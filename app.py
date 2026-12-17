import streamlit as st
from langchain_google_genai import ChatGoogleGenerativeAI

from config import MODELOS, SEARCH_K, TEMPERATURE

st.set_page_config(page_title="SpecLab", page_icon="🧭", layout="wide")
st.title("SpecLab")
st.caption("Asistente para definir productos de software")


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
st.sidebar.button(
    "Generar PRD",
    disabled=True,
    help="Se habilitará cuando esté implementada la generación del PRD.",
)
st.sidebar.button(
    "Generar documento técnico",
    disabled=True,
    help="Se habilitará cuando estén implementados el RAG y la generación técnica.",
)
if st.sidebar.button("Vaciar sesión"):
    reiniciar_estado()
st.sidebar.caption("La generación y exportación de documentos llegarán en fases posteriores.")

col_conversacion, col_documentos = st.columns([1.7, 1])

with col_conversacion:
    st.subheader("Conversación")
    nombre_fase = (
        "Definición del producto"
        if st.session_state.fase == "producto"
        else "Definición técnica"
    )
    st.caption(f"Etapa actual: {nombre_fase}")

    for mensaje in st.session_state.mensajes:
        with st.chat_message(mensaje["rol"]):
            st.markdown(mensaje["contenido"])

    mensaje_nuevo = st.chat_input(
        "Describe el producto que quieres crear...",
        disabled=llm is None,
    )
    if mensaje_nuevo:
        st.session_state.mensajes.append(
            {
                "rol": "user",
                "contenido": mensaje_nuevo,
                "fase": st.session_state.fase,
            }
        )
        with st.chat_message("user"):
            st.markdown(mensaje_nuevo)
        st.info(
            "El mensaje se ha guardado en esta sesión. "
            "La respuesta del modelo se conectará en la siguiente fase."
        )
    elif llm is not None:
        st.caption("La conversación con el modelo aún no está conectada.")

with col_documentos:
    st.subheader("Archivos generados")
    if st.session_state.prd_markdown:
        st.markdown(st.session_state.prd_markdown)
    else:
        st.info("El PRD aparecerá aquí cuando se implemente su generación.")

    st.divider()
    if st.session_state.documento_tecnico_markdown:
        st.markdown(st.session_state.documento_tecnico_markdown)
    else:
        st.info(
            "El documento técnico aparecerá aquí cuando se implemente "
            "la recuperación del corpus y su generación."
        )

    st.subheader("Fuentes recuperadas")
    if st.session_state.fuentes_recuperadas:
        st.write(st.session_state.fuentes_recuperadas)
    else:
        st.caption("Las fuentes del corpus aparecerán al implementar el RAG.")