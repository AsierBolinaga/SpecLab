"""Regresiones de la fase 0. No usan credenciales ni servicios externos."""

import logging
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from cadenas import generar_prd, responder_conversacion
from entrevista import aplicar_turno, contexto_generador, resumir_decisiones
from esquemas import DocumentoTecnico, PRD, TurnoTecnico
from exportadores import prd_a_markdown
from persistencia import cargar_proyecto
from prompts import (
    CONVERSACION_PRODUCTO_PROMPT,
    CONVERSACION_TECNICA_PROMPT,
    DOCUMENTO_TECNICO_PROMPT,
    PRD_PROMPT,
)
from validacion import (
    ErrorDocumento,
    resumir_cambios_prd,
    validar_prd,
    validar_tecnico,
)

# AppTest asigna session_state fuera de una ejecuci?n y Streamlit avisa en cada asignaci?n.
logging.getLogger("streamlit.runtime.scriptrunner_utils.script_run_context").addFilter(
    lambda registro: "missing ScriptRunContext" not in registro.getMessage()
)

def ejemplo():
    return PRD(
        introduccion="Contador del ESP32 en la web.",
        objetivos=["Compartir el contador en pantalla."],
        casos_uso=[dict(identificador="CU-01", nombre="Panel",
                        descripcion="Abrir el panel", actor="Presentador")],
        historias_usuario=[
            dict(identificador=f"HU-0{i}", titulo=titulo, caso_uso_asociado="CU-01",
                 enunciado=f"Como presentador quiero {titulo.lower()} para informar al público.",
                 criterios_aceptacion=[f"Se puede {titulo.lower()}."])
            for i, titulo in enumerate(("Ver el contador", "Pausar", "Ver la desconexión"), 1)
        ],
    )


def turno(tema="Conexión", detalle="Evaluar BLE primero", estado="por evaluar"):
    return TurnoTecnico(
        respuesta="¿Qué periodicidad máxima debe tener el envío?",
        cambios=[dict(tema=tema, detalle=detalle, estado=estado)],
    )


def propuesta():
    return DocumentoTecnico(
        contexto_restricciones="Web", organizacion_integracion="Panel",
        tecnologias=[dict(nombre="BLE", funcion="Conexión",
                          justificacion="Opción local", estado="Por evaluar")],
        reglas_desarrollo=["Probar la espera."], decisiones_pendientes=[],
        fuentes=[dict(fuente="web.md", uso="Revisar el navegador.")],
    )


def boton(app, nombre):
    return next(b for b in app.button if b.label == nombre)


def cargar_app():
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"),
                            default_timeout=90).run()
    app.session_state["api_key"] = "test-key-not-real"
    app.session_state["fase"] = "tecnico"
    app.session_state["prd"] = ejemplo()
    app.session_state["prd_markdown"] = prd_a_markdown(ejemplo())
    app.session_state["mensajes"].append(
        dict(rol="assistant", fase="tecnico", contenido="¿Evaluamos primero BLE o Wi-Fi?")
    )
    return app.run()


class ValidacionTests(unittest.TestCase):
    def test_campos_obligatorios_y_criterios(self):
        for campo in ("objetivos", "casos_uso", "historias_usuario"):
            with self.subTest(campo=campo), self.assertRaisesRegex(ErrorDocumento, campo):
                validar_prd(ejemplo().model_copy(update={campo: []}))
        for criterios in ([], ["  "]):
            prd = ejemplo()
            prd.historias_usuario[0].criterios_aceptacion = criterios
            with self.assertRaisesRegex(ErrorDocumento, "criterios_aceptacion"):
                validar_prd(prd)

    def test_referencias_invalidas_y_duplicadas(self):
        for campo in ("casos_uso", "historias_usuario"):
            prd = ejemplo()
            items = getattr(prd, campo)
            items.append(items[0])
            with self.subTest(campo=campo), self.assertRaisesRegex(ErrorDocumento, "repite"):
                validar_prd(prd)
        prd = ejemplo()
        prd.historias_usuario[1].caso_uso_asociado = "CU-99"
        with self.assertRaisesRegex(ErrorDocumento, "HU-02.caso_uso_asociado"):
            validar_prd(prd)
        prd = ejemplo()
        for codigo in (" ", "CU-01", "HU-00"):
            prd.historias_usuario[0].identificador = codigo
            with self.assertRaisesRegex(ErrorDocumento, "identificador"):
                validar_prd(prd)

    def test_baja_sin_renumeracion_ni_reutilizacion(self):
        original = ejemplo()
        nuevo = ejemplo()
        nuevo.historias_usuario.pop(1)
        validar_prd(nuevo, original)
        nuevo.historias_usuario[1].identificador = "HU-02"
        with self.assertRaisesRegex(ErrorDocumento, "HU-03"):
            validar_prd(nuevo, original)
        nuevo.historias_usuario[1].identificador = "HU-03"
        with self.assertRaisesRegex(ErrorDocumento, "retirado"):
            validar_prd(original, nuevo, {"HU-02"})

    def test_intercambiar_titulos_no_se_confunde_con_renumerar(self):
        anterior = ejemplo()
        nuevo = ejemplo()
        nuevo.historias_usuario[0].titulo, nuevo.historias_usuario[1].titulo = (
            nuevo.historias_usuario[1].titulo,
            nuevo.historias_usuario[0].titulo,
        )
        validar_prd(nuevo, anterior)

    def test_resumen_de_edicion_muestra_altas_bajas_y_cambios(self):
        anterior = ejemplo()
        nuevo = ejemplo()
        nuevo.historias_usuario.pop(1)
        nuevo.historias_usuario[0].titulo = "Mostrar el contador actual"
        nuevo.historias_usuario.append(
            PRD.HistoriaUsuario(
                identificador="HU-04",
                titulo="Avisar de desconexión",
                caso_uso_asociado="CU-01",
                enunciado="Como presentador quiero detectar un corte para avisar.",
                criterios_aceptacion=["Se indica la desconexión."],
            )
        )
        resumen = resumir_cambios_prd(anterior, nuevo)
        self.assertIn("historias añadidos: HU-04", resumen)
        self.assertIn("historias eliminados: HU-02", resumen)
        self.assertIn("historias modificados: HU-01", resumen)

    def test_edicion_recibe_prd_y_reservas(self):
        modelo = Mock()
        entradas = []

        def generar(entrada):
            entradas.append(entrada.to_string())
            return ejemplo()

        modelo.with_structured_output.return_value = RunnableLambda(generar)
        generar_prd([HumanMessage(content="Conservar las historias.")], modelo,
                    anterior=ejemplo(), reservados={"HU-04"})
        self.assertIn("HU-04", entradas[0])
        self.assertIn("HU-03: Ver la desconexión", entradas[0])
        self.assertIn("Conservar las historias.", entradas[0])

    def test_tecnico_permite_cero_decisiones_pendientes(self):
        doc = propuesta()
        validar_tecnico(doc, ["web.md"])
        with self.assertRaisesRegex(ErrorDocumento, "motivo_sin_fuentes"):
            validar_tecnico(doc.model_copy(update={"fuentes": []}), ["web.md"])
        doc.tecnologias[0].justificacion = "   "
        with self.assertRaisesRegex(ErrorDocumento, "justificacion"):
            validar_tecnico(doc, ["web.md"])


class EntrevistaTests(unittest.TestCase):
    def test_opcion_relativa_y_correccion_sin_perder_otros_temas(self):
        pregunta = "¿Evaluamos primero BLE o Wi-Fi?"
        decisiones = aplicar_turno({}, turno(), pregunta, "La primera")
        self.assertIn(pregunta, contexto_generador(decisiones, []))
        self.assertIn("La primera", contexto_generador(decisiones, []))
        decisiones = aplicar_turno(
            decisiones, turno("Envío", "Periodo máximo 2 s", "confirmada"),
            "¿Periodo?", "2 s",
        )
        corregidas = aplicar_turno(
            decisiones, turno("conexión", "Evaluar Wi-Fi primero"),
            "¿Alguna corrección?", "Cambia a Wi-Fi",
        )
        actual = contexto_generador(corregidas, [])
        self.assertIn("Periodo máximo 2 s", actual)
        self.assertIn("Evaluar Wi-Fi primero", actual)
        self.assertNotIn("Evaluar BLE primero", actual)
        self.assertEqual(len(resumir_decisiones(corregidas)), 2)
        self.assertIn("Evaluar BLE primero", contexto_generador(decisiones, []))

    def test_normaliza_tildes_y_conserva_aclaraciones_sin_parsear(self):
        decisiones = aplicar_turno(
            {},
            turno("Conexión", "Evaluar BLE primero"),
            "¿Evaluamos primero BLE o Wi-Fi?",
            "La primera",
        )
        corregidas = aplicar_turno(
            decisiones,
            turno("Conexion", "Evaluar Wi-Fi primero"),
            "¿Alguna corrección?",
            "Cambia a Wi-Fi",
        )
        self.assertEqual(len(corregidas), 1)
        contexto = contexto_generador(corregidas, ["Me da igual, elige tú"])
        self.assertIn("Evaluar Wi-Fi primero", contexto)
        self.assertNotIn("Evaluar BLE primero", contexto)
        self.assertIn("sin decisión estructurada", contexto)
        self.assertIn("no asumir como confirmada", contexto)
        self.assertIn("Me da igual, elige tú", contexto)

    def test_una_llamada_incluye_prd_y_condiciones_temporales(self):
        llm = Mock()
        entradas = []
        llm.with_structured_output.return_value = RunnableLambda(
            lambda entrada: entradas.append(entrada.to_string()) or turno()
        )
        resultado = responder_conversacion(
            "La primera", [], "tecnico", llm,
            prd_markdown="PRD del contador", decisiones="Tiempo pendiente",
        )
        llm.with_structured_output.assert_called_once_with(TurnoTecnico, include_raw=True)
        self.assertEqual(len(entradas), 1)
        self.assertIn("PRD del contador", entradas[0])
        self.assertIn("Tiempo pendiente", entradas[0])
        self.assertEqual(resultado.cambios[0].estado, "por evaluar")
        for texto in [entradas[0]] + [
            p.messages[0].prompt.template
            for p in (
                CONVERSACION_PRODUCTO_PROMPT,
                CONVERSACION_TECNICA_PROMPT,
                PRD_PROMPT,
                DOCUMENTO_TECNICO_PROMPT,
            )
        ]:
            for clave in (
                "requisito cuantificable",
                "evento inicial",
                "condiciones de prueba",
                "pendiente",
            ):
                self.assertIn(clave, texto)

    def test_turno_invalido_no_puede_sobrescribir_un_tema_dos_veces(self):
        dato = turno().model_dump()
        dato["cambios"] *= 2
        with self.assertRaises(ValidationError):
            TurnoTecnico.model_validate(dato)

    def test_turno_rechaza_temas_equivalentes_normalizados(self):
        dato = turno("Conexión  local").model_dump()
        dato["cambios"].append({
            "tema": "  conexion local  ", "detalle": "Otra opción", "estado": "confirmada",
        })
        with self.assertRaisesRegex(ValidationError, "mismo tema"):
            TurnoTecnico.model_validate(dato)


class SesionTests(unittest.TestCase):
    def test_reintento_tecnico_recupera_pregunta_y_confirma_prd_modificado(self):
        app = cargar_app()
        pregunta = "¿Evaluamos primero BLE o Wi-Fi?"
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("La primera").run()
        boton(app, "Modificar PRD").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Añadir contexto al producto").run()
        nuevo_prd = ejemplo().model_copy(deep=True)
        nuevo_prd.introduccion = "Contador actualizado con contexto adicional."
        with patch("cadenas.generar_prd", return_value=nuevo_prd):
            boton(app, "Generar PRD").click().run()
        self.assertEqual(app.session_state["prd"], nuevo_prd)
        self.assertTrue(boton(app, "Reintentar mensaje").disabled)
        self.assertTrue(any("PRD ha cambiado" in aviso.value for aviso in app.warning))
        app.checkbox(key="confirmar_reintento_tecnico").check().run()
        with patch("cadenas.responder_conversacion", side_effect=[RuntimeError("error"), turno()]) as responder:
            with self.assertLogs("speclab", level="ERROR"):
                boton(app, "Reintentar mensaje").click().run()
            boton(app, "Reintentar mensaje").click().run()
        self.assertEqual(responder.call_args.args[1][-1].content, pregunta)
        self.assertEqual(app.session_state["decisiones_tecnicas"]["conexion"]["pregunta"], pregunta)
        self.assertEqual(app.session_state["decisiones_tecnicas"]["conexion"]["respuesta"], "La primera")
        recuperadas = [m for m in app.session_state["mensajes"] if m.get("contexto_reintento")]
        self.assertEqual([m["contenido"] for m in recuperadas], [pregunta])
        self.assertTrue(any("Pregunta original recuperada" in c.value for c in app.caption))
        self.assertFalse(app.exception, app.exception)

    def test_confirmacion_depende_del_contenido_del_prd_y_se_reinicia(self):
        app = cargar_app()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("La primera").run()
        boton(app, "Modificar PRD").click().run()
        boton(app, "Cancelar edición del PRD").click().run()
        self.assertFalse(boton(app, "Reintentar mensaje").disabled)
        self.assertFalse(any(c.key == "confirmar_reintento_tecnico" for c in app.checkbox))

        boton(app, "Modificar PRD").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Conservar el producto").run()
        with patch("cadenas.generar_prd", return_value=ejemplo()):
            boton(app, "Generar PRD").click().run()
        self.assertFalse(boton(app, "Reintentar mensaje").disabled)
        self.assertFalse(any(c.key == "confirmar_reintento_tecnico" for c in app.checkbox))

        for texto in ("Primera revisión", "Segunda revisión"):
            boton(app, "Modificar PRD").click().run()
            with patch("cadenas.responder_conversacion", return_value="Entendido"):
                app.chat_input[0].set_value(texto).run()
            prd = ejemplo().model_copy(deep=True)
            prd.introduccion = texto
            with patch("cadenas.generar_prd", return_value=prd):
                boton(app, "Generar PRD").click().run()
            self.assertTrue(boton(app, "Reintentar mensaje").disabled)
            self.assertFalse(app.checkbox(key="confirmar_reintento_tecnico").value)
            app.checkbox(key="confirmar_reintento_tecnico").check().run()
            self.assertFalse(boton(app, "Reintentar mensaje").disabled)
        boton(app, "Descartar mensaje fallido").click().run()
        self.assertFalse(any(m.get("pendiente_reenvio") for m in app.session_state["mensajes"]))
        self.assertFalse(app.exception, app.exception)

    def test_mensaje_anterior_sin_contexto_solo_se_puede_descartar(self):
        app = cargar_app()
        app.session_state["mensajes"].append({
            "rol": "user", "contenido": "La primera", "fase": "tecnico",
            "fallido": True, "pendiente_reenvio": True,
        })
        app.run()
        self.assertTrue(boton(app, "Reintentar mensaje").disabled)
        self.assertTrue(any("No se puede recuperar" in aviso.value for aviso in app.warning))
        boton(app, "Descartar mensaje fallido").click().run()
        self.assertFalse(app.chat_input[0].disabled)
        self.assertFalse(app.exception, app.exception)

    def test_producto_fallido_bloquea_generacion_hasta_resolver(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"),
                                default_timeout=90).run()
        app.session_state["api_key"] = "test-key-not-real"
        app.run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Quiero un contador").run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            app.chat_input[0].set_value("Debe actualizarse cada cinco segundos").run()
        self.assertTrue(boton(app, "Generar PRD").disabled)
        self.assertTrue(app.chat_input[0].disabled)
        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            boton(app, "Reintentar mensaje").click().run()
        self.assertEqual(responder.call_args.args[0], "Debe actualizarse cada cinco segundos")
        self.assertFalse(boton(app, "Generar PRD").disabled)

    def test_tecnico_fallido_bloquea_generacion_y_descartar_conserva_estado(self):
        app = cargar_app()
        app.session_state["documento_tecnico"] = propuesta()
        app.session_state["preferencias_tecnicas"] = ["Usar Bluetooth"]
        app.run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            app.chat_input[0].set_value("Descarta Bluetooth. Utilizaremos Wi-Fi.").run()
        self.assertTrue(boton(app, "Generar documento técnico").disabled)
        self.assertFalse(any(s.key == "historia_seleccionada" for s in app.selectbox))
        boton(app, "Descartar mensaje fallido").click().run()
        self.assertFalse(boton(app, "Generar documento técnico").disabled)
        self.assertEqual(app.session_state["preferencias_tecnicas"], ["Usar Bluetooth"])
        self.assertFalse(app.session_state["documento_tecnico_pendiente"])
        self.assertTrue(any("Mensaje descartado" in c.value for c in app.caption))

    def test_descartar_producto_tras_reintentos_restaura_estado_de_edicion(self):
        app = cargar_app()
        app.session_state["documento_tecnico"] = propuesta()
        app.session_state["documento_tecnico_pendiente"] = True
        app.run()
        boton(app, "Modificar PRD").click().run()
        with patch("cadenas.responder_conversacion",
                   side_effect=[RuntimeError("error"), RuntimeError("error"), ""]):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("Cambiar el contador").run()
                boton(app, "Reintentar mensaje").click().run()
                boton(app, "Reintentar mensaje").click().run()
        self.assertTrue(app.session_state["prd_pendiente"])
        self.assertTrue(boton(app, "Generar PRD").disabled)
        boton(app, "Descartar mensaje fallido").click().run()
        self.assertFalse(app.session_state["prd_pendiente"])
        self.assertTrue(app.session_state["documento_tecnico_pendiente"])
        boton(app, "Cancelar edición del PRD").click().run()
        self.assertEqual(app.session_state["prd"], ejemplo())
        self.assertTrue(app.session_state["documento_tecnico_pendiente"])
        self.assertFalse(any(m.get("pendiente_reenvio") for m in app.session_state["mensajes"]))

    def test_reintento_tecnico_aplica_correccion_al_generador(self):
        app = cargar_app()
        app.session_state["documento_tecnico"] = propuesta()
        with patch("cadenas.responder_conversacion",
                   side_effect=[RuntimeError("error"), turno("Conexión", "Wi-Fi", "confirmada")]):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("Usaremos Wi-Fi").run()
            boton(app, "Reintentar mensaje").click().run()
        fuente = Document(page_content="Web", metadata={"source": "web.md", "chunk_index": 0})
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_documento_tecnico", return_value=propuesta()) as generar,
        ):
            boton(app, "Generar documento técnico").click().run()
        self.assertIn("Wi-Fi", generar.call_args.args[1])
        self.assertEqual(
            sum(m["contenido"] == "Usaremos Wi-Fi" and not m.get("fallido")
                for m in app.session_state["mensajes"]), 1,
        )
        self.assertFalse(app.exception, app.exception)

    def test_flujo_desde_idea_hasta_descargas_con_respuestas_json(self):
        # Solo simulamos la generación remota y el acceso al índice. El adaptador
        # de LangChain, los prompts y los parsers Pydantic son los de la aplicación.
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"),
                                default_timeout=90).run()
        app.session_state["api_key"] = "test-key-not-real"
        app.run()
        pregunta = TurnoTecnico(respuesta="¿Evaluamos primero BLE o Wi-Fi?", cambios=[])
        respuestas = iter([
            "¿Quién utiliza el panel?",
            ejemplo().model_dump_json(),
            pregunta.model_dump_json(),
            turno().model_dump_json(),
            propuesta().model_dump_json(),
        ])
        fuente = Document(page_content="Web", metadata={"source": "web.md", "chunk_index": 0})

        def remoto(*args, **kwargs):
            msg = AIMessage(content=next(respuestas))
            return ChatResult(generations=[ChatGeneration(message=msg)])

        with (
            patch.object(ChatGoogleGenerativeAI, "_generate", side_effect=remoto) as llamadas,
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]),
        ):
            app.chat_input[0].set_value("Quiero un contador web.").run()
            boton(app, "Generar PRD").click().run()
            self.assertEqual(app.session_state["prd"], ejemplo())
            app.chat_input[0].set_value("¿Qué posibilidades tenemos?").run()
            self.assertFalse(boton(app, "Generar documento técnico").disabled)
            app.chat_input[0].set_value("La primera").run()
            self.assertFalse(app.exception, app.exception)
            self.assertIn("conexion", app.session_state["decisiones_tecnicas"])
            boton(app, "Generar documento técnico").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(llamadas.call_count, 5)
        self.assertEqual(app.session_state["documento_tecnico"], propuesta())
        self.assertEqual(app.session_state["fuentes_recuperadas"][0]["source"], "web.md")
        self.assertEqual({boton.label for boton in app.get("download_button")},
                         {"Descargar PRD (.md)", "Descargar documento técnico (.md)",
                          "Descargar toda la documentación (.zip)"})
        # Fase 1: lo que se descarga tras generar se puede volver a cargar.
        proyecto = cargar_proyecto(app.session_state["prd_archivo"],
                                   app.session_state["documento_tecnico_archivo"])
        self.assertEqual(proyecto.prd, ejemplo())
        self.assertEqual(proyecto.tecnico.documento, propuesta())
        self.assertEqual(proyecto.tecnico.decisiones, app.session_state["decisiones_tecnicas"])

    def test_pregunta_y_decision_llegan_hasta_el_generador(self):
        app = cargar_app()
        fuente = Document(page_content="Web", metadata={"source": "web.md", "chunk_index": 0})
        with (
            patch.object(ChatGoogleGenerativeAI, "with_structured_output",
                         return_value=RunnableLambda(lambda _: turno())),
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]) as buscar,
            patch("cadenas.generar_documento_tecnico",
                  side_effect=ErrorDocumento("prueba controlada")) as generar,
            self.assertLogs("speclab", level="ERROR"),
        ):
            app.chat_input[0].set_value("La primera").run()
            self.assertFalse(app.exception, app.exception)
            boton(app, "Generar documento técnico").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertIn("Evaluar BLE primero", buscar.call_args.args[0])
        self.assertIn("ESP32", generar.call_args.args[0])
        self.assertIn("¿Evaluamos primero BLE o Wi-Fi?", generar.call_args.args[1])
        self.assertIn("La primera", generar.call_args.args[1])
        self.assertIn("por evaluar", generar.call_args.args[1])

    def test_fallo_del_turno_tecnico_y_reintento(self):
        app = cargar_app()
        with patch("cadenas.responder_conversacion",
                   side_effect=[RuntimeError("test-key-not-real"), turno()]):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("La primera").run()
            self.assertFalse(app.exception, app.exception)
            self.assertTrue(boton(app, "Generar documento técnico").disabled)
            self.assertNotIn("test-key-not-real", app.session_state["error"])
            boton(app, "Reintentar mensaje").click().run()
        dato = app.session_state["decisiones_tecnicas"]["conexion"]
        self.assertEqual(dato["pregunta"], "¿Evaluamos primero BLE o Wi-Fi?")
        self.assertEqual(dato["respuesta"], "La primera")
        self.assertEqual(dato["detalle"], "Evaluar BLE primero")
        boton(app, "Vaciar sesión").click().run()
        self.assertFalse(app.session_state["decisiones_tecnicas"])
        self.assertFalse(app.session_state["ids_reservados"])

    def test_turno_sin_decision_estructurada_permite_generar_tecnico(self):
        app = cargar_app()
        sin_decision = TurnoTecnico(
            respuesta="De acuerdo, dejaré la elección pendiente.",
            cambios=[],
        )
        fuente = Document(page_content="Web", metadata={"source": "web.md", "chunk_index": 0})
        with patch("cadenas.responder_conversacion", return_value=sin_decision):
            app.chat_input[0].set_value("Me da igual, elige tú").run()
        self.assertFalse(boton(app, "Generar documento técnico").disabled)
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_documento_tecnico", return_value=propuesta()) as generar,
        ):
            boton(app, "Generar documento técnico").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertIn("Me da igual, elige tú", generar.call_args.args[1])
        self.assertIn("sin decisión estructurada", generar.call_args.args[1])

    def test_fallo_de_producto_se_excluye_del_reintento_y_se_registra_sin_datos(self):
        app = AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py"),
            default_timeout=90,
        ).run()
        app.session_state["api_key"] = "test-key-not-real"
        app.run()
        historiales = []

        def responder(mensaje, historial, *args, **kwargs):
            historiales.append([elemento.content for elemento in historial])
            if len(historiales) == 1:
                raise RuntimeError("credential-must-not-be-logged")
            return "¿Qué más necesitas?"

        with (
            patch("cadenas.responder_conversacion", side_effect=responder),
            self.assertLogs("speclab", level="ERROR") as registros,
        ):
            app.chat_input[0].set_value("Quiero un contador").run()
            self.assertTrue(boton(app, "Generar PRD").disabled)
            boton(app, "Reintentar mensaje").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertNotIn("credential-must-not-be-logged", registros.output[0])
        self.assertNotIn("Quiero un contador", historiales[1])

    def test_edicion_rechaza_renumeracion_y_conserva_archivos(self):
        app = cargar_app()
        app.session_state["historias_csv"] = "CSV original"
        app.session_state["documento_tecnico_markdown"] = "Técnico original"
        app.session_state["documento_tecnico"] = propuesta()
        malo = ejemplo()
        malo.historias_usuario.pop(1)
        malo.historias_usuario[-1].identificador = "HU-02"
        bueno = ejemplo()
        bueno.historias_usuario.pop(1)
        candidatos = iter([malo, bueno])
        entradas = []

        def generar(entrada):
            entradas.append(entrada.to_string())
            return next(candidatos)

        with (
            patch("cadenas.responder_conversacion", return_value="Entendido."),
            patch.object(ChatGoogleGenerativeAI, "with_structured_output",
                         return_value=RunnableLambda(generar)),
        ):
            boton(app, "Modificar PRD").click().run()
            app.chat_input[0].set_value("Eliminar solo HU-02.").run()
            with self.assertLogs("speclab", level="ERROR"):
                boton(app, "Generar PRD").click().run()
            self.assertFalse(app.exception, app.exception)
            self.assertIn("HU-03", app.session_state["error"])
            self.assertEqual(app.session_state["prd"], ejemplo())
            self.assertEqual(app.session_state["prd_markdown"], prd_a_markdown(ejemplo()))
            self.assertEqual(app.session_state["historias_csv"], "CSV original")
            self.assertEqual(app.session_state["documento_tecnico_markdown"], "Técnico original")
            self.assertIn("HU-02: Pausar", entradas[0])
            self.assertIn("Eliminar solo HU-02.", entradas[0])
            self.assertNotIn("BLE o Wi-Fi?", entradas[0])
            boton(app, "Generar PRD").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(app.session_state["prd"], bueno)
        self.assertIn("HU-02", app.session_state["ids_reservados"])
        self.assertIn("HU-03", app.session_state["prd_markdown"])
        self.assertTrue(app.session_state["documento_tecnico_pendiente"])
        self.assertIsNone(app.session_state["historias_csv"])

    def test_cancelar_edicion_restaura_estado(self):
        app = cargar_app()
        originales = list(app.session_state["mensajes"])
        app.session_state["documento_tecnico"] = propuesta()
        with patch("cadenas.responder_conversacion", return_value="Recibido"):
            boton(app, "Modificar PRD").click().run()
            app.chat_input[0].set_value("Borrar la segunda historia").run()
            self.assertTrue(app.session_state["documento_tecnico_pendiente"])
            boton(app, "Cancelar edición del PRD").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(app.session_state["fase"], "tecnico")
        self.assertEqual(app.session_state["mensajes"], originales)
        self.assertEqual(app.session_state["prd"], ejemplo())
        self.assertFalse(app.session_state["documento_tecnico_pendiente"])


if __name__ == "__main__":
    unittest.main()
