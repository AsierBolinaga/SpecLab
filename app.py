import streamlit as st
import chromadb.errors
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.exceptions import OutputParserException
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai._common import GoogleGenerativeAIError
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleAPIError,
    GoogleContextOverflowError,
)
from pydantic import ValidationError

from cadenas import (
    generar_documento_tecnico,
    generar_prd,
    responder_conversacion,
)
from config import MODELOS, SEARCH_K, TEMPERATURE
from exportadores import (
    documento_tecnico_a_markdown,
    historias_a_csv,
    prd_a_markdown,
)
from indexador import indexar
from rag import (
    construir_consulta_tecnica,
    formatear_contexto_recuperado,
    recuperar_documentos,
)

st.set_page_config(page_title="SpecLab", page_icon="🧭", layout="wide")
st.title("SpecLab")
st.caption("Asistente para definir productos de software")


def convertir_historial(historial: list[dict[str, str]]) -> list[BaseMessage]:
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


def _valores_iniciales() -> dict:
    return {
        "mensajes": [
            {
                "rol": "assistant",
                "contenido": (
                    "Soy SpecLab, tu asistente para definir productos de "
                    "software. Cuéntame qué aplicación quieres crear."
                ),
                "fase": "producto",
            }
        ],
        "fase": "producto",
        "preferencias_tecnicas": [],
        "prd": None,
        "prd_markdown": None,
        "documento_tecnico": None,
        "documento_tecnico_markdown": None,
        "historias_csv": None,
        "fuentes_recuperadas": [],
        "documento_tecnico_pendiente": False,
        "prd_pendiente": False,
        "error": None,
        "mensaje_exito": None,
    }


def iniciar_estado() -> None:
    """Inicializa la información que vive solo durante esta sesión de Streamlit."""
    for clave, valor in _valores_iniciales().items():
        st.session_state.setdefault(clave, valor)


def reiniciar_estado() -> None:
    """Restablece la conversación y los resultados sin borrar la configuración."""
    for clave in _valores_iniciales():
        st.session_state.pop(clave, None)
    iniciar_estado()


iniciar_estado()

st.sidebar.header("Configuración")
api_key = st.sidebar.text_input(
    "API key de Google",
    type="password",
    key="api_key",
)
modelo = st.sidebar.selectbox(
    "Modelo",
    options=MODELOS,
    key="modelo",
)
k = st.sidebar.number_input(
    "Documentos técnicos recuperados (K)",
    min_value=1,
    max_value=10,
    value=SEARCH_K,
    step=1,
    key="search_k",
)
temperatura = st.sidebar.number_input(
    "Temperatura del modelo",
    min_value=0.0,
    max_value=2.0,
    value=TEMPERATURE,
    step=0.1,
    key="temperatura",
)

llm = None
if api_key.strip():
    llm = ChatGoogleGenerativeAI(
        model=modelo,
        google_api_key=api_key.strip(),
        temperature=float(temperatura),
    )
else:
    st.sidebar.info("Introduce la API key para habilitar las funciones del modelo.")

st.sidebar.divider()
hay_mensajes_usuario = any(
    mensaje["rol"] == "user" for mensaje in st.session_state.mensajes
)
puede_generar_prd = (
    llm is not None
    and st.session_state.fase == "producto"
    and hay_mensajes_usuario
)
generar_prd_pulsado = st.sidebar.button(
    "Generar PRD",
    disabled=not puede_generar_prd,
    help="Disponible cuando haya una API key y mensajes en la fase de producto.",
)
hay_preferencias_tecnicas = bool(st.session_state.preferencias_tecnicas)
puede_generar_documento_tecnico = (
    llm is not None
    and st.session_state.fase == "tecnico"
    and st.session_state.prd is not None
    and hay_preferencias_tecnicas
)
generar_documento_tecnico_pulsado = st.sidebar.button(
    "Generar documento técnico",
    disabled=not puede_generar_documento_tecnico,
    help="Disponible tras generar el PRD y aportar preferencias técnicas.",
)
preparar_indice_pulsado = st.sidebar.button(
    "Preparar/actualizar índice técnico",
    disabled=not bool(api_key.strip()),
    help=(
        "Genera embeddings para las fichas del corpus con la API de Google. "
        "Puede tardar y consumir cuota; solo se ejecuta al pulsar este botón."
    ),
)
if preparar_indice_pulsado and api_key.strip():
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    try:
        with st.spinner("Indexando las fichas técnicas del corpus..."):
            cantidad_fragmentos = indexar(api_key.strip())
    except (
        GoogleGenerativeAIError,
        GoogleAPIError,
        chromadb.errors.ChromaError,
        OSError,
        RuntimeError,
        ValueError,
    ) as error:
        if isinstance(error, (RuntimeError, ValueError)):
            detalle_error = str(error)
        else:
            detalle_error = (
                "Comprueba la API key, la cuota de embeddings y los permisos "
                "de almacenamiento."
            )
        st.session_state.error = (
            "No se pudo preparar el índice técnico "
            f"({type(error).__name__}). {detalle_error}"
        )
    else:
        st.session_state.mensaje_exito = (
            "Índice técnico preparado: "
            f"{cantidad_fragmentos} fragmentos listos para recuperar."
        )
    st.rerun()

if generar_prd_pulsado and llm is not None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    historial = convertir_historial(st.session_state.mensajes)
    try:
        with st.spinner("Generando y validando el PRD..."):
            nuevo_prd = generar_prd(historial, llm)
            nuevo_prd_markdown = prd_a_markdown(nuevo_prd)
            nuevo_historias_csv = historias_a_csv(nuevo_prd)
    except (
        ChatGoogleGenerativeAIError,
        GoogleAPIError,
        GoogleContextOverflowError,
        OutputParserException,
        ValidationError,
    ) as error:
        st.session_state.error = (
            f"No se pudo generar y validar el PRD ({type(error).__name__}). "
            "Se conserva la versión válida anterior, si existía."
        )
    else:
        st.session_state.prd = nuevo_prd
        st.session_state.prd_markdown = nuevo_prd_markdown
        st.session_state.historias_csv = nuevo_historias_csv
        st.session_state.prd_pendiente = False
        st.session_state.fase = "tecnico"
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
            "PRD generado y validado. La conversación ha pasado a la fase técnica."
        )
    st.rerun()

if generar_documento_tecnico_pulsado and llm is not None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    consulta = construir_consulta_tecnica(
        st.session_state.prd,
        st.session_state.preferencias_tecnicas,
    )
    preferencias = "\n".join(
        f"- {preferencia}"
        for preferencia in st.session_state.preferencias_tecnicas
    )
    try:
        with st.spinner("Recuperando fuentes y generando el documento técnico..."):
            documentos_recuperados = recuperar_documentos(
                consulta,
                api_key,
                int(k),
            )
            contexto = formatear_contexto_recuperado(documentos_recuperados)
            fuentes_disponibles = sorted(
                {
                    documento.metadata["source"]
                    for documento in documentos_recuperados
                }
            )
            nuevo_documento_tecnico = generar_documento_tecnico(
                st.session_state.prd_markdown,
                preferencias,
                contexto,
                fuentes_disponibles,
                llm,
            )
            nuevo_documento_tecnico_markdown = documento_tecnico_a_markdown(
                nuevo_documento_tecnico
            )
    except (
        ChatGoogleGenerativeAIError,
        GoogleAPIError,
        GoogleContextOverflowError,
        GoogleGenerativeAIError,
        chromadb.errors.ChromaError,
        FileNotFoundError,
        OutputParserException,
        ValidationError,
        ValueError,
    ) as error:
        if isinstance(error, FileNotFoundError):
            detalle_error = str(error)
        elif isinstance(error, ValidationError):
            detalle_error = (
                "La salida generada no cumple el esquema del documento técnico "
                "(ValidationError)."
            )
        elif isinstance(error, OutputParserException):
            detalle_error = (
                "El modelo no devolvió una salida estructurada válida "
                "(OutputParserException)."
            )
        elif isinstance(error, ValueError):
            detalle_error = str(error)
        else:
            detalle_error = (
                f"Error de proveedor o almacenamiento ({type(error).__name__}). "
                "Comprueba la API key, la cuota y la disponibilidad del índice."
            )
        st.session_state.error = (
            "No se pudo generar y validar el documento técnico. "
            f"{detalle_error} Se conserva la última versión válida, si existía."
        )
    else:
        st.session_state.documento_tecnico = nuevo_documento_tecnico
        st.session_state.documento_tecnico_markdown = (
            nuevo_documento_tecnico_markdown
        )
        st.session_state.fuentes_recuperadas = [
            {
                "source": documento.metadata["source"],
                "chunk_index": documento.metadata["chunk_index"],
                "contenido": documento.page_content,
            }
            for documento in documentos_recuperados
        ]
        st.session_state.documento_tecnico_pendiente = False
        st.session_state.mensaje_exito = (
            "Documento técnico generado y validado con las fuentes recuperadas."
        )
    st.rerun()

if st.sidebar.button("Vaciar sesión"):
    reiniciar_estado()
st.sidebar.caption("Descarga los documentos desde el panel de resultados.")

col_conversacion, col_documentos = st.columns([1.7, 1])

with col_conversacion:
    st.subheader("Conversación")
    nombre_fase = (
        "Definición del producto"
        if st.session_state.fase == "producto"
        else "Definición técnica"
    )
    st.caption(f"Etapa actual: {nombre_fase}")

    if st.session_state.error:
        st.error(st.session_state.error)
    if st.session_state.mensaje_exito:
        st.success(st.session_state.mensaje_exito)

    for mensaje in st.session_state.mensajes:
        with st.chat_message(mensaje["rol"]):
            st.markdown(mensaje["contenido"])

    placeholder_chat = (
        "Describe el producto que quieres crear..."
        if st.session_state.fase == "producto"
        else "Indica tus preferencias o restricciones técnicas..."
    )
    mensaje_nuevo = st.chat_input(placeholder_chat, disabled=llm is None)
    if mensaje_nuevo is not None:
        mensaje = mensaje_nuevo.strip()
        if not mensaje:
            st.warning("Escribe un mensaje antes de enviarlo.")
        elif llm is not None:
            st.session_state.error = None
            st.session_state.mensaje_exito = None
            if st.session_state.fase == "tecnico":
                st.session_state.preferencias_tecnicas.append(mensaje)
                if st.session_state.documento_tecnico is not None:
                    st.session_state.documento_tecnico_pendiente = True
            historial = convertir_historial(st.session_state.mensajes)
            st.session_state.mensajes.append(
                {
                    "rol": "user",
                    "contenido": mensaje,
                    "fase": st.session_state.fase,
                }
            )
            try:
                with st.spinner("SpecLab está preparando una respuesta..."):
                    respuesta = responder_conversacion(
                        mensaje,
                        historial,
                        st.session_state.fase,
                        llm,
                    )
            except (
                ChatGoogleGenerativeAIError,
                GoogleAPIError,
                GoogleContextOverflowError,
            ) as error:
                st.session_state.error = (
                    "Gemini no pudo responder "
                    f"({type(error).__name__}). Comprueba la API key, el modelo, "
                    "la cuota disponible y la conexión, y vuelve a intentarlo."
                )
            else:
                if respuesta.strip():
                    st.session_state.mensajes.append(
                        {
                            "rol": "assistant",
                            "contenido": respuesta,
                            "fase": st.session_state.fase,
                        }
                    )
                else:
                    st.session_state.error = (
                        "Gemini devolvió una respuesta vacía. "
                        "Puedes continuar enviando otra pregunta."
                    )
            st.rerun()
        else:
            st.error("Configura una API key válida antes de enviar mensajes.")

with col_documentos:
    st.subheader("Archivos generados")
    if st.session_state.prd_markdown:
        st.markdown(st.session_state.prd_markdown)
        st.download_button(
            "Descargar PRD (.md)",
            data=st.session_state.prd_markdown,
            file_name="prd.md",
            mime="text/markdown; charset=utf-8",
            key="descargar_prd",
        )
        if st.session_state.historias_csv and st.session_state.prd.historias_usuario:
            st.download_button(
                "Descargar historias de usuario (.csv)",
                data=st.session_state.historias_csv,
                file_name="historias-usuario.csv",
                mime="text/csv; charset=utf-8",
                key="descargar_historias_csv",
            )
    else:
        st.info("El PRD aparecerá aquí cuando lo generes desde la conversación.")

    st.divider()
    if st.session_state.documento_tecnico_markdown:
        if st.session_state.documento_tecnico_pendiente:
            st.warning(
                "Hay nuevas preferencias técnicas. Este documento es la última "
                "versión válida y debe regenerarse."
            )
        st.markdown(st.session_state.documento_tecnico_markdown)
        st.download_button(
            "Descargar documento técnico (.md)",
            data=st.session_state.documento_tecnico_markdown,
            file_name="documento-tecnico.md",
            mime="text/markdown; charset=utf-8",
            key="descargar_documento_tecnico",
        )
    else:
        st.info("El documento técnico aparecerá aquí cuando lo generes.")

    st.subheader("Fuentes recuperadas")
    if st.session_state.fuentes_recuperadas:
        for fuente in st.session_state.fuentes_recuperadas:
            with st.expander(
                f"{fuente['source']} · fragmento {fuente['chunk_index']}"
            ):
                st.markdown(fuente["contenido"])
    else:
        st.caption(
            "Las fuentes del corpus aparecerán al generar el documento técnico."
        )