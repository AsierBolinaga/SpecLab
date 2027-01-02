"""Carga, fragmenta e indexa el corpus Markdown en ChromaDB."""
import hashlib
import json
import os
from getpass import getpass
from pathlib import Path
from threading import RLock

import chromadb
from langchain_chroma import Chroma
from langchain_community.document_loaders import TextLoader
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from config import (
    BATCH_SIZE,
    CHROMA_DB_PATH,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    COLLECTION_NAME,
    CORPUS_PATH,
    EMBEDDING_MODEL,
)

COLECCION_TEMPORAL = f"{COLLECTION_NAME}_staging"
COLECCION_ANTERIOR = f"{COLLECTION_NAME}_backup"
_bloqueo_indexacion = RLock()
_VERSION_INDICE = 1
_CLAVE_HUELLA = "speclab_huella"
_CLAVE_FRAGMENTOS = "speclab_fragmentos"


def _obtener_api_key(api_key: str | None = None) -> str:
    """Obtiene la clave del argumento, entorno o entrada oculta de terminal."""
    api_key = (api_key or os.environ.get("GOOGLE_API_KEY", "")).strip()
    if not api_key:
        api_key = getpass("Introduce tu API key de Google (entrada oculta): ").strip()
    if not api_key:
        raise ValueError("La API key no puede estar vacía. No se ha modificado la base.")
    return api_key


def _archivos_corpus(corpus_path: Path) -> list[Path]:
    archivos = sorted(
        archivo
        for archivo in corpus_path.rglob("*")
        if archivo.is_file() and archivo.suffix.lower() == ".md"
    )
    if not archivos:
        raise ValueError(f"No hay documentos Markdown en {corpus_path}")
    return archivos


def _huella_corpus(corpus_path: Path) -> str:
    configuracion = json.dumps({
        "version": _VERSION_INDICE,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "embedding_model": EMBEDDING_MODEL,
    }, sort_keys=True, separators=(",", ":")).encode("utf-8")
    huella = hashlib.sha256()
    huella.update(configuracion)
    for archivo in _archivos_corpus(corpus_path):
        ruta = archivo.relative_to(corpus_path).as_posix().encode("utf-8")
        contenido = archivo.read_bytes()
        huella.update(len(ruta).to_bytes(8, "big"))
        huella.update(ruta)
        huella.update(len(contenido).to_bytes(8, "big"))
        huella.update(contenido)
    return huella.hexdigest()


def cargar_y_fragmentar_corpus(
    corpus_path: Path | None = None,
) -> list[Document]:
    """Carga los Markdown y devuelve fragmentos con metadatos de procedencia."""
    if corpus_path is None:
        corpus_path = CORPUS_PATH

    documentos: list[Document] = []
    for archivo in _archivos_corpus(corpus_path):
        ruta_relativa = archivo.relative_to(corpus_path).as_posix()
        for documento in TextLoader(
            str(archivo),
            encoding="utf-8",
        ).load():
            contenido = documento.page_content.strip()
            if contenido:
                documentos.append(
                    Document(
                        page_content=contenido,
                        metadata={"source": ruta_relativa},
                    )
                )

    if not documentos:
        raise ValueError(f"No hay contenido Markdown indexable en {corpus_path}")

    divisor = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    fragmentos = divisor.split_documents(documentos)
    indices_por_fuente: dict[str, int] = {}
    for fragmento in fragmentos:
        fuente = fragmento.metadata["source"]
        indice = indices_por_fuente.get(fuente, 0)
        fragmento.metadata["chunk_index"] = indice
        indices_por_fuente[fuente] = indice + 1

    return fragmentos


def indexar(api_key: str | None = None) -> int:
    """Reconstruye la colección persistente y devuelve el número indexado."""
    with _bloqueo_indexacion:
        return _indexar(api_key)


def asegurar_indice(api_key: str) -> bool:
    """Reconstruye el índice si falta, está incompleto o no corresponde al corpus y configuración."""
    with _bloqueo_indexacion:
        huella = _huella_corpus(CORPUS_PATH)
        if CHROMA_DB_PATH.exists():
            cliente = chromadb.PersistentClient(path=str(CHROMA_DB_PATH))
            try:
                nombres = {coleccion.name for coleccion in cliente.list_collections()}
                if COLLECTION_NAME in nombres:
                    coleccion = cliente.get_collection(name=COLLECTION_NAME)
                    cantidad = coleccion.count()
                    metadatos = coleccion.metadata or {}
                    if (
                        cantidad > 0
                        and metadatos.get(_CLAVE_HUELLA) == huella
                        and metadatos.get(_CLAVE_FRAGMENTOS) == cantidad
                    ):
                        return False
            finally:
                cliente.close()
        indexar(api_key)
        return True


def _indexar(api_key: str | None = None) -> int:
    clave = _obtener_api_key(api_key)
    huella = _huella_corpus(CORPUS_PATH)
    fragmentos = cargar_y_fragmentar_corpus(CORPUS_PATH)
    embeddings = GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        api_key=clave,
    )
    cliente = chromadb.PersistentClient(path=str(CHROMA_DB_PATH))

    try:
        nombres_colecciones = {
            coleccion.name for coleccion in cliente.list_collections()
        }
        if COLECCION_ANTERIOR in nombres_colecciones:
            if COLLECTION_NAME not in nombres_colecciones:
                cliente.get_collection(name=COLECCION_ANTERIOR).modify(
                    name=COLLECTION_NAME
                )
            else:
                cliente.delete_collection(name=COLECCION_ANTERIOR)
        nombres_colecciones = {
            coleccion.name for coleccion in cliente.list_collections()
        }
        if COLECCION_TEMPORAL in nombres_colecciones:
            cliente.delete_collection(name=COLECCION_TEMPORAL)

        vectorstore = Chroma(
            client=cliente,
            collection_name=COLECCION_TEMPORAL,
            embedding_function=embeddings,
        )
        for inicio in range(0, len(fragmentos), BATCH_SIZE):
            lote = fragmentos[inicio : inicio + BATCH_SIZE]
            ids = [
                f"{fragmento.metadata['source']}::chunk-{fragmento.metadata['chunk_index']:04d}"
                for fragmento in lote
            ]
            vectorstore.add_documents(documents=lote, ids=ids)

        cantidad_indexada = cliente.get_collection(
            name=COLECCION_TEMPORAL
        ).count()
        if cantidad_indexada != len(fragmentos):
            raise RuntimeError(
                "La comprobación de ChromaDB no coincide: "
                f"esperados {len(fragmentos)}, almacenados {cantidad_indexada}."
            )

        if _huella_corpus(CORPUS_PATH) != huella:
            raise RuntimeError("El corpus o la configuración cambiaron durante la indexación.")
        cliente.get_collection(name=COLECCION_TEMPORAL).modify(
            metadata={_CLAVE_HUELLA: huella, _CLAVE_FRAGMENTOS: len(fragmentos)}
        )

        nombres_colecciones = {
            coleccion.name for coleccion in cliente.list_collections()
        }
        if COLLECTION_NAME in nombres_colecciones:
            cliente.get_collection(name=COLLECTION_NAME).modify(
                name=COLECCION_ANTERIOR
            )
        cliente.get_collection(name=COLECCION_TEMPORAL).modify(
            name=COLLECTION_NAME
        )
        nombres_colecciones = {
            coleccion.name for coleccion in cliente.list_collections()
        }
        if COLECCION_ANTERIOR in nombres_colecciones:
            cliente.delete_collection(name=COLECCION_ANTERIOR)
    finally:
        cliente.close()

    print(
        f"Indexación completada: {cantidad_indexada} fragmentos "
        f"en la colección '{COLLECTION_NAME}' ({CHROMA_DB_PATH})."
    )
    return cantidad_indexada


if __name__ == "__main__":
    indexar()
