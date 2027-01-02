"""Inicialización y restauración del estado de una sesión Streamlit."""

import uuid

import streamlit as st

from exportadores import (
    documento_tecnico_a_markdown, especificacion_a_markdown, plan_a_markdown, prd_a_markdown, prefijo_proyecto,
    tareas_a_markdown,
)
from flujo import preparar_historia
from persistencia import (
    ProyectoCargado, exportar_especificacion, exportar_plan, exportar_prd, exportar_tareas,
    exportar_tecnico, huella_especificacion, huella_plan, huella_prd, huella_tecnico,
)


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
        "especificaciones_archivadas": {},
        "especificaciones_en_revision": {},
        "planes": {},
        "planes_archivados": {},
        "tareas": {},
        "tareas_archivadas": {},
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
                    tecnico.documento, cargada.mensajes, ids_reservados=cargada.ids_reservados,
                ),
                "ids_reservados": cargada.ids_reservados,
                "prd_revision": huella_prd(proyecto.prd),
                "tecnico_revision": huella_tecnico(tecnico.documento),
                "pendiente": False,
            }
        for historia_id, cargado in proyecto.planes.items():
            especificacion = proyecto.especificaciones[historia_id].documento
            estado.mensajes.extend(
                {**mensaje, "fase": "plan", "historia": historia_id}
                for mensaje in cargado.mensajes
            )
            estado.planes[historia_id] = {
                "documento": cargado.documento,
                "markdown": plan_a_markdown(cargado.documento),
                "archivo": exportar_plan(
                    cargado.documento, proyecto.proyecto_id, proyecto.prd,
                    tecnico.documento, especificacion, cargado.mensajes, cargado.fuentes_recuperadas,
                    decisiones_rag=cargado.decisiones_rag,
                ),
                "prd_revision": huella_prd(proyecto.prd),
                "tecnico_revision": huella_tecnico(tecnico.documento),
                "especificacion_revision": huella_especificacion(especificacion),
                "fuentes_recuperadas": cargado.fuentes_recuperadas,
                "decisiones_rag": cargado.decisiones_rag,
                "pendiente": False,
            }
        for historia_id, cargadas in proyecto.tareas.items():
            especificacion = proyecto.especificaciones[historia_id].documento
            plan = proyecto.planes[historia_id].documento
            estado.mensajes.extend(
                {**mensaje, "fase": "tareas", "historia": historia_id}
                for mensaje in cargadas.mensajes
            )
            estado.tareas[historia_id] = {
                "documento": cargadas.documento,
                "markdown": tareas_a_markdown(cargadas.documento),
                "archivo": exportar_tareas(
                    cargadas.documento, proyecto.proyecto_id, proyecto.prd,
                    tecnico.documento, especificacion, plan, cargadas.mensajes,
                ),
                "prd_revision": huella_prd(proyecto.prd),
                "tecnico_revision": huella_tecnico(tecnico.documento),
                "especificacion_revision": huella_especificacion(especificacion),
                "plan_revision": huella_plan(plan),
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


