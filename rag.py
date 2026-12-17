"""Recuperación de documentación técnica desde ChromaDB."""

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from config import CHROMA_DB_PATH, COLLECTION_NAME, EMBEDDING_MODEL


def recuperar_documentos(consulta: str, api_key: str, k: int) -> list[Document]:
    """Recupera hasta K fragmentos relevantes, conservando su procedencia."""
    consulta = consulta.strip()
    if not consulta:
        raise ValueError("La consulta de recuperación no puede estar vacía.")
    if not api_key.strip():
        raise ValueError("La API key de Google no puede estar vacía.")
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("K debe ser un entero positivo.")

    if not CHROMA_DB_PATH.exists():
        raise FileNotFoundError(
            f"No existe el índice de ChromaDB en {CHROMA_DB_PATH}. "
            "Ejecuta primero `python indexador.py`."
        )

    cliente = chromadb.PersistentClient(path=str(CHROMA_DB_PATH))
    try:
        nombres_colecciones = {
            coleccion.name for coleccion in cliente.list_collections()
        }
        if COLLECTION_NAME not in nombres_colecciones:
            raise FileNotFoundError(
                f"No existe la colección '{COLLECTION_NAME}' en {CHROMA_DB_PATH}. "
                "Ejecuta primero `python indexador.py`."
            )

        embeddings = GoogleGenerativeAIEmbeddings(
            model=EMBEDDING_MODEL,
            api_key=api_key.strip(),
        )
        vectorstore = Chroma(
            client=cliente,
            collection_name=COLLECTION_NAME,
            embedding_function=embeddings,
        )
        documentos = vectorstore.similarity_search(consulta, k=k)
        for documento in documentos:
            if not documento.metadata.get("source"):
                raise ValueError(
                    "Un fragmento recuperado no contiene metadatos de procedencia."
                )
        return documentos
    finally:
        cliente.close()
