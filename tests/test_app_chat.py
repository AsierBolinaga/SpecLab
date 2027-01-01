import logging
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import Mock, patch

from langchain_core.messages import AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleAuthenticationError
import streamlit as st
from streamlit.runtime.scriptrunner_utils.script_run_context import ScriptRunContext
from streamlit.testing.v1 import AppTest

# AppTest asigna session_state fuera de una ejecuci?n y Streamlit avisa en cada asignaci?n.
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(
    lambda registro: "missing ScriptRunContext" not in registro.getMessage()
)

class ConversacionAppTest(unittest.TestCase):
    def test_muestra_mensaje_antes_de_invocar_modelo(self) -> None:
        ruta_app = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
        app.session_state["api_key"] = "test-key-not-real"
        app.run(timeout=120)
        capturas = []
        rutas = {}
        indicador_visible = Event()
        encolar_original = ScriptRunContext.enqueue

        def encolar(contexto, evento):
            if evento.WhichOneof("type") == "delta":
                delta = evento.delta
                tipo = delta.WhichOneof("type")
                if tipo == "new_element":
                    elemento = delta.new_element
                    if elemento.WhichOneof("type") == "chat_input":
                        rutas["entrada"] = tuple(evento.metadata.delta_path)
                    elif elemento.WhichOneof("type") == "markdown" and elemento.markdown.body == "Mensaje de prueba":
                        rutas["mensaje"] = tuple(evento.metadata.delta_path)
                    elif elemento.WhichOneof("type") == "spinner":
                        rutas["indicador"] = tuple(evento.metadata.delta_path)
                        indicador_visible.set()
                elif tipo == "new_transient" and any(
                    elemento.WhichOneof("type") == "spinner"
                    for elemento in delta.new_transient.elements
                ):
                    rutas["indicador"] = tuple(evento.metadata.delta_path)
                    indicador_visible.set()
            return encolar_original(contexto, evento)

        with (
            patch.object(st, "chat_message", wraps=st.chat_message) as burbuja,
            patch.object(st, "markdown", wraps=st.markdown) as markdown,
            patch.object(ScriptRunContext, "enqueue", encolar),
        ):
            def responder(*args, **kwargs):
                indicador_visible.wait(5)
                capturas.append(
                    (list(burbuja.call_args_list), list(markdown.call_args_list), dict(rutas))
                )
                return AIMessage(content="Respuesta simulada")

            with patch.object(ChatGoogleGenerativeAI, "invoke", side_effect=responder):
                app.chat_input[0].set_value("Mensaje de prueba").run(timeout=120)

        self.assertFalse(app.exception, app.exception)
        self.assertEqual(len(capturas), 1)
        burbujas, textos, rutas_espera = capturas[0]
        self.assertEqual(burbujas[-1].args[0], "user")
        self.assertEqual(textos[-1].args[0], "Mensaje de prueba")
        self.assertIn("indicador", rutas_espera)
        self.assertLess(rutas_espera["mensaje"], rutas_espera["indicador"])
        self.assertLess(rutas_espera["indicador"], rutas_espera["entrada"])
        self.assertEqual(
            [m["contenido"] for m in app.session_state["mensajes"][-2:]],
            ["Mensaje de prueba", "Respuesta simulada"],
        )
        self.assertEqual(
            sum(m["contenido"] == "Mensaje de prueba" for m in app.session_state["mensajes"]),
            1,
        )

    def test_historial_respuesta_y_error_de_proveedor(self) -> None:
        invocar_simulado = Mock(
            side_effect=[
                AIMessage(content="¿Qué usuarios utilizarán el producto?"),
                GoogleAuthenticationError("credenciales simuladas"),
            ]
        )

        ruta_app = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(ruta_app), default_timeout=120).run()
        self.assertFalse(app.exception, app.exception)
        app.session_state["api_key"] = "test-key-not-real"
        app.run(timeout=120)

        with patch.object(ChatGoogleGenerativeAI, "invoke", invocar_simulado):
            app.chat_input[0].set_value("Quiero crear una aplicación").run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(
                app.session_state["mensajes"][-1]["contenido"],
                "¿Qué usuarios utilizarán el producto?",
            )
            mensajes_primera_llamada = (
                invocar_simulado.call_args_list[0].args[0].to_messages()
            )
            contenido_primera_llamada = [
                mensaje.content for mensaje in mensajes_primera_llamada
            ]
            self.assertEqual(
                contenido_primera_llamada.count("Quiero crear una aplicación"),
                1,
            )
            self.assertEqual(
                [mensaje.type for mensaje in mensajes_primera_llamada[-2:]],
                ["ai", "human"],
            )

            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("Provocar fallo").run(timeout=120)
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(
                app.session_state["mensajes"][-1]["contenido"],
                "Provocar fallo",
            )
            self.assertEqual(app.session_state["mensajes"][-1]["rol"], "user")
            self.assertIn("GoogleAuthenticationError", app.session_state["error"])
            self.assertEqual(len(app.session_state["mensajes"]), 4)
            self.assertEqual(
                sum(m.value == "Provocar fallo" for m in app.markdown), 1
            )


if __name__ == "__main__":
    unittest.main()
