"""Regresiones de la fase 1: reanudar desde Markdown y elegir historia."""

import logging
from pathlib import Path
import unittest
from unittest.mock import patch

from langchain_core.documents import Document
from langchain_google_genai import ChatGoogleGenerativeAI
import streamlit as st
from streamlit.testing.v1 import AppTest

from esquemas import DocumentoTecnico, PRD
from exportadores import historias_a_csv, nombre_archivo_proyecto, secciones_markdown
from persistencia import (
    ErrorCarga,
    cargar_proyecto,
    exportar_prd,
    exportar_tecnico,
)

# AppTest asigna session_state fuera de una ejecuci?n y Streamlit avisa en cada asignaci?n.
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(
    lambda registro: "missing ScriptRunContext" not in registro.getMessage()
)

RUTA_APP = Path(__file__).resolve().parents[1] / "app.py"
PROYECTO = "proyecto-esp32"


def prd_ejemplo(umbral="10 segundos"):
    # Contenido que el Markdown visible no puede representar sin ambigüedad.
    return PRD(
        introduccion="Web que muestra el contador de un ESP32.\n\n<!-- speclab:datos -->",
        objetivos=["Ver el contador | en directo", "Detectar desconexiones --> avisar"],
        casos_uso=[dict(identificador="CU-01", nombre="Panel", actor="Público",
                        descripcion="Línea 1\nLínea 2<br>literal")],
        historias_usuario=[
            dict(identificador="HU-01", titulo="Visualizar el contador",
                 caso_uso_asociado="CU-01",
                 enunciado="Como público quiero ver el contador.",
                 criterios_aceptacion=["Se actualiza\n- y muestra la hora"]),
            dict(identificador="HU-03", titulo="Detectar desconexiones",
                 caso_uso_asociado="CU-01",
                 enunciado="Como público quiero saber si el ESP32 se desconecta.",
                 criterios_aceptacion=[f"Avisa en menos de {umbral}."]),
        ],
    )


def tecnico_ejemplo():
    return DocumentoTecnico(
        contexto_restricciones="Navegador y ESP32.", organizacion_integracion="Panel web.",
        tecnologias=[dict(nombre="BLE", funcion="Conexión", justificacion="Local",
                          estado="Por evaluar")],
        reglas_desarrollo=["Probar la reconexión."], decisiones_pendientes=[],
        fuentes=[dict(fuente="web-bluetooth.md", uso="Compatibilidad")],
    )


DECISIONES = {"conexion": dict(tema="Conexión", estado="por evaluar", detalle="BLE o Wi-Fi",
                               pregunta="¿BLE o Wi-Fi?", respuesta="Las dos")}
FUENTES = [dict(source="web-bluetooth.md", chunk_index=2, contenido="Chrome")]


def archivos(prd=None, proyecto=PROYECTO, prd_tecnico=None):
    prd = prd or prd_ejemplo()
    texto_prd = exportar_prd(prd, proyecto, {"CU-01", "HU-01", "HU-02", "HU-03"})
    texto_tecnico = exportar_tecnico(tecnico_ejemplo(), PROYECTO, prd_tecnico or prd,
                                     DECISIONES, ["Sin servidor propio"], FUENTES)
    return texto_prd, texto_tecnico


class FormatoTests(unittest.TestCase):
    def test_nombre_proyecto_en_prd_y_compatibilidad_anterior(self):
        anterior = archivos()[0]
        self.assertIsNone(cargar_proyecto(anterior).nombre_proyecto)
        nuevo = exportar_prd(
            prd_ejemplo(), PROYECTO, {"CU-01", "HU-01", "HU-02", "HU-03"},
            nombre_proyecto="Contador Ñandú",
        )
        recuperado = cargar_proyecto(nuevo, archivos()[1])
        self.assertEqual(recuperado.nombre_proyecto, "Contador Ñandú")
        self.assertEqual(recuperado.prd, prd_ejemplo())
        self.assertEqual(
            nombre_archivo_proyecto("Contador Ñandú / 2027", "prd.md"),
            "contador_nandu_2027_prd.md",
        )
        self.assertEqual(nombre_archivo_proyecto("项目", "proyecto.zip"), "项目_proyecto.zip")
        with self.assertRaisesRegex(ValueError, "letra o número"):
            nombre_archivo_proyecto("... 🧭", "prd.md")

    def test_previsualizacion_no_separa_encabezados_en_bloques_de_codigo(self):
        markdown = (
            "# PRD\n\n## Introducción\n\nTexto.\n\n```md\n## No es sección\n```\n\n"
            "## Historias de usuario\n\n### HU-01\n\nHistoria.\n"
        )
        preambulo, secciones = secciones_markdown(markdown)
        self.assertEqual(preambulo, "# PRD\n\n")
        self.assertEqual([titulo for titulo, _ in secciones],
                         ["Introducción", "Historias de usuario"])
        self.assertIn("## No es sección", secciones[0][1])
        self.assertIn("### HU-01", secciones[1][1])

    def test_ida_y_vuelta_conserva_todos_los_campos(self):
        texto_prd, texto_tecnico = archivos()
        # Simula guardarlo en Windows: BOM retirado por la app y finales CRLF.
        proyecto = cargar_proyecto(texto_prd.replace("\n", "\r\n"), texto_tecnico)
        self.assertEqual(proyecto.proyecto_id, PROYECTO)
        self.assertEqual(proyecto.prd, prd_ejemplo())
        self.assertEqual(proyecto.prd.historias_usuario[0].criterios_aceptacion,
                         ["Se actualiza\n- y muestra la hora"])
        self.assertEqual(proyecto.ids_reservados, {"CU-01", "HU-01", "HU-02", "HU-03"})
        self.assertEqual(proyecto.tecnico.documento, tecnico_ejemplo())
        self.assertEqual(proyecto.tecnico.decisiones, DECISIONES)
        self.assertEqual(proyecto.tecnico.aclaraciones, ["Sin servidor propio"])
        self.assertEqual(proyecto.tecnico.fuentes_recuperadas, FUENTES)

    def test_solo_prd(self):
        proyecto = cargar_proyecto(archivos()[0])
        self.assertIsNone(proyecto.tecnico)

    def test_rechazos(self):
        texto_prd, texto_tecnico = archivos()
        editado = texto_prd.replace("### HU-01: Visualizar", "### HU-01: Mostrar")
        datos_editados = texto_prd.replace('"titulo": "Visualizar', '"titulo": "Mostrar')
        casos = {
            "no es compatible": ("# PRD\n\nArchivo sin bloque de datos.\n", None),
            "parece editado": (editado, None),
            "parece editado ": (datos_editados, None),
            "no es JSON válido": (texto_prd.replace('"tipo": "prd"', '"tipo": prd'), None),
            "versión 2": (texto_prd.replace('"version": 1', '"version": 2'), None),
            "no un PRD": (texto_tecnico, None),
            "no un documento técnico": (texto_prd, texto_prd),
            "proyectos distintos": (archivos(proyecto="otro")[0], texto_tecnico),
            "otra revisión": (archivos(prd_ejemplo("3 segundos"))[0],
                              archivos(prd_ejemplo("3 segundos"),
                                       prd_tecnico=prd_ejemplo())[1]),
            "siguen activos": (texto_prd.replace('"HU-02"', '"HU-01"'), None),
        }
        for motivo, (prd, tecnico) in casos.items():
            with self.subTest(motivo=motivo):
                with self.assertRaisesRegex(ErrorCarga, motivo.strip()):
                    cargar_proyecto(prd, tecnico)


def boton(app, nombre):
    return next(b for b in app.button if b.label == nombre)


class ArchivoSubido:
    def __init__(self, texto, nombre):
        self.name = nombre
        self._datos = texto.encode("utf-8-sig")

    def getvalue(self):
        return self._datos


def subidas(prd, tecnico=None, especificacion=None):
    """AppTest no admite file_uploader: se sustituye por archivos ya elegidos."""
    textos = [especificacion] if isinstance(especificacion, str) else especificacion or []
    archivos_por_clave = {
        "subida_prd": ArchivoSubido(prd, "prd.md") if prd else None,
        "subida_tecnico": ArchivoSubido(tecnico, "documento-tecnico.md") if tecnico else None,
        "subida_especificacion": [
            ArchivoSubido(texto, f"spec-{indice}.md")
            for indice, texto in enumerate(textos, start=1)
        ],
    }
    return patch("streamlit.file_uploader",
                 side_effect=lambda *args, key, **kwargs: archivos_por_clave[key])


class SesionTests(unittest.TestCase):
    def test_subidas_admiten_varias_especificaciones(self):
        with patch(
            "streamlit.file_uploader",
            side_effect=lambda *args, key, **kwargs: [] if key == "subida_especificacion" else None,
        ) as selector:
            app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(len(selector.call_args_list), 3)
        self.assertEqual(
            {llamada.kwargs["key"] for llamada in selector.call_args_list},
            {"subida_prd", "subida_tecnico", "subida_especificacion"},
        )
        opciones = {llamada.kwargs["key"]: llamada.kwargs["accept_multiple_files"]
                    for llamada in selector.call_args_list}
        self.assertEqual(opciones, {
            "subida_prd": False, "subida_tecnico": False, "subida_especificacion": True,
        })

    def test_descargas_antes_de_las_previsualizaciones(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        self.assertEqual(list(app.get("download_button")), [])
        app.text_input(key="nombre_proyecto_entrada").set_value("Contador").run()

        app.session_state["prd"] = prd_ejemplo()
        app.session_state["prd_markdown"] = "Previsualización PRD"
        app.session_state["prd_archivo"] = archivos()[0]
        app.run()
        self.assertEqual(
            [boton.label for boton in app.get("download_button")],
            ["Descargar PRD (.md)", "Descargar toda la documentación (.zip)"],
        )
        elementos = [elemento.type for elemento in app]
        self.assertLess(elementos.index("download_button"), next(
            indice for indice, elemento in enumerate(app)
            if elemento.type == "markdown" and elemento.value == "Previsualización PRD"
        ))

        app.session_state["documento_tecnico_markdown"] = "Previsualización técnica"
        app.session_state["documento_tecnico_archivo"] = archivos()[1]
        app.run()
        self.assertEqual(
            [boton.label for boton in app.get("download_button")],
            ["Descargar PRD (.md)", "Descargar documento técnico (.md)",
             "Descargar toda la documentación (.zip)"],
        )
        app.session_state["historias_csv"] = historias_a_csv(prd_ejemplo())
        app.session_state["prd_pendiente"] = True
        app.session_state["documento_tecnico_pendiente"] = True
        app.run()
        self.assertFalse(app.exception, app.exception)
        elementos = [
            elemento.label if elemento.type == "download_button" else elemento.value
            for elemento in app
            if elemento.type in ("download_button", "markdown")
        ]
        prd = elementos.index("Descargar PRD (.md)")
        tecnico = elementos.index("Descargar documento técnico (.md)")
        csv = elementos.index("Descargar historias de usuario (.csv)")
        vista_prd = elementos.index("Previsualización PRD")
        vista_tecnica = elementos.index("Previsualización técnica")
        self.assertLess(prd, tecnico)
        self.assertLess(tecnico, csv)
        self.assertLess(csv, vista_prd)
        self.assertLess(vista_prd, vista_tecnica)
        self.assertEqual(len(app.warning), 2)

    def test_nombre_obligatorio_renombrado_y_recuperacion_de_prd_antiguo(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with subidas(*archivos()):
            app.run()
            boton(app, "Cargar proyecto").click().run()
        self.assertEqual(app.session_state["nombre_proyecto"], "")
        self.assertTrue(all(b.proto.disabled for b in app.get("download_button")))
        app.text_input(key="nombre_proyecto_entrada").set_value("...").run()
        self.assertTrue(all(b.proto.disabled for b in app.get("download_button")))
        self.assertTrue(any("nombre" in aviso.value.lower() for aviso in app.warning))

        with patch("streamlit.download_button", wraps=st.download_button) as descargas:
            app.text_input(key="nombre_proyecto_entrada").set_value("Contador Ñandú").run()
        self.assertFalse(app.exception, app.exception)
        self.assertFalse(any(b.proto.disabled for b in app.get("download_button")))
        nombres = {llamada.kwargs["key"]: llamada.kwargs["file_name"]
                   for llamada in descargas.call_args_list}
        self.assertEqual(nombres["descargar_prd"], "prd.md")
        self.assertEqual(nombres["descargar_documento_tecnico"],
                         "documento técnico.md")
        self.assertEqual(nombres["descargar_proyecto_zip"], "contador_nandu.zip")
        self.assertEqual(cargar_proyecto(app.session_state["prd_archivo"]).nombre_proyecto,
                         "Contador Ñandú")
        self.assertEqual(app.session_state["proyecto_id"], PROYECTO)

        app.text_input(key="nombre_proyecto_entrada").set_value("Nuevo nombre").run()
        self.assertEqual(cargar_proyecto(app.session_state["prd_archivo"]).nombre_proyecto,
                         "Nuevo nombre")
        self.assertEqual(app.session_state["proyecto_id"], PROYECTO)
        self.assertIsNotNone(cargar_proyecto(
            app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"]
        ).tecnico)
        boton(app, "Vaciar sesión").click().run()
        self.assertEqual(app.text_input(key="nombre_proyecto_entrada").value, "")

    def test_reanudar_sin_modelo_y_cambiar_de_historia(self):
        texto_prd, texto_tecnico = archivos()
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with (
            patch.object(ChatGoogleGenerativeAI, "_generate") as modelo,
            subidas(texto_prd, texto_tecnico),
        ):
            app.run()
            boton(app, "Cargar proyecto").click().run()
        self.assertFalse(app.exception, app.exception)
        modelo.assert_not_called()
        estado = app.session_state
        self.assertIsNone(estado["error"])
        self.assertEqual(estado["proyecto_id"], PROYECTO)
        self.assertEqual(estado["fase"], "tecnico")
        self.assertEqual(estado["decisiones_tecnicas"], DECISIONES)
        self.assertEqual(estado["prd_archivo"], texto_prd)
        self.assertEqual(estado["documento_tecnico_archivo"], texto_tecnico)
        secciones = {expander.label for expander in app.expander}
        self.assertIn("Introducción", secciones)
        self.assertIn("Historias de usuario", secciones)
        self.assertIn("Tecnologías seleccionadas", secciones)

        selector = app.selectbox(key="historia_seleccionada")
        self.assertEqual(selector.options, ["HU-01 — Visualizar el contador",
                                            "HU-03 — Detectar desconexiones"])
        selector.set_value("HU-03").run()
        self.assertEqual(app.session_state["historia_seleccionada"], "HU-03")
        self.assertTrue(any(
            m.value.startswith("**Caso de uso:** CU-01\n\nComo público quiero saber si")
            for m in app.markdown
        ))
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertEqual(app.session_state["historia_seleccionada"], "HU-01")
        self.assertEqual(app.session_state["prd"], prd_ejemplo())

    def test_solo_prd_continua_en_la_fase_tecnica(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with subidas(archivos()[0]):
            app.run()
            boton(app, "Cargar proyecto").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(app.session_state["fase"], "tecnico")
        self.assertIsNone(app.session_state["documento_tecnico"])
        self.assertFalse(any(s.key == "historia_seleccionada" for s in app.selectbox))

    def test_decisiones_recuperadas_permiten_regenerar_sin_aclaraciones(self):
        prd = prd_ejemplo()
        texto_prd = archivos()[0]
        texto_tecnico = exportar_tecnico(
            tecnico_ejemplo(), PROYECTO, prd, DECISIONES, [], FUENTES,
        )
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with subidas(texto_prd, texto_tecnico):
            app.run()
            boton(app, "Cargar proyecto").click().run()
        app.session_state["api_key"] = "test-key-not-real"
        app.run()
        with (
            patch("cadenas.responder_conversacion", return_value="Recibido"),
            patch("cadenas.generar_prd", return_value=prd_ejemplo("3 segundos")),
        ):
            boton(app, "Modificar PRD").click().run()
            app.chat_input[0].set_value("Cambiar el plazo").run()
            boton(app, "Generar PRD").click().run()
        self.assertFalse(app.session_state["preferencias_tecnicas"])
        self.assertTrue(app.session_state["decisiones_tecnicas"])
        self.assertTrue(app.session_state["documento_tecnico_pendiente"])
        self.assertFalse(boton(app, "Generar documento técnico").disabled)
        fuente = Document(page_content="Chrome", metadata={
            "source": "web-bluetooth.md", "chunk_index": 2,
        })
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_documento_tecnico", return_value=tecnico_ejemplo()) as generar,
        ):
            boton(app, "Generar documento técnico").click().run()
        self.assertIn("BLE o Wi-Fi", generar.call_args.args[1])
        self.assertIn("Las dos", generar.call_args.args[1])
        self.assertFalse(app.session_state["documento_tecnico_pendiente"])

    def test_carga_fallida_no_toca_la_sesion(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.session_state["prd"] = prd_ejemplo()
        app.session_state["proyecto_id"] = "actual"
        with subidas("# PRD\n\nArchivo sin bloque de datos.\n"):
            app.run()
            self.assertTrue(boton(app, "Cargar proyecto").disabled)
            app.checkbox[0].check().run()
            boton(app, "Cargar proyecto").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertIn("No se ha cargado el proyecto", app.session_state["error"])
        self.assertIn("no es compatible con esta versión de SpecLab", app.session_state["error"])
        self.assertEqual(app.session_state["proyecto_id"], "actual")
        self.assertEqual(app.session_state["prd"], prd_ejemplo())

    def test_confirmacion_se_reinicia_tras_cargar_y_al_cambiar_archivos(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with subidas(*archivos()):
            app.run()
            boton(app, "Cargar proyecto").click().run()
            app.checkbox[0].check().run()
            boton(app, "Cargar proyecto").click().run()
            self.assertFalse(app.checkbox[0].value)
            self.assertTrue(boton(app, "Cargar proyecto").disabled)

        callbacks = {}
        cambio = False
        def selector(*args, key, on_change=None, **kwargs):
            callbacks[key] = on_change
            if cambio and key == "subida_prd" and on_change is not None:
                on_change()
            return [] if key == "subida_especificacion" else ArchivoSubido(archivos()[0], "prd.md")

        with patch("streamlit.file_uploader", side_effect=selector):
            app.run()
            app.checkbox[0].check().run()
            self.assertTrue(callable(callbacks["subida_prd"]))
            cambio = True
            app.run()
            self.assertFalse(app.checkbox[0].value)
            self.assertTrue(boton(app, "Cargar proyecto").disabled)


if __name__ == "__main__":
    unittest.main()
