"""Pruebas de la salida de Gemini para tareas. No requieren clave ni tráfico real.

Desde la raíz de SpecLab, con las dependencias de desarrollo instaladas:
    python -m unittest discover -s tests -p test_fase4_respuestas.py -v

Se simula la respuesta del SDK. El adaptador de LangChain y el analizador de
salida estructurada se ejecutan sin sustituir sus funciones de validación.
"""

import json
import unittest
from unittest.mock import patch

from google.genai import types
from langchain_google_genai import ChatGoogleGenerativeAI

import test_fase4 as fase4
from cadenas import RespuestaGeminiVaciaError, generar_tareas
from config import MODELOS
from test_fase1 import boton
from test_fase2 import especificacion
from test_fase3 import plan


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

    def test_json_incompleto_con_stop_necesita_correccion(self):
        self.comprobar_correccion(respuesta(borrador_cortado()))

    def test_max_tokens_con_json_legible_necesita_correccion(self):
        self.comprobar_correccion(respuesta(borrador_completo(), "MAX_TOKENS"))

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
        self.assertTrue(app.session_state["error"])
        self.assertEqual(app.session_state["tareas"]["HU-01"]["archivo"], anterior)


if __name__ == "__main__":
    unittest.main()
