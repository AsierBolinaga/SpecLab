import logging
from pathlib import Path
import traceback
import uuid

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
    generar_especificacion,
    generar_prd,
    responder_conversacion,
)
from config import MODELOS, SEARCH_K, TEMPERATURE
from entrevista import aplicar_turno, contexto_generador, resumir_decisiones
from esquemas import TurnoTecnico
from validacion import ErrorDocumento, ids_prd, resumir_cambios_prd
from exportadores import (
    documento_tecnico_a_markdown,
    especificacion_a_markdown,
    historias_a_csv,
    nombre_archivo_especificacion,
    nombre_archivo_proyecto,
    prd_a_markdown,
    prefijo_proyecto,
    secciones_markdown,
)
from indexador import asegurar_indice
from persistencia import (
    ErrorCarga,
    ProyectoCargado,
    cargar_proyecto,
    cargar_proyecto_zip,
    exportar_especificacion,
    exportar_prd,
    exportar_proyecto_zip,
    exportar_tecnico,
    huella_prd,
    huella_tecnico,
)
from rag import (
    construir_consulta_tecnica,
    formatear_contexto_recuperado,
    recuperar_documentos,
)

logger = logging.getLogger("speclab")

st.set_page_config(page_title="SpecLab", page_icon="🧭", layout="wide")
st.title("SpecLab")
st.caption("Asistente para definir productos de software")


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
        "proyecto_id": uuid.uuid4().hex,
        "nombre_proyecto": "",
        "preferencias_tecnicas": [],
        "decisiones_tecnicas": {},
        "ids_reservados": set(),
        "inicio_edicion": None,
        "prd": None,
        "prd_markdown": None,
        "prd_archivo": None,
        "documento_tecnico": None,
        "documento_tecnico_markdown": None,
        "documento_tecnico_archivo": None,
        "historias_csv": None,
        "historia_activa": None,
        "historia_consultada": None,
        "especificaciones": {},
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
    st.session_state.pop("historia_seleccionada", None)
    iniciar_estado()


def _texto_subido(archivo) -> str:
    try:
        return archivo.getvalue().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ErrorCarga(f"{archivo.name} no está codificado en UTF-8.") from None


def aplicar_proyecto(proyecto: ProyectoCargado) -> None:
    """Sustituye la sesión por un proyecto ya validado por completo."""
    if proyecto.especificaciones and proyecto.tecnico is None:
        raise ValueError("Las especificaciones cargadas necesitan un documento técnico.")
    reiniciar_estado()
    estado = st.session_state
    estado.proyecto_id = proyecto.proyecto_id
    estado.nombre_proyecto = proyecto.nombre_proyecto or ""
    estado.prd = proyecto.prd
    estado.prd_markdown = prd_a_markdown(proyecto.prd)
    estado.historias_csv = proyecto.historias_csv
    estado.ids_reservados = set(proyecto.ids_reservados)
    estado.prd_archivo = exportar_prd(
        proyecto.prd, proyecto.proyecto_id, estado.ids_reservados,
        nombre_proyecto=proyecto.nombre_proyecto,
    )
    estado.fase = "tecnico"
    tecnico = proyecto.tecnico
    if tecnico is None:
        aviso = (
            "He cargado el PRD. Continuemos con la definición técnica: indica tus "
            "preferencias o restricciones para preparar la propuesta."
        )
    else:
        estado.documento_tecnico = tecnico.documento
        estado.documento_tecnico_markdown = documento_tecnico_a_markdown(tecnico.documento)
        estado.decisiones_tecnicas = tecnico.decisiones
        estado.preferencias_tecnicas = tecnico.aclaraciones
        estado.fuentes_recuperadas = tecnico.fuentes_recuperadas
        estado.documento_tecnico_archivo = exportar_tecnico(
            tecnico.documento,
            proyecto.proyecto_id,
            proyecto.prd,
            tecnico.decisiones,
            tecnico.aclaraciones,
            tecnico.fuentes_recuperadas,
        )
        aviso = (
            "He cargado el PRD y el documento técnico. Elige una historia de usuario "
            "en el panel de resultados para comenzar su entrevista, o continúa aquí "
            "si quieres revisar la propuesta técnica."
        )
    estado.mensajes = [{"rol": "assistant", "contenido": aviso, "fase": "tecnico"}]
    if proyecto.especificaciones and tecnico is not None:
        for historia_id, cargada in proyecto.especificaciones.items():
            estado.mensajes.extend(
                {**mensaje, "fase": "especificacion", "historia": historia_id}
                for mensaje in cargada.mensajes
            )
            estado.especificaciones[historia_id] = {
                "documento": cargada.documento,
                "markdown": especificacion_a_markdown(cargada.documento),
                "archivo": exportar_especificacion(
                    cargada.documento, proyecto.proyecto_id, proyecto.prd,
                    tecnico.documento, cargada.mensajes,
                ),
                "prd_revision": huella_prd(proyecto.prd),
                "tecnico_revision": huella_tecnico(tecnico.documento),
                "pendiente": False,
            }
        historia_id = next(iter(proyecto.especificaciones))
        estado.historia_seleccionada = historia_id
        estado.historia_consultada = historia_id
        historias = ", ".join(proyecto.especificaciones)
        estado.mensajes[0]["contenido"] = (
            f"He cargado el PRD, el documento técnico y las especificaciones de {historias}. "
            "Puedes continuar la entrevista o seleccionar otra historia."
        )
        preparar_historia(historia_id)
    estado.mensaje_exito = "Proyecto cargado y validado correctamente."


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
                "¿Qué debe incluir y qué debería quedar fuera de su alcance?"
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


def documentos_base_vigentes() -> bool:
    return bool(
        st.session_state.prd is not None
        and st.session_state.documento_tecnico is not None
        and not st.session_state.prd_pendiente
        and not st.session_state.documento_tecnico_pendiente
        and st.session_state.inicio_edicion is None
    )


def buscar_historia(identificador: str | None):
    prd = st.session_state.prd
    if prd is None or identificador is None:
        return None
    return next((h for h in prd.historias_usuario if h.identificador == identificador), None)


def cambiar_nombre_proyecto() -> None:
    nombre = st.session_state.nombre_proyecto_entrada.strip()
    st.session_state.nombre_proyecto = nombre
    try:
        prefijo_proyecto(nombre)
    except ValueError:
        return
    if st.session_state.prd is not None:
        st.session_state.prd_archivo = exportar_prd(
            st.session_state.prd, st.session_state.proyecto_id,
            st.session_state.ids_reservados, nombre_proyecto=nombre,
        )


def previsualizar_documento(markdown: str) -> None:
    preambulo, secciones = secciones_markdown(markdown)
    if preambulo.strip():
        st.markdown(preambulo)
    for titulo, contenido in secciones:
        with st.expander(titulo):
            st.markdown(contenido)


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


iniciar_estado()

st.sidebar.header("Configuración")
if st.session_state.get("nombre_proyecto_entrada") != st.session_state.nombre_proyecto:
    st.session_state.nombre_proyecto_entrada = st.session_state.nombre_proyecto
st.sidebar.text_input(
    "Nombre del proyecto",
    key="nombre_proyecto_entrada",
    max_chars=100,
    on_change=cambiar_nombre_proyecto,
    help="Se guarda con el proyecto y se utiliza para nombrar las descargas.",
)
try:
    prefijo_proyecto(st.session_state.nombre_proyecto)
except ValueError:
    nombre_valido = False
    st.sidebar.warning("Indica un nombre con alguna letra o número para habilitar las descargas.")
else:
    nombre_valido = True


def nombre_descarga(archivo: str) -> str | None:
    if not nombre_valido:
        return None
    return nombre_archivo_proyecto(st.session_state.nombre_proyecto, archivo)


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
inicio = st.session_state.inicio_edicion
mensajes_producto = (
    st.session_state.mensajes[inicio[0]:]
    if inicio is not None
    else st.session_state.mensajes
)
hay_mensajes_usuario = any(
    mensaje["rol"] == "user"
    and mensaje["fase"] == "producto"
    and not mensaje.get("fallido")
    for mensaje in mensajes_producto
)
puede_generar_prd = (
    llm is not None
    and st.session_state.fase == "producto"
    and hay_mensajes_usuario
    and (st.session_state.inicio_edicion is None or st.session_state.prd_pendiente)
)
generar_prd_pulsado = st.sidebar.button(
    "Generar PRD",
    disabled=not puede_generar_prd,
    help="Disponible cuando haya una API key y un mensaje válido de producto.",
    use_container_width=True,
)
modificar_prd_pulsado = st.sidebar.button(
    "Modificar PRD",
    disabled=st.session_state.prd is None or st.session_state.fase != "tecnico",
    help="Vuelve a la conversación de producto para indicar correcciones.",
    use_container_width=True,
)
if modificar_prd_pulsado:
    st.session_state.inicio_edicion = (
        len(st.session_state.mensajes),
        st.session_state.documento_tecnico_pendiente,
    )
    st.session_state.fase = "producto"
    st.session_state.error = None
    st.session_state.mensaje_exito = (
        "Indica los cambios en el chat y vuelve a generar el PRD."
    )
    st.rerun()

if st.session_state.inicio_edicion is not None:
    if st.sidebar.button("Cancelar edición del PRD", use_container_width=True):
        inicio, tecnico_pendiente = st.session_state.inicio_edicion
        # Solo se retiran los mensajes de la edición cancelada.
        st.session_state.mensajes = st.session_state.mensajes[:inicio]
        st.session_state.prd_pendiente = False
        st.session_state.documento_tecnico_pendiente = tecnico_pendiente
        st.session_state.inicio_edicion = None
        st.session_state.fase = "tecnico"
        st.session_state.error = None
        st.session_state.mensaje_exito = "Se mantiene el PRD anterior."
        st.rerun()

hay_preferencias_tecnicas = bool(st.session_state.preferencias_tecnicas)
hay_respuestas_tecnicas = any(
    mensaje["rol"] == "user"
    and mensaje["fase"] == "tecnico"
    and not mensaje.get("fallido")
    for mensaje in st.session_state.mensajes
)
puede_generar_documento_tecnico = (
    llm is not None
    and st.session_state.fase == "tecnico"
    and st.session_state.prd is not None
    and (hay_preferencias_tecnicas or hay_respuestas_tecnicas)
)
generar_documento_tecnico_pulsado = st.sidebar.button(
    "Generar documento técnico",
    disabled=not puede_generar_documento_tecnico,
    help="Disponible tras generar el PRD y responder en la fase técnica.",
    use_container_width=True,
)
historia_activa = buscar_historia(st.session_state.historia_activa)
hay_respuestas_especificacion = any(
    mensaje["rol"] == "user"
    and mensaje["fase"] == "especificacion"
    and mensaje.get("historia") == st.session_state.historia_activa
    and not mensaje.get("fallido")
    for mensaje in st.session_state.mensajes
)
generar_especificacion_pulsado = st.sidebar.button(
    "Generar especificación",
    disabled=not (
        llm is not None
        and st.session_state.fase == "especificacion"
        and documentos_base_vigentes()
        and historia_activa is not None
        and hay_respuestas_especificacion
    ),
    help="Selecciona una historia, prepara su especificación y responde en la entrevista.",
    use_container_width=True,
)
if st.session_state.fase == "especificacion":
    if st.sidebar.button("Volver a definición técnica", use_container_width=True):
        st.session_state.fase = "tecnico"
        st.session_state.historia_activa = None
        st.rerun()
generar_csv_pulsado = st.sidebar.button(
    "Generar CSV de historias",
    disabled=(
        st.session_state.prd is None
        or not st.session_state.prd.historias_usuario
    ),
    help="Disponible cuando el PRD contiene historias de usuario.",
    use_container_width=True,
)
if generar_csv_pulsado:
    st.session_state.error = None
    st.session_state.historias_csv = historias_a_csv(st.session_state.prd)
    st.session_state.mensaje_exito = "CSV de historias generado y listo para descargar."

if generar_prd_pulsado and llm is not None:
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
            nuevo_prd = generar_prd(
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

if generar_documento_tecnico_pulsado and llm is not None:
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    vigentes = st.session_state.decisiones_tecnicas
    consulta = construir_consulta_tecnica(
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
            asegurar_indice(api_key.strip())
        etapa = "recuperación del corpus"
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
            etapa = "generación y validación del documento"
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

if (
    generar_especificacion_pulsado
    and llm is not None
    and historia_activa is not None
    and st.session_state.prd is not None
    and st.session_state.documento_tecnico is not None
    and documentos_base_vigentes()
):
    st.session_state.error = None
    st.session_state.mensaje_exito = None
    mensajes_historia = [
        {"rol": mensaje["rol"], "contenido": mensaje["contenido"]}
        for mensaje in st.session_state.mensajes
        if mensaje["fase"] == "especificacion"
        and mensaje.get("historia") == historia_activa.identificador
        and not mensaje.get("fallido")
    ]
    version_anterior = st.session_state.especificaciones.get(historia_activa.identificador)
    try:
        with st.spinner("Generando y validando la especificación..."):
            especificacion = generar_especificacion(
                st.session_state.prd_markdown,
                st.session_state.documento_tecnico_markdown,
                historia_activa,
                convertir_historial(mensajes_historia),
                llm,
                anterior=version_anterior["markdown"] if version_anterior else "",
            )
            markdown = especificacion_a_markdown(especificacion)
            archivo = exportar_especificacion(
                especificacion, st.session_state.proyecto_id, st.session_state.prd,
                st.session_state.documento_tecnico, mensajes_historia,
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
        st.session_state.especificaciones[historia_activa.identificador] = {
            "documento": especificacion,
            "markdown": markdown,
            "archivo": archivo,
            "prd_revision": huella_prd(st.session_state.prd),
            "tecnico_revision": huella_tecnico(st.session_state.documento_tecnico),
            "pendiente": False,
        }
        st.session_state.mensaje_exito = (
            f"Especificación de {historia_activa.identificador} generada y validada."
        )
    st.rerun()

if st.sidebar.button("Vaciar sesión", use_container_width=True):
    reiniciar_estado()
    st.rerun()
st.sidebar.caption("Descarga los documentos desde el panel de resultados.")

hay_trabajo = st.session_state.prd is not None or any(
    mensaje["rol"] == "user" for mensaje in st.session_state.mensajes
)
with st.sidebar.expander("Retomar proyecto desde Markdown o ZIP", expanded=not hay_trabajo):
    st.caption(
        "Carga un PRD para continuar con la definición técnica y, opcionalmente, "
        "un documento técnico y varias especificaciones asociadas para retomar historias. "
        "También puedes cargar un ZIP descargado de SpecLab. No se necesita la API key."
    )
    formato_carga = st.radio("Formato del proyecto", ["Markdown", "ZIP"], horizontal=True)
    archivo_zip = None
    archivo_prd = None
    archivo_tecnico = None
    archivos_especificaciones = []
    if formato_carga == "ZIP":
        archivo_zip = st.file_uploader("Proyecto (.zip)", type=["zip"], key="subida_zip")
    else:
        st.caption("Se admite un PRD, un documento técnico y una especificación por historia.")
        archivo_prd = st.file_uploader(
            "PRD (.md)", type=["md"], accept_multiple_files=False, key="subida_prd"
        )
        archivo_tecnico = st.file_uploader(
            "Documento técnico (.md, opcional)", type=["md"], accept_multiple_files=False,
            key="subida_tecnico",
        )
        archivos_especificaciones = st.file_uploader(
            "Especificaciones (.md, opcional)", type=["md"], accept_multiple_files=True,
            key="subida_especificacion",
        )
    reemplazar = True
    if hay_trabajo:
        reemplazar = st.checkbox(
            "Sustituir el trabajo de esta sesión",
            help="La conversación y los documentos actuales se perderán si no los has descargado.",
        )
    cargar_pulsado = st.button(
        "Cargar proyecto",
        disabled=(archivo_zip is None if formato_carga == "ZIP" else archivo_prd is None)
        or not reemplazar,
        use_container_width=True,
    )
if cargar_pulsado:
    st.session_state.mensaje_exito = None
    try:
        if formato_carga == "ZIP" and archivo_zip is not None:
            proyecto_cargado = cargar_proyecto_zip(archivo_zip.getvalue())
        elif formato_carga == "Markdown" and archivo_prd is not None:
            proyecto_cargado = cargar_proyecto(
                _texto_subido(archivo_prd),
                _texto_subido(archivo_tecnico) if archivo_tecnico is not None else None,
                [_texto_subido(archivo) for archivo in archivos_especificaciones],
            )
        else:
            raise ErrorCarga("Selecciona un archivo para cargar el proyecto.")
    except ErrorCarga as error:
        st.session_state.error = (
            f"No se ha cargado el proyecto. {error} La sesión actual no ha cambiado."
        )
    else:
        aplicar_proyecto(proyecto_cargado)
    st.rerun()

col_conversacion, col_documentos = st.columns([1.7, 1])

with col_conversacion:
    st.subheader("Conversación")
    nombre_fase = {
        "producto": "Definición del producto",
        "tecnico": "Definición técnica",
        "especificacion": f"Especificación de {st.session_state.historia_activa}",
    }[st.session_state.fase]
    st.caption(f"Etapa actual: {nombre_fase}")

    if st.session_state.error:
        st.error(st.session_state.error)
    if st.session_state.mensaje_exito:
        st.success(st.session_state.mensaje_exito)

    if st.session_state.fase == "tecnico" and st.session_state.decisiones_tecnicas:
        with st.expander("Decisiones técnicas vigentes", expanded=True):
            for resumen in resumir_decisiones(st.session_state.decisiones_tecnicas):
                st.text(resumen)
            st.caption("Si una interpretación es incorrecta, corrígela en el chat.")

    for mensaje in st.session_state.mensajes:
        if mensaje["fase"] == "especificacion" and (
            st.session_state.fase != "especificacion"
            or mensaje.get("historia") != st.session_state.historia_activa
        ):
            continue
        with st.chat_message(mensaje["rol"]):
            st.markdown(mensaje["contenido"])

    zona_mensaje_actual = st.container()
    placeholder_chat = {
        "producto": "Describe el producto que quieres crear o responde a la pregunta...",
        "tecnico": "Indica tus preferencias o restricciones técnicas...",
        "especificacion": "Aclara los requisitos de la historia seleccionada...",
    }[st.session_state.fase]
    entrevista_disponible = (
        st.session_state.fase != "especificacion"
        or (documentos_base_vigentes() and historia_activa is not None)
    )
    mensaje_nuevo = st.chat_input(
        placeholder_chat, disabled=llm is None or not entrevista_disponible
    )
    if mensaje_nuevo is not None:
        mensaje = mensaje_nuevo.strip()
        if not mensaje:
            zona_mensaje_actual.warning("Escribe un mensaje antes de enviarlo.")
        elif llm is not None:
            st.session_state.error = None
            st.session_state.mensaje_exito = None
            fase = st.session_state.fase
            if fase == "producto" and st.session_state.prd is not None:
                st.session_state.prd_pendiente = True
                if st.session_state.documento_tecnico is not None:
                    st.session_state.documento_tecnico_pendiente = True
            if fase == "especificacion":
                anterior = st.session_state.especificaciones.get(st.session_state.historia_activa)
                if anterior is not None:
                    anterior["pendiente"] = True

            hilo = [
                m for m in st.session_state.mensajes
                if m["fase"] == fase and not m.get("fallido")
                and (fase != "especificacion"
                     or m.get("historia") == st.session_state.historia_activa)
            ]
            historial = convertir_historial(hilo)
            pregunta = next(
                (m["contenido"] for m in reversed(hilo) if m["rol"] == "assistant"),
                "",
            )
            entrada = {"rol": "user", "contenido": mensaje, "fase": fase}
            if fase == "especificacion":
                entrada["historia"] = st.session_state.historia_activa
            st.session_state.mensajes.append(entrada)
            with zona_mensaje_actual:
                with st.chat_message("user"):
                    st.markdown(mensaje)
            try:
                with zona_mensaje_actual, st.spinner("SpecLab está preparando una respuesta..."):
                    contexto = {
                        "prd_markdown": st.session_state.prd_markdown or "",
                        "decisiones": "\n".join(
                            resumir_decisiones(st.session_state.decisiones_tecnicas)
                        ),
                    }
                    if fase == "especificacion":
                        turno = responder_conversacion(
                            mensaje, historial, fase, llm, **contexto,
                            tecnico_markdown=st.session_state.documento_tecnico_markdown or "",
                            historia=historia_activa,
                            especificacion_anterior=(
                                anterior["markdown"] if anterior is not None else ""
                            ),
                        )
                    else:
                        turno = responder_conversacion(
                            mensaje, historial, fase, llm, **contexto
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
                entrada["fallido"] = True
                _registrar_error(f"conversación de {fase}", error)
                st.session_state.error = (
                    f"Gemini no pudo responder ({type(error).__name__}). "
                    "Las decisiones vigentes se conservan. Vuelve a enviar el mensaje."
                )
            else:
                respuesta = turno.respuesta if isinstance(turno, TurnoTecnico) else turno
                if respuesta.strip():
                    if fase == "tecnico":
                        if isinstance(turno, TurnoTecnico) and turno.cambios:
                            entrada["cambios"] = [c.model_dump() for c in turno.cambios]
                            st.session_state.decisiones_tecnicas = aplicar_turno(
                                st.session_state.decisiones_tecnicas, turno, pregunta, mensaje
                            )
                        else:
                            st.session_state.preferencias_tecnicas.append(mensaje)
                        if st.session_state.documento_tecnico is not None:
                            st.session_state.documento_tecnico_pendiente = True
                    salida = {"rol": "assistant", "contenido": respuesta, "fase": fase}
                    if fase == "especificacion":
                        salida["historia"] = st.session_state.historia_activa
                    st.session_state.mensajes.append(salida)
                else:
                    entrada["fallido"] = True
                    _registrar_error(
                        f"conversación de {fase}",
                        ValueError("El modelo devolvió una respuesta vacía."),
                    )
                    st.session_state.error = (
                        "Gemini devolvió una respuesta vacía. "
                        "Puedes continuar enviando otra pregunta."
                    )
            st.rerun()
        else:
            zona_mensaje_actual.error("Configura una API key válida antes de enviar mensajes.")

with col_documentos:
    st.subheader("Historia de usuario")
    documentos_vigentes = documentos_base_vigentes()
    elegida = st.session_state.historia_consultada
    if documentos_vigentes:
        historias = {
            historia.identificador: historia
            for historia in st.session_state.prd.historias_usuario
        }
        # La selección se guarda por ID; si la historia ya no existe, se descarta.
        if st.session_state.get("historia_seleccionada") not in historias:
            st.session_state.pop("historia_seleccionada", None)
        elegida = st.selectbox(
            "Historia con la que trabajar",
            options=list(historias),
            index=None,
            format_func=lambda identificador: (
                f"{identificador} — {historias[identificador].titulo}"
            ),
            placeholder="Elige una historia",
            key="historia_seleccionada",
            on_change=cambiar_historia,
        )
        st.session_state.historia_consultada = elegida
        if elegida is not None:
            historia = historias[elegida]
            if (
                st.session_state.fase != "especificacion"
                or st.session_state.historia_activa != elegida
            ):
                if st.button("Preparar especificación", use_container_width=True):
                    preparar_historia(elegida)
                    st.rerun()
            st.markdown(
                f"**Caso de uso:** {historia.caso_uso_asociado}\n\n{historia.enunciado}"
            )
            st.markdown(
                "**Criterios de aceptación:**\n\n"
                + "\n".join(f"- {criterio}" for criterio in historia.criterios_aceptacion)
            )
    else:
        st.caption(
            "Disponible cuando haya un PRD y un documento técnico vigentes, "
            "generados en la sesión o cargados desde Markdown."
        )

    st.divider()
    st.subheader("Archivos generados")
    especificacion_actual = st.session_state.especificaciones.get(elegida)
    if st.session_state.prd_markdown and st.session_state.prd_archivo:
        st.download_button(
            "Descargar PRD (.md)",
            data=st.session_state.prd_archivo,
            file_name=nombre_descarga("prd.md"),
            mime="text/markdown; charset=utf-8",
            key="descargar_prd",
            disabled=not nombre_valido,
        )
    if st.session_state.documento_tecnico_markdown and st.session_state.documento_tecnico_archivo:
        st.download_button(
            "Descargar documento técnico (.md)",
            data=st.session_state.documento_tecnico_archivo,
            file_name=nombre_descarga("documento-tecnico.md"),
            mime="text/markdown; charset=utf-8",
            key="descargar_documento_tecnico",
            disabled=not nombre_valido,
        )
    if especificacion_actual is not None:
        st.download_button(
            "Descargar especificación (.md)",
            data=especificacion_actual["archivo"],
            file_name=nombre_descarga(
                nombre_archivo_especificacion(especificacion_actual["documento"].historia)
            ),
            mime="text/markdown; charset=utf-8",
            key="descargar_especificacion",
            disabled=not nombre_valido,
        )
    if (
        st.session_state.prd_markdown
        and st.session_state.historias_csv
        and st.session_state.prd.historias_usuario
    ):
        st.download_button(
            "Descargar historias de usuario (.csv)",
            data=st.session_state.historias_csv,
            file_name=nombre_descarga("historias-usuario.csv"),
            mime="text/csv; charset=utf-8",
            key="descargar_historias_csv",
            disabled=not nombre_valido,
        )

    if st.session_state.prd_archivo:
        try:
            proyecto_zip = exportar_proyecto_zip(
                st.session_state.prd_archivo,
                st.session_state.documento_tecnico_archivo,
                {identificador: datos["archivo"]
                 for identificador, datos in st.session_state.especificaciones.items()},
                st.session_state.historias_csv,
            )
        except ErrorCarga as error:
            st.warning(
                f"No se puede descargar el ZIP: {error} Actualiza los documentos "
                "incompatibles o recupera las versiones correspondientes."
            )
        else:
            st.download_button(
                "Descargar toda la documentación (.zip)",
                data=proyecto_zip,
                file_name=nombre_descarga("proyecto.zip"),
                mime="application/zip",
                key="descargar_proyecto_zip",
                disabled=not nombre_valido,
            )
            st.caption(
                "El ZIP contiene las últimas versiones descargables. Los cambios y "
                "entrevistas posteriores a su generación no se guardan en él."
            )

    if st.session_state.prd_markdown:
        if st.session_state.prd_pendiente:
            st.warning(
                "Hay cambios de producto pendientes. Se muestra la última "
                "versión válida del PRD, que es la que se descarga; vuelve a generarlo."
            )
        previsualizar_documento(st.session_state.prd_markdown)
    else:
        st.info("El PRD aparecerá aquí cuando lo generes desde la conversación.")

    st.divider()
    if st.session_state.documento_tecnico_markdown:
        if st.session_state.documento_tecnico_pendiente:
            st.warning(
                "Hay cambios pendientes. Este documento es la última "
                "versión válida, que es la que se descarga, y debe regenerarse "
                "si cambia el PRD o las preferencias técnicas."
            )
        previsualizar_documento(st.session_state.documento_tecnico_markdown)
    else:
        st.info("El documento técnico aparecerá aquí cuando lo generes.")

    if especificacion_actual is not None:
        st.divider()
        if (
            especificacion_actual["pendiente"]
            or not documentos_vigentes
            or especificacion_actual["prd_revision"] != huella_prd(st.session_state.prd)
            or especificacion_actual["tecnico_revision"]
            != huella_tecnico(st.session_state.documento_tecnico)
        ):
            st.warning(
                "Hay cambios pendientes o han cambiado los documentos de partida. "
                "Se muestra y descarga la última especificación válida; vuelve a generarla."
            )
        previsualizar_documento(especificacion_actual["markdown"])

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