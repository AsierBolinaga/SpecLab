import csv
from io import StringIO
import logging
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from cadenas import generar_prd
from esquemas import PRD
from exportadores import historias_a_csv, prd_a_markdown
from test_documento_tecnico import crear_documento_tecnico

# AppTest asigna session_state fuera de una ejecuci?n y Streamlit avisa en cada asignaci?n.
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(
    lambda registro: "missing ScriptRunContext" not in registro.getMessage()
)

def crear_prd() -> PRD:
    return PRD(
        introduccion="Aplicación para compartir apuntes entre estudiantes.",
        objetivos=["Compartir apuntes de forma organizada."],
        casos_uso=[
            PRD.CasoUso(
                identificador="CU-01",
                nombre="Compartir apuntes",
                actor="Estudiante",
                descripcion="El estudiante comparte apuntes con su grupo.",
            )
        ],
        historias_usuario=[
            PRD.HistoriaUsuario(
                identificador="HU-01",
                titulo="Publicar apuntes",
                caso_uso_asociado="CU-01",
                enunciado="Como estudiante, quiero publicar apuntes para compartirlos.",
                criterios_aceptacion=["El archivo queda visible para el grupo."],
            )
        ],
    )


class PRDTests(unittest.TestCase):
    def test_generar_prd_usa_salida_estructurada_pydantic(self) -> None:
        esperado = crear_prd()
        modelo = Mock()

        def devolver_prd(entrada):
            self.assertIsNotNone(entrada)
            return esperado

        modelo.with_structured_output.return_value = RunnableLambda(
            devolver_prd
        )

        resultado = generar_prd([HumanMessage(content="Idea del producto")], modelo)

        self.assertEqual(resultado, esperado)
        modelo.with_structured_output.assert_called_once_with(PRD, include_raw=True)

    def test_exporta_los_bloques_y_criterios_a_markdown(self) -> None:
        markdown = prd_a_markdown(crear_prd())

        self.assertIn("# PRD\n", markdown)
        self.assertIn("## Objetivos", markdown)
        self.assertIn("## Casos de uso", markdown)
        self.assertIn("| Identificador | Nombre | Actor | Descripción |", markdown)
        self.assertIn(
            "| CU-01 | Compartir apuntes | Estudiante | "
            "El estudiante comparte apuntes con su grupo. |",
            markdown,
        )
        self.assertIn("## Historias de usuario", markdown)
        self.assertIn("### HU-01: Publicar apuntes", markdown)
        self.assertIn("- El archivo queda visible para el grupo.", markdown)
        self.assertTrue(markdown.endswith("\n"))

    def test_tabla_de_casos_escapa_separadores_y_saltos(self) -> None:
        prd = crear_prd()
        prd.casos_uso[0].nombre = "Compartir | editar"
        prd.casos_uso[0].descripcion = "Primera línea\nSegunda línea"

        markdown = prd_a_markdown(prd)

        self.assertIn(
            r"| CU-01 | Compartir \| editar | Estudiante | "
            "Primera línea<br>Segunda línea |",
            markdown,
        )

    def test_exporta_historias_a_csv_escapando_comillas_y_saltos_de_linea(self) -> None:
        prd = crear_prd()
        prd.historias_usuario[0].criterios_aceptacion = [
            'El texto incluye una coma, y unas "comillas".',
            "La segunda línea conserva su salto.",
        ]

        csv_generado = historias_a_csv(prd)
        filas = list(csv.reader(StringIO(csv_generado, newline="")))

        self.assertEqual(
            filas[0],
            [
                "Identificador",
                "Summary",
                "Caso de uso asociado",
                "Enunciado",
                "Criterios de aceptación",
            ],
        )
        self.assertEqual(filas[1][0], "HU-01")
        self.assertEqual(
            filas[1][4],
            'El texto incluye una coma, y unas "comillas".\n'
            "La segunda línea conserva su salto.",
        )
        self.assertTrue(csv_generado.endswith("\n"))

    def test_fallo_de_validacion_conserva_hilo_y_no_avanza_de_fase(self) -> None:
        with self.assertRaises(ValidationError) as contexto:
            PRD.model_validate({})

        modelo_prd = crear_prd()
        generar_simulado = Mock(
            side_effect=[contexto.exception, modelo_prd]
        )
        ruta_app = Path(__file__).resolve().parents[1] / "app.py"

        with patch("cadenas.generar_prd", generar_simulado):
            app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
            boton_csv = next(
                boton for boton in app.button
                if boton.label == "Generar CSV de historias"
            )
            self.assertTrue(boton_csv.disabled)
            app.session_state["api_key"] = "test-key-not-real"
            prd_anterior = crear_prd()
            app.session_state["prd"] = prd_anterior
            app.session_state["prd_markdown"] = "# PRD anterior\n"
            app.session_state["prd_pendiente"] = True
            app.session_state["mensajes"].append(
                {
                    "rol": "user",
                    "contenido": "Quiero compartir apuntes.",
                    "fase": "producto",
                }
            )
            app.run(timeout=120)

            boton = next(button for button in app.button if button.label == "Generar PRD")
            with self.assertLogs("speclab", level="ERROR"):
                boton.click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(app.session_state["prd"], prd_anterior)
            self.assertEqual(
                app.session_state["prd_markdown"],
                "# PRD anterior\n",
            )
            self.assertTrue(app.session_state["prd_pendiente"])
            self.assertEqual(app.session_state["fase"], "producto")
            self.assertIn("ValidationError", app.session_state["error"])
            self.assertEqual(
                app.session_state["mensajes"][-1]["contenido"],
                "Quiero compartir apuntes.",
            )

            boton = next(button for button in app.button if button.label == "Generar PRD")
            boton.click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(app.session_state["prd"], modelo_prd)
            self.assertIn("### HU-01: Publicar apuntes", app.session_state["prd_markdown"])
            self.assertIsNone(app.session_state["historias_csv"])
            self.assertEqual(
                {boton.label for boton in app.get("download_button")},
                {"Descargar PRD (.md)", "Descargar toda la documentación (.zip)"},
            )
            boton_csv = next(
                boton for boton in app.button
                if boton.label == "Generar CSV de historias"
            )
            self.assertFalse(boton_csv.disabled)
            boton_csv.click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(
                list(csv.reader(StringIO(app.session_state["historias_csv"])))[1][0],
                "HU-01",
            )
            self.assertEqual(
                {boton.label for boton in app.get("download_button")},
                {
                    "Descargar PRD (.md)",
                    "Descargar historias de usuario (.csv)",
                    "Descargar toda la documentación (.zip)",
                },
            )
            self.assertEqual(app.session_state["fase"], "tecnico")
            self.assertEqual(
                app.session_state["mensajes"][-1]["fase"],
                "tecnico",
            )
            self.assertTrue(app.button[0].disabled)

    def test_editar_prd_conserva_ultima_version_y_marca_documento_pendiente(self) -> None:
        prd_anterior = crear_prd()
        prd_nuevo = crear_prd()
        prd_nuevo.introduccion = "Producto corregido."
        with self.assertRaises(ValidationError) as contexto:
            PRD.model_validate({})
        generar = Mock(side_effect=[contexto.exception, prd_nuevo])
        ruta_app = Path(__file__).resolve().parents[1] / "app.py"

        with (
            patch("cadenas.generar_prd", generar),
            patch("cadenas.responder_conversacion", return_value="Cambio anotado."),
        ):
            app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
            app.session_state["api_key"] = "test-key-not-real"
            app.session_state["fase"] = "tecnico"
            app.session_state["prd"] = prd_anterior
            app.session_state["prd_markdown"] = "# PRD anterior\n"
            app.session_state["historias_csv"] = "CSV anterior"
            app.session_state["documento_tecnico"] = crear_documento_tecnico()
            app.session_state["documento_tecnico_markdown"] = "# Técnico anterior\n"
            app.session_state["preferencias_tecnicas"] = ["Preferencia técnica"]
            app.session_state["mensajes"].extend(
                [
                    {"rol": "user", "contenido": "Idea inicial", "fase": "producto"},
                    {"rol": "user", "contenido": "Solo técnico", "fase": "tecnico"},
                ]
            )
            app.run(timeout=120)
            next(b for b in app.button if b.label == "Modificar PRD").click().run(timeout=120)
            self.assertEqual(app.session_state["fase"], "producto")
            app.chat_input[0].set_value("Cambiar el producto.").run(timeout=120)

            self.assertTrue(app.session_state["prd_pendiente"])
            self.assertTrue(app.session_state["documento_tecnico_pendiente"])
            self.assertEqual(app.session_state["historias_csv"], "CSV anterior")
            with self.assertLogs("speclab", level="ERROR"):
                next(b for b in app.button if b.label == "Generar PRD").click().run(timeout=120)
            self.assertEqual(app.session_state["prd"], prd_anterior)
            self.assertEqual(app.session_state["historias_csv"], "CSV anterior")
            self.assertEqual(app.session_state["documento_tecnico_markdown"], "# Técnico anterior\n")
            self.assertTrue(app.session_state["prd_pendiente"])

            next(b for b in app.button if b.label == "Generar PRD").click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(app.session_state["prd"], prd_nuevo)
            self.assertFalse(app.session_state["prd_pendiente"])
            self.assertIsNone(app.session_state["historias_csv"])
            self.assertTrue(app.session_state["documento_tecnico_pendiente"])
            self.assertEqual(app.session_state["preferencias_tecnicas"], ["Preferencia técnica"])
            contenidos = [mensaje.content for mensaje in generar.call_args.args[0]]
            self.assertIn("Cambiar el producto.", contenidos)
            self.assertNotIn("Solo técnico", contenidos)


if __name__ == "__main__":
    unittest.main()
