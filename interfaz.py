"""Componentes de importación, resultados y previsualización."""

import hashlib

import streamlit as st

from estado import aplicar_proyecto
from exportadores import (
    nombre_archivo_especificacion, nombre_archivo_plan, nombre_archivo_tareas, prefijo_proyecto,
    secciones_markdown,
)
from flujo import (
    aceptar_revision_especificacion, cambiar_historia, documentos_base_vigentes,
    especificacion_vigente, plan_vigente, preparar_historia, preparar_plan, preparar_tareas,
    revision_especificacion_vigente, tareas_vigentes,
)
from persistencia import (
    ErrorCarga, cargar_proyecto, cargar_proyecto_zip, exportar_proyecto_zip,
    huella_prd, huella_tecnico,
)


def _texto_subido(archivo) -> str:
    try:
        return archivo.getvalue().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ErrorCarga(f"{archivo.name} no está codificado en UTF-8.") from None


def previsualizar_documento(markdown: str) -> None:
    preambulo, secciones = secciones_markdown(markdown)
    if preambulo.strip():
        st.markdown(preambulo)
    for titulo, contenido in secciones:
        with st.expander(titulo):
            st.markdown(contenido)


def _desconfirmar_carga() -> None:
    st.session_state.confirmar_reemplazo = False
    st.session_state.confirmar_migracion_planes = False
    st.session_state.migracion_planes_pendiente = None


def _firma_carga(formato: str, archivos: list) -> str:
    huella = hashlib.sha256(formato.encode("utf-8"))
    for archivo in archivos:
        nombre = archivo.name.encode("utf-8")
        contenido = archivo.getvalue()
        huella.update(len(nombre).to_bytes(8, "big"))
        huella.update(nombre)
        huella.update(len(contenido).to_bytes(8, "big"))
        huella.update(contenido)
    return huella.hexdigest()


def mostrar_carga() -> None:
    if st.session_state.pop("reiniciar_confirmacion_carga", False):
        _desconfirmar_carga()
    hay_trabajo = st.session_state.prd is not None or any(
        mensaje["rol"] == "user" for mensaje in st.session_state.mensajes
    )
    with st.sidebar.expander("Retomar proyecto desde Markdown o ZIP", expanded=not hay_trabajo):
        st.caption(
            "Carga un PRD para continuar con la definición técnica y, opcionalmente, "
            "un documento técnico, especificaciones, planes y tareas para retomar historias. "
            "También puedes cargar un ZIP descargado de SpecLab. No se necesita la API key."
        )
        formato_carga = st.radio(
            "Formato del proyecto", ["Markdown", "ZIP"], horizontal=True,
            on_change=_desconfirmar_carga,
        )
        archivo_zip = None
        archivo_prd = None
        archivo_tecnico = None
        archivos_especificaciones = []
        archivos_planes = []
        archivos_tareas = []
        if formato_carga == "ZIP":
            archivo_zip = st.file_uploader(
                "Proyecto (.zip)", type=["zip"], key="subida_zip",
                on_change=_desconfirmar_carga,
            )
        else:
            st.caption(
                "Se admite un PRD, un documento técnico y, por historia, una especificación, "
                "un plan y una lista de tareas."
            )
            archivo_prd = st.file_uploader(
                "PRD (.md)", type=["md"], accept_multiple_files=False, key="subida_prd",
                on_change=_desconfirmar_carga,
            )
            archivo_tecnico = st.file_uploader(
                "Documento técnico (.md, opcional)", type=["md"], accept_multiple_files=False,
                key="subida_tecnico", on_change=_desconfirmar_carga,
            )
            archivos_especificaciones = st.file_uploader(
                "Especificaciones (.md, opcional)", type=["md"], accept_multiple_files=True,
                key="subida_especificacion", on_change=_desconfirmar_carga,
            )
            archivos_planes = st.file_uploader(
                "Planes (.md, opcional)", type=["md"], accept_multiple_files=True,
                key="subida_plan", on_change=_desconfirmar_carga,
            )
            archivos_tareas = st.file_uploader(
                "Tareas (.md, opcional)", type=["md"], accept_multiple_files=True,
                key="subida_tareas", on_change=_desconfirmar_carga,
            )
        archivos_actuales = (
            [archivo_zip] if archivo_zip is not None else []
        ) if formato_carga == "ZIP" else [
            archivo for archivo in [
                archivo_prd, archivo_tecnico, *archivos_especificaciones, *archivos_planes,
                *archivos_tareas,
            ]
            if archivo is not None
        ]
        pendiente = st.session_state.get("migracion_planes_pendiente")
        if pendiente and pendiente["firma"] != _firma_carga(formato_carga, archivos_actuales):
            _desconfirmar_carga()
            pendiente = None
        confirmar_migracion = False
        if pendiente:
            st.warning(
                "Estos planes citan fuentes y también contienen un motivo de ausencia. "
                "La migración elimina ese motivo de la copia importada, conserva las citas "
                "y no modifica los archivos originales. Revisa cada caso antes de aceptar."
            )
            for migracion in pendiente["migraciones"]:
                st.text(f"{migracion.historia}: {migracion.motivo_original}")
            confirmar_migracion = st.checkbox(
                "Confirmo la migración de estos planes",
                key="confirmar_migracion_planes",
            )
        reemplazar = True
        if hay_trabajo:
            reemplazar = st.checkbox(
                "Sustituir el trabajo de esta sesión",
                key="confirmar_reemplazo",
                help="La conversación y los documentos actuales, incluidas las especificaciones "
                     "archivadas, se perderán si no los has descargado.",
            )
        cargar_pulsado = st.button(
            "Cargar proyecto",
            disabled=(archivo_zip is None if formato_carga == "ZIP" else archivo_prd is None)
            or not reemplazar or (bool(pendiente) and not confirmar_migracion),
            use_container_width=True,
        )
    if cargar_pulsado:
        st.session_state.mensaje_exito = None
        try:
            if formato_carga == "ZIP" and archivo_zip is not None:
                proyecto_cargado = cargar_proyecto_zip(archivo_zip.getvalue(), permitir_migracion=True)
            elif formato_carga == "Markdown" and archivo_prd is not None:
                proyecto_cargado = cargar_proyecto(
                    _texto_subido(archivo_prd),
                    _texto_subido(archivo_tecnico) if archivo_tecnico is not None else None,
                    [_texto_subido(archivo) for archivo in archivos_especificaciones],
                    [_texto_subido(archivo) for archivo in archivos_planes],
                    [_texto_subido(archivo) for archivo in archivos_tareas],
                    permitir_migracion=True,
                )
            else:
                raise ErrorCarga("Selecciona un archivo para cargar el proyecto.")
        except ErrorCarga as error:
            st.session_state.error = (
                f"No se ha cargado el proyecto. {error} La sesión actual no ha cambiado."
            )
        else:
            migraciones = proyecto_cargado.migraciones_planes
            firma = _firma_carga(formato_carga, archivos_actuales) if migraciones else None
            if migraciones and not (
                pendiente and confirmar_migracion and pendiente["firma"] == firma
                and pendiente["migraciones"] == migraciones
            ):
                st.session_state.error = None
                st.session_state.migracion_planes_pendiente = {
                    "firma": firma, "migraciones": migraciones,
                }
                st.session_state.confirmar_migracion_planes = False
            else:
                aplicar_proyecto(proyecto_cargado)
                if migraciones:
                    st.session_state.mensaje_exito += (
                        f" Se migraron {len(migraciones)} planes tras tu confirmación."
                    )
                st.session_state.reiniciar_confirmacion_carga = True
        st.rerun()


def mostrar_resultados(nombre_valido: bool) -> None:
    def nombre_descarga(archivo: str) -> str | None:
        if not nombre_valido:
            return None
        return archivo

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
            if st.session_state.fase != "plan" or st.session_state.historia_activa != elegida:
                if st.button(
                    "Preparar plan", disabled=not especificacion_vigente(elegida),
                    help="Necesita una especificación vigente de esta historia.",
                    use_container_width=True,
                ):
                    preparar_plan(elegida)
                    st.rerun()
            if st.session_state.fase != "tareas" or st.session_state.historia_activa != elegida:
                if st.button(
                    "Preparar tareas", disabled=not plan_vigente(elegida),
                    help="Necesita un plan vigente de esta historia.",
                    use_container_width=True,
                ):
                    preparar_tareas(elegida)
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
    plan_actual = st.session_state.planes.get(elegida)
    tareas_actuales = st.session_state.tareas.get(elegida)
    revision = st.session_state.especificaciones_en_revision.get(elegida)
    if revision is not None:
        st.warning(
            "Revisa si los identificadores siguen representando los mismos requisitos. "
            "La especificación anterior se conserva hasta que aceptes."
        )
        for identificador, antes, despues in revision["cambios"]:
            st.markdown(f"**{identificador}**\n\nAntes: {antes}\n\nAhora: {despues}")
        vigente = revision_especificacion_vigente(elegida)
        if not vigente:
            st.warning("La revisión ha quedado desactualizada. Descártala y vuelve a generar.")
        if st.button("Aceptar cambios de requisitos", disabled=not vigente):
            aceptar_revision_especificacion(elegida)
            st.rerun()
        if st.button("Descartar revisión"):
            st.session_state.especificaciones_en_revision.pop(elegida)
            st.session_state.mensaje_exito = "Se conserva la especificación anterior."
            st.rerun()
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
            file_name=nombre_descarga("documento técnico.md"),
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
    if plan_actual is not None:
        st.download_button(
            "Descargar plan (.md)", data=plan_actual["archivo"],
            file_name=nombre_descarga(nombre_archivo_plan(plan_actual["documento"].historia)),
            mime="text/markdown; charset=utf-8", key="descargar_plan",
            disabled=not nombre_valido,
        )
    if tareas_actuales is not None:
        st.download_button(
            "Descargar tareas (.md)", data=tareas_actuales["archivo"],
            file_name=nombre_descarga(nombre_archivo_tareas(tareas_actuales["documento"].historia)),
            mime="text/markdown; charset=utf-8", key="descargar_tareas",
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
                planes={identificador: datos["archivo"]
                        for identificador, datos in st.session_state.planes.items()},
                tareas={identificador: datos["archivo"]
                        for identificador, datos in st.session_state.tareas.items()},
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
                file_name=(f"{prefijo_proyecto(st.session_state.nombre_proyecto)}.zip"
                           if nombre_valido else None),
                mime="application/zip",
                key="descargar_proyecto_zip",
                disabled=not nombre_valido,
            )
            st.caption(
                "El ZIP contiene las últimas versiones descargables. Los cambios y "
                "entrevistas posteriores a su generación no se guardan en él."
            )

    if st.session_state.especificaciones_archivadas:
        st.subheader("Especificaciones archivadas")
        st.caption(
            "Las especificaciones archivadas de historias eliminadas no se incluyen en el ZIP vigente. "
            "Se conserva la última versión generada, sin cambios posteriores. Descárgalas antes "
            "de vaciar, sustituir o terminar la sesión: se perderán. "
            "Para importarlas necesitarás el PRD y el documento técnico originales compatibles."
        )
        for identificador, datos in st.session_state.especificaciones_archivadas.items():
            st.download_button(
                f"Descargar especificación archivada de {identificador} (.md)",
                data=datos["archivo"],
                file_name=nombre_descarga(nombre_archivo_especificacion(datos["documento"].historia)),
                mime="text/markdown; charset=utf-8",
                key=f"descargar_archivada_{identificador}",
                disabled=not nombre_valido,
            )

    if st.session_state.planes_archivados:
        st.subheader("Planes archivados")
        st.caption(
            "Los planes de historias eliminadas quedan fuera del ZIP y se perderán al terminar "
            "la sesión. Para importarlos necesitarás sus documentos de partida originales."
        )
        for identificador, datos in st.session_state.planes_archivados.items():
            st.download_button(
                f"Descargar plan archivado de {identificador} (.md)", data=datos["archivo"],
                file_name=nombre_descarga(nombre_archivo_plan(datos["documento"].historia)),
                mime="text/markdown; charset=utf-8", key=f"descargar_plan_archivado_{identificador}",
                disabled=not nombre_valido,
            )

    if st.session_state.tareas_archivadas:
        st.subheader("Tareas archivadas")
        st.caption(
            "Las tareas de historias eliminadas quedan fuera del ZIP y se perderán al terminar "
            "la sesión. Para importarlas necesitarás su especificación y su plan originales."
        )
        for identificador, datos in st.session_state.tareas_archivadas.items():
            st.download_button(
                f"Descargar tareas archivadas de {identificador} (.md)", data=datos["archivo"],
                file_name=nombre_descarga(nombre_archivo_tareas(datos["documento"].historia)),
                mime="text/markdown; charset=utf-8", key=f"descargar_tareas_archivadas_{identificador}",
                disabled=not nombre_valido,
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
        if (st.session_state.documento_tecnico is not None
                and not st.session_state.documento_tecnico.fuentes):
            st.warning(
                "El documento técnico no cita fuentes recuperadas. Motivo indicado por el modelo: "
                f"{st.session_state.documento_tecnico.motivo_sin_fuentes} "
                "Revisa las decisiones pendientes y los fragmentos recuperados."
            )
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
        if not especificacion_actual["documento"].casos_limite:
            st.warning(
                "No se han concretado casos límite. Revísalos en la entrevista "
                "y vuelve a generar la especificación si corresponde."
            )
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

    if plan_actual is not None:
        st.divider()
        if not plan_actual["documento"].fuentes:
            st.warning(
                "El plan no cita fuentes recuperadas. Motivo indicado por el modelo: "
                f"{plan_actual['documento'].motivo_sin_fuentes} "
                "Revisa las cuestiones pendientes y los fragmentos recuperados."
            )
        if not plan_vigente(elegida):
            st.warning(
                "El plan tiene cambios pendientes o sus documentos de partida han cambiado. "
                "Se muestra la última versión válida; vuelve a generar el plan."
            )
        previsualizar_documento(plan_actual["markdown"])
        decisiones_rag = plan_actual.get("decisiones_rag")
        if decisiones_rag is not None:
            with st.expander("Decisiones interpretadas para la búsqueda del plan"):
                st.caption(
                    "Interpretación del modelo: revísala y corrígela en la entrevista si es necesario. "
                    "Las decisiones descartadas no se incluyen en la búsqueda."
                )
                for decision in decisiones_rag.decisiones:
                    st.text(f"{decision.tema} ({decision.estado}): {decision.detalle}")
                if not decisiones_rag.decisiones:
                    st.caption("No se identificaron decisiones.")
        st.subheader("Fuentes recuperadas para el plan")
        for fuente in plan_actual["fuentes_recuperadas"]:
            with st.expander(f"{fuente['source']} · fragmento {fuente['chunk_index']} · plan"):
                st.markdown(fuente["contenido"])

    if tareas_actuales is not None:
        st.divider()
        if not tareas_vigentes(elegida):
            st.warning(
                "Las tareas tienen cambios pendientes o sus documentos de partida han cambiado. "
                "Se muestra la última versión válida; vuelve a generarlas."
            )
        previsualizar_documento(tareas_actuales["markdown"])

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
