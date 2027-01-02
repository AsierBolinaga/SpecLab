"""Transiciones del proyecto y generación de documentos de la sesión."""

import logging
from pathlib import Path
import traceback

import chromadb.errors
import httpx
import streamlit as st
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_google_genai._common import GoogleGenerativeAIError
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleAPIError,
    GoogleContextOverflowError,
)
from pydantic import ValidationError

import cadenas
import indexador
import rag
from entrevista import contexto_generador, resumir_decisiones
from esquemas import DecisionesPlan, PRD
from exportadores import (
    documento_tecnico_a_markdown, especificacion_a_markdown, plan_a_markdown, prd_a_markdown,
    tareas_a_markdown,
)
from persistencia import (
    exportar_especificacion, exportar_plan, exportar_prd, exportar_tareas, exportar_tecnico,
    huella_especificacion, huella_plan, huella_prd, huella_tecnico,
)
from validacion import (
    ErrorDocumento, cambios_ambiguos_requisitos, ids_prd, resumir_cambios_prd,
    validar_especificacion, validar_plan, validar_tareas,
)

logger = logging.getLogger("speclab")

# Fases con una entrevista independiente por historia de usuario.
FASES_HISTORIA = ("especificacion", "plan", "tareas")


def convertir_historial(historial: list[dict]) -> list[BaseMessage]:
    """Adapta los mensajes de la sesión a los tipos que espera LangChain."""
    mensajes_langchain: list[BaseMessage] = []
    for mensaje in historial:
        if mensaje["rol"] == "user":
            mensajes_langchain.append(HumanMessage(content=mensaje["contenido"]))
        elif mensaje["rol"] == "assistant":
            mensajes_langchain.append(AIMessage(content=mensaje["contenido"]))
        else:
            raise ValueError(f"Rol de mensaje no compatible: {mensaje['rol']}")
    return mensajes_langchain


def preparar_historia(identificador: str) -> None:
    st.session_state.fase = "especificacion"
    st.session_state.historia_activa = identificador
    st.session_state.error = None
    if not any(
        mensaje["fase"] == "especificacion"
        and mensaje.get("historia") == identificador
        for mensaje in st.session_state.mensajes
    ):
        st.session_state.mensajes.append({
            "rol": "assistant",
            "contenido": (
                f"Vamos a concretar la historia {identificador}. "
                "¿Qué debe incluir, qué queda fuera y qué casos límite deben contemplarse?"
            ),
            "fase": "especificacion",
            "historia": identificador,
        })


def preparar_plan(identificador: str) -> None:
    if not especificacion_vigente(identificador):
        raise ValueError("Se necesita una especificación vigente para preparar el plan.")
    st.session_state.fase = "plan"
    st.session_state.historia_activa = identificador
    st.session_state.error = None
    if not any(m["fase"] == "plan" and m.get("historia") == identificador
               for m in st.session_state.mensajes):
        st.session_state.mensajes.append({
            "rol": "assistant", "fase": "plan", "historia": identificador,
            "contenido": (
                f"Vamos a planificar {identificador}. ¿Hay restricciones de implementación, "
                "integración o verificación que debamos tener en cuenta?"
            ),
        })


def preparar_tareas(identificador: str) -> None:
    if not plan_vigente(identificador):
        raise ValueError("Se necesita un plan vigente para preparar las tareas.")
    st.session_state.fase = "tareas"
    st.session_state.historia_activa = identificador
    st.session_state.error = None
    if not any(m["fase"] == "tareas" and m.get("historia") == identificador
               for m in st.session_state.mensajes):
        st.session_state.mensajes.append({
            "rol": "assistant", "fase": "tareas", "historia": identificador,
            "contenido": (
                f"Vamos a desglosar {identificador} en tareas. ¿Qué existe ya, qué nivel de "
                "detalle prefieres y cuándo se considera terminada una tarea?"
            ),
        })


def cambiar_historia() -> None:
    seleccionada = st.session_state.historia_seleccionada
    st.session_state.historia_consultada = seleccionada
    if seleccionada is not None:
        preparar_historia(seleccionada)
    elif st.session_state.fase in FASES_HISTORIA:
        st.session_state.fase = "tecnico"
        st.session_state.historia_activa = None


def mensaje_pendiente(fase: str, historia: str | None = None) -> dict | None:
    return next((
        mensaje for mensaje in st.session_state.mensajes
        if mensaje["fase"] == fase
        and (fase not in FASES_HISTORIA or mensaje.get("historia") == historia)
        and mensaje.get("pendiente_reenvio")
    ), None)


def documentos_base_vigentes() -> bool:
    return bool(
        st.session_state.prd is not None
        and st.session_state.documento_tecnico is not None
        and not st.session_state.prd_pendiente
        and not st.session_state.documento_tecnico_pendiente
        and st.session_state.inicio_edicion is None
        and mensaje_pendiente("producto") is None
        and mensaje_pendiente("tecnico") is None
    )


def especificacion_vigente(identificador: str | None) -> bool:
    especificacion = st.session_state.especificaciones.get(identificador)
    if not documentos_base_vigentes() or especificacion is None:
        return False
    return bool(
        not especificacion["pendiente"]
        and identificador not in st.session_state.especificaciones_en_revision
        and mensaje_pendiente("especificacion", identificador) is None
        and especificacion["prd_revision"] == huella_prd(st.session_state.prd)
        and especificacion["tecnico_revision"] == huella_tecnico(st.session_state.documento_tecnico)
    )


def plan_vigente(identificador: str | None) -> bool:
    plan = st.session_state.planes.get(identificador)
    if plan is None or not especificacion_vigente(identificador):
        return False
    return bool(
        not plan["pendiente"] and mensaje_pendiente("plan", identificador) is None
        and plan["prd_revision"] == huella_prd(st.session_state.prd)
        and plan["tecnico_revision"] == huella_tecnico(st.session_state.documento_tecnico)
        and plan["especificacion_revision"] == huella_especificacion(
            st.session_state.especificaciones[identificador]["documento"]
        )
    )


def documentos_de_fase(fase: str) -> dict:
    return {
        "especificacion": st.session_state.especificaciones,
        "plan": st.session_state.planes,
        "tareas": st.session_state.tareas,
    }[fase]


def contexto_documentos(fase: str, identificador: str) -> tuple[str, ...]:
    """Huellas de los documentos de los que parte el plan o las tareas."""
    contexto = (
        huella_prd(st.session_state.prd),
        huella_tecnico(st.session_state.documento_tecnico),
        huella_especificacion(st.session_state.especificaciones[identificador]["documento"]),
    )
    if fase == "tareas":
        contexto += (huella_plan(st.session_state.planes[identificador]["documento"]),)
    return contexto


def tareas_vigentes(identificador: str | None) -> bool:
    tareas = st.session_state.tareas.get(identificador)
    if tareas is None or not plan_vigente(identificador):
        return False
    return bool(
        not tareas["pendiente"] and mensaje_pendiente("tareas", identificador) is None
        and (tareas["prd_revision"], tareas["tecnico_revision"],
             tareas["especificacion_revision"], tareas["plan_revision"])
        == contexto_documentos("tareas", identificador)
    )


def buscar_historia(identificador: str | None):
    prd = st.session_state.prd
    if prd is None or identificador is None:
        return None
    return next((h for h in prd.historias_usuario if h.identificador == identificador), None)


def archivar_especificaciones_retiradas(nuevo_prd: PRD) -> None:
    historias_vigentes = {historia.identificador for historia in nuevo_prd.historias_usuario}
    for identificador in list(st.session_state.especificaciones):
        if identificador not in historias_vigentes:
            st.session_state.especificaciones_archivadas[identificador] = (
                st.session_state.especificaciones.pop(identificador)
            )
    for identificador in list(st.session_state.especificaciones_en_revision):
        if identificador not in historias_vigentes:
            st.session_state.especificaciones_en_revision.pop(identificador)
    for identificador in list(st.session_state.planes):
        if identificador not in historias_vigentes:
            st.session_state.planes_archivados[identificador] = st.session_state.planes.pop(identificador)
    for identificador in list(st.session_state.tareas):
        if identificador not in historias_vigentes:
            st.session_state.tareas_archivadas[identificador] = st.session_state.tareas.pop(identificador)


def mensajes_historia(fase: str, identificador: str | None) -> list[dict]:
    """Entrevista válida de una historia en una fase, sin los mensajes fallidos."""
    return [
        {"rol": mensaje["rol"], "contenido": mensaje["contenido"]}
        for mensaje in st.session_state.mensajes
        if mensaje["fase"] == fase
        and mensaje.get("historia") == identificador
        and not mensaje.get("fallido")
    ]


def revision_especificacion_vigente(identificador: str) -> bool:
    revision = st.session_state.especificaciones_en_revision.get(identificador)
    anterior = st.session_state.especificaciones.get(identificador)
    if revision is None or anterior is None or not documentos_base_vigentes():
        return False
    return bool(
        revision["archivo_anterior"] == anterior["archivo"]
        and revision["prd_revision"] == huella_prd(st.session_state.prd)
        and revision["tecnico_revision"] == huella_tecnico(st.session_state.documento_tecnico)
        and revision["mensajes"] == mensajes_historia("especificacion", identificador)
        # Un fallo en el plan o las tareas no puede bloquear la especificación de la que dependen.
        and mensaje_pendiente("especificacion", identificador) is None
    )


def aceptar_revision_especificacion(identificador: str) -> None:
    if not revision_especificacion_vigente(identificador):
        st.session_state.error = "La revisión ya no está vigente. Descártala y vuelve a generar."
        return
    revision = st.session_state.especificaciones_en_revision.pop(identificador)
    st.session_state.especificaciones[identificador] = revision["datos"]
    st.session_state.error = None
    st.session_state.mensaje_exito = f"Especificación de {identificador} revisada y aceptada."


def _registrar_error(etapa: str, error: Exception) -> None:
    traza = " > ".join(
        f"{Path(marco.filename).name}:{marco.lineno}:{marco.name}"
        for marco in traceback.extract_tb(error.__traceback__)
    )
    logger.error(
        "Error en %s (%s). Traza sin datos: %s",
        etapa,
        type(error).__name__,
        traza,
    )


def generar_prd_sesion(llm, nombre_valido: bool) -> None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    inicio = st.session_state.inicio_edicion
    mensajes = st.session_state.mensajes[inicio[0]:] if inicio else st.session_state.mensajes
    historial = convertir_historial(
        [
            mensaje for mensaje in mensajes
            if mensaje["fase"] == "producto" and not mensaje.get("fallido")
        ]
    )
    try:
        with st.spinner("Generando y validando el PRD..."):
            nuevo_prd = cadenas.generar_prd(
                historial, llm,
                anterior=st.session_state.prd,
                reservados=st.session_state.ids_reservados,
            )
            nuevo_prd_markdown = prd_a_markdown(nuevo_prd)
    except (
        ChatGoogleGenerativeAIError,
        GoogleAPIError,
        GoogleContextOverflowError,
        GoogleGenerativeAIError,
        httpx.RequestError,
        OutputParserException,
        ValidationError,
        ValueError,
        RuntimeError,
        OSError,
    ) as error:
        _registrar_error("generación del PRD", error)
        detalle = str(error) if isinstance(error, ErrorDocumento) else type(error).__name__
        st.session_state.error = (
            f"No se pudo generar y validar el PRD ({detalle}). "
            "Se conserva la versión válida anterior, si existía."
        )
    else:
        cambios_prd = resumir_cambios_prd(st.session_state.prd, nuevo_prd)
        archivar_especificaciones_retiradas(nuevo_prd)
        st.session_state.ids_reservados.update(ids_prd(st.session_state.prd))
        st.session_state.ids_reservados.update(ids_prd(nuevo_prd))
        st.session_state.inicio_edicion = None
        st.session_state.prd = nuevo_prd
        st.session_state.prd_markdown = nuevo_prd_markdown
        st.session_state.prd_archivo = exportar_prd(
            nuevo_prd,
            st.session_state.proyecto_id,
            st.session_state.ids_reservados,
            nombre_proyecto=st.session_state.nombre_proyecto if nombre_valido else None,
        )
        st.session_state.historias_csv = None
        st.session_state.prd_pendiente = False
        st.session_state.fase = "tecnico"
        if st.session_state.documento_tecnico is not None:
            st.session_state.documento_tecnico_pendiente = True
        st.session_state.mensajes.append(
            {
                "rol": "assistant",
                "contenido": (
                    "El PRD está generado. Ahora podemos definir las preferencias "
                    "técnicas para preparar la propuesta."
                ),
                "fase": "tecnico",
            }
        )
        st.session_state.mensaje_exito = (
            f"PRD generado y validado. {cambios_prd} "
            "La conversación ha pasado a la fase técnica."
        )
    st.rerun()


def generar_tecnico_sesion(llm, api_key: str, k: int) -> None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    vigentes = st.session_state.decisiones_tecnicas
    consulta = rag.construir_consulta_tecnica(
        st.session_state.prd,
        [
            *resumir_decisiones({
                tema: decision for tema, decision in vigentes.items()
                if decision["estado"] != "descartada"
            }),
            *st.session_state.preferencias_tecnicas,
        ],
    )
    preferencias = contexto_generador(vigentes, st.session_state.preferencias_tecnicas)
    etapa = "preparación del índice"
    try:
        with st.spinner(
            "Comprobando el índice técnico. Si falta, está incompleto o desactualizado, "
            "se reconstruirá con Google y puede consumir cuota..."
        ):
            indexador.asegurar_indice(api_key.strip())
        etapa = "recuperación del corpus"
        with st.spinner("Recuperando fuentes y generando el documento técnico..."):
            documentos_recuperados = rag.recuperar_documentos(
                consulta,
                api_key,
                int(k),
            )
            contexto = rag.formatear_contexto_recuperado(documentos_recuperados)
            fuentes_disponibles = sorted(
                {
                    documento.metadata["source"]
                    for documento in documentos_recuperados
                }
            )
            etapa = "generación y validación del documento"
            nuevo_documento_tecnico = cadenas.generar_documento_tecnico(
                st.session_state.prd_markdown,
                preferencias,
                contexto,
                fuentes_disponibles,
                llm,
            )
            nuevo_documento_tecnico_markdown = documento_tecnico_a_markdown(
                nuevo_documento_tecnico
            )
        nuevas_fuentes = [
            {
                "source": documento.metadata["source"],
                "chunk_index": documento.metadata["chunk_index"],
                "contenido": documento.page_content,
            }
            for documento in documentos_recuperados
        ]
    except (
        ChatGoogleGenerativeAIError,
        GoogleAPIError,
        GoogleContextOverflowError,
        GoogleGenerativeAIError,
        httpx.RequestError,
        chromadb.errors.ChromaError,
        OSError,
        RuntimeError,
        OutputParserException,
        ValidationError,
        ValueError,
    ) as error:
        _registrar_error(etapa, error)
        if isinstance(error, ValidationError):
            detalle_error = (
                "La salida generada no cumple el esquema del documento técnico "
                "(ValidationError)."
            )
        elif isinstance(error, OutputParserException):
            detalle_error = (
                "El modelo no devolvió una salida estructurada válida "
                "(OutputParserException)."
            )
        elif isinstance(error, ErrorDocumento):
            detalle_error = str(error)
        else:
            detalle_error = (
                f"Error de proveedor o almacenamiento ({type(error).__name__}). "
                "Comprueba la API key, la cuota y la disponibilidad del índice."
            )
        st.session_state.error = (
            f"No se pudo completar la {etapa}. "
            f"{detalle_error} Se conserva la última versión válida, si existía."
        )
    else:
        st.session_state.documento_tecnico = nuevo_documento_tecnico
        st.session_state.documento_tecnico_markdown = (
            nuevo_documento_tecnico_markdown
        )
        st.session_state.fuentes_recuperadas = nuevas_fuentes
        # El archivo fija el PRD, las decisiones y las fuentes usados en esta generación.
        st.session_state.documento_tecnico_archivo = exportar_tecnico(
            nuevo_documento_tecnico,
            st.session_state.proyecto_id,
            st.session_state.prd,
            st.session_state.decisiones_tecnicas,
            st.session_state.preferencias_tecnicas,
            nuevas_fuentes,
        )
        st.session_state.documento_tecnico_pendiente = False
        st.session_state.mensaje_exito = (
            "Documento técnico generado y validado."
        )
    st.rerun()


def generar_especificacion_sesion(llm, historia_activa: PRD.HistoriaUsuario) -> None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    mensajes_entrevista = mensajes_historia("especificacion", historia_activa.identificador)
    version_anterior = st.session_state.especificaciones.get(historia_activa.identificador)
    documento_anterior = version_anterior["documento"] if version_anterior else None
    ids_anteriores = (
        {r.identificador for r in documento_anterior.requisitos_funcionales}
        if documento_anterior else set()
    )
    reservados = set(version_anterior.get("ids_reservados", ())) if version_anterior else set()
    reservados.update(ids_anteriores)
    try:
        with st.spinner("Generando y validando la especificación..."):
            especificacion = cadenas.generar_especificacion(
                st.session_state.prd_markdown,
                st.session_state.documento_tecnico_markdown,
                historia_activa,
                convertir_historial(mensajes_entrevista),
                llm,
                anterior=version_anterior["markdown"] if version_anterior else "",
                ids_retirados=reservados - ids_anteriores,
            )
            validar_especificacion(
                especificacion, historia_activa, anterior=documento_anterior, reservados=reservados,
            )
            reservados.update(r.identificador for r in especificacion.requisitos_funcionales)
            markdown = especificacion_a_markdown(especificacion)
            archivo = exportar_especificacion(
                especificacion, st.session_state.proyecto_id, st.session_state.prd,
                st.session_state.documento_tecnico, mensajes_entrevista, ids_reservados=reservados,
            )
    except (
        ChatGoogleGenerativeAIError,
        GoogleAPIError,
        GoogleContextOverflowError,
        GoogleGenerativeAIError,
        httpx.RequestError,
        OutputParserException,
        ValidationError,
        ValueError,
        RuntimeError,
        OSError,
    ) as error:
        _registrar_error("generación de la especificación", error)
        detalle = str(error) if isinstance(error, ErrorDocumento) else type(error).__name__
        st.session_state.error = (
            f"No se pudo generar y validar la especificación ({detalle}). "
            "Se conserva la versión válida anterior, si existía."
        )
    else:
        datos = {
            "documento": especificacion,
            "markdown": markdown,
            "archivo": archivo,
            "ids_reservados": reservados,
            "prd_revision": huella_prd(st.session_state.prd),
            "tecnico_revision": huella_tecnico(st.session_state.documento_tecnico),
            "pendiente": False,
        }
        cambios = (
            cambios_ambiguos_requisitos(documento_anterior, especificacion)
            if documento_anterior else []
        )
        if cambios:
            st.session_state.especificaciones_en_revision[historia_activa.identificador] = {
                "datos": datos,
                "cambios": cambios,
                "mensajes": mensajes_entrevista,
                "archivo_anterior": version_anterior["archivo"],
                "prd_revision": datos["prd_revision"],
                "tecnico_revision": datos["tecnico_revision"],
            }
            st.session_state.mensaje_exito = (
                "Revisa los cambios de identificadores antes de publicar la especificación."
            )
        else:
            st.session_state.especificaciones[historia_activa.identificador] = datos
            st.session_state.mensaje_exito = (
                f"Especificación de {historia_activa.identificador} generada y validada."
            )
    st.rerun()


def generar_plan_sesion(llm, historia_activa: PRD.HistoriaUsuario, api_key: str, k: int) -> None:
    identificador = historia_activa.identificador
    if not especificacion_vigente(identificador) or mensaje_pendiente("plan", identificador):
        st.session_state.error = "El plan necesita una especificación vigente y una entrevista sin mensajes pendientes."
        st.rerun()
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    especificacion = st.session_state.especificaciones[identificador]
    anterior = st.session_state.planes.get(identificador)
    mensajes = mensajes_historia("plan", identificador)
    etapa = "preparación del índice"
    try:
        with st.spinner("Interpretando las decisiones y recuperando fuentes para el plan..."):
            indexador.asegurar_indice(api_key.strip())
            etapa = "interpretación de las decisiones del plan"
            decisiones = DecisionesPlan(decisiones=cadenas.extraer_decisiones_plan(
                st.session_state.documento_tecnico_markdown, especificacion["markdown"],
                convertir_historial(mensajes), llm,
            ))
            etapa = "recuperación del corpus"
            consulta = rag.construir_consulta_plan(
                especificacion["documento"], decisiones.decisiones,
            )
            documentos = rag.recuperar_documentos(consulta, api_key, k)
            contexto = rag.formatear_contexto_recuperado(documentos)
            fuentes = sorted({documento.metadata["source"] for documento in documentos})
            fragmentos = [
                {"source": d.metadata["source"], "chunk_index": d.metadata["chunk_index"],
                 "contenido": d.page_content}
                for d in documentos
            ]
            etapa = "generación del plan"
            plan = cadenas.generar_plan(
                st.session_state.prd_markdown, st.session_state.documento_tecnico_markdown,
                especificacion["documento"], especificacion["markdown"],
                convertir_historial(mensajes), contexto, fuentes, llm,
                anterior=anterior["markdown"] if anterior else "",
            )
            validar_plan(plan, historia_activa, fuentes)
            markdown = plan_a_markdown(plan)
            archivo = exportar_plan(
                plan, st.session_state.proyecto_id, st.session_state.prd,
                st.session_state.documento_tecnico, especificacion["documento"],
                mensajes, fragmentos, decisiones_rag=decisiones,
            )
    except (
        ChatGoogleGenerativeAIError, GoogleAPIError, GoogleContextOverflowError,
        GoogleGenerativeAIError, chromadb.errors.ChromaError, OSError, RuntimeError,
        httpx.RequestError,
        OutputParserException, ValidationError, ValueError,
    ) as error:
        _registrar_error(etapa, error)
        detalle = str(error) if isinstance(error, ErrorDocumento) else type(error).__name__
        st.session_state.error = (
            f"No se pudo completar la {etapa} ({detalle}). "
            "Se conserva la última versión válida del plan, si existía."
        )
    else:
        st.session_state.planes[identificador] = {
            "documento": plan, "markdown": markdown, "archivo": archivo,
            "prd_revision": huella_prd(st.session_state.prd),
            "tecnico_revision": huella_tecnico(st.session_state.documento_tecnico),
            "especificacion_revision": huella_especificacion(especificacion["documento"]),
            "fuentes_recuperadas": fragmentos, "decisiones_rag": decisiones, "pendiente": False,
        }
        st.session_state.mensaje_exito = f"Plan de {identificador} generado y validado."
    st.rerun()


def generar_tareas_sesion(llm, historia_activa: PRD.HistoriaUsuario) -> None:
    identificador = historia_activa.identificador
    if not plan_vigente(identificador) or mensaje_pendiente("tareas", identificador):
        st.session_state.error = "Las tareas necesitan un plan vigente y una entrevista sin mensajes pendientes."
        st.rerun()
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    especificacion = st.session_state.especificaciones[identificador]
    plan = st.session_state.planes[identificador]
    anterior = st.session_state.tareas.get(identificador)
    mensajes = mensajes_historia("tareas", identificador)
    correcciones: list[Exception] = []
    try:
        with st.spinner("Generando y validando las tareas..."):
            tareas = cadenas.generar_tareas(
                especificacion["documento"], especificacion["markdown"], plan["documento"],
                plan["markdown"], st.session_state.documento_tecnico_markdown,
                convertir_historial(mensajes), llm,
                anterior=anterior["markdown"] if anterior else "",
                al_corregir=correcciones.append,
            )
            validar_tareas(tareas, especificacion["documento"], plan["documento"])
            markdown = tareas_a_markdown(tareas)
            archivo = exportar_tareas(
                tareas, st.session_state.proyecto_id, st.session_state.prd,
                st.session_state.documento_tecnico, especificacion["documento"],
                plan["documento"], mensajes,
            )
    except (
        ChatGoogleGenerativeAIError, GoogleAPIError, GoogleContextOverflowError,
        GoogleGenerativeAIError, OutputParserException, ValidationError, ValueError,
        httpx.RequestError, RuntimeError, OSError,
    ) as error:
        _registrar_error("generación de las tareas", error)
        detalle = (
            str(error)
            if isinstance(error, (ErrorDocumento, cadenas.RespuestaGeminiVaciaError))
            else type(error).__name__
        )
        intentos = f" tras {len(correcciones)} correcciones automáticas" if correcciones else ""
        st.session_state.error = (
            f"No se pudieron generar y validar las tareas{intentos} ({detalle}). "
            "Se conserva la última versión válida, si existía."
        )
    else:
        revisiones = contexto_documentos("tareas", identificador)
        st.session_state.tareas[identificador] = {
            "documento": tareas, "markdown": markdown, "archivo": archivo,
            "prd_revision": revisiones[0], "tecnico_revision": revisiones[1],
            "especificacion_revision": revisiones[2], "plan_revision": revisiones[3],
            "pendiente": False,
        }
        st.session_state.mensaje_exito = f"Tareas de {identificador} generadas y validadas."
        if correcciones:
            st.session_state.mensaje_exito += f" Correcciones automáticas: {len(correcciones)}."
    st.rerun()
