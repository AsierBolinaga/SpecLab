"""Regresiones de planes por historia; no usan servicios externos."""

import unittest
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableLambda
from streamlit.testing.v1 import AppTest

from cadenas import extraer_decisiones_plan, generar_plan
from esquemas import BorradorPlan, DecisionesPlan, DecisionTecnica, Plan
from exportadores import nombre_archivo_plan, plan_a_markdown
from persistencia import (
    ErrorCarga, cargar_proyecto, cargar_proyecto_zip, exportar_especificacion,
    exportar_plan, exportar_proyecto_zip, exportar_tecnico, huella_tecnico,
)
from test_fase1 import PROYECTO, RUTA_APP, archivos, boton, prd_ejemplo, tecnico_ejemplo
from test_fase2 import especificacion
from validacion import ErrorDocumento, validar_plan


def borrador():
    return BorradorPlan(
        resumen="Implementar la visualización del contador.",
        contexto_tecnico="Aplicación web y conexión por evaluar.",
        componentes=["Vista del contador", "Gestión de conexión"],
        fases=["Preparar interfaz", "Implementar recepción", "Verificar errores"],
        dependencias=["Concretar el transporte"],
        verificacion=["Comprobar el criterio de visualización."],
        supuestos_pendientes=["Confirmar la tecnología de conexión."],
        fuentes=[dict(fuente="web-bluetooth.md", uso="Revisar restricciones del navegador.")],
    )


def plan(historia=None):
    return Plan(historia=historia or prd_ejemplo().historias_usuario[0], **borrador().model_dump())


def fragmentos():
    return [dict(source="web-bluetooth.md", chunk_index=2, contenido="Limitaciones del navegador.")]


def archivos_historia(historia=None):
    spec = especificacion(historia)
    texto = exportar_especificacion(spec, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), [])
    plan_texto = exportar_plan(
        plan(spec.historia), PROYECTO, prd_ejemplo(), tecnico_ejemplo(), spec,
        [{"rol": "user", "contenido": "Revisar la reconexión"}], fragmentos(),
    )
    return spec, texto, plan_texto


def zip_plan_con_motivo_anterior(motivo="No aplica"):
    spec, texto_spec, _ = archivos_historia()
    anterior = plan().model_copy(update={"motivo_sin_fuentes": motivo})
    texto_plan = exportar_plan(
        anterior, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), spec, [], fragmentos(),
    )
    prd, tecnico = archivos()
    salida = BytesIO()
    with ZipFile(salida, "w") as paquete:
        paquete.writestr("prd.md", prd)
        paquete.writestr("documento técnico.md", tecnico)
        paquete.writestr("001_visualizar_el_contador_spec.md", texto_spec)
        paquete.writestr("001_visualizar_el_contador_plan.md", texto_plan)
    return salida.getvalue()


class PlanTests(unittest.TestCase):
    def test_plan_anterior_con_fuentes_y_motivo_exige_confirmar_migracion(self):
        paquete = zip_plan_con_motivo_anterior("No aplica")
        with self.assertRaisesRegex(ErrorCarga, "confirm"):
            cargar_proyecto_zip(paquete)
        recuperado = cargar_proyecto_zip(paquete, permitir_migracion=True)
        self.assertEqual(recuperado.planes["HU-01"].documento.motivo_sin_fuentes, "")
        self.assertEqual(recuperado.migraciones_planes[0].motivo_original, "No aplica")
        with ZipFile(BytesIO(paquete)) as archivo:
            spec = archivo.read("001_visualizar_el_contador_spec.md").decode("utf-8")
            texto = archivo.read("001_visualizar_el_contador_plan.md").decode("utf-8")
        importado = cargar_proyecto(*archivos(), [spec], [texto], permitir_migracion=True)
        self.assertEqual(importado.migraciones_planes[0].historia, "HU-01")
        for invalido, patron in (
            (texto.replace('"source": "web-bluetooth.md"', '"source": "inventada.md"'),
             "fuente no recuperada"),
            (texto.replace("Implementar la visualización", "Modificado", 1), "parece editado"),
        ):
            with self.subTest(patron=patron), self.assertRaisesRegex(ErrorCarga, patron):
                cargar_proyecto(*archivos(), [spec], [invalido], permitir_migracion=True)
        cambiado = especificacion().model_copy(update={"alcance": "Otro alcance"})
        spec_cambiada = exportar_especificacion(
            cambiado, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), [],
        )
        with self.assertRaisesRegex(ErrorCarga, "otra revisión de la especificación"):
            cargar_proyecto(*archivos(), [spec_cambiada], [texto], permitir_migracion=True)

        historia = prd_ejemplo().historias_usuario[1]
        otra_spec = especificacion(historia)
        otro_texto_spec = exportar_especificacion(
            otra_spec, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), [],
        )
        otro_plan = plan(historia).model_copy(update={"motivo_sin_fuentes": "Revisar"})
        otro_texto_plan = exportar_plan(
            otro_plan, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), otra_spec, [], fragmentos(),
        )
        cargado = cargar_proyecto(
            *archivos(), [spec, otro_texto_spec], [texto, otro_texto_plan],
            permitir_migracion=True,
        )
        self.assertEqual(
            [(m.historia, m.motivo_original) for m in cargado.migraciones_planes],
            [("HU-01", "No aplica"), ("HU-03", "Revisar")],
        )

    def test_tecnico_anterior_conserva_huella_y_compatibilidad_con_especificacion(self):
        import hashlib
        import json
        tecnico = tecnico_ejemplo()
        original = json.dumps(
            tecnico.model_dump(mode="json", exclude={"motivo_sin_fuentes"}),
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        self.assertEqual(huella_tecnico(tecnico),
                         "sha256:" + hashlib.sha256(original.encode("utf-8")).hexdigest())
        prd, texto_tecnico = archivos()
        antiguo = texto_tecnico.replace(',\n    "motivo_sin_fuentes": ""', "", 1)
        self.assertNotEqual(antiguo, texto_tecnico)
        _, spec, plan_texto = archivos_historia()
        self.assertIn("HU-01", cargar_proyecto(prd, antiguo, [spec], [plan_texto]).planes)

    def test_tecnico_sin_fuentes_viaja_con_especificacion_y_zip(self):
        tecnico = tecnico_ejemplo().model_copy(update={
            "fuentes": [], "motivo_sin_fuentes": "Ningún fragmento es aplicable.",
        })
        prd = prd_ejemplo()
        texto_prd, _ = archivos()
        texto_tecnico = exportar_tecnico(tecnico, PROYECTO, prd, {}, [], fragmentos())
        spec = especificacion()
        texto_spec = exportar_especificacion(spec, PROYECTO, prd, tecnico, [])
        paquete = exportar_proyecto_zip(texto_prd, texto_tecnico, {"HU-01": texto_spec})
        recuperado = cargar_proyecto_zip(paquete)
        self.assertIsNotNone(recuperado.tecnico)
        if recuperado.tecnico is not None:
            self.assertEqual(recuperado.tecnico.documento.motivo_sin_fuentes,
                             "Ningún fragmento es aplicable.")
        self.assertIn("HU-01", recuperado.especificaciones)

    def test_interpretacion_estructurada_conserva_contexto_y_rechaza_temas_duplicados(self):
        from unittest.mock import Mock
        modelo = Mock()
        entradas = []
        decision = DecisionTecnica(tema="Frontend", estado="confirmada", detalle="Vue")

        def interpretar(entrada):
            entradas.append(entrada.to_messages())
            return DecisionesPlan(decisiones=[decision])

        modelo.with_structured_output.return_value = RunnableLambda(interpretar)
        resultado = extraer_decisiones_plan(
            "Antes React", "Historia", [HumanMessage(content="Ahora Vue")], modelo,
        )
        self.assertEqual(resultado, [decision])
        contenido = "\n".join(str(m.content) for m in entradas[0])
        self.assertIn("Antes React", contenido)
        self.assertIn("Ahora Vue", contenido)
        with self.assertRaisesRegex(ValueError, "mismo tema"):
            DecisionesPlan(decisiones=[
                decision, decision.model_copy(update={"tema": "FRONTEND"}),
            ])

    def test_sin_fuentes_exige_motivo_y_lo_preserva_al_reimportar(self):
        sin_fuentes = plan().model_copy(update={
            "fuentes": [], "motivo_sin_fuentes": "Los fragmentos no tratan useState.",
        })
        validar_plan(sin_fuentes, sin_fuentes.historia, ["web-bluetooth.md"])
        self.assertIn("Los fragmentos no tratan useState.", plan_a_markdown(sin_fuentes))
        spec, texto_spec, _ = archivos_historia()
        texto_plan = exportar_plan(
            sin_fuentes, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), spec, [], fragmentos(),
        )
        cargado = cargar_proyecto(*archivos(), [texto_spec], [texto_plan])
        self.assertEqual(cargado.planes["HU-01"].documento.motivo_sin_fuentes,
                         "Los fragmentos no tratan useState.")
        paquete = exportar_proyecto_zip(
            *archivos(), {"HU-01": texto_spec}, planes={"HU-01": texto_plan},
        )
        recuperado = cargar_proyecto_zip(paquete)
        self.assertIn("Los fragmentos no tratan useState.",
                      plan_a_markdown(recuperado.planes["HU-01"].documento))
        incompleto = sin_fuentes.model_copy(update={"motivo_sin_fuentes": "  "})
        with self.assertRaisesRegex(ErrorDocumento, "motivo"):
            validar_plan(incompleto, incompleto.historia, ["web-bluetooth.md"])

    def test_fuentes_con_campos_vacios_se_rechazan(self):
        for campo in ("fuente", "uso"):
            cita = plan().fuentes[0].model_copy(update={campo: " "})
            invalido = plan().model_copy(update={"fuentes": [cita]})
            with self.subTest(campo=campo), self.assertRaisesRegex(ErrorDocumento, campo):
                validar_plan(invalido, invalido.historia, ["web-bluetooth.md"])

    def test_fuentes_y_motivo_de_ausencia_son_incompatibles(self):
        contradictorio = plan().model_copy(update={"motivo_sin_fuentes": "No existen fuentes."})
        with self.assertRaisesRegex(ErrorDocumento, "motivo"):
            validar_plan(contradictorio, contradictorio.historia, ["web-bluetooth.md"])

    def test_plan_anterior_sin_campo_nuevo_sigue_siendo_importable(self):
        _, spec, texto = archivos_historia()
        anterior = texto.replace('    "motivo_sin_fuentes": "",\n', "", 1)
        self.assertNotEqual(anterior, texto)
        cargado = cargar_proyecto(*archivos(), [spec], [anterior])
        self.assertEqual(cargado.planes["HU-01"].documento.fuentes[0].fuente, "web-bluetooth.md")

    def test_cadena_conserva_historia_y_rechaza_fuentes_no_recuperadas(self):
        spec = especificacion()
        from unittest.mock import Mock
        modelo = Mock()
        llamadas = []

        def responder(entrada):
            llamadas.append(entrada.to_messages())
            return borrador()

        modelo.with_structured_output.return_value = RunnableLambda(responder)
        generado = generar_plan("prd", "técnico", spec, "spec",
                                [HumanMessage(content="Aclaración de la historia")], "contexto",
                                ["web-bluetooth.md"], modelo)
        self.assertEqual(generado.historia, spec.historia)
        self.assertEqual(generado.fuentes[0].fuente, "web-bluetooth.md")
        texto = "\n".join(str(m.content) for m in llamadas[0])
        for dato in ("prd", "técnico", "spec", "contexto", "Aclaración de la historia"):
            self.assertIn(dato, texto)
        with self.assertRaisesRegex(ErrorDocumento, "no recuperada"):
            generar_plan("prd", "técnico", spec, "spec", [], "contexto", ["otra.md"], modelo)
        modelo.with_structured_output.return_value = RunnableLambda(lambda _: borrador().model_copy(
            update={"fuentes": [], "motivo_sin_fuentes": "Sin documentación pertinente."},
        ))
        sin_fuentes = generar_plan("prd", "técnico", spec, "spec", [], "contexto",
                                   ["web-bluetooth.md"], modelo)
        self.assertEqual(sin_fuentes.motivo_sin_fuentes, "Sin documentación pertinente.")

    def test_importa_varios_planes_zip_y_rechaza_revision_incompatible(self):
        historias = prd_ejemplo().historias_usuario
        datos = [archivos_historia(historia) for historia in historias]
        specs = {h.identificador: dato[1] for h, dato in zip(historias, datos)}
        planes = {h.identificador: dato[2] for h, dato in zip(historias, datos)}
        zip_bytes = exportar_proyecto_zip(*archivos(), specs, planes=planes)
        with ZipFile(BytesIO(zip_bytes)) as paquete:
            self.assertIn("001_visualizar_el_contador_plan.md", paquete.namelist())
            self.assertIn("003_detectar_desconexiones_plan.md", paquete.namelist())
        recuperado = cargar_proyecto_zip(zip_bytes)
        self.assertEqual(set(recuperado.planes), {"HU-01", "HU-03"})
        self.assertEqual(recuperado.planes["HU-01"].fuentes_recuperadas, fragmentos())
        self.assertEqual(recuperado.planes["HU-01"].mensajes[0]["contenido"], "Revisar la reconexión")
        self.assertEqual(nombre_archivo_plan(historias[0]), "001_visualizar_el_contador_plan.md")
        cambiado = datos[0][0].model_copy(update={"alcance": "Otro alcance"})
        spec_cambiada = exportar_especificacion(
            cambiado, PROYECTO, prd_ejemplo(), tecnico_ejemplo(), [],
        )
        with self.assertRaisesRegex(ErrorCarga, "otra revisión de la especificación"):
            cargar_proyecto(*archivos(), [spec_cambiada], [datos[0][2]])
        with self.assertRaisesRegex(ErrorCarga, "necesita la especificación"):
            cargar_proyecto(*archivos(), [], [datos[0][2]])
        with self.assertRaisesRegex(ErrorCarga, "varios planes"):
            cargar_proyecto(*archivos(), [datos[0][1]], [datos[0][2], datos[0][2]])
        with self.assertRaisesRegex(ErrorCarga, "parece editado"):
            cargar_proyecto(*archivos(), [datos[0][1]], [datos[0][2].replace("Implementar la visualización", "Editado", 1)])
        anterior = cargar_proyecto_zip(exportar_proyecto_zip(*archivos(), specs))
        self.assertFalse(anterior.planes)

    def test_fuentes_del_plan_deben_haber_sido_recuperadas(self):
        spec, texto, plan_texto = archivos_historia()
        falso = plan_texto.replace('"source": "web-bluetooth.md"', '"source": "otra.md"')
        with self.assertRaisesRegex(ErrorCarga, "fuente no recuperada"):
            cargar_proyecto(*archivos(), [texto], [falso])


class SesionPlanTests(unittest.TestCase):
    def cargar_con_spec(self):
        spec, texto, _ = archivos_historia()
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        prd, tecnico = archivos()
        app.file_uploader(key="subida_prd").set_value(("prd.md", prd.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_tecnico").set_value(("tecnico.md", tecnico.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_especificacion").set_value(
            [("spec.md", texto.encode(), "text/markdown")]
        ).run()
        boton(app, "Cargar proyecto").click().run()
        app.session_state["api_key"] = "test-key-not-real"
        app.run()
        return app, spec

    def test_vaciar_sesion_descarta_la_confirmacion_de_migracion(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.radio[0].set_value("ZIP").run()
        app.file_uploader(key="subida_zip").set_value(
            ("anterior.zip", zip_plan_con_motivo_anterior(), "application/zip")
        ).run()
        boton(app, "Cargar proyecto").click().run()
        app.checkbox(key="confirmar_migracion_planes").check().run()
        boton(app, "Vaciar sesión").click().run()
        boton(app, "Cargar proyecto").click().run()
        self.assertNotEqual(app.session_state["proyecto_id"], PROYECTO)
        self.assertTrue(any("elimina ese motivo" in w.value for w in app.warning))
        self.assertFalse(app.session_state["confirmar_migracion_planes"])
        self.assertTrue(boton(app, "Cargar proyecto").disabled)
        self.assertFalse(app.exception, app.exception)

    def test_importacion_antigua_exige_confirmacion_y_la_reinicia_al_cambiar_archivo(self):
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.session_state["prd"] = prd_ejemplo()
        original = app.session_state["proyecto_id"]
        app.run()
        app.radio[0].set_value("ZIP").run()
        primero = zip_plan_con_motivo_anterior()
        app.file_uploader(key="subida_zip").set_value(("anterior.zip", primero, "application/zip")).run()
        app.checkbox(key="confirmar_reemplazo").check().run()
        boton(app, "Cargar proyecto").click().run()
        self.assertEqual(app.session_state["proyecto_id"], original)
        self.assertTrue(boton(app, "Cargar proyecto").disabled)
        self.assertTrue(any("elimina ese motivo" in w.value for w in app.warning))
        self.assertTrue(any("No aplica" in t.value for t in app.text))
        app.checkbox(key="confirmar_migracion_planes").check().run()
        segundo = zip_plan_con_motivo_anterior("Otro motivo")
        app.file_uploader(key="subida_zip").set_value(("otro.zip", segundo, "application/zip")).run()
        self.assertFalse(app.session_state["confirmar_migracion_planes"])
        self.assertFalse(app.session_state["confirmar_reemplazo"])
        app.checkbox(key="confirmar_reemplazo").check().run()
        boton(app, "Cargar proyecto").click().run()
        self.assertEqual(app.session_state["proyecto_id"], original)
        self.assertTrue(any("Otro motivo" in t.value for t in app.text))
        app.checkbox(key="confirmar_migracion_planes").check().run()
        boton(app, "Cargar proyecto").click().run()
        self.assertEqual(app.session_state["proyecto_id"], PROYECTO)
        datos = app.session_state["planes"]["HU-01"]
        self.assertEqual(datos["documento"].motivo_sin_fuentes, "")
        self.assertEqual(datos["documento"].fuentes[0].fuente, "web-bluetooth.md")
        self.assertIn("tras tu confirmación", app.session_state["mensaje_exito"])
        paquete = exportar_proyecto_zip(
            app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"],
            {"HU-01": app.session_state["especificaciones"]["HU-01"]["archivo"]},
            planes={"HU-01": datos["archivo"]},
        )
        self.assertFalse(cargar_proyecto_zip(paquete).migraciones_planes)
        self.assertFalse(app.exception, app.exception)

    def test_aviso_tecnico_sin_fuentes_al_importar(self):
        tecnico = tecnico_ejemplo().model_copy(update={
            "fuentes": [], "motivo_sin_fuentes": "No hay fragmentos pertinentes.",
        })
        prd, _ = archivos()
        texto = exportar_tecnico(tecnico, PROYECTO, prd_ejemplo(), {}, [], fragmentos())
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.file_uploader(key="subida_prd").set_value(("prd.md", prd.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_tecnico").set_value(("tecnico.md", texto.encode(), "text/markdown")).run()
        boton(app, "Cargar proyecto").click().run()
        self.assertTrue(any("documento técnico no cita fuentes" in w.value.lower()
                            and "No hay fragmentos pertinentes." in w.value for w in app.warning))
        self.assertFalse(app.exception, app.exception)

    def test_rag_usa_decisiones_vigentes_tras_correccion(self):
        app, _ = self.cargar_con_spec()
        boton(app, "Preparar plan").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Utilizaremos React con JSX y useState").run()
            app.chat_input[0].set_value("Cambio de decisión: Vue con Composition API").run()
        vigente = [DecisionTecnica(tema="Frontend", estado="confirmada",
                                   detalle="Vue con Composition API")]
        with (
            patch("cadenas.extraer_decisiones_plan", return_value=vigente) as extraer,
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[
                Document(page_content="Vue", metadata={"source": "web-bluetooth.md", "chunk_index": 2}),
            ]) as buscar,
            patch("cadenas.generar_plan", return_value=plan()),
        ):
            boton(app, "Generar plan").click().run()
        consulta = buscar.call_args.args[0]
        self.assertIn("Vue", consulta)
        self.assertIn("Composition API", consulta)
        self.assertNotIn("React", consulta)
        self.assertNotIn("useState", consulta)
        self.assertIn("React", str(extraer.call_args))
        self.assertIn("Vue", str(extraer.call_args))
        datos = app.session_state["planes"]["HU-01"]
        self.assertEqual(datos["decisiones_rag"].decisiones, vigente)
        paquete = exportar_proyecto_zip(
            app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"],
            {"HU-01": app.session_state["especificaciones"]["HU-01"]["archivo"]},
            planes={"HU-01": datos["archivo"]},
        )
        recuperadas = cargar_proyecto_zip(paquete).planes["HU-01"].decisiones_rag
        self.assertIsNotNone(recuperadas)
        if recuperadas is not None:
            self.assertEqual(recuperadas.decisiones, vigente)
        otro = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        otro.radio[0].set_value("ZIP").run()
        otro.file_uploader(key="subida_zip").set_value(("proyecto.zip", paquete, "application/zip")).run()
        boton(otro, "Cargar proyecto").click().run()
        self.assertEqual(otro.session_state["planes"]["HU-01"]["decisiones_rag"].decisiones,
                         vigente)
        self.assertTrue(any("Decisiones interpretadas para la búsqueda" in e.label
                            for e in otro.expander))
        self.assertFalse(otro.exception, otro.exception)

    def test_consulta_usa_aclaraciones_validas_y_advierte_si_no_hay_fuentes(self):
        app, spec = self.cargar_con_spec()
        boton(app, "Preparar plan").click().run()
        with patch("cadenas.responder_conversacion", return_value="¿Utilizamos useState?"):
            app.chat_input[0].set_value("Utilicemos React para la interfaz").run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("ESTO DEBE DESCARTARSE").run()
        boton(app, "Descartar mensaje fallido").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Sí, useState").run()
        app.session_state["mensajes"].append({
            "fase": "plan", "historia": "HU-03", "rol": "user",
            "contenido": "CONTEXTO DE OTRA HISTORIA",
        })
        sin_fuentes = plan().model_copy(update={
            "fuentes": [], "motivo_sin_fuentes": "No hay documentación relevante de React.",
        })
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("cadenas.extraer_decisiones_plan", return_value=[
                DecisionTecnica(tema="Frontend", estado="confirmada", detalle="React y useState"),
            ]) as extraer,
            patch("rag.recuperar_documentos", return_value=[
                Document(page_content="Limitaciones.", metadata={
                    "source": "web-bluetooth.md", "chunk_index": 2,
                }),
            ]) as buscar,
            patch("cadenas.generar_plan", return_value=sin_fuentes),
        ):
            boton(app, "Generar plan").click().run()
        consulta = buscar.call_args.args[0]
        self.assertIn(spec.alcance, consulta)
        self.assertIn("React", consulta)
        self.assertIn("useState", consulta)
        self.assertNotIn("ESTO DEBE DESCARTARSE", consulta)
        self.assertNotIn("CONTEXTO DE OTRA HISTORIA", consulta)
        historial = str(extraer.call_args)
        self.assertIn("¿Utilizamos useState?", historial)
        self.assertNotIn("ESTO DEBE DESCARTARSE", historial)
        self.assertNotIn("CONTEXTO DE OTRA HISTORIA", historial)
        self.assertFalse(app.exception, app.exception)
        self.assertTrue(any("no cita fuentes" in w.value.lower() for w in app.warning))
        self.assertIn("No hay documentación relevante de React.",
                      app.session_state["planes"]["HU-01"]["archivo"])
        paquete = exportar_proyecto_zip(
            app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"],
            {"HU-01": app.session_state["especificaciones"]["HU-01"]["archivo"]},
            planes={"HU-01": app.session_state["planes"]["HU-01"]["archivo"]},
        )
        otro = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        otro.radio[0].set_value("ZIP").run()
        otro.file_uploader(key="subida_zip").set_value(("proyecto.zip", paquete, "application/zip")).run()
        boton(otro, "Cargar proyecto").click().run()
        self.assertTrue(any("no cita fuentes" in w.value.lower() for w in otro.warning))
        self.assertFalse(otro.exception, otro.exception)

    def test_plan_rag_versiones_error_y_recuperacion_zip(self):
        app, spec = self.cargar_con_spec()
        boton(app, "Preparar plan").click().run()
        self.assertEqual(app.session_state["fase"], "plan")
        self.assertTrue(boton(app, "Generar plan").disabled)
        with (
            patch("cadenas.responder_conversacion", return_value="Entendido") as responder,
            patch("rag.recuperar_documentos") as buscar_en_entrevista,
        ):
            app.chat_input[0].set_value("Considerar reconexión").run()
        buscar_en_entrevista.assert_not_called()
        self.assertEqual(responder.call_args.args[2], "plan")
        self.assertIn("RF-001", responder.call_args.kwargs["especificacion_markdown"])
        documento = Document(page_content="Limitaciones del navegador.", metadata={
            "source": "web-bluetooth.md", "chunk_index": 2,
        })
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("cadenas.extraer_decisiones_plan", return_value=[
                DecisionTecnica(tema="Conexión", estado="por evaluar", detalle="BLE"),
            ]),
            patch("rag.recuperar_documentos", return_value=[documento]) as buscar,
            patch("cadenas.generar_plan", return_value=plan()) as generar,
        ):
            boton(app, "Generar plan").click().run()
        self.assertIn(spec.alcance, buscar.call_args.args[0])
        self.assertIn("web-bluetooth.md", generar.call_args.args[5])
        archivo = app.session_state["planes"]["HU-01"]["archivo"]
        self.assertIn("Descargar plan (.md)", [b.label for b in app.get("download_button")])
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Añadir prueba").run()
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("cadenas.extraer_decisiones_plan", side_effect=RuntimeError("error")),
            patch("rag.recuperar_documentos") as buscar,
            self.assertLogs("speclab", level="ERROR"),
        ):
            boton(app, "Generar plan").click().run()
        buscar.assert_not_called()
        self.assertEqual(app.session_state["planes"]["HU-01"]["archivo"], archivo)
        self.assertIn("interpretación de las decisiones", app.session_state["error"])
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("cadenas.extraer_decisiones_plan", return_value=[]),
            patch("rag.recuperar_documentos", return_value=[]),
            patch("cadenas.generar_plan") as generar,
            self.assertLogs("speclab", level="ERROR"),
        ):
            boton(app, "Generar plan").click().run()
        generar.assert_not_called()
        self.assertEqual(app.session_state["planes"]["HU-01"]["archivo"], archivo)
        self.assertIn("recuperación del corpus", app.session_state["error"])
        with (
            patch("indexador.asegurar_indice", side_effect=RuntimeError("error")),
            self.assertLogs("speclab", level="ERROR"),
        ):
            boton(app, "Generar plan").click().run()
        self.assertEqual(app.session_state["planes"]["HU-01"]["archivo"], archivo)
        self.assertTrue(app.session_state["planes"]["HU-01"]["pendiente"])
        self.assertIn("última versión válida", app.session_state["error"])
        paquete = exportar_proyecto_zip(
            app.session_state["prd_archivo"], app.session_state["documento_tecnico_archivo"],
            {"HU-01": app.session_state["especificaciones"]["HU-01"]["archivo"]},
            planes={"HU-01": archivo},
        )
        otro = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        otro.radio[0].set_value("ZIP").run()
        otro.file_uploader(key="subida_zip").set_value(("proyecto.zip", paquete, "application/zip")).run()
        boton(otro, "Cargar proyecto").click().run()
        self.assertEqual(otro.session_state["planes"]["HU-01"]["archivo"], archivo)
        self.assertEqual(otro.session_state["planes"]["HU-01"]["fuentes_recuperadas"], fragmentos())
        self.assertFalse(otro.exception, otro.exception)

    def test_fallo_plan_bloquea_y_cambio_spec_pide_confirmacion(self):
        app, spec = self.cargar_con_spec()
        boton(app, "Preparar plan").click().run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("La primera").run()
        self.assertTrue(boton(app, "Generar plan").disabled)
        pregunta = next(m["contenido"] for m in app.session_state["mensajes"] if m["fase"] == "plan" and m["rol"] == "assistant")
        boton(app, "Volver a especificación").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Cambiar alcance").run()
        modificada = spec.model_copy(update={"alcance": "Nuevo alcance"})
        with patch("cadenas.generar_especificacion", return_value=modificada):
            boton(app, "Generar especificación").click().run()
        boton(app, "Preparar plan").click().run()
        self.assertTrue(boton(app, "Reintentar mensaje").disabled)
        app.checkbox(key="confirmar_reintento_plan_HU-01").check().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            boton(app, "Reintentar mensaje").click().run()
        self.assertEqual(responder.call_args.args[1][-1].content, pregunta)
        self.assertFalse(boton(app, "Generar plan").disabled)
        self.assertFalse(app.exception, app.exception)

    def test_importa_varios_planes_por_selectores_y_aisla_entrevistas(self):
        historias = prd_ejemplo().historias_usuario
        datos = [archivos_historia(historia) for historia in historias]
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        prd, tecnico = archivos()
        app.file_uploader(key="subida_prd").set_value(("prd.md", prd.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_tecnico").set_value(("tecnico.md", tecnico.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_especificacion").set_value([
            (f"spec-{i}.md", dato[1].encode(), "text/markdown") for i, dato in enumerate(datos)
        ]).run()
        app.file_uploader(key="subida_plan").set_value([
            (f"plan-{i}.md", dato[2].encode(), "text/markdown") for i, dato in enumerate(datos)
        ]).run()
        boton(app, "Cargar proyecto").click().run()
        self.assertEqual(set(app.session_state["planes"]), {"HU-01", "HU-03"})
        app.session_state["api_key"] = "test-key-not-real"
        app.run()
        boton(app, "Preparar plan").click().run()
        with patch("cadenas.responder_conversacion", side_effect=RuntimeError("error")):
            with self.assertLogs("speclab", level="ERROR"):
                app.chat_input[0].set_value("Corrección exclusiva HU-01").run()
        app.selectbox(key="historia_seleccionada").set_value("HU-03").run()
        boton(app, "Preparar plan").click().run()
        self.assertNotIn("Reintentar mensaje", [b.label for b in app.button])
        with patch("cadenas.responder_conversacion", return_value="Entendido") as responder:
            app.chat_input[0].set_value("Plan de HU-03").run()
        self.assertFalse(any("Corrección exclusiva HU-01" in str(m.content)
                             for m in responder.call_args.args[1]))
        app.selectbox(key="historia_seleccionada").set_value("HU-01").run()
        boton(app, "Preparar plan").click().run()
        self.assertTrue(boton(app, "Generar plan").disabled)
        boton(app, "Descartar mensaje fallido").click().run()
        self.assertFalse(app.session_state["planes"]["HU-01"]["pendiente"])
        self.assertFalse(app.exception, app.exception)

    def test_especificacion_pendiente_bloquea_plan_y_vuelta_a_vigencia(self):
        app, spec = self.cargar_con_spec()
        boton(app, "Preparar plan").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Planificar").run()
        fuente = Document(page_content="Web", metadata={"source": "web-bluetooth.md", "chunk_index": 2})
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("cadenas.extraer_decisiones_plan", return_value=[]),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_plan", return_value=plan()),
        ):
            boton(app, "Generar plan").click().run()
        archivo = app.session_state["planes"]["HU-01"]["archivo"]
        boton(app, "Volver a especificación").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Cambiar alcance").run()
        self.assertTrue(boton(app, "Preparar plan").disabled)
        cambiada = spec.model_copy(update={"alcance": "Alcance modificado"})
        with patch("cadenas.generar_especificacion", return_value=cambiada):
            boton(app, "Generar especificación").click().run()
        self.assertEqual(app.session_state["planes"]["HU-01"]["archivo"], archivo)
        self.assertTrue(any("plan tiene cambios pendientes" in w.value for w in app.warning))
        self.assertTrue(any("ZIP" in w.value and "especificación" in w.value for w in app.warning))
        self.assertFalse(boton(app, "Preparar plan").disabled)
        self.assertFalse(app.exception, app.exception)

    def test_historia_eliminada_archiva_plan_y_no_bloquea_zip(self):
        _, spec_texto, plan_texto = archivos_historia()
        prd, tecnico = archivos()
        app = AppTest.from_file(str(RUTA_APP), default_timeout=90).run()
        app.file_uploader(key="subida_prd").set_value(("prd.md", prd.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_tecnico").set_value(("tecnico.md", tecnico.encode(), "text/markdown")).run()
        app.file_uploader(key="subida_especificacion").set_value(
            [("spec.md", spec_texto.encode(), "text/markdown")]
        ).run()
        app.file_uploader(key="subida_plan").set_value(
            [("plan.md", plan_texto.encode(), "text/markdown")]
        ).run()
        boton(app, "Cargar proyecto").click().run()
        app.session_state["api_key"] = "test-key-not-real"
        app.text_input(key="nombre_proyecto_entrada").set_value("Proyecto").run()
        boton(app, "Volver a definición técnica").click().run()
        boton(app, "Modificar PRD").click().run()
        with patch("cadenas.responder_conversacion", return_value="Entendido"):
            app.chat_input[0].set_value("Eliminar HU-01").run()
        nuevo = prd_ejemplo().model_copy(deep=True)
        nuevo.historias_usuario = [nuevo.historias_usuario[1]]
        with patch("cadenas.generar_prd", return_value=nuevo):
            boton(app, "Generar PRD").click().run()
        self.assertNotIn("HU-01", app.session_state["planes"])
        self.assertEqual(app.session_state["planes_archivados"]["HU-01"]["archivo"], plan_texto)
        self.assertIn("Descargar plan archivado de HU-01 (.md)",
                      [b.label for b in app.get("download_button")])
        fuente = Document(page_content="Web", metadata={"source": "web-bluetooth.md", "chunk_index": 2})
        with (
            patch("indexador.asegurar_indice", return_value=False),
            patch("rag.recuperar_documentos", return_value=[fuente]),
            patch("cadenas.generar_documento_tecnico", return_value=tecnico_ejemplo()),
        ):
            boton(app, "Generar documento técnico").click().run()
        self.assertIn("Descargar toda la documentación (.zip)",
                      [b.label for b in app.get("download_button")])
        self.assertFalse(app.exception, app.exception)


if __name__ == "__main__":
    unittest.main()
