"""Transiciones del proyecto y generación de documentos de la sesión."""

import logging
from pathlib import Path
import traceback

import chromadb.errors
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
from esquemas import PRD
from exportadores import documento_tecnico_a_markdown, especificacion_a_markdown, prd_a_markdown
from persistencia import (
    exportar_especificacion, exportar_prd, exportar_tecnico, huella_prd, huella_tecnico,
)
from validacion import (
    ErrorDocumento, cambios_ambiguos_requisitos, ids_prd, resumir_cambios_prd,
    validar_especificacion,
)

logger = logging.getLogger("speclab")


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


def cambiar_historia() -> None:
    seleccionada = st.session_state.historia_seleccionada
    st.session_state.historia_consultada = seleccionada
    if seleccionada is not None:
        preparar_historia(seleccionada)
    elif st.session_state.fase == "especificacion":
        st.session_state.fase = "tecnico"
        st.session_state.historia_activa = None


def mensaje_pendiente(fase: str, historia: str | None = None) -> dict | None:
    return next((
        mensaje for mensaje in st.session_state.mensajes
        if mensaje["fase"] == fase
        and (fase != "especificacion" or mensaje.get("historia") == historia)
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


def mensajes_especificacion(identificador: str) -> list[dict]:
    return [
        {"rol": mensaje["rol"], "contenido": mensaje["contenido"]}
        for mensaje in st.session_state.mensajes
        if mensaje["fase"] == "especificacion"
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
        and revision["mensajes"] == mensajes_especificacion(identificador)
        and not any(
            mensaje.get("pendiente_reenvio") and mensaje.get("historia") == identificador
            for mensaje in st.session_state.mensajes
        )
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
            *resumir_decisiones(vigentes),
            *st.session_state.preferencias_tecnicas,
        ],
    )
    preferencias = contexto_generador(vigentes, st.session_state.preferencias_tecnicas)
    etapa = "preparación del índice"
    try:
        with st.spinner(
            "Comprobando el índice técnico. Si falta, se preparará con Google "
            "y puede consumir cuota..."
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
            "Documento técnico generado y validado con las fuentes recuperadas."
        )
    st.rerun()


def generar_especificacion_sesion(llm, historia_activa: PRD.HistoriaUsuario) -> None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    mensajes_historia = mensajes_especificacion(historia_activa.identificador)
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
                convertir_historial(mensajes_historia),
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
                st.session_state.documento_tecnico, mensajes_historia, ids_reservados=reservados,
            )
    except (
        ChatGoogleGenerativeAIError,
        GoogleAPIError,
        GoogleContextOverflowError,
        GoogleGenerativeAIError,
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
                "mensajes": mensajes_historia,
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
