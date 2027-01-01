from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from esquemas import BorradorEspecificacion, DocumentoTecnico, Especificacion, PRD, TurnoTecnico
from exportadores import prd_a_markdown
from prompts import (
    CONVERSACION_PRODUCTO_PROMPT,
    CONVERSACION_ESPECIFICACION_PROMPT,
    CONVERSACION_TECNICA_PROMPT,
    DOCUMENTO_TECNICO_PROMPT,
    ESPECIFICACION_PROMPT,
    PRD_PROMPT,
)
from validacion import ids_prd, validar_especificacion, validar_prd, validar_tecnico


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
) -> str | TurnoTecnico:
    """Una llamada por turno, incluso al interpretar las decisiones técnicas."""
    datos = {"historial": historial, "mensaje": mensaje, "prd": prd_markdown}
    if fase == "producto":
        cadena = CONVERSACION_PRODUCTO_PROMPT | llm
        return cadena.invoke(datos).text

    if fase == "especificacion":
        if historia is None:
            raise ValueError("Se necesita una historia para la entrevista.")
        cadena = CONVERSACION_ESPECIFICACION_PROMPT | llm
        return cadena.invoke({
            **datos,
            "tecnico": tecnico_markdown,
            "historia": historia.model_dump_json(indent=2),
            "anterior": especificacion_anterior or "No hay especificación anterior.",
        }).text
    if fase != "tecnico":
        raise ValueError(f"Fase de conversación no compatible: {fase}")
    cadena = CONVERSACION_TECNICA_PROMPT | llm.with_structured_output(TurnoTecnico)
    return TurnoTecnico.model_validate(cadena.invoke({**datos, "decisiones": decisiones}))


def generar_prd(
    historial: list[BaseMessage],
    llm: ChatGoogleGenerativeAI,
    *,
    anterior: PRD | None = None,
    reservados=(),
) -> PRD:
    """Comprueba el borrador contra el PRD vigente antes de sustituirlo."""
    cadena = PRD_PROMPT | llm.with_structured_output(PRD)
    retirados = set(reservados) - ids_prd(anterior)
    resultado = cadena.invoke({
        "historial": historial,
        "anterior": prd_a_markdown(anterior) if anterior is not None else "Primer PRD.",
        "retirados": ", ".join(sorted(retirados)) or "Ninguno.",
    })
    prd = PRD.model_validate(resultado)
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
    cadena = DOCUMENTO_TECNICO_PROMPT | llm.with_structured_output(DocumentoTecnico)
    resultado = cadena.invoke(
        {
            "prd": prd_markdown,
            "preferencias": preferencias,
            "contexto": contexto,
        }
    )
    documento = DocumentoTecnico.model_validate(resultado)
    validar_tecnico(documento, fuentes_disponibles)
    return documento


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
    cadena = ESPECIFICACION_PROMPT | llm.with_structured_output(BorradorEspecificacion)
    resultado = cadena.invoke({
        "prd": prd_markdown,
        "tecnico": tecnico_markdown,
        "historia": historia.model_dump_json(indent=2),
        "historial": historial,
        "anterior": anterior or "No hay especificación anterior.",
        "ids_retirados": ", ".join(sorted(ids_retirados)) or "Ninguno.",
    })
    borrador = BorradorEspecificacion.model_validate(resultado)
    especificacion = Especificacion(historia=historia, **borrador.model_dump())
    validar_especificacion(especificacion, historia)
    return especificacion
