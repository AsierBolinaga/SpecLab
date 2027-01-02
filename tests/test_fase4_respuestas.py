"""Pruebas de la salida de Gemini para tareas. No requieren clave ni tráfico real.

Desde la raíz de SpecLab, con las dependencias de desarrollo instaladas:
    python -m unittest discover -s tests -p test_fase4_respuestas.py -v

Se simula la respuesta del SDK. El adaptador de LangChain y el analizador de
salida estructurada se ejecutan sin sustituir sus funciones de validación.
"""

import json
import unittest
from unittest.mock import Mock, patch

from google.genai import types
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI

import test_fase4 as fase4
from cadenas import (
    RespuestaGeminiVaciaError, generar_documento_tecnico, generar_especificacion,
    generar_plan, generar_prd, generar_tareas, extraer_decisiones_plan,
    responder_conversacion,
)
from config import MODELOS
from test_fase1 import boton, prd_ejemplo
from test_fase2 import especificacion
from test_fase3 import plan
from validacion import ErrorDocumento


def respuesta(texto, fin="STOP", *, interno=False):
    parte = types.Part(text=texto, thought=interno)
    contenido = types.Content(role="model", parts=[parte])
    candidato = types.Candidate(content=contenido, finish_reason=fin)
    return types.GenerateContentResponse(candidates=[candidato])


def borrador_completo():
    return fase4.lista().model_dump_json(exclude={"historia", "fases"})


def borrador_cortado():
    # Ya se han generado los ID y las referencias. Solo falta el final de la
    # última verificación. Un analizador tolerante podría cerrar todo el JSON.
    datos = json.loads(borrador_completo())
    ordenado = {"supuestos_pendientes": [], "tareas": datos["tareas"]}
    texto = json.dumps(ordenado, ensure_ascii=False)
    return texto.rsplit('"verificacion":', 1)[0] + '"verificacion":"El valor se actualiza en menos de'


class RespuestasGeminiTareasTests(unittest.TestCase):
    def generar(self):
        modelo = ChatGoogleGenerativeAI(
            model=MODELOS[0], google_api_key="clave-ficticia-de-prueba", max_retries=1,
        )
        return generar_tareas(
            especificacion(), "ESPEC", plan(), "PLAN", "TECNICO", [], modelo,
        )

    def comprobar_sin_correccion(self, dato):
        with patch("google.genai.models.Models.generate_content", return_value=dato) as llamada:
            with self.assertRaises(RespuestaGeminiVaciaError):
                self.generar()
        self.assertEqual(llamada.call_count, 1)

    def test_solo_espacios_no_inicia_correcciones(self):
        self.comprobar_sin_correccion(respuesta("  \n  "))

    def test_sin_texto_de_salida_no_inicia_correcciones(self):
        self.comprobar_sin_correccion(respuesta("Metadato de prueba", interno=True))

    def test_recitation_con_texto_parcial_detiene_la_generacion(self):
        self.comprobar_sin_correccion(respuesta("Texto parcial", "RECITATION"))

    def comprobar_correccion(self, primera):
        valida = respuesta(borrador_completo())
        with patch("google.genai.models.Models.generate_content", side_effect=[primera, valida]) as llamada:
            documento = self.generar()
        self.assertEqual(llamada.call_count, 2)
        self.assertEqual(documento, fase4.lista())
        return str(llamada.call_args)

    def modelo_truncado(self):
        incompleta = AIMessage(
            content='{"parcial":',
            response_metadata={"finish_reason": "MAX_TOKENS"},
        )
        modelo = Mock()
        modelo.with_structured_output.return_value = RunnableLambda(
            lambda _: {
                "raw": incompleta,
                "parsed": None,
                "parsing_error": None,
            }
        )
        return modelo

    def test_todas_las_salidas_estructuradas_rechazan_max_tokens(self):
        historia = prd_ejemplo().historias_usuario[0]
        spec = especificacion()
        casos = (
            ("PRD", lambda llm: generar_prd([], llm)),
            ("documento técnico", lambda llm: generar_documento_tecnico(
                "PRD", "Preferencias", "Contexto", [], llm,
            )),
            ("decisiones para RAG", lambda llm: extraer_decisiones_plan(
                "Técnico", "Especificación", [], llm,
            )),
            ("especificación", lambda llm: generar_especificacion(
                "PRD", "Técnico", historia, [], llm,
            )),
            ("plan", lambda llm: generar_plan(
                "PRD", "Técnico", spec, "Spec", [], "Contexto", [], llm,
            )),
            ("decisiones técnicas", lambda llm: responder_conversacion(
                "Definir tecnología", [], "tecnico", llm,
            )),
        )
        for nombre, generar in casos:
            with self.subTest(salida=nombre):
                with self.assertRaisesRegex(ErrorDocumento, "agotó el límite de tokens"):
                    generar(self.modelo_truncado())

    def test_respuesta_conversacional_truncada_se_rechaza(self):
        modelo = RunnableLambda(lambda _: AIMessage(
            content="La decisión es BLE o",
            response_metadata={"finish_reason": "MAX_TOKENS"},
        ))
        with self.assertRaisesRegex(ErrorDocumento, "agotó el límite de tokens"):
            responder_conversacion("¿Qué enlace?", [], "producto", modelo)

    def test_json_incompleto_con_stop_necesita_correccion(self):
        self.comprobar_correccion(respuesta(borrador_cortado()))

    def test_max_tokens_con_json_legible_necesita_correccion(self):
        reintento = self.comprobar_correccion(respuesta(borrador_completo(), "MAX_TOKENS"))
        self.assertIn("más breve", reintento)

    def test_tres_salidas_cortadas_conservan_la_version_publicada(self):
        app = fase4.SesionTareasTests().cargar_con_plan(fase4.archivos_tareas()[2])
        boton(app, "Preparar tareas").click().run()
        self.assertFalse(boton(app, "Generar tareas").disabled)
        anterior = app.session_state["tareas"]["HU-01"]["archivo"]
        incompleta = respuesta(borrador_cortado(), "MAX_TOKENS")
        with patch("google.genai.models.Models.generate_content", return_value=incompleta) as llamada:
            boton(app, "Generar tareas").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(llamada.call_count, 3)
        self.assertIn("agotó el límite de tokens", app.session_state["error"])
        self.assertEqual(app.session_state["tareas"]["HU-01"]["archivo"], anterior)


if __name__ == "__main__":
    unittest.main()
