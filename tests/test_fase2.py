import logging
import unittest
from unittest.mock import Mock, patch

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from streamlit.testing.v1 import AppTest

from cadenas import generar_especificacion, responder_conversacion
from esquemas import BorradorEspecificacion, Especificacion
from exportadores import nombre_archivo_especificacion
from persistencia import ErrorCarga, cargar_proyecto, exportar_especificacion
from test_fase1 import (
    PROYECTO, RUTA_APP, archivos, boton, prd_ejemplo, subidas, tecnico_ejemplo,
)
from validacion import ErrorDocumento, validar_especificacion

logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(
    lambda registro: "missing ScriptRunContext" not in registro.getMessage()
)


def borrador():
    return BorradorEspecificacion(
        alcance="Mostrar el contador acordado.",
        fuera_de_alcance=["Editar el contador."],
        escenarios_principales=["El público abre el panel y ve el contador."],
        escenarios_alternativos=[],
        requisitos_funcionales=[dict(identificador="RF-001", descripcion="Mostrar el contador.")],
        criterios_aceptacion=[dict(
            dado="un contador disponible", cuando="se abre el panel",
            entonces="se muestra el contador",
        )],
        casos_limite=["Si no hay conexión, informar al público."],
        supuestos_pendientes=["Confirmar el tiempo de actualización."],
    )


def especificacion(historia=None):
    return Especificacion(
        historia=historia or prd_ejemplo().historias_usuario[0],
        **borrador().model_dump(),
    )


def cargar_app():
    app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
    with subidas(*archivos()):
        app.run()
        boton(app, "Cargar proyecto").click().run()
    app.session_state["api_key"] = "test-key-not-real"
    app.run()
    return app


class EspecificacionTests(unittest.TestCase):
    def test_cadena_conserva_historia_y_contexto_y_valida_requisitos(self):
        llamadas = []

        def generar(entrada):
            llamadas.append(entrada.to_messages())
            return borrador()

        llm = Mock()
        llm.with_structured_output.return_value = RunnableLambda(generar)
        historia = prd_ejemplo().historias_usuario[0]
        resultado = generar_especificacion(
            "PRD DE PRUEBA", "TÉCNICO DE PRUEBA", historia,
            [HumanMessage(content="Aclaración de la historia")], llm,
            anterior="VERSIÓN ANTERIOR",
        )
        self.assertEqual(resultado.historia, historia)
        llm.with_structured_output.assert_called_once_with(BorradorEspecificacion)
        contexto = "\n".join(str(m.content) for m in llamadas[0])
        for texto in ("PRD DE PRUEBA", "TÉCNICO DE PRUEBA",
                      historia.enunciado, "Aclaración de la historia", "VERSIÓN ANTERIOR"):
            self.assertIn(texto, contexto)

        resultado.requisitos_funcionales.append(resultado.requisitos_funcionales[0])
        with self.assertRaisesRegex(ErrorDocumento, "duplicado"):
            validar_especificacion(resultado, historia)
        self.assertEqual(nombre_archivo_especificacion(historia),
                         "001_visualizar_el_contador_spec.md")

    def test_entrevista_no_usa_prompt_tecnico_ni_otra_historia(self):
        llm = RunnableLambda(lambda entrada: AIMessage(content="Pregunta concreta"))
        historia = prd_ejemplo().historias_usuario[0]
        resultado = responder_conversacion(
            "Mi respuesta", [AIMessage(content="Pregunta previa")],
            "especificacion", llm, prd_markdown="PRD",
            tecnico_markdown="TÉCNICO", historia=historia,
        )
        self.assertEqual(resultado, "Pregunta concreta")
        with self.assertRaisesRegex(ValueError, "historia"):
            responder_conversacion("x", [], "especificacion", llm)

    def test_persistencia_valida_proyecto_revision_historia_y_texto(self):
        prd = prd_ejemplo()
        tecnico = tecnico_ejemplo()
        mensajes = [
            {"rol": "assistant", "contenido": "¿Cuándo avisar?"},
            {"rol": "user", "contenido": "En 10 segundos <br> -->"},
        ]
        archivo = exportar_especificacion(especificacion(), PROYECTO, prd, tecnico, mensajes)
        texto_prd, texto_tecnico = archivos()
        cargado = cargar_proyecto(texto_prd, texto_tecnico, [archivo])
        self.assertEqual(cargado.especificaciones["HU-01"].documento, especificacion())
        self.assertEqual(cargado.especificaciones["HU-01"].mensajes, mensajes)

        otros = archivos(prd_ejemplo("3 segundos"))
        otro_tecnico = tecnico.model_copy(update={"contexto_restricciones": "Otro contexto."})
        archivo_tecnico_distinto = exportar_especificacion(
            especificacion(), PROYECTO, prd, otro_tecnico, mensajes,
        )
        archivo_otro_proyecto = exportar_especificacion(
            especificacion(), "otro-proyecto", prd, tecnico, mensajes,
        )
        historia_modificada = especificacion().model_copy(deep=True)
        historia_modificada.historia.titulo = "Otra historia"
        archivo_otra_historia = exportar_especificacion(
            historia_modificada, PROYECTO, prd, tecnico, mensajes,
        )
        casos = [
            (texto_prd, None, archivo, "documento técnico"),
            (texto_prd, texto_tecnico, archivo_otro_proyecto, "otro proyecto"),
            (otros[0], otros[1], archivo, "otra revisión del PRD"),
            (texto_prd, texto_tecnico, archivo_tecnico_distinto, "otra revisión del documento técnico"),
            (texto_prd, texto_tecnico, archivo_otra_historia, "historia"),
            (texto_prd, texto_tecnico, archivo.replace("Mostrar el contador acordado.", "Editado.", 1), "parece editado"),
        ]
        for prd_texto, tecnico_texto, spec_texto, motivo in casos:
            with self.subTest(motivo=motivo), self.assertRaisesRegex(ErrorCarga, motivo):
                cargar_proyecto(prd_texto, tecnico_texto, [spec_texto])

    def test_varias_especificaciones_y_duplicados(self):
        prd = prd_ejemplo()
        tecnico = tecnico_ejemplo()
        primero = exportar_especificacion(
            especificacion(prd.historias_usuario[0]), PROYECTO, prd, tecnico,
            [{"rol": "user", "contenido": "Respuesta HU-01"}],
        )
        segundo = exportar_especificacion(
            especificacion(prd.historias_usuario[1]), PROYECTO, prd, tecnico,
            [{"rol": "user", "contenido": "Respuesta HU-03"}],
        )
        prd_texto, tecnico_texto = archivos()
        cargado = cargar_proyecto(prd_texto, tecnico_texto, [primero, segundo])
        self.assertEqual(list(cargado.especificaciones), ["HU-01", "HU-03"])
        self.assertEqual(cargado.especificaciones["HU-01"].mensajes[0]["contenido"],
                         "Respuesta HU-01")
        self.assertEqual(cargado.especificaciones["HU-03"].mensajes[0]["contenido"],
                         "Respuesta HU-03")
        with self.assertRaisesRegex(ErrorCarga, "Especificación 2:.*HU-01"):
            cargar_proyecto(prd_texto, tecnico_texto, [primero, primero])
        with self.assertRaisesRegex(ErrorCarga, "Especificación 2:.*parece editado"):
            cargar_proyecto(
                prd_texto, tecnico_texto,
                [primero, segundo.replace("Mostrar el contador acordado.", "Editado.", 1)],
            )
        with self.assertRaisesRegex(ErrorCarga, "documento técnico"):
            cargar_proyecto(prd_texto, None, [primero, segundo])


class SesionEspecificacionTests(unittest.TestCase):
    def test_seleccionar_historia_inicia_entrevista_con_su_contexto(self):
        app = cargar_app()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()

        with patch("cadenas.responder_conversacion", return_value="Pregunta de alcance") as responder:
            app.chat_input[0].set_value("Vamos con la historia seleccionada").run()

        self.assertFalse(app.exception, app.exception)
        self.assertEqual(app.session_state["fase"], "especificacion")
        self.assertEqual(app.session_state["historia_activa"], "HU-01")
        self.assertEqual(responder.call_args.args[2], "especificacion")
        self.assertEqual(responder.call_args.kwargs["historia"].identificador, "HU-01")
        self.assertFalse(app.session_state["documento_tecnico_pendiente"])
        self.assertEqual(app.selectbox(key="historia_seleccionada").value, "HU-01")
        self.assertNotIn("Vamos con la historia seleccionada",
                         app.session_state["preferencias_tecnicas"])
        boton(app, "Volver a definición técnica").click().run()
        self.assertEqual(app.session_state["fase"], "tecnico")
        boton(app, "Preparar especificación").click().run()
        self.assertEqual(app.session_state["historia_activa"], "HU-01")
        self.assertTrue(any(m.value == "Vamos con la historia seleccionada" for m in app.markdown))
        app.selectbox(key="historia_seleccionada").set_value(None).run()
        self.assertEqual(app.session_state["fase"], "tecnico")
        self.assertIsNone(app.session_state["historia_activa"])
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertTrue(any(m.value == "Vamos con la historia seleccionada" for m in app.markdown))

    def test_flujo_por_historia_fallo_y_recuperacion(self):
        app = cargar_app()
        self.assertTrue(boton(app, "Generar especificación").disabled)
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertEqual(app.session_state["fase"], "especificacion")
        self.assertTrue(boton(app, "Generar especificación").disabled)

        with patch("cadenas.responder_conversacion", return_value="Pregunta de seguimiento"):
            app.chat_input[0].set_value("Mostrar siempre el contador").run()
        self.assertFalse(boton(app, "Generar especificación").disabled)
        with patch("cadenas.generar_especificacion", return_value=especificacion()) as generar:
            boton(app, "Generar especificación").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(generar.call_args.args[2].identificador, "HU-01")
        archivo = app.session_state["especificaciones"]["HU-01"]["archivo"]
        self.assertIn("Descargar especificación (.md)",
                      [b.label for b in app.get("download_button")])

        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            app.chat_input[0].set_value("Cambiar el alcance").run()
        self.assertIn("RF-001", responder.call_args.kwargs["especificacion_anterior"])
        with (
            patch("cadenas.generar_especificacion",
                  side_effect=ErrorDocumento("fallo simulado")) as generar,
            self.assertLogs("speclab", level="ERROR"),
        ):
            boton(app, "Generar especificación").click().run()
        self.assertIn("RF-001", generar.call_args.kwargs["anterior"])
        self.assertIn("Se conserva la versión válida anterior", app.session_state["error"])
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["archivo"], archivo)
        self.assertTrue(app.session_state["especificaciones"]["HU-01"]["pendiente"])

        app.selectbox(key="historia_seleccionada").set_value("HU-03").run()
        self.assertEqual(app.session_state["fase"], "especificacion")
        self.assertEqual(app.session_state["historia_activa"], "HU-03")
        self.assertTrue(boton(app, "Generar especificación").disabled)
        with patch("cadenas.responder_conversacion", return_value="Pregunta de HU-03") as responder:
            app.chat_input[0].set_value("Avisar de desconexiones").run()
        historial = responder.call_args.args[1]
        self.assertFalse(any("Mostrar siempre" in str(m.content) for m in historial))
        self.assertEqual(responder.call_args.kwargs["historia"].identificador, "HU-03")
        with patch(
            "cadenas.generar_especificacion",
            return_value=especificacion(prd_ejemplo().historias_usuario[1]),
        ):
            boton(app, "Generar especificación").click().run()
        self.assertEqual(set(app.session_state["especificaciones"]), {"HU-01", "HU-03"})
        archivo_segundo = app.session_state["especificaciones"]["HU-03"]["archivo"]
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["archivo"], archivo)
        self.assertNotEqual(app.session_state["especificaciones"]["HU-01"]["archivo"],
                            archivo_segundo)
        self.assertTrue(any("Hay cambios pendientes" in aviso.value for aviso in app.warning))

        nuevo = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with subidas(*archivos(), especificacion=[archivo, archivo_segundo]):
            nuevo.run()
            boton(nuevo, "Cargar proyecto").click().run()
        self.assertFalse(nuevo.exception, nuevo.exception)
        self.assertEqual(nuevo.selectbox(key="historia_seleccionada").value, "HU-01")
        self.assertEqual(nuevo.session_state["fase"], "especificacion")
        self.assertEqual(nuevo.session_state["historia_activa"], "HU-01")
        self.assertTrue(any(m.value == "Mostrar siempre el contador" for m in nuevo.markdown))
        self.assertEqual(set(nuevo.session_state["especificaciones"]), {"HU-01", "HU-03"})
        self.assertEqual(nuevo.session_state["especificaciones"]["HU-01"]["archivo"], archivo)
        self.assertEqual(nuevo.session_state["especificaciones"]["HU-03"]["archivo"],
                         archivo_segundo)
        self.assertTrue(any(
            m.get("historia") == "HU-01" and m["contenido"] == "Mostrar siempre el contador"
            for m in nuevo.session_state["mensajes"]
        ))
        nuevo.selectbox(key="historia_seleccionada").set_value("HU-03").run()
        self.assertTrue(any(m.value == "Avisar de desconexiones" for m in nuevo.markdown))
        self.assertFalse(any(m.value == "Mostrar siempre el contador" for m in nuevo.markdown))
        previo = nuevo.session_state["proyecto_id"]
        with subidas(*archivos(), especificacion=[
            archivo,
            archivo_segundo.replace("Mostrar el contador acordado.", "Texto editado.", 1),
        ]):
            nuevo.run()
            nuevo.checkbox[0].check().run()
            boton(nuevo, "Cargar proyecto").click().run()
        self.assertIn("Especificación 2", nuevo.session_state["error"])
        self.assertIn("parece editado", nuevo.session_state["error"])
        self.assertEqual(nuevo.session_state["proyecto_id"], previo)
        self.assertEqual(nuevo.session_state["especificaciones"]["HU-01"]["archivo"], archivo)
        self.assertEqual(nuevo.session_state["especificaciones"]["HU-03"]["archivo"],
                         archivo_segundo)

        tecnico_nuevo = tecnico_ejemplo().model_copy(update={"contexto_restricciones": "Cambio"})
        nuevo.session_state["documento_tecnico"] = tecnico_nuevo
        nuevo.run()
        self.assertTrue(any("han cambiado los documentos" in aviso.value for aviso in nuevo.warning))
        nuevo.session_state["documento_tecnico_pendiente"] = True
        nuevo.run()
        self.assertIn("Descargar especificación (.md)",
                      [b.label for b in nuevo.get("download_button")])
        self.assertTrue(any("han cambiado los documentos" in aviso.value for aviso in nuevo.warning))


if __name__ == "__main__":
    unittest.main()
