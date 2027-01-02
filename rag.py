"""Recuperación de documentación técnica desde ChromaDB."""

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from config import CHROMA_DB_PATH, COLLECTION_NAME, EMBEDDING_MODEL
from esquemas import DocumentoTecnico, Especificacion, PRD


def construir_consulta_tecnica(prd: PRD, preferencias: list[str]) -> str:
    """Construye la consulta semántica con el producto y las preferencias técnicas."""
    secciones = [
        "Tecnologías, arquitectura, datos, despliegue, seguridad e integración "
        "adecuados para este producto.",
        prd.introduccion,
    ]
    if prd.objetivos:
        secciones.append("Objetivos: " + "; ".join(prd.objetivos))
    if preferencias:
        secciones.append("Preferencias técnicas: " + "; ".join(preferencias))
    return "\n".join(secciones)


def construir_consulta_plan(
    especificacion: Especificacion, tecnico: DocumentoTecnico, mensajes: list[dict],
) -> str:
    secciones = [
        "Documentación técnica para implementar y verificar esta historia.",
        f"Historia: {especificacion.historia.titulo}. {especificacion.historia.enunciado}",
        f"Alcance: {especificacion.alcance}",
        "Requisitos: " + "; ".join(r.descripcion for r in especificacion.requisitos_funcionales),
        "Tecnologías y estado: " + "; ".join(
            f"{t.nombre} ({t.estado}): {t.funcion}" for t in tecnico.tecnologias
        ),
    ]
    pregunta = ""
    for mensaje in mensajes:
        if mensaje["rol"] == "assistant":
            pregunta = mensaje["contenido"]
        elif mensaje["rol"] == "user":
            if pregunta:
                secciones.append("Intervención anterior del asistente: " + pregunta)
            secciones.append("Respuesta del usuario: " + mensaje["contenido"])
            pregunta = ""
    return "\n".join(secciones)


def formatear_contexto_recuperado(documentos: list[Document]) -> str:
    """Añade identificadores de fuente al texto que se entrega a la cadena técnica."""
    if not documentos:
        raise ValueError("La recuperación no devolvió fragmentos técnicos.")

    fragmentos: list[str] = []
    for documento in documentos:
        fuente = documento.metadata.get("source")
        indice = documento.metadata.get("chunk_index")
        if not fuente or indice is None:
            raise ValueError(
                "Un fragmento recuperado no contiene fuente e índice válidos."
            )
        fragmentos.append(
            f"[Fuente: {fuente} | Fragmento: {indice}]\n{documento.page_content}"
        )
    return "\n\n---\n\n".join(fragmentos)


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
