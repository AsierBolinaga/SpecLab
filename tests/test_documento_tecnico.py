import logging
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from cadenas import generar_documento_tecnico
from esquemas import DocumentoTecnico, PRD
from exportadores import documento_tecnico_a_markdown
from rag import construir_consulta_tecnica, formatear_contexto_recuperado
from validacion import ErrorDocumento, validar_tecnico

# AppTest asigna session_state fuera de una ejecuci?n y Streamlit avisa en cada asignaci?n.
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(
    lambda registro: "missing ScriptRunContext" not in registro.getMessage()
)

FUENTE = "02_backend/postgresql.md"


def crear_prd() -> PRD:
    return PRD(
        introduccion="Aplicación para compartir apuntes entre estudiantes.",
        objetivos=["Compartir apuntes de forma organizada."],
        casos_uso=[],
        historias_usuario=[],
    )


def crear_documento_tecnico(fuente: str = FUENTE) -> DocumentoTecnico:
    return DocumentoTecnico(
        contexto_restricciones="Aplicación web para grupos de estudiantes.",
        tecnologias=[
            DocumentoTecnico.TecnologiaSeleccionada(
                nombre="PostgreSQL",
                funcion="Persistencia relacional",
                justificacion="Adecuado para datos relacionados.",
                estado="Propuesta",
            )
        ],
        organizacion_integracion="El backend accede a PostgreSQL mediante una API.",
        reglas_desarrollo=["Versionar el esquema de base de datos."],
        fuentes=[
            DocumentoTecnico.FuenteTecnica(
                fuente=fuente,
                uso="Criterios para seleccionar una base de datos relacional.",
            )
        ],
        decisiones_pendientes=["Elegir el ORM."],
    )


class DocumentoTecnicoTests(unittest.TestCase):
    def test_busqueda_excluye_descartadas_sin_borrarlas_del_contexto(self) -> None:
        ruta_app = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
        app.session_state["api_key"] = "test-key-not-real"
        app.session_state["fase"] = "tecnico"
        app.session_state["prd"] = crear_prd()
        app.session_state["prd_markdown"] = "# PRD"
        app.session_state["decisiones_tecnicas"] = {
            "ios": dict(tema="iOS", estado="confirmada", detalle="Core Bluetooth",
                        pregunta="¿Plataforma?", respuesta="iOS"),
            "android": dict(tema="Android", estado="descartada", detalle="Android BLE",
                            pregunta="¿Android?", respuesta="No"),
        }
        app.run()
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[
                Document(page_content="iOS", metadata={"source": FUENTE, "chunk_index": 0}),
            ]) as buscar,
            patch("cadenas.generar_documento_tecnico", return_value=crear_documento_tecnico()) as generar,
        ):
            next(b for b in app.button if b.label == "Generar documento técnico").click().run()
        self.assertIn("Core Bluetooth", buscar.call_args.args[0])
        self.assertNotIn("Android", buscar.call_args.args[0])
        self.assertIn("Android BLE", generar.call_args.args[1])
        self.assertIn("android", app.session_state["decisiones_tecnicas"])

    def test_sin_fuentes_exige_motivo_y_lo_muestra(self) -> None:
        documento = crear_documento_tecnico().model_copy(update={
            "fuentes": [], "motivo_sin_fuentes": "Los fragmentos no son pertinentes.",
        })
        validar_tecnico(documento, [FUENTE])
        self.assertIn("Los fragmentos no son pertinentes.", documento_tecnico_a_markdown(documento))
        modelo = Mock()
        modelo.with_structured_output.return_value = RunnableLambda(lambda _: documento)
        generado = generar_documento_tecnico("PRD", "Preferencias", "Contexto", [FUENTE], modelo)
        self.assertEqual(generado.motivo_sin_fuentes, documento.motivo_sin_fuentes)
        with self.assertRaisesRegex(ErrorDocumento, "motivo"):
            validar_tecnico(documento.model_copy(update={"motivo_sin_fuentes": ""}), [FUENTE])
        contradictorio = crear_documento_tecnico().model_copy(update={
            "motivo_sin_fuentes": "No hay fuentes.",
        })
        with self.assertRaisesRegex(ErrorDocumento, "motivo"):
            validar_tecnico(contradictorio, [FUENTE])

    def test_consulta_y_contexto_incluyen_producto_preferencias_y_fuente(self) -> None:
        consulta = construir_consulta_tecnica(
            crear_prd(),
            ["Backend con Python y PostgreSQL"],
        )
        contexto = formatear_contexto_recuperado(
            [
                Document(
                    page_content="PostgreSQL es una base de datos relacional.",
                    metadata={"source": FUENTE, "chunk_index": 2},
                )
            ]
        )

        self.assertIn("Aplicación para compartir apuntes", consulta)
        self.assertIn("Backend con Python y PostgreSQL", consulta)
        self.assertIn(f"[Fuente: {FUENTE} | Fragmento: 2]", contexto)

    def test_cadena_estructurada_rechaza_fuentes_no_recuperadas(self) -> None:
        modelo = Mock()

        def generar_con_fuente_no_valida(entrada):
            self.assertIn("Fuente: ", entrada.to_string())
            return crear_documento_tecnico("fuente-inventada.md")

        modelo.with_structured_output.return_value = RunnableLambda(
            generar_con_fuente_no_valida
        )

        with self.assertRaisesRegex(ValueError, "no se recuperaron"):
            generar_documento_tecnico(
                "# PRD",
                "- Python y PostgreSQL",
                f"[Fuente: {FUENTE} | Fragmento: 0]\nTexto técnico.",
                [FUENTE],
                modelo,
            )

    def test_cadena_estructurada_acepta_fuente_recuperada(self) -> None:
        esperado = crear_documento_tecnico()
        modelo = Mock()

        def devolver_documento(entrada):
            self.assertIsNotNone(entrada)
            return esperado

        modelo.with_structured_output.return_value = RunnableLambda(
            devolver_documento
        )

        resultado = generar_documento_tecnico(
            "# PRD",
            "- Python y PostgreSQL",
            f"[Fuente: {FUENTE} | Fragmento: 0]\nTexto técnico.",
            [FUENTE],
            modelo,
        )

        self.assertEqual(resultado, esperado)
        modelo.with_structured_output.assert_called_once_with(
            DocumentoTecnico, include_raw=True
        )

    def test_exporta_secciones_tecnicas_y_fuentes_a_markdown(self) -> None:
        markdown = documento_tecnico_a_markdown(crear_documento_tecnico())

        self.assertIn("# Documento técnico", markdown)
        self.assertIn("## Tecnologías seleccionadas", markdown)
        self.assertIn("### PostgreSQL", markdown)
        self.assertIn("## Organización e integración", markdown)
        self.assertIn(f"- **{FUENTE}:**", markdown)
        self.assertIn("## Decisiones pendientes", markdown)

    def test_generacion_rag_y_conservacion_de_version_ante_error(self) -> None:
        fuente_recuperada = Document(
            page_content="PostgreSQL es una base de datos relacional.",
            metadata={"source": FUENTE, "chunk_index": 0},
        )
        prd = crear_prd()
        documento_anterior = crear_documento_tecnico()
        documento_nuevo = crear_documento_tecnico()
        with self.assertRaises(ValidationError) as contexto:
            DocumentoTecnico.model_validate({})

        recuperar = Mock(return_value=[fuente_recuperada])
        generar = Mock(side_effect=[contexto.exception, documento_nuevo])
        ruta_app = Path(__file__).resolve().parents[1] / "app.py"

        with (
            patch("rag.recuperar_documentos", recuperar),
            patch("cadenas.generar_documento_tecnico", generar),
            patch(
                "indexador.asegurar_indice",
                side_effect=[RuntimeError("test-key-not-real"), False, False],
            ) as asegurar,
        ):
            app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
            app.session_state["api_key"] = "test-key-not-real"
            app.session_state["fase"] = "tecnico"
            app.session_state["prd"] = prd
            app.session_state["prd_markdown"] = "# PRD\n"
            app.session_state["preferencias_tecnicas"] = [
                "Backend con Python y PostgreSQL"
            ]
            app.session_state["documento_tecnico"] = documento_anterior
            app.session_state["documento_tecnico_markdown"] = "# Documento anterior\n"
            app.session_state["documento_tecnico_pendiente"] = True
            app.session_state["fuentes_recuperadas"] = [
                {
                    "source": "fuente-anterior.md",
                    "chunk_index": 1,
                    "contenido": "Fuente anterior",
                }
            ]
            app.run(timeout=120)

            boton = next(
                elemento
                for elemento in app.button
                if elemento.label == "Generar documento técnico"
            )
            self.assertFalse(boton.disabled)
            with self.assertLogs("speclab", level="ERROR") as registro:
                boton.click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertIn("RuntimeError", app.session_state["error"])
            self.assertIn("preparación del índice", app.session_state["error"])
            self.assertNotIn("test-key-not-real", app.session_state["error"])
            self.assertNotIn("test-key-not-real", "\n".join(registro.output))
            self.assertEqual(app.session_state["documento_tecnico"], documento_anterior)
            recuperar.assert_not_called()

            boton = next(
                elemento
                for elemento in app.button
                if elemento.label == "Generar documento técnico"
            )
            with self.assertLogs("speclab", level="ERROR"):
                boton.click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(app.session_state["documento_tecnico"], documento_anterior)
            self.assertEqual(
                app.session_state["documento_tecnico_markdown"],
                "# Documento anterior\n",
            )
            self.assertTrue(app.session_state["documento_tecnico_pendiente"])
            self.assertEqual(
                app.session_state["fuentes_recuperadas"][0]["source"],
                "fuente-anterior.md",
            )
            self.assertIn("ValidationError", app.session_state["error"])
            self.assertEqual(recuperar.call_count, 1)

            boton = next(
                elemento
                for elemento in app.button
                if elemento.label == "Generar documento técnico"
            )
            boton.click().run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(app.session_state["documento_tecnico"], documento_nuevo)
            self.assertFalse(app.session_state["documento_tecnico_pendiente"])
            self.assertIn("### PostgreSQL", app.session_state["documento_tecnico_markdown"])
            self.assertIn(
                "Descargar documento técnico (.md)",
                {boton.label for boton in app.get("download_button")},
            )
            self.assertEqual(
                app.session_state["fuentes_recuperadas"][0]["source"],
                FUENTE,
            )
            self.assertEqual(recuperar.call_count, 2)
            self.assertEqual(asegurar.call_count, 3)
            self.assertEqual(recuperar.call_args.args[1], "test-key-not-real")
            self.assertEqual(recuperar.call_args.args[2], 3)
            self.assertIn(
                "Python y PostgreSQL",
                generar.call_args.args[1],
            )
            self.assertIn(
                f"[Fuente: {FUENTE} | Fragmento: 0]",
                generar.call_args.args[2],
            )
            self.assertEqual(generar.call_args.args[3], [FUENTE])

    def test_nueva_preferencia_marca_version_tecnica_como_pendiente(self) -> None:
        documento_anterior = crear_documento_tecnico()
        ruta_app = Path(__file__).resolve().parents[1] / "app.py"
        recuperar = Mock()

        with (
            patch(
                "cadenas.responder_conversacion",
                return_value="¿Hay alguna tecnología que debamos evitar?",
            ),
            patch("rag.recuperar_documentos", recuperar),
        ):
            app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
            app.session_state["api_key"] = "test-key-not-real"
            app.session_state["fase"] = "tecnico"
            app.session_state["prd"] = crear_prd()
            app.session_state["prd_markdown"] = "# PRD\n"
            app.session_state["preferencias_tecnicas"] = [
                "Backend con Python y PostgreSQL"
            ]
            app.session_state["documento_tecnico"] = documento_anterior
            app.session_state["documento_tecnico_markdown"] = "# Documento anterior\n"
            app.run(timeout=120)
            app.chat_input[0].set_value(
                "No queremos utilizar MongoDB."
            ).run(timeout=120)

        self.assertFalse(app.exception, app.exception)
        self.assertTrue(app.session_state["documento_tecnico_pendiente"])
        self.assertEqual(
            app.session_state["documento_tecnico_markdown"],
            "# Documento anterior\n",
        )
        self.assertEqual(
            app.session_state["preferencias_tecnicas"][-1],
            "No queremos utilizar MongoDB.",
        )
        recuperar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
