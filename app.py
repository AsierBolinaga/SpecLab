import streamlit as st
from langchain_core.exceptions import OutputParserException
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai._common import GoogleGenerativeAIError
from langchain_google_genai.chat_models import (
    ChatGoogleGenerativeAIError,
    GoogleAPIError,
    GoogleContextOverflowError,
)
from pydantic import ValidationError

from cadenas import responder_conversacion
from config import MODELOS, SEARCH_K, TEMPERATURE
from entrevista import aplicar_turno, resumir_decisiones
from esquemas import TurnoTecnico
from exportadores import historias_a_csv, prefijo_proyecto
from estado import cambiar_nombre_proyecto, iniciar_estado, reiniciar_estado
from flujo import (
    _registrar_error, buscar_historia, convertir_historial, documentos_base_vigentes,
    especificacion_vigente, generar_especificacion_sesion, generar_plan_sesion,
    generar_prd_sesion, generar_tecnico_sesion, mensaje_pendiente, preparar_historia,
)
from interfaz import mostrar_carga, mostrar_resultados
from persistencia import huella_especificacion, huella_prd, huella_tecnico

st.set_page_config(page_title="SpecLab", page_icon="🧭", layout="wide")
st.title("SpecLab")
st.caption("Asistente para definir productos de software")


iniciar_estado()
fallido_producto = mensaje_pendiente("producto")
fallido_tecnico = mensaje_pendiente("tecnico")
fallido_actual = mensaje_pendiente(st.session_state.fase, st.session_state.historia_activa)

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
    and fallido_producto is None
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
    and fallido_producto is None
    and fallido_tecnico is None
    and (hay_preferencias_tecnicas or hay_respuestas_tecnicas
         or bool(st.session_state.decisiones_tecnicas))
)
generar_documento_tecnico_pulsado = st.sidebar.button(
    "Generar documento técnico",
    disabled=not puede_generar_documento_tecnico,
    help="Disponible con API key, PRD y preferencias, respuestas o decisiones técnicas.",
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
        and fallido_actual is None
        and st.session_state.historia_activa not in st.session_state.especificaciones_en_revision
    ),
    help="Selecciona una historia, prepara su especificación y responde en la entrevista.",
    use_container_width=True,
)
hay_respuestas_plan = any(
    mensaje["rol"] == "user" and mensaje["fase"] == "plan"
    and mensaje.get("historia") == st.session_state.historia_activa
    and not mensaje.get("fallido")
    for mensaje in st.session_state.mensajes
)
generar_plan_pulsado = st.sidebar.button(
    "Generar plan",
    disabled=not (
        llm is not None and st.session_state.fase == "plan"
        and historia_activa is not None and especificacion_vigente(st.session_state.historia_activa)
        and hay_respuestas_plan and fallido_actual is None
    ),
    help="Necesita una especificación vigente y una respuesta en la entrevista del plan.",
    use_container_width=True,
)
if st.session_state.fase == "plan" and historia_activa is not None:
    if st.sidebar.button("Volver a especificación", use_container_width=True):
        preparar_historia(historia_activa.identificador)
        st.rerun()
if st.session_state.fase in ("especificacion", "plan"):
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
    generar_prd_sesion(llm, nombre_valido)

if generar_documento_tecnico_pulsado and llm is not None:
    generar_tecnico_sesion(llm, api_key, int(k))

if (
    generar_especificacion_pulsado
    and llm is not None
    and historia_activa is not None
    and st.session_state.prd is not None
    and st.session_state.documento_tecnico is not None
    and documentos_base_vigentes()
):
    generar_especificacion_sesion(llm, historia_activa)

if (
    generar_plan_pulsado and llm is not None and historia_activa is not None
    and especificacion_vigente(historia_activa.identificador)
):
    generar_plan_sesion(llm, historia_activa, api_key, int(k))

if st.sidebar.button("Vaciar sesión", use_container_width=True):
    reiniciar_estado()
    st.session_state.reiniciar_confirmacion_carga = True
    st.rerun()
st.sidebar.caption("Descarga los documentos desde el panel de resultados.")

mostrar_carga()

col_conversacion, col_documentos = st.columns([1.7, 1])

with col_conversacion:
    st.subheader("Conversación")
    nombre_fase = {
        "producto": "Definición del producto",
        "tecnico": "Definición técnica",
        "especificacion": f"Especificación de {st.session_state.historia_activa}",
        "plan": f"Plan de {st.session_state.historia_activa}",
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

    if st.session_state.fase == "especificacion":
        st.caption("Casos límite: ¿qué situaciones excepcionales o errores deben contemplarse?")

    for mensaje in st.session_state.mensajes:
        if mensaje["fase"] in ("especificacion", "plan") and (
            st.session_state.fase != mensaje["fase"]
            or mensaje.get("historia") != st.session_state.historia_activa
        ):
            continue
        with st.chat_message(mensaje["rol"]):
            st.markdown(mensaje["contenido"])
            if mensaje.get("descartado"):
                st.caption("Mensaje descartado: no se incluirá en la generación.")
            elif mensaje.get("reintentado"):
                st.caption("Mensaje fallido reintentado.")
            elif mensaje.get("contexto_reintento"):
                st.caption("Pregunta original recuperada para el reintento.")

    zona_mensaje_actual = st.container()
    placeholder_chat = {
        "producto": "Describe el producto que quieres crear o responde a la pregunta...",
        "tecnico": "Indica tus preferencias o restricciones técnicas...",
        "especificacion": "Aclara los requisitos de la historia seleccionada...",
        "plan": "Aclara cómo implementar o verificar esta historia...",
    }[st.session_state.fase]
    entrevista_disponible = (
        st.session_state.fase not in ("especificacion", "plan")
        or (st.session_state.fase == "especificacion"
            and documentos_base_vigentes() and historia_activa is not None)
        or (st.session_state.fase == "plan" and historia_activa is not None
            and especificacion_vigente(historia_activa.identificador))
    )
    reintentar = False
    if fallido_actual is not None:
        st.warning(
            "Hay un mensaje que Gemini no procesó. Reinténtalo o descártalo antes de generar."
        )
        if st.session_state.fase == "plan" and not entrevista_disponible:
            st.warning("Actualiza primero la especificación antes de reintentar el mensaje del plan.")
        confirmar_reintento = True
        if st.session_state.fase == "tecnico":
            contexto_disponible = (
                "pregunta_original" in fallido_actual and "prd_revision" in fallido_actual
            )
            if not contexto_disponible:
                st.warning(
                    "No se puede recuperar el contexto original de este mensaje. "
                    "Descártalo y vuelve a formular tu respuesta."
                )
                confirmar_reintento = False
            elif huella_prd(st.session_state.prd) != fallido_actual["prd_revision"]:
                st.warning("El PRD ha cambiado desde este mensaje. Revisa si sigue siendo aplicable.")
                st.markdown(
                    f"**Pregunta original:** {fallido_actual['pregunta_original']}\n\n"
                    f"**Respuesta pendiente:** {fallido_actual['contenido']}"
                )
                confirmar_reintento = st.checkbox(
                    "Confirmo que la respuesta sigue siendo aplicable al PRD actual",
                    key="confirmar_reintento_tecnico",
                )
        elif st.session_state.fase == "plan" and entrevista_disponible:
            contexto_actual = (
                huella_prd(st.session_state.prd),
                huella_tecnico(st.session_state.documento_tecnico),
                huella_especificacion(st.session_state.especificaciones[st.session_state.historia_activa]["documento"]),
            )
            if contexto_actual != fallido_actual["contexto_original"]:
                st.warning("Los documentos del plan han cambiado desde este mensaje. Revisa si sigue siendo aplicable.")
                st.markdown(
                    f"**Pregunta original:** {fallido_actual['pregunta_original']}\n\n"
                    f"**Respuesta pendiente:** {fallido_actual['contenido']}"
                )
                confirmar_reintento = st.checkbox(
                    "Confirmo que la respuesta sigue siendo aplicable a los documentos actuales",
                    key=f"confirmar_reintento_plan_{st.session_state.historia_activa}",
                )
        reintentar = st.button(
            "Reintentar mensaje",
            disabled=llm is None or not confirmar_reintento
            or (st.session_state.fase == "plan" and not entrevista_disponible),
        )
        if st.button("Descartar mensaje fallido"):
            fallido_actual["pendiente_reenvio"] = False
            fallido_actual["descartado"] = True
            if st.session_state.fase == "producto":
                st.session_state.prd_pendiente = fallido_actual["prd_pendiente_previo"]
                st.session_state.documento_tecnico_pendiente = fallido_actual["tecnico_pendiente_previo"]
            elif st.session_state.fase in ("especificacion", "plan"):
                documentos = (st.session_state.especificaciones if st.session_state.fase == "especificacion"
                              else st.session_state.planes)
                anterior = documentos.get(st.session_state.historia_activa)
                if anterior is not None:
                    anterior["pendiente"] = fallido_actual["pendiente_previo"]
            st.session_state.error = None
            st.rerun()
    mensaje_chat = st.chat_input(
        placeholder_chat,
        disabled=llm is None or not entrevista_disponible or fallido_actual is not None,
    )
    mensaje_nuevo = fallido_actual["contenido"] if reintentar else mensaje_chat
    if mensaje_nuevo is not None:
        mensaje = mensaje_nuevo.strip()
        if not mensaje:
            zona_mensaje_actual.warning("Escribe un mensaje antes de enviarlo.")
        elif llm is not None:
            st.session_state.error = None
            st.session_state.mensaje_exito = None
            fase = st.session_state.fase
            if fase == "producto":
                prd_pendiente_previo = (
                    fallido_actual["prd_pendiente_previo"] if reintentar
                    else st.session_state.prd_pendiente
                )
                tecnico_pendiente_previo = (
                    fallido_actual["tecnico_pendiente_previo"] if reintentar
                    else st.session_state.documento_tecnico_pendiente
                )
            if fase == "producto" and st.session_state.prd is not None:
                st.session_state.prd_pendiente = True
                if st.session_state.documento_tecnico is not None:
                    st.session_state.documento_tecnico_pendiente = True
            if fase in ("especificacion", "plan"):
                documentos = st.session_state.especificaciones if fase == "especificacion" else st.session_state.planes
                anterior = documentos.get(st.session_state.historia_activa)
                pendiente_previo = (
                    fallido_actual["pendiente_previo"] if reintentar
                    else anterior["pendiente"] if anterior is not None else False
                )
                if anterior is not None:
                    anterior["pendiente"] = True

            hilo = [
                m for m in st.session_state.mensajes
                if m["fase"] == fase and not m.get("fallido")
                and (fase not in ("especificacion", "plan")
                     or m.get("historia") == st.session_state.historia_activa)
            ]
            pregunta = next(
                (m["contenido"] for m in reversed(hilo) if m["rol"] == "assistant"),
                "",
            )
            pregunta_recuperada = False
            if fase in ("tecnico", "plan") and reintentar:
                pregunta = fallido_actual["pregunta_original"]
                if pregunta and (not hilo or hilo[-1]["rol"] != "assistant"
                                 or hilo[-1]["contenido"] != pregunta):
                    hilo.append({"rol": "assistant", "contenido": pregunta, "fase": fase})
                    pregunta_recuperada = True
            historial = convertir_historial(hilo)
            entrada = {"rol": "user", "contenido": mensaje, "fase": fase}
            if fase == "producto":
                entrada["prd_pendiente_previo"] = prd_pendiente_previo
                entrada["tecnico_pendiente_previo"] = tecnico_pendiente_previo
            elif fase == "tecnico":
                entrada["pregunta_original"] = pregunta
                entrada["prd_revision"] = (
                    fallido_actual["prd_revision"] if reintentar
                    else huella_prd(st.session_state.prd)
                )
            elif fase in ("especificacion", "plan"):
                entrada["historia"] = st.session_state.historia_activa
                entrada["pendiente_previo"] = pendiente_previo
                if fase == "plan":
                    entrada["pregunta_original"] = pregunta
                    entrada["contexto_original"] = (
                        fallido_actual["contexto_original"] if reintentar else (
                            huella_prd(st.session_state.prd),
                            huella_tecnico(st.session_state.documento_tecnico),
                            huella_especificacion(
                                st.session_state.especificaciones[st.session_state.historia_activa]["documento"]
                            ),
                        )
                    )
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
                    elif fase == "plan":
                        turno = responder_conversacion(
                            mensaje, historial, fase, llm, **contexto,
                            tecnico_markdown=st.session_state.documento_tecnico_markdown or "",
                            historia=historia_activa,
                            especificacion_markdown=st.session_state.especificaciones[
                                st.session_state.historia_activa
                            ]["markdown"],
                            plan_anterior=anterior["markdown"] if anterior is not None else "",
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
                entrada["pendiente_reenvio"] = True
                _registrar_error(f"conversación de {fase}", error)
                st.session_state.error = (
                    f"Gemini no pudo responder ({type(error).__name__}). "
                    "Las decisiones vigentes se conservan. Reintenta o descarta el mensaje."
                )
            else:
                respuesta = turno.respuesta if isinstance(turno, TurnoTecnico) else turno
                if respuesta.strip():
                    if pregunta_recuperada:
                        contexto_recuperado = {
                            "rol": "assistant", "contenido": pregunta, "fase": fase,
                            "contexto_reintento": True,
                        }
                        if fase == "plan":
                            contexto_recuperado["historia"] = st.session_state.historia_activa
                        st.session_state.mensajes.insert(-1, contexto_recuperado)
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
                    if fase in ("especificacion", "plan"):
                        salida["historia"] = st.session_state.historia_activa
                    st.session_state.mensajes.append(salida)
                else:
                    entrada["fallido"] = True
                    entrada["pendiente_reenvio"] = True
                    _registrar_error(
                        f"conversación de {fase}",
                        ValueError("El modelo devolvió una respuesta vacía."),
                    )
                    st.session_state.error = (
                        "Gemini devolvió una respuesta vacía. "
                        "Reintenta o descarta el mensaje."
                    )
            if reintentar:
                fallido_actual["pendiente_reenvio"] = False
                fallido_actual["reintentado"] = True
            st.rerun()
        else:
            zona_mensaje_actual.error("Configura una API key válida antes de enviar mensajes.")

with col_documentos:
    mostrar_resultados(nombre_valido)
