from collections.abc import Callable
from typing import Any, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from esquemas import (
    BorradorEspecificacion, BorradorPlan, BorradorTareas, DecisionesPlan, DecisionTecnica,
    DocumentoTecnico, Especificacion, ListaTareas, Plan, PRD, TurnoTecnico,
)
from exportadores import prd_a_markdown
from prompts import (
    CONVERSACION_PRODUCTO_PROMPT,
    CONVERSACION_ESPECIFICACION_PROMPT,
    CONVERSACION_PLAN_PROMPT,
    CONVERSACION_TAREAS_PROMPT,
    CONVERSACION_TECNICA_PROMPT,
    DECISIONES_PLAN_PROMPT,
    DOCUMENTO_TECNICO_PROMPT,
    ESPECIFICACION_PROMPT,
    PLAN_PROMPT,
    PRD_PROMPT,
    TAREAS_PROMPT,
)
from validacion import (
    ErrorDocumento, ids_prd, validar_especificacion, validar_plan, validar_prd, validar_tareas,
    validar_tecnico,
)

MAX_CORRECCIONES = 2
Modelo = TypeVar("Modelo", bound=BaseModel)


class RespuestaGeminiVaciaError(RuntimeError):
    """Gemini no proporcionó un borrador que se pueda corregir."""


class RespuestaGeminiIncompletaError(ErrorDocumento):
    """Gemini terminó una respuesta antes de completarla."""


def _respuesta_bloqueada_o_vacia(respuesta: AIMessage) -> bool:
    metadatos = respuesta.response_metadata
    feedback = metadatos.get("prompt_feedback", {})
    motivo_bloqueo = feedback.get("block_reason")
    nombre_bloqueo = getattr(motivo_bloqueo, "name", motivo_bloqueo)
    if nombre_bloqueo not in (None, 0, "0", "BLOCKED_REASON_UNSPECIFIED"):
        return True

    motivo_fin = metadatos.get("finish_reason")
    nombre_fin = getattr(motivo_fin, "name", motivo_fin)
    if nombre_fin in {
        "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION",
    }:
        return True
    return not respuesta.text.strip() and not respuesta.tool_calls


def _verificar_respuesta_completa(respuesta: AIMessage) -> None:
    if _respuesta_bloqueada_o_vacia(respuesta):
        raise RespuestaGeminiVaciaError(
            "Gemini devolvió una respuesta vacía o bloqueada."
        )

    motivo = respuesta.response_metadata.get("finish_reason")
    nombre_motivo = getattr(motivo, "name", motivo)
    if nombre_motivo is None or nombre_motivo == "STOP":
        return
    if nombre_motivo == "MAX_TOKENS":
        raise RespuestaGeminiIncompletaError(
            "Gemini agotó el límite de tokens antes de completar la respuesta."
        )
    raise RespuestaGeminiIncompletaError(
        f"Gemini terminó la respuesta antes de completarla ({nombre_motivo})."
    )


def _interpretar_salida_estructurada(resultado: Any, modelo: type[Modelo]) -> Modelo:
    if not isinstance(resultado, dict) or "raw" not in resultado:
        return modelo.model_validate(resultado)

    respuesta = resultado["raw"]
    if not isinstance(respuesta, AIMessage):
        raise TypeError("La salida estructurada no contiene un AIMessage original.")
    _verificar_respuesta_completa(respuesta)

    error_parseo = resultado.get("parsing_error")
    if error_parseo is not None:
        raise error_parseo
    if respuesta.tool_calls:
        return modelo.model_validate(resultado["parsed"])
    return modelo.model_validate_json(respuesta.text)


def _invocar_texto_completo(cadena, entrada: dict) -> str:
    respuesta = cadena.invoke(entrada)
    if not isinstance(respuesta, AIMessage):
        raise TypeError("La respuesta conversacional no es un AIMessage.")
    _verificar_respuesta_completa(respuesta)
    return respuesta.text


def responder_conversacion(
    mensaje: str,
    historial: list[BaseMessage],
    fase: str,
    llm: ChatGoogleGenerativeAI,
    *,
    prd_markdown: str = "",
    decisiones: str = "",
    tecnico_markdown: str = "",
    historia: PRD.HistoriaUsuario | None = None,
    especificacion_anterior: str = "",
    especificacion_markdown: str = "",
    plan_anterior: str = "",
    plan_markdown: str = "",
    tareas_anteriores: str = "",
) -> str | TurnoTecnico:
    """Una llamada por turno, incluso al interpretar las decisiones técnicas."""
    datos = {"historial": historial, "mensaje": mensaje, "prd": prd_markdown}
    if fase == "producto":
        cadena = CONVERSACION_PRODUCTO_PROMPT | llm
        return _invocar_texto_completo(cadena, datos)

    if fase == "especificacion":
        if historia is None:
            raise ValueError("Se necesita una historia para la entrevista.")
        cadena = CONVERSACION_ESPECIFICACION_PROMPT | llm
        return _invocar_texto_completo(cadena, {
            **datos,
            "tecnico": tecnico_markdown,
            "historia": historia.model_dump_json(indent=2),
            "anterior": especificacion_anterior or "No hay especificación anterior.",
        })
    if fase == "plan":
        if historia is None or not especificacion_markdown:
            raise ValueError("Se necesita una especificación para la entrevista del plan.")
        cadena = CONVERSACION_PLAN_PROMPT | llm
        return _invocar_texto_completo(cadena, {
            **datos, "tecnico": tecnico_markdown, "especificacion": especificacion_markdown,
            "anterior": plan_anterior or "No hay plan anterior.",
        })
    if fase == "tareas":
        if not especificacion_markdown or not plan_markdown:
            raise ValueError("Se necesitan la especificación y el plan para la entrevista de tareas.")
        cadena = CONVERSACION_TAREAS_PROMPT | llm
        return _invocar_texto_completo(cadena, {
            **datos, "tecnico": tecnico_markdown, "especificacion": especificacion_markdown,
            "plan": plan_markdown, "anterior": tareas_anteriores or "No hay tareas anteriores.",
        })
    if fase != "tecnico":
        raise ValueError(f"Fase de conversación no compatible: {fase}")
    cadena = CONVERSACION_TECNICA_PROMPT | llm.with_structured_output(
        TurnoTecnico, include_raw=True
    )
    return _interpretar_salida_estructurada(
        cadena.invoke({**datos, "decisiones": decisiones}), TurnoTecnico
    )


def generar_prd(
    historial: list[BaseMessage],
    llm: ChatGoogleGenerativeAI,
    *,
    anterior: PRD | None = None,
    reservados=(),
) -> PRD:
    """Comprueba el borrador contra el PRD vigente antes de sustituirlo."""
    cadena = PRD_PROMPT | llm.with_structured_output(PRD, include_raw=True)
    retirados = set(reservados) - ids_prd(anterior)
    resultado = cadena.invoke({
        "historial": historial,
        "anterior": prd_a_markdown(anterior) if anterior is not None else "Primer PRD.",
        "retirados": ", ".join(sorted(retirados)) or "Ninguno.",
    })
    prd = _interpretar_salida_estructurada(resultado, PRD)
    validar_prd(prd, anterior, reservados)
    return prd


def generar_documento_tecnico(
    prd_markdown: str,
    preferencias: str,
    contexto: str,
    fuentes_disponibles: list[str],
    llm: ChatGoogleGenerativeAI,
) -> DocumentoTecnico:
    """Genera y valida el documento técnico, limitando citas a fuentes recuperadas."""
    cadena = DOCUMENTO_TECNICO_PROMPT | llm.with_structured_output(
        DocumentoTecnico, include_raw=True
    )
    resultado = cadena.invoke(
        {
            "prd": prd_markdown,
            "preferencias": preferencias,
            "contexto": contexto,
        }
    )
    documento = _interpretar_salida_estructurada(resultado, DocumentoTecnico)
    validar_tecnico(documento, fuentes_disponibles)
    return documento


def extraer_decisiones_plan(
    tecnico_markdown: str, especificacion_markdown: str,
    historial: list[BaseMessage], llm: ChatGoogleGenerativeAI,
) -> list[DecisionTecnica]:
    cadena = DECISIONES_PLAN_PROMPT | llm.with_structured_output(
        DecisionesPlan, include_raw=True
    )
    resultado = cadena.invoke({
        "tecnico": tecnico_markdown, "especificacion": especificacion_markdown,
        "historial": historial,
    })
    return _interpretar_salida_estructurada(resultado, DecisionesPlan).decisiones


def generar_especificacion(
    prd_markdown: str,
    tecnico_markdown: str,
    historia: PRD.HistoriaUsuario,
    historial: list[BaseMessage],
    llm: ChatGoogleGenerativeAI,
    *,
    anterior: str = "",
    ids_retirados=(),
) -> Especificacion:
    cadena = ESPECIFICACION_PROMPT | llm.with_structured_output(
        BorradorEspecificacion, include_raw=True
    )
    resultado = cadena.invoke({
        "prd": prd_markdown,
        "tecnico": tecnico_markdown,
        "historia": historia.model_dump_json(indent=2),
        "historial": historial,
        "anterior": anterior or "No hay especificación anterior.",
        "ids_retirados": ", ".join(sorted(ids_retirados)) or "Ninguno.",
    })
    borrador = _interpretar_salida_estructurada(resultado, BorradorEspecificacion)
    especificacion = Especificacion(historia=historia, **borrador.model_dump())
    validar_especificacion(especificacion, historia)
    return especificacion


def generar_plan(
    prd_markdown: str, tecnico_markdown: str, especificacion: Especificacion,
    especificacion_markdown: str, historial: list[BaseMessage], contexto: str,
    fuentes_disponibles: list[str], llm: ChatGoogleGenerativeAI, *, anterior: str = "",
) -> Plan:
    cadena = PLAN_PROMPT | llm.with_structured_output(BorradorPlan, include_raw=True)
    resultado = cadena.invoke({
        "prd": prd_markdown, "tecnico": tecnico_markdown,
        "especificacion": especificacion_markdown, "historial": historial,
        "contexto": contexto, "anterior": anterior or "No hay plan anterior.",
    })
    borrador = _interpretar_salida_estructurada(resultado, BorradorPlan)
    plan = Plan(historia=especificacion.historia, **borrador.model_dump())
    validar_plan(plan, especificacion.historia, fuentes_disponibles)
    return plan


def generar_tareas(
    especificacion: Especificacion, especificacion_markdown: str, plan: Plan,
    plan_markdown: str, tecnico_markdown: str, historial: list[BaseMessage],
    llm: ChatGoogleGenerativeAI, *, anterior: str = "",
    al_corregir: Callable[[Exception], None] | None = None,
) -> ListaTareas:
    """Sin RAG: las tareas descomponen un plan que ya se apoyó en el corpus.

    Un resultado inválido vuelve al modelo con sus errores hasta MAX_CORRECCIONES veces.
    """
    cadena = TAREAS_PROMPT | llm.with_structured_output(
        BorradorTareas, include_raw=True
    )
    entrada = {
        "tecnico": tecnico_markdown, "especificacion": especificacion_markdown,
        "plan": plan_markdown, "historial": historial,
        "anterior": anterior or "No hay tareas anteriores.",
    }
    correcciones = 0
    while True:
        borrador = None
        try:
            borrador = _interpretar_salida_estructurada(
                cadena.invoke(entrada), BorradorTareas
            )
            tareas = ListaTareas(
                historia=especificacion.historia, fases=plan.fases, **borrador.model_dump()
            )
            validar_tareas(tareas, especificacion, plan)
            return tareas
        except (ErrorDocumento, ValidationError, OutputParserException) as error:
            if correcciones == MAX_CORRECCIONES:
                raise
            correcciones += 1
            if al_corregir is not None:
                al_corregir(error)
            propuesta = borrador.model_dump_json(indent=2) if borrador else "No se pudo interpretar."
            peticion = (
                "Devuelve la lista completa, pero más breve."
                if isinstance(error, RespuestaGeminiIncompletaError)
                else "Devuelve la lista completa corregida y conserva lo que ya es válido."
            )
            entrada["correccion"] = [HumanMessage(content=(
                f"La propuesta anterior no es válida: {error}\n\n"
                f"Propuesta anterior:\n{propuesta}\n\n"
                f"{peticion}"
            ))]
