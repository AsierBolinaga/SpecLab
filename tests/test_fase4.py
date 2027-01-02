"""Regresiones de las tareas por historia; no usan servicios externos."""

import unittest
from io import BytesIO
from unittest.mock import Mock, patch
from zipfile import ZipFile

import httpx
from langchain_core.documents import Document
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from streamlit.testing.v1 import AppTest

from cadenas import RespuestaGeminiVaciaError, generar_tareas, responder_conversacion
from esquemas import BorradorTareas, ListaTareas
from exportadores import nombre_archivo_tareas, tareas_a_markdown
from persistencia import (
    ErrorCarga, cargar_proyecto, cargar_proyecto_zip, exportar_plan, exportar_proyecto_zip,
    exportar_tareas,
)
from test_fase1 import PROYECTO, RUTA_APP, archivos, boton, prd_ejemplo, tecnico_ejemplo
from test_fase2 import especificacion
from test_fase3 import archivos_historia, fragmentos, plan
from validacion import ErrorDocumento, validar_tareas


def lista(historia=None, cambios=()):
    """Una tarea por fase del plan de ejemplo; `cambios` modifica tareas concretas."""
    historia = historia or prd_ejemplo().historias_usuario[0]
    tareas = [
        dict(identificador="T001", fase=1, descripcion="Crear la vista del contador.",
             requisitos=["RF-001"], depende_de=[],
             verificacion="La vista muestra un valor de prueba."),
        dict(identificador="T002", fase=2, descripcion="Recibir el contador.",
             requisitos=["RF-001"], depende_de=["T001"],
             verificacion="El valor recibido se muestra."),
        dict(identificador="T003", fase=3, descripcion="Probar la desconexión.",
             requisitos=["RF-001"], depende_de=["T002"],
             verificacion="Al desconectar aparece un aviso."),
    ]
    for indice, campos in cambios:
        tareas[indice].update(campos)
    return ListaTareas(historia=historia, fases=plan(historia).fases,
                       tareas=tareas, supuestos_pendientes=[])


def archivos_tareas():
    spec, texto_spec, texto_plan = archivos_historia()
    tareas = exportar_tareas(
        lista(), PROYECTO, prd_ejemplo(), tecnico_ejemplo(), spec, plan(),
        [{"rol": "user", "contenido": "Detalle fino"}],
    )
    return texto_spec, texto_plan, tareas


class ModeloTareasTests(unittest.TestCase):
    def test_cadenas_usan_especificacion_plan_y_entrevista(self):
        modelo = Mock()
        llamadas = []

        def responder(entrada):
            llamadas.append("\n".join(str(m.content) for m in entrada.to_messages()))
            return BorradorTareas(**lista().model_dump(exclude={"historia", "fases"}))

        modelo.with_structured_output.return_value = RunnableLambda(responder)
        generadas = generar_tareas(
            especificacion(), "ESPEC", plan(), "PLAN", "TECNICO",
            [HumanMessage(content="Ya existe la API")], modelo,
        )
        self.assertEqual(generadas.historia, especificacion().historia)
        self.assertEqual(generadas.fases, plan().fases)
        for dato in ("ESPEC", "PLAN", "TECNICO", "Ya existe la API"):
            self.assertIn(dato, llamadas[0])
        entrevista = RunnableLambda(lambda entrada: AIMessage(
            content="\n".join(str(m.content) for m in entrada.to_messages())
        ))
        respuesta = responder_conversacion(
            "Detalle fino", [], "tareas", entrevista,
            especificacion_markdown="ESPEC", plan_markdown="PLAN",
        )
        self.assertIn("ESPEC", respuesta)
        self.assertIn("PLAN", respuesta)
        with self.assertRaisesRegex(ValueError, "plan"):
            responder_conversacion("x", [], "tareas", entrevista, especificacion_markdown="ESPEC")

    def test_corrige_con_los_errores_y_desiste_tras_dos_intentos(self):
        def borrador(*cambios):
            return BorradorTareas(
                **lista(cambios=cambios).model_dump(exclude={"historia", "fases"})
            )

        invalido = borrador((0, {"requisitos": ["RF-999"]}))
        respuestas, llamadas = [], []

        def responder(entrada):
            llamadas.append(entrada.to_messages())
            respuesta = respuestas.pop(0)
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta

        modelo = Mock()
        modelo.with_structured_output.return_value = RunnableLambda(responder)

        def generar(al_corregir=None):
            return generar_tareas(
                especificacion(), "ESPEC", plan(), "PLAN", "TECNICO", [], modelo,
                al_corregir=al_corregir,
            )

        corregidos = []
        respuestas[:] = [invalido, borrador()]
        self.assertEqual(generar(corregidos.append), lista())
        self.assertEqual(len(corregidos), 1)
        correccion = llamadas[-1][-1].content
        self.assertIn("RF-999", correccion)
        self.assertIn("Crear la vista del contador.", correccion)

        llamadas.clear()
        respuestas[:] = [None, invalido, invalido]
        with self.assertRaisesRegex(ErrorDocumento, "RF-999"):
            generar()
        self.assertEqual(len(llamadas), 3)

        llamadas.clear()
        respuestas[:] = [RuntimeError("proveedor")]
        with self.assertRaisesRegex(RuntimeError, "proveedor"):
            generar()
        self.assertEqual(len(llamadas), 1)

    def test_respuesta_vacia_o_bloqueada_no_inicia_autocorrecciones(self):
        respuestas = (
            AIMessage(content=""),
            AIMessage(
                content="",
                response_metadata={
                    "prompt_feedback": {"block_reason": "SAFETY"},
                },
            ),
        )
        for respuesta in respuestas:
            with self.subTest(metadatos=respuesta.response_metadata):
                modelo = Mock()
                llamadas = []

                def responder(entrada):
                    llamadas.append(entrada)
                    return {
                        "raw": respuesta,
                        "parsed": None,
                        "parsing_error": OutputParserException("No se pudo analizar."),
                    }

                modelo.with_structured_output.return_value = RunnableLambda(responder)
                with self.assertRaisesRegex(RespuestaGeminiVaciaError, "vacía o bloqueada"):
                    generar_tareas(
                        especificacion(), "ESPEC", plan(), "PLAN", "TECNICO", [], modelo,
                    )
                self.assertEqual(len(llamadas), 1)

    def test_acepta_tareas_trazables_y_las_exporta_como_la_plantilla(self):
        tareas = lista()
        validar_tareas(tareas, especificacion(), plan())
        markdown = tareas_a_markdown(tareas)
        self.assertEqual(nombre_archivo_tareas(tareas.historia),
                         "001_visualizar_el_contador_tasks.md")
        for fragmento in (
            "# Tareas · HU-01 · Visualizar el contador",
            "[Especificación](001_visualizar_el_contador_spec.md) · "
            "[Plan](001_visualizar_el_contador_plan.md)",
            "## Fase 2 · Implementar recepción\n\n"
            "- [ ] T002 [HU-01] Recibir el contador.\n"
            "  - Requisitos: RF-001\n"
            "  - Depende de: T001\n"
            "  - Verificación: El valor recibido se muestra.",
            "## Supuestos y cuestiones pendientes\n\n- Ninguno indicado.",
        ):
            self.assertIn(fragmento, markdown)
        self.assertIn("  - Depende de: ninguna", markdown)

    def test_rechaza_tareas_sin_trazabilidad_o_desordenadas(self):
        casos = {
            "se esperaba T002": [(1, {"identificador": "T2"})],
            "verificacion está vacío": [(0, {"verificacion": " "})],
            "no indica los requisitos": [(2, {"requisitos": []})],
            "requisitos inexistentes: RF-999": [(0, {"requisitos": ["RF-001", "RF-999"]})],
            "no son anteriores: T002": [(1, {"depende_de": ["T002"]})],
            "no son anteriores: T003": [(0, {"depende_de": ["T003"]})],
            "fuera del orden": [(1, {"fase": 3}), (2, {"fase": 2})],
            "ninguna fase del plan": [(2, {"fase": 4})],
            "fases del plan sin tareas: 3": [(2, {"fase": 2})],
        }
        for patron, cambios in casos.items():
            with self.subTest(patron=patron), self.assertRaisesRegex(ErrorDocumento, patron):
                validar_tareas(lista(cambios=cambios), especificacion(), plan())
        dos_requisitos = especificacion().model_copy(update={"requisitos_funcionales": [
            *especificacion().requisitos_funcionales,
            especificacion().requisitos_funcionales[0].model_copy(
                update={"identificador": "RF-002", "descripcion": "Avisar de la desconexión."}
            ),
        ]})
        with self.assertRaisesRegex(ErrorDocumento, "requisitos sin tareas: RF-002"):
            validar_tareas(lista(), dos_requisitos, plan())
        with self.assertRaisesRegex(ErrorDocumento, "fases de las tareas"):
            validar_tareas(lista(), especificacion(), plan().model_copy(update={"fases": ["Otra"]}))
        with self.assertRaisesRegex(ErrorDocumento, "RF-999.*T002.verificacion"):
            validar_tareas(
                lista(cambios=[(0, {"requisitos": ["RF-999"]}), (1, {"verificacion": ""})]),
                especificacion(), plan(),
            )


class PersistenciaTareasTests(unittest.TestCase):
    def test_ida_y_vuelta_por_markdown_y_zip(self):
        spec, plan_texto, tareas = archivos_tareas()
        importado = cargar_proyecto(*archivos(), [spec], [plan_texto], [tareas])
        self.assertEqual(importado.tareas["HU-01"].documento, lista())
        self.assertEqual(importado.tareas["HU-01"].mensajes[0]["contenido"], "Detalle fino")
        paquete = exportar_proyecto_zip(
            *archivos(), {"HU-01": spec}, planes={"HU-01": plan_texto}, tareas={"HU-01": tareas},
        )
        with ZipFile(BytesIO(paquete)) as contenido:
            self.assertIn("001_visualizar_el_contador_tasks.md", contenido.namelist())
        self.assertEqual(cargar_proyecto_zip(paquete).tareas["HU-01"].documento, lista())

    def test_rechaza_tareas_incompatibles_sin_cargar_nada(self):
        spec, plan_texto, tareas = archivos_tareas()
        especificacion_historia = especificacion()
        otro_plan = exportar_plan(
            plan().model_copy(update={"resumen": "Otro resumen."}), PROYECTO, prd_ejemplo(),
            tecnico_ejemplo(), especificacion_historia, [], fragmentos(),
        )
        inventadas = exportar_tareas(
            lista(cambios=[(0, {"requisitos": ["RF-999"]})]), PROYECTO, prd_ejemplo(),
            tecnico_ejemplo(), especificacion_historia, plan(), [],
        )
        casos = {
            "necesita la especificación y el plan": ([spec], [], [tareas]),
            "otra revisión del plan": ([spec], [otro_plan], [tareas]),
            "parece editado": ([spec], [plan_texto],
                               [tareas.replace("Recibir el contador.", "Editado.", 1)]),
            "requisitos inexistentes: RF-999": ([spec], [plan_texto], [inventadas]),
            "varias listas de tareas": ([spec], [plan_texto], [tareas, tareas]),
        }
        for patron, (specs, planes, listas) in casos.items():
            with self.subTest(patron=patron), self.assertRaisesRegex(ErrorCarga, patron):
                cargar_proyecto(*archivos(), specs, planes, listas)
        with self.assertRaisesRegex(ErrorCarga, "HU-01: Tareas 1: se generó con otra revisión del plan"):
            exportar_proyecto_zip(
                *archivos(), {"HU-01": spec}, planes={"HU-01": otro_plan}, tareas={"HU-01": tareas},
            )


class SesionTareasTests(unittest.TestCase):
    def cargar_con_plan(self, tareas=None):
        _, spec, plan_texto = archivos_historia()
        prd, tecnico = archivos()
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.file_uploader(key="subida_prd").set_value(("prd.md", prd.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_tecnico").set_value(
            ("tecnico.md", tecnico.encode(), "text/markdown")
        ).run()
        app.file_uploader(key="subida_especificacion").set_value(
            [("spec.md", spec.encode(), "text/markdown")]
        ).run()
        app.file_uploader(key="subida_plan").set_value(
            [("plan.md", plan_texto.encode(), "text/markdown")]
        ).run()
        if tareas:
            app.file_uploader(key="subida_tareas").set_value(
                [("tasks.md", tareas.encode(), "text/markdown")]
            ).run()
        boton(app, "Cargar proyecto").click().run()
        app.session_state["api_key"] = "test-key-not-real"
        app.text_input(key="nombre_proyecto_entrada").set_value("Proyecto").run()
        return app

    def regenerar_plan_cambiado(self, app):
        boton(app, "Volver al plan").click().run()
        fuente = Document(page_content="Web", metadata={"source": "web-bluetooth.md", "chunk_index": 2})
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("cadenas.extraer_decisiones_plan", return_value=[]),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_plan",
                  return_value=plan().model_copy(update={"resumen": "Plan revisado."})),
        ):
            boton(app, "Generar plan").click().run()

    def test_entrevista_generacion_descarga_y_recarga(self):
        app = self.cargar_con_plan()
        boton(app, "Preparar tareas").click().run()
        self.assertEqual(app.session_state["fase"], "tareas")
        self.assertTrue(boton(app, "Generar tareas").disabled)
        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            app.chat_input[0].set_value("No hay nada implementado").run()
        self.assertEqual(responder.call_args.args[2], "tareas")
        self.assertIn("RF-001", responder.call_args.kwargs["especificacion_markdown"])
        self.assertIn("Implementar recepción", responder.call_args.kwargs["plan_markdown"])
        def generar_con_correccion(*_args, al_corregir, **_kwargs):
            al_corregir(ErrorDocumento("T002 inválida"))
            return lista()

        with patch("cadenas.generar_tareas", side_effect=generar_con_correccion) as generar:
            boton(app, "Generar tareas").click().run()
        self.assertIn("Correcciones automáticas: 1", app.session_state["mensaje_exito"])
        self.assertIn("No hay nada implementado", [m.content for m in generar.call_args.args[5]])
        datos = app.session_state["tareas"]["HU-01"]
        self.assertIn("- [ ] T001 [HU-01]", datos["markdown"])
        etiquetas = [b.label for b in app.get("download_button")]
        self.assertIn("Descargar tareas (.md)", etiquetas)
        self.assertIn("Descargar toda la documentación (.zip)", etiquetas)
        paquete = exportar_proyecto_zip(
            app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"],
            {"HU-01": app.session_state["especificaciones"]["HU-01"]["archivo"]},
            planes={"HU-01": app.session_state["planes"]["HU-01"]["archivo"]},
            tareas={"HU-01": datos["archivo"]},
        )
        otro = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        otro.radio[0].set_value("ZIP").run()
        otro.file_uploader(key="subida_zip").set_value(
            ("proyecto.zip", paquete, "application/zip")
        ).run()
        boton(otro, "Cargar proyecto").click().run()
        self.assertEqual(otro.session_state["tareas"]["HU-01"]["archivo"], datos["archivo"])
        self.assertTrue(any(
            m["fase"] == "tareas" and m["contenido"] == "No hay nada implementado"
            for m in otro.session_state["mensajes"]
        ))
        self.assertFalse(app.exception, app.exception)
        self.assertFalse(otro.exception, otro.exception)

    def test_resultado_invalido_no_sustituye_y_cambiar_el_plan_invalida(self):
        app = self.cargar_con_plan(archivos_tareas()[2])
        boton(app, "Preparar tareas").click().run()
        original = app.session_state["tareas"]["HU-01"]["archivo"]
        invalidas = lista(cambios=[(0, {"requisitos": ["RF-999"]})])
        with patch("cadenas.generar_tareas", return_value=invalidas):
            with self.assertLogs("speclab", level="ERROR"):
                boton(app, "Generar tareas").click().run()
        self.assertIn("RF-999", app.session_state["error"])
        self.assertEqual(app.session_state["tareas"]["HU-01"]["archivo"], original)
        self.regenerar_plan_cambiado(app)
        self.assertTrue(any("tareas tienen cambios pendientes" in w.value for w in app.warning))
        self.assertTrue(any("ZIP" in w.value and "otra revisión del plan" in w.value
                            for w in app.warning))
        self.assertFalse(boton(app, "Preparar tareas").disabled)
        self.assertFalse(app.exception, app.exception)

    def test_mensaje_fallido_bloquea_y_pide_confirmar_si_cambia_el_plan(self):
        app = self.cargar_con_plan()
        boton(app, "Preparar tareas").click().run()
        pregunta = app.session_state["mensajes"][-1]["contenido"]
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("La primera").run()
        self.assertTrue(boton(app, "Generar tareas").disabled)
        self.regenerar_plan_cambiado(app)
        boton(app, "Preparar tareas").click().run()
        self.assertTrue(boton(app, "Reintentar mensaje").disabled)
        app.checkbox(key="confirmar_reintento_tareas_HU-01").check().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            boton(app, "Reintentar mensaje").click().run()
        self.assertEqual(responder.call_args.args[1][-1].content, pregunta)
        self.assertFalse(boton(app, "Generar tareas").disabled)
        self.assertFalse(app.exception, app.exception)

    def test_error_de_red_en_entrevista_marca_mensaje_fallido(self):
        for error in (httpx.ReadTimeout("timeout"), httpx.ConnectError("sin conexión")):
            with self.subTest(error=type(error).__name__):
                app = self.cargar_con_plan()
                boton(app, "Preparar tareas").click().run()
                with patch("cadenas.responder_conversacion", side_effect=error):
                    with self.assertLogs("speclab", level="ERROR"):
                        app.chat_input[0].set_value("Continuar").run()
                mensaje = app.session_state["mensajes"][-1]
                self.assertTrue(mensaje["fallido"])
                self.assertTrue(mensaje["pendiente_reenvio"])
                self.assertTrue(boton(app, "Generar tareas").disabled)
                self.assertTrue(any(b.label == "Reintentar mensaje" for b in app.button))
                self.assertFalse(app.exception, app.exception)

    def test_error_de_red_en_generacion_conserva_tareas_vigentes(self):
        errores = (
            httpx.ConnectError("sin conexión"),
            RespuestaGeminiVaciaError("Gemini devolvió una respuesta vacía o bloqueada."),
        )
        for error in errores:
            with self.subTest(error=type(error).__name__):
                app = self.cargar_con_plan(archivos_tareas()[2])
                boton(app, "Preparar tareas").click().run()
                original = app.session_state["tareas"]["HU-01"]["archivo"]
                with patch("cadenas.generar_tareas", side_effect=error):
                    with self.assertLogs("speclab", level="ERROR"):
                        boton(app, "Generar tareas").click().run()
                self.assertEqual(
                    app.session_state["tareas"]["HU-01"]["archivo"], original
                )
                self.assertIn(
                    "respuesta vacía o bloqueada"
                    if isinstance(error, RespuestaGeminiVaciaError)
                    else "ConnectError",
                    app.session_state["error"],
                )
                self.assertFalse(app.exception, app.exception)

    def test_fallo_en_plan_o_tareas_no_bloquea_la_revision_de_la_especificacion(self):
        spec = especificacion()
        modificada = spec.model_copy(update={"requisitos_funcionales": [
            spec.requisitos_funcionales[0].model_copy(
                update={"descripcion": "Mostrar el contador en 5 segundos."}
            ),
        ]})
        for fase, preparar in (("tareas", "Preparar tareas"), ("plan", "Preparar plan")):
            with self.subTest(fase=fase):
                app = self.cargar_con_plan()
                boton(app, preparar).click().run()
                with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
                    with self.assertLogs("speclab", level="ERROR"):
                        app.chat_input[0].set_value("La primera").run()
                boton(app, "Preparar especificación").click().run()
                with patch("cadenas.responder_conversacion", return_value="Entendido"):
                    app.chat_input[0].set_value("Añadir el plazo").run()
                with patch("cadenas.generar_especificacion", return_value=modificada):
                    boton(app, "Generar especificación").click().run()
                self.assertFalse(boton(app, "Aceptar cambios de requisitos").disabled)
                boton(app, "Aceptar cambios de requisitos").click().run()
                self.assertFalse(boton(app, "Preparar plan").disabled)
                if fase == "plan":
                    boton(app, "Preparar plan").click().run()
                    self.assertTrue(boton(app, "Reintentar mensaje").disabled)
                self.assertFalse(app.exception, app.exception)

    def test_historia_eliminada_archiva_sus_tareas(self):
        app = self.cargar_con_plan(archivos_tareas()[2])
        archivo = app.session_state["tareas"]["HU-01"]["archivo"]
        boton(app, "Volver a definición técnica").click().run()
        boton(app, "Modificar PRD").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Eliminar HU-01").run()
        nuevo = prd_ejemplo().model_copy(deep=True)
        nuevo.historias_usuario = [nuevo.historias_usuario[1]]
        with patch("cadenas.generar_prd", return_value=nuevo):
            boton(app, "Generar PRD").click().run()
        self.assertNotIn("HU-01", app.session_state["tareas"])
        self.assertEqual(app.session_state["tareas_archivadas"]["HU-01"]["archivo"], archivo)
        self.assertIn("Descargar tareas archivadas de HU-01 (.md)",
                      [b.label for b in app.get("download_button")])
        self.assertFalse(app.exception, app.exception)


if __name__ == "__main__":
    unittest.main()
