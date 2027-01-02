from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from langchain_core.embeddings import Embeddings
import chromadb
import indexador
import rag


class EmbeddingsDeterministas(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        texto = text.lower()
        return [
            float(texto.count("postgresql")),
            float(texto.count("react")),
            1.0,
        ]


class EmbeddingsQueFalla(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError(
            f"fallo simulado al generar embeddings para {len(texts)} textos"
        )

    def embed_query(self, text: str) -> list[float]:
        return [float(len(text)), 0.0, 1.0]


class IndexadorRagTests(unittest.TestCase):
    def test_asegurar_reindexa_si_cambia_el_corpus_o_el_indice_es_antiguo(self) -> None:
        with TemporaryDirectory() as directorio:
            raiz = Path(directorio)
            corpus = raiz / "corpus"
            corpus.mkdir()
            fichero = corpus / "react.md"
            fichero.write_text("React original", encoding="utf-8")
            base = raiz / "db"
            with (
                patch.object(indexador, "CORPUS_PATH", corpus),
                patch.object(indexador, "CHROMA_DB_PATH", base),
                patch.object(indexador, "GoogleGenerativeAIEmbeddings", return_value=EmbeddingsDeterministas()),
            ):
                cliente = chromadb.PersistentClient(path=str(base))
                try:
                    anterior = cliente.create_collection(indexador.COLLECTION_NAME)
                    anterior.add(ids=["viejo"], embeddings=[[1.0, 0.0, 1.0]], documents=["viejo"])
                finally:
                    cliente.close()
                self.assertTrue(indexador.asegurar_indice("clave"))
                self.assertFalse(indexador.asegurar_indice("clave"))
                fichero.write_text("React actualizado", encoding="utf-8")
                self.assertTrue(indexador.asegurar_indice("clave"))
                nuevo = corpus / "postgresql.md"
                nuevo.write_text("PostgreSQL", encoding="utf-8")
                self.assertTrue(indexador.asegurar_indice("clave"))
                nuevo.unlink()
                self.assertTrue(indexador.asegurar_indice("clave"))
                with patch.object(indexador, "CHUNK_OVERLAP", 123):
                    self.assertTrue(indexador.asegurar_indice("clave"))

    def test_asegurar_reindexa_un_indice_incompleto_o_sin_recuento(self) -> None:
        with TemporaryDirectory() as directorio:
            raiz = Path(directorio)
            corpus = raiz / "corpus"
            corpus.mkdir()
            (corpus / "react.md").write_text("React", encoding="utf-8")
            (corpus / "postgresql.md").write_text("PostgreSQL", encoding="utf-8")
            base = raiz / "db"
            with (
                patch.object(indexador, "CORPUS_PATH", corpus),
                patch.object(indexador, "CHROMA_DB_PATH", base),
                patch.object(indexador, "GoogleGenerativeAIEmbeddings", return_value=EmbeddingsDeterministas()),
            ):
                indexador.indexar("clave")
                cliente = chromadb.PersistentClient(path=str(base))
                try:
                    cliente.get_collection(indexador.COLLECTION_NAME).delete(ids=["react.md::chunk-0000"])
                finally:
                    cliente.close()
                self.assertTrue(indexador.asegurar_indice("clave"))
                cliente = chromadb.PersistentClient(path=str(base))
                try:
                    coleccion = cliente.get_collection(indexador.COLLECTION_NAME)
                    self.assertEqual(coleccion.count(), 2)
                    # Índice de la versión anterior: tiene huella, pero no recuento.
                    coleccion.modify(metadata={
                        indexador._CLAVE_HUELLA: coleccion.metadata[indexador._CLAVE_HUELLA]
                    })
                finally:
                    cliente.close()
                self.assertTrue(indexador.asegurar_indice("clave"))
                self.assertFalse(indexador.asegurar_indice("clave"))

    def test_error_al_reindexar_no_acepta_el_indice_antiguo(self) -> None:
        with TemporaryDirectory() as directorio:
            raiz = Path(directorio)
            corpus = raiz / "corpus"
            corpus.mkdir()
            fichero = corpus / "react.md"
            fichero.write_text("React original", encoding="utf-8")
            base = raiz / "db"
            with (
                patch.object(indexador, "CORPUS_PATH", corpus),
                patch.object(indexador, "CHROMA_DB_PATH", base),
                patch.object(indexador, "GoogleGenerativeAIEmbeddings", return_value=EmbeddingsDeterministas()),
            ):
                indexador.indexar("clave")
                fichero.write_text("React modificado", encoding="utf-8")
                with patch.object(indexador, "GoogleGenerativeAIEmbeddings", return_value=EmbeddingsQueFalla()):
                    with self.assertRaisesRegex(RuntimeError, "fallo simulado"):
                        indexador.asegurar_indice("clave")
                cliente = chromadb.PersistentClient(path=str(base))
                try:
                    datos = cliente.get_collection(indexador.COLLECTION_NAME).get(include=["documents"])
                    self.assertEqual(datos["documents"], ["React original"])
                finally:
                    cliente.close()
                self.assertTrue(indexador.asegurar_indice("clave"))

    def test_cambio_durante_indexacion_no_publica_un_indice_incompleto(self) -> None:
        with TemporaryDirectory() as directorio:
            raiz = Path(directorio)
            corpus = raiz / "corpus"
            corpus.mkdir()
            fichero = corpus / "react.md"
            fichero.write_text("React original", encoding="utf-8")
            base = raiz / "db"
            with (
                patch.object(indexador, "CORPUS_PATH", corpus),
                patch.object(indexador, "CHROMA_DB_PATH", base),
                patch.object(indexador, "GoogleGenerativeAIEmbeddings", return_value=EmbeddingsDeterministas()),
            ):
                indexador.indexar("clave")
                fichero.write_text("React modificado", encoding="utf-8")
                class EmbeddingsQueModificaCorpus(EmbeddingsDeterministas):
                    def embed_documents(self, texts):
                        fichero.write_text("React cambia durante indexación", encoding="utf-8")
                        return super().embed_documents(texts)

                with patch.object(indexador, "GoogleGenerativeAIEmbeddings", return_value=EmbeddingsQueModificaCorpus()):
                    with self.assertRaisesRegex(RuntimeError, "corpus.*cambi"):
                        indexador.asegurar_indice("clave")
                cliente = chromadb.PersistentClient(path=str(base))
                try:
                    datos = cliente.get_collection(indexador.COLLECTION_NAME).get(include=["documents"])
                    self.assertEqual(datos["documents"], ["React original"])
                finally:
                    cliente.close()
                self.assertTrue(indexador.asegurar_indice("clave"))

    def test_carga_markdown_utf8_con_formato_y_procedencia(self) -> None:
        with TemporaryDirectory() as directorio:
            corpus = Path(directorio)
            (corpus / "guías").mkdir()
            contenido = "# Guía\n\n- **Autenticación** y [API](https://example.com)\n"
            (corpus / "guías" / "seguridad.md").write_text(
                contenido, encoding="utf-8"
            )
            (corpus / "vacío.md").write_text(" \n", encoding="utf-8")

            fragmentos = indexador.cargar_y_fragmentar_corpus(corpus)

            self.assertEqual(len(fragmentos), 1)
            self.assertEqual(fragmentos[0].page_content, contenido.strip())
            self.assertEqual(fragmentos[0].metadata["source"], "guías/seguridad.md")
            self.assertEqual(fragmentos[0].metadata["chunk_index"], 0)

    def test_error_explicito_si_markdown_no_es_utf8(self) -> None:
        with TemporaryDirectory() as directorio:
            corpus = Path(directorio)
            (corpus / "invalido.md").write_bytes(b"\xff")

            with self.assertRaises(RuntimeError) as error:
                indexador.cargar_y_fragmentar_corpus(corpus)
            self.assertIsInstance(error.exception.__cause__, UnicodeDecodeError)

    def test_indexa_fragmentos_y_recupera_documentos_con_fuente(self) -> None:
        embeddings = EmbeddingsDeterministas()

        with TemporaryDirectory() as directorio:
            raiz = Path(directorio)
            corpus = raiz / "corpus"
            (corpus / "02_backend").mkdir(parents=True)
            (corpus / "03_frontend").mkdir()
            (corpus / "02_backend" / "postgresql.md").write_text(
                "# PostgreSQL\n\n"
                + "PostgreSQL es una base de datos relacional. " * 70,
                encoding="utf-8",
            )
            (corpus / "03_frontend" / "react.md").write_text(
                "# React\n\nReact permite construir interfaces de usuario.",
                encoding="utf-8",
            )
            base_datos = raiz / "chroma_db"
            base_datos.mkdir()

            with (
                redirect_stdout(StringIO()) as salida,
                patch.object(indexador, "CORPUS_PATH", corpus),
                patch.object(indexador, "CHROMA_DB_PATH", base_datos),
                patch.object(
                    indexador,
                    "GoogleGenerativeAIEmbeddings",
                    return_value=embeddings,
                ),
                patch.object(rag, "CHROMA_DB_PATH", base_datos),
                patch.object(
                    rag,
                    "GoogleGenerativeAIEmbeddings",
                    return_value=embeddings,
                ),
            ):
                with patch.object(indexador, "indexar", wraps=indexador.indexar) as crear:
                    with ThreadPoolExecutor(max_workers=2) as ejecutor:
                        resultados = list(
                            ejecutor.map(
                                indexador.asegurar_indice,
                                ["clave-de-prueba", "clave-de-prueba"],
                            )
                        )
                    self.assertCountEqual(resultados, [True, False])
                    crear.assert_called_once_with("clave-de-prueba")
                with patch.object(indexador, "indexar") as reindexar:
                    self.assertFalse(indexador.asegurar_indice("clave-de-prueba"))
                    reindexar.assert_not_called()
                cantidad = len(indexador.cargar_y_fragmentar_corpus(corpus))
                documentos = rag.recuperar_documentos(
                    "PostgreSQL relacional",
                    api_key="clave-de-prueba",
                    k=2,
                )

                self.assertGreater(cantidad, 2)
                self.assertLessEqual(len(documentos), 2)
                self.assertTrue(
                    all(documento.metadata.get("source") for documento in documentos)
                )
                self.assertEqual(
                    documentos[0].metadata["source"],
                    "02_backend/postgresql.md",
                )
                self.assertIn("chunk_index", documentos[0].metadata)

                with patch.object(
                    indexador,
                    "GoogleGenerativeAIEmbeddings",
                    return_value=EmbeddingsQueFalla(),
                ):
                    with self.assertRaisesRegex(RuntimeError, "fallo simulado"):
                        indexador.indexar(api_key="clave-de-prueba")

                documentos_anteriores = rag.recuperar_documentos(
                    "PostgreSQL relacional",
                    api_key="clave-de-prueba",
                    k=1,
                )
                self.assertEqual(
                    documentos_anteriores[0].metadata["source"],
                    "02_backend/postgresql.md",
                )

                cantidad_reindexada = indexador.indexar(
                    api_key="clave-de-prueba"
                )
                self.assertEqual(cantidad_reindexada, cantidad)
            self.assertEqual(salida.getvalue().count("Indexación completada"), 2)

    def test_validacion_de_consulta_clave_y_k(self) -> None:
        with self.assertRaisesRegex(ValueError, "consulta"):
            rag.recuperar_documentos("  ", "clave", 1)
        with self.assertRaisesRegex(ValueError, "API key"):
            rag.recuperar_documentos("PostgreSQL", " ", 1)
        with self.assertRaisesRegex(ValueError, "K"):
            rag.recuperar_documentos("PostgreSQL", "clave", 0)

    def test_error_explicito_si_no_existe_el_indice(self) -> None:
        with TemporaryDirectory() as directorio:
            with patch.object(rag, "CHROMA_DB_PATH", Path(directorio) / "ausente"):
                with self.assertRaisesRegex(FileNotFoundError, "indexador.py"):
                    rag.recuperar_documentos("PostgreSQL", "clave", 1)


if __name__ == "__main__":
    unittest.main()
