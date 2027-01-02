import logging
from io import BytesIO
import unittest
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED, ZipFile

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.documents import Document
import streamlit as st
from streamlit.testing.v1 import AppTest

from cadenas import generar_especificacion, responder_conversacion
from esquemas import BorradorEspecificacion, Especificacion
from exportadores import historias_a_csv, nombre_archivo_especificacion
from persistencia import (
    ErrorCarga, cargar_proyecto, cargar_proyecto_zip, exportar_especificacion,
    exportar_prd, exportar_proyecto_zip,
)
from test_fase1 import (
    PROYECTO, RUTA_APP, archivos, boton, prd_ejemplo, subidas, tecnico_ejemplo,
)
from validacion import ErrorDocumento, cambios_ambiguos_requisitos, validar_especificacion, validar_prd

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
    def test_revision_incluye_altas_y_bajas_separadas_y_con_modificaciones(self):
        anterior = especificacion().model_copy(deep=True)
        anterior.requisitos_funcionales.append(
            Especificacion.Requisito(identificador="RF-002", descripcion="Avisar desconexión.")
        )
        for modificar in (False, True):
            for operacion in ("alta", "baja"):
                with self.subTest(modificar=modificar, operacion=operacion):
                    nuevo = anterior.model_copy(deep=True)
                    if modificar:
                        nuevo.requisitos_funcionales[0].descripcion = "Mostrar cada cinco segundos."
                    if operacion == "baja":
                        nuevo.requisitos_funcionales.pop()
                        esperado = ("RF-002", "Avisar desconexión.", "(eliminado)")
                    else:
                        nuevo.requisitos_funcionales.append(Especificacion.Requisito(
                            identificador="RF-003", descripcion="Guardar datos.",
                        ))
                        esperado = ("RF-003", "(nuevo)", "Guardar datos.")
                    cambios = cambios_ambiguos_requisitos(anterior, nuevo)
                    self.assertIn(esperado, cambios)
                    self.assertEqual(len(cambios), 2 if modificar else 1)

    def test_requisitos_rechazan_intercambios_y_reutilizacion(self):
        anterior = especificacion().model_copy(deep=True)
        anterior.requisitos_funcionales.append(
            Especificacion.Requisito(identificador="RF-002", descripcion="Detectar desconexión.")
        )
        nuevo = anterior.model_copy(deep=True)
        nuevo.requisitos_funcionales[0].identificador = "RF-002"
        nuevo.requisitos_funcionales[1].identificador = "RF-001"
        with self.assertRaisesRegex(ErrorDocumento, "RF-001.*RF-002"):
            validar_especificacion(nuevo, nuevo.historia, anterior=anterior)
        reutilizado = especificacion().model_copy(deep=True)
        reutilizado.requisitos_funcionales[0].identificador = "RF-003"
        with self.assertRaisesRegex(ErrorDocumento, "RF-003.*retirado"):
            validar_especificacion(reutilizado, reutilizado.historia, reservados={"RF-003"})

    def test_ids_retirados_de_requisitos_sobreviven_a_la_importacion(self):
        spec = especificacion()
        texto = exportar_especificacion(
            spec, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), [],
            ids_reservados={"RF-001", "RF-002"},
        )
        cargada = cargar_proyecto(*archivos(), [texto]).especificaciones["HU-01"]
        self.assertEqual(cargada.ids_reservados, {"RF-001", "RF-002"})

    def test_importa_especificacion_anterior_sin_casos_limite(self):
        sin_casos = especificacion().model_copy(update={"casos_limite": []})
        texto = exportar_especificacion(sin_casos, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), [])
        self.assertIn("Pendientes de concretar.", texto)
        anterior = texto.replace("Pendientes de concretar.", "Ninguno identificado.", 1)
        self.assertEqual(cargar_proyecto(*archivos(), [anterior])
                         .especificaciones["HU-01"].documento, sin_casos)

    def test_zip_recupera_todos_los_documentos_y_entrevistas(self):
        prd = prd_ejemplo()
        tecnico = tecnico_ejemplo()
        textos = {
            historia.identificador: exportar_especificacion(
                especificacion(historia), PROYECTO, prd, tecnico,
                [{"rol": "user", "contenido": f"Entrevista {historia.identificador}"}],
            )
            for historia in prd.historias_usuario
        }
        csv = historias_a_csv(prd)
        zip_bytes = exportar_proyecto_zip(*archivos(), textos, csv)
        with ZipFile(BytesIO(zip_bytes)) as paquete:
            self.assertEqual(set(paquete.namelist()), {
                "prd.md", "documento técnico.md", "historias-usuario.csv",
                "001_visualizar_el_contador_spec.md",
                "003_detectar_desconexiones_spec.md",
            })
            self.assertEqual(paquete.read("historias-usuario.csv").decode("utf-8"), csv)
        proyecto = cargar_proyecto_zip(zip_bytes)
        self.assertEqual(proyecto.prd, prd)
        self.assertEqual(proyecto.tecnico.documento, tecnico)
        self.assertEqual(proyecto.historias_csv, csv)
        self.assertEqual(set(proyecto.especificaciones), {"HU-01", "HU-03"})
        self.assertEqual(proyecto.especificaciones["HU-03"].mensajes[0]["contenido"],
                         "Entrevista HU-03")

        solo_prd = cargar_proyecto_zip(exportar_proyecto_zip(archivos()[0], None, {}))
        self.assertIsNone(solo_prd.tecnico)
        self.assertIsNone(solo_prd.historias_csv)

    def test_zip_con_nombre_recupera_todas_las_historias(self):
        prd = prd_ejemplo()
        tecnico = tecnico_ejemplo()
        texto_prd = exportar_prd(
            prd, PROYECTO, {"CU-01", "HU-01", "HU-02", "HU-03"},
            nombre_proyecto="Mi contador Ñ",
        )
        specs = {
            historia.identificador: exportar_especificacion(
                especificacion(historia), PROYECTO, prd, tecnico,
                [{"rol": "user", "contenido": historia.identificador}],
            )
            for historia in prd.historias_usuario
        }
        zip_bytes = exportar_proyecto_zip(
            texto_prd, archivos()[1], specs, historias_a_csv(prd),
        )
        with ZipFile(BytesIO(zip_bytes)) as paquete:
            self.assertEqual(set(paquete.namelist()), {
                "prd.md",
                "documento técnico.md",
                "historias-usuario.csv",
                "001_visualizar_el_contador_spec.md",
                "003_detectar_desconexiones_spec.md",
            })
        recuperado = cargar_proyecto_zip(zip_bytes)
        self.assertEqual(recuperado.nombre_proyecto, "Mi contador Ñ")
        self.assertEqual(set(recuperado.especificaciones), {"HU-01", "HU-03"})
        self.assertEqual(recuperado.especificaciones["HU-03"].mensajes[0]["contenido"], "HU-03")
        legado = BytesIO()
        with ZipFile(BytesIO(zip_bytes)) as origen, ZipFile(legado, "w") as destino:
            for nombre in origen.namelist():
                anterior = "documento-tecnico.md" if nombre == "documento técnico.md" else nombre
                destino.writestr(f"mi_contador_n_{anterior}", origen.read(nombre))
        self.assertEqual(set(cargar_proyecto_zip(legado.getvalue()).especificaciones),
                         {"HU-01", "HU-03"})

    def test_zip_rechaza_incompatibilidades_y_archivos_invalidos(self):
        prd = prd_ejemplo()
        tecnico = tecnico_ejemplo()
        spec = exportar_especificacion(especificacion(), PROYECTO, prd, tecnico, [])
        prd_nuevo, tecnico_nuevo = archivos(prd_ejemplo("3 segundos"))
        with self.assertRaisesRegex(ErrorCarga, "HU-01.*otra revisión del PRD"):
            exportar_proyecto_zip(prd_nuevo, tecnico_nuevo, {"HU-01": spec})
        otro_tecnico = tecnico.model_copy(update={"contexto_restricciones": "Nuevo contexto"})
        spec_antigua = exportar_especificacion(
            especificacion(), PROYECTO, prd, otro_tecnico, [],
        )
        with self.assertRaisesRegex(ErrorCarga, "HU-01.*otra revisión del documento técnico"):
            exportar_proyecto_zip(*archivos(), {"HU-01": spec_antigua})
        with self.assertRaisesRegex(ErrorCarga, "CSV"):
            exportar_proyecto_zip(*archivos(), {}, "CSV incompatible")

        def zip_manual(entradas):
            salida = BytesIO()
            with ZipFile(salida, "w", ZIP_DEFLATED) as paquete:
                for nombre, contenido in entradas:
                    paquete.writestr(nombre, contenido)
            return salida.getvalue()

        with self.assertWarns(UserWarning):
            duplicado = zip_manual([("prd.md", archivos()[0]), ("prd.md", archivos()[0])])
        casos = [
            (b"no es zip", "dañado"),
            (zip_manual([("../prd.md", archivos()[0])]), "no reconocido"),
            (duplicado, "duplicado"),
            (zip_manual([("prd.md", b"\xff")]), "UTF-8"),
            (zip_manual([("documento-tecnico.md", archivos()[1])]), "no contiene prd"),
            (zip_manual([("prd.md", archivos()[0]), ("historias-usuario.csv", "otro")]), "CSV"),
            (zip_manual([("prd.md", archivos()[0]), ("documento-tecnico.md", archivos()[1]),
                         ("001_visualizar_el_contador_spec.md",
                          spec.replace("Mostrar el contador acordado.", "Editado.", 1))]),
             "parece editado"),
        ]
        for datos, motivo in casos:
            with self.subTest(motivo=motivo), self.assertRaisesRegex(ErrorCarga, motivo):
                cargar_proyecto_zip(datos)
        paquete_comprimido = exportar_proyecto_zip(*archivos(), {})
        with patch("persistencia._LIMITE_ZIP", len(paquete_comprimido) + 1):
            with self.assertRaisesRegex(ErrorCarga, "50 MiB"):
                cargar_proyecto_zip(paquete_comprimido)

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
        llm.with_structured_output.assert_called_once_with(
            BorradorEspecificacion, include_raw=True
        )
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
    def test_importa_varias_especificaciones_y_zip_con_selectores_reales(self):
        prd = prd_ejemplo()
        specs = [
            exportar_especificacion(
                especificacion(historia), PROYECTO, prd, tecnico_ejemplo(),
                [{"rol": "user", "contenido": historia.identificador}],
            )
            for historia in prd.historias_usuario
        ]
        prd_texto, tecnico_texto = archivos()
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.file_uploader(key="subida_prd").set_value(
            ("prd.md", prd_texto.encode("utf-8"), "text/markdown")
        ).run()
        app.file_uploader(key="subida_tecnico").set_value(
            ("tecnico.md", tecnico_texto.encode("utf-8"), "text/markdown")
        ).run()
        app.file_uploader(key="subida_especificacion").set_value([
            (f"spec-{i}.md", spec.encode("utf-8"), "text/markdown")
            for i, spec in enumerate(specs)
        ]).run()
        boton(app, "Cargar proyecto").click().run()
        self.assertEqual(set(app.session_state["especificaciones"]), {"HU-01", "HU-03"})
        app.radio[0].set_value("ZIP").run()
        paquete = exportar_proyecto_zip(prd_texto, tecnico_texto, {
            historia.identificador: spec for historia, spec in zip(prd.historias_usuario, specs)
        })
        app.file_uploader(key="subida_zip").set_value(
            ("proyecto.zip", paquete, "application/zip")
        ).run()
        self.assertTrue(boton(app, "Cargar proyecto").disabled)
        app.checkbox[0].check().run()
        boton(app, "Cargar proyecto").click().run()
        self.assertEqual(set(app.session_state["especificaciones"]), {"HU-01", "HU-03"})
        self.assertFalse(app.checkbox[0].value)
        self.assertFalse(app.exception, app.exception)

    def test_requisito_retirado_no_se_reutiliza_tras_reimportar(self):
        app = cargar_app()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Mostrar el contador").run()
        anterior = especificacion().model_copy(deep=True)
        anterior.requisitos_funcionales.append(
            Especificacion.Requisito(identificador="RF-002", descripcion="Detectar desconexión.")
        )
        with patch("cadenas.generar_especificacion", return_value=anterior):
            boton(app, "Generar especificación").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Eliminar la detección").run()
        with patch("cadenas.generar_especificacion", return_value=especificacion()):
            boton(app, "Generar especificación").click().run()
        self.assertIn("RF-002", app.session_state["especificaciones_en_revision"]["HU-01"]["cambios"][0])
        boton(app, "Aceptar cambios de requisitos").click().run()
        archivo = app.session_state["especificaciones"]["HU-01"]["archivo"]

        nuevo = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with subidas(*archivos(), especificacion=archivo):
            nuevo.run()
            boton(nuevo, "Cargar proyecto").click().run()
        self.assertIn("RF-002", nuevo.session_state["especificaciones"]["HU-01"]["ids_reservados"])
        nuevo.session_state["api_key"] = "test-key-not-real"
        nuevo.run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            nuevo.chat_input[0].set_value("Añadir una nueva función").run()
        reutilizado = especificacion().model_copy(deep=True)
        reutilizado.requisitos_funcionales.append(
            Especificacion.Requisito(identificador="RF-002", descripcion="Editar el contador.")
        )
        with patch("cadenas.generar_especificacion", return_value=reutilizado):
            boton(nuevo, "Generar especificación").click().run()
        self.assertIn("RF-002", nuevo.session_state["error"])
        self.assertIn("retirado", nuevo.session_state["error"])
        self.assertEqual(nuevo.session_state["especificaciones"]["HU-01"]["archivo"], archivo)

    def test_revisa_cambios_ambiguos_antes_de_publicarlos(self):
        app = cargar_app()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Mostrar el contador").run()
        anterior = especificacion()
        anterior.requisitos_funcionales.append(
            Especificacion.Requisito(identificador="RF-002", descripcion="Avisar desconexión.")
        )
        with patch("cadenas.generar_especificacion", return_value=anterior):
            boton(app, "Generar especificación").click().run()
        archivo_anterior = app.session_state["especificaciones"]["HU-01"]["archivo"]
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Actualizar el requisito").run()
        nuevo = anterior.model_copy(deep=True)
        nuevo.requisitos_funcionales[0].descripcion = "Mostrar el contador cada cinco segundos."
        nuevo.requisitos_funcionales.pop()
        with patch("cadenas.generar_especificacion", return_value=nuevo):
            boton(app, "Generar especificación").click().run()
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["archivo"], archivo_anterior)
        self.assertTrue(any("RF-001" in m.value and "cinco segundos" in m.value
                            for m in app.markdown))
        self.assertTrue(any("RF-002" in m.value and "(eliminado)" in m.value
                            for m in app.markdown))
        boton(app, "Volver a definición técnica").click().run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("Cambiar la conexión").run()
        self.assertTrue(boton(app, "Aceptar cambios de requisitos").disabled)
        boton(app, "Descartar mensaje fallido").click().run()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertFalse(boton(app, "Aceptar cambios de requisitos").disabled)
        boton(app, "Aceptar cambios de requisitos").click().run()
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["documento"], nuevo)
        otra = nuevo.model_copy(deep=True)
        otra.requisitos_funcionales[0].descripcion = "Mostrar el contador cada diez segundos."
        with patch("cadenas.generar_especificacion", return_value=otra):
            boton(app, "Generar especificación").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Esperar a la siguiente revisión").run()
        self.assertTrue(boton(app, "Aceptar cambios de requisitos").disabled)
        boton(app, "Descartar revisión").click().run()
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["documento"], nuevo)

    def test_correccion_fallida_exige_reintentar_o_descartar(self):
        app = cargar_app()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Mostrar el contador").run()
        with patch("cadenas.generar_especificacion", return_value=especificacion()):
            boton(app, "Generar especificación").click().run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            app.chat_input[0].set_value("Actualizar cada cinco segundos").run()
        self.assertTrue(boton(app, "Generar especificación").disabled)
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            boton(app, "Reintentar mensaje").click().run()
        self.assertTrue(boton(app, "Generar especificación").disabled)
        app.selectbox(key="historia_seleccionada").set_value("HU-03").run()
        self.assertNotIn("Reintentar mensaje", [b.label for b in app.button])
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertTrue(boton(app, "Generar especificación").disabled)
        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            boton(app, "Reintentar mensaje").click().run()
        self.assertEqual(responder.call_args.args[0], "Actualizar cada cinco segundos")
        self.assertFalse(boton(app, "Generar especificación").disabled)
        with patch("cadenas.generar_especificacion", return_value=especificacion()) as generar:
            boton(app, "Generar especificación").click().run()
        self.assertTrue(any("Actualizar cada cinco segundos" in str(m.content)
                            for m in generar.call_args.args[3]))
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            app.chat_input[0].set_value("Corrección descartada").run()
        boton(app, "Descartar mensaje fallido").click().run()
        self.assertFalse(boton(app, "Generar especificación").disabled)
        self.assertTrue(any("Mensaje descartado" in c.value for c in app.caption))

    def test_avisa_si_no_se_concretan_casos_limite(self):
        app = cargar_app()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        self.assertTrue(any("casos límite" in m.value.lower() for m in app.markdown))
        self.assertTrue(any("casos límite" in c.value.lower() and "?" in c.value
                            for c in app.caption))
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Alcance").run()
        sin_casos = especificacion().model_copy(update={"casos_limite": []})
        with patch("cadenas.generar_especificacion", return_value=sin_casos):
            boton(app, "Generar especificación").click().run()
        self.assertTrue(any("casos límite" in a.value.lower() for a in app.warning))
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["documento"], sin_casos)

    def test_archiva_historia_eliminada_y_descarga_zip_vigente(self):
        app = cargar_app()
        app.text_input(key="nombre_proyecto_entrada").set_value("Proyecto").run()
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Alcance de HU-01").run()
        with patch("cadenas.generar_especificacion", return_value=especificacion()):
            boton(app, "Generar especificación").click().run()
        archivo_anterior = app.session_state["especificaciones"]["HU-01"]["archivo"]
        app.selectbox(key="historia_seleccionada").set_value("HU-03").run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Alcance de HU-03").run()
        with patch("cadenas.generar_especificacion",
                   return_value=especificacion(prd_ejemplo().historias_usuario[1])):
            boton(app, "Generar especificación").click().run()

        prd_nuevo = prd_ejemplo()
        prd_nuevo.historias_usuario = prd_nuevo.historias_usuario[1:]
        validar_prd(prd_nuevo, prd_ejemplo(), {"CU-01", "HU-01", "HU-02", "HU-03"})
        boton(app, "Volver a definición técnica").click().run()
        with patch("cadenas.responder_conversacion", return_value="Recibido"):
            boton(app, "Modificar PRD").click().run()
            app.chat_input[0].set_value("Eliminar HU-01").run()
        with patch("cadenas.generar_prd", side_effect=ValueError("Salida inválida")):
            boton(app, "Generar PRD").click().run()
        self.assertIn("HU-01", app.session_state["especificaciones"])
        self.assertFalse(app.session_state["especificaciones_archivadas"])
        boton(app, "Cancelar edición del PRD").click().run()
        self.assertIn("HU-01", app.session_state["especificaciones"])
        self.assertFalse(app.session_state["especificaciones_archivadas"])
        with (
            patch("cadenas.responder_conversacion", return_value="Recibido"),
            patch("cadenas.generar_prd", return_value=prd_nuevo),
        ):
            boton(app, "Modificar PRD").click().run()
            app.chat_input[0].set_value("Eliminar HU-01").run()
            boton(app, "Generar PRD").click().run()
        self.assertFalse(app.exception, app.exception)
        self.assertNotIn("HU-01", app.session_state["especificaciones"])
        self.assertEqual(app.session_state["especificaciones_archivadas"]["HU-01"]["archivo"],
                         archivo_anterior)
        self.assertIn("HU-03", app.session_state["especificaciones"])
        self.assertEqual(
            set(cargar_proyecto(*archivos(), [archivo_anterior]).especificaciones), {"HU-01"},
        )

        fuente = Document(page_content="Chrome", metadata={
            "source": "web-bluetooth.md", "chunk_index": 2,
        })
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_documento_tecnico", return_value=tecnico_ejemplo()),
        ):
            boton(app, "Generar documento técnico").click().run()
        self.assertTrue(any("ZIP" in aviso.value and "incompatibles" in aviso.value
                            for aviso in app.warning))
        app.selectbox(key="historia_seleccionada").set_value("HU-03").run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Alcance de HU-03").run()
        with (
            patch("cadenas.generar_especificacion",
                  return_value=especificacion(prd_nuevo.historias_usuario[0])),
            patch("streamlit.download_button", wraps=st.download_button) as descargas,
        ):
            boton(app, "Generar especificación").click().run()
        self.assertFalse(app.exception, app.exception)
        llamadas = {llamada.kwargs["key"]: llamada.kwargs
                    for llamada in descargas.call_args_list}
        self.assertEqual(llamadas["descargar_archivada_HU-01"]["data"], archivo_anterior)
        vigente = cargar_proyecto_zip(llamadas["descargar_proyecto_zip"]["data"])
        self.assertEqual(set(vigente.especificaciones), {"HU-03"})
        self.assertTrue(any("archivadas" in c.value.lower() and "sesión" in c.value.lower()
                            for c in app.caption))
        archivadas = app.session_state["especificaciones_archivadas"].copy()
        with subidas(*archivos()):
            app.run()
            app.checkbox[0].check().run()
            boton(app, "Cargar proyecto").click().run()
        self.assertFalse(app.session_state["especificaciones_archivadas"])
        app.session_state["especificaciones_archivadas"] = archivadas
        boton(app, "Vaciar sesión").click().run()
        self.assertFalse(app.session_state["especificaciones_archivadas"])

    def test_interfaz_carga_zip_y_conserva_sesion_ante_error(self):
        prd = prd_ejemplo()
        spec = exportar_especificacion(
            especificacion(), PROYECTO, prd, tecnico_ejemplo(),
            [{"rol": "user", "contenido": "Aclaración de la historia"}],
        )
        datos_zip = exportar_proyecto_zip(
            *archivos(), {"HU-01": spec}, historias_a_csv(prd),
        )

        class ArchivoZip:
            def __init__(self, contenido):
                self.contenido = contenido

            def getvalue(self):
                return self.contenido

        subido = ArchivoZip(datos_zip)
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        with patch(
            "streamlit.file_uploader",
            side_effect=lambda *args, key, **kwargs: (
                subido if key == "subida_zip" else [] if key == "subida_especificacion" else None
            ),
        ):
            app.radio[0].set_value("ZIP").run()
            boton(app, "Cargar proyecto").click().run()
            self.assertFalse(app.exception, app.exception)
            self.assertEqual(app.session_state["proyecto_id"], PROYECTO)
            self.assertEqual(app.session_state["historia_activa"], "HU-01")
            self.assertEqual(app.session_state["historias_csv"], historias_a_csv(prd))
            self.assertTrue(any(m.value == "Aclaración de la historia" for m in app.markdown))
            self.assertIn("Requisitos funcionales", {e.label for e in app.expander})
            self.assertIn("Descargar toda la documentación (.zip)",
                          [b.label for b in app.get("download_button")])

            with patch("streamlit.download_button", wraps=st.download_button) as descargas:
                app.text_input(key="nombre_proyecto_entrada").set_value("Mi proyecto").run()
            llamadas = {llamada.kwargs["key"]: llamada.kwargs
                        for llamada in descargas.call_args_list}
            self.assertEqual(llamadas["descargar_especificacion"]["file_name"],
                             "001_visualizar_el_contador_spec.md")
            self.assertEqual(llamadas["descargar_historias_csv"]["file_name"],
                             "historias-usuario.csv")
            zip_renombrado = llamadas["descargar_proyecto_zip"]["data"]
            self.assertEqual(cargar_proyecto_zip(zip_renombrado).nombre_proyecto, "Mi proyecto")

            subido.contenido = zip_renombrado
            app.checkbox[0].check().run()
            boton(app, "Cargar proyecto").click().run()
            self.assertEqual(app.text_input(key="nombre_proyecto_entrada").value, "Mi proyecto")
            subido.contenido = b"archivo invalido"
            app.checkbox[0].check().run()
            boton(app, "Cargar proyecto").click().run()
        self.assertIn("ZIP está dañado", app.session_state["error"])
        self.assertEqual(app.session_state["proyecto_id"], PROYECTO)
        self.assertEqual(app.session_state["especificaciones"]["HU-01"]["archivo"], spec)
        nuevo_prd = prd_ejemplo("3 segundos")
        app.session_state["prd"] = nuevo_prd
        app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"] = (
            archivos(nuevo_prd)
        )
        app.session_state["historias_csv"] = historias_a_csv(nuevo_prd)
        app.run()
        self.assertNotIn("Descargar toda la documentación (.zip)",
                         [b.label for b in app.get("download_button")])
        self.assertTrue(any("HU-01" in w.value and "otra revisión del PRD" in w.value
                            for w in app.warning))
        self.assertIn("Descargar especificación (.md)",
                      [b.label for b in app.get("download_button")])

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
