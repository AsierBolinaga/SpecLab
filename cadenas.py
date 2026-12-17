from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from esquemas import DocumentoTecnico, PRD
from prompts import (
    CONVERSACION_PRODUCTO_PROMPT,
    CONVERSACION_TECNICA_PROMPT,
    DOCUMENTO_TECNICO_PROMPT,
    PRD_PROMPT,
)


def responder_conversacion(mensaje: str, historial: list[BaseMessage], fase: str,
                            llm: ChatGoogleGenerativeAI) -> str:
    """Ejecuta la cadena de conversación adecuada para la fase controlada por Python."""
    prompt = CONVERSACION_PRODUCTO_PROMPT if fase == "producto" else CONVERSACION_TECNICA_PROMPT
    cadena = prompt | llm
    respuesta = cadena.invoke({"historial": historial, "mensaje": mensaje})
    return respuesta.text


def generar_prd(historial: list[BaseMessage], llm: ChatGoogleGenerativeAI) -> PRD:
    """Genera y valida el PRD estructurado a partir del hilo de producto."""
    cadena = PRD_PROMPT | llm.with_structured_output(PRD)
    resultado = cadena.invoke({"historial": historial})
    return PRD.model_validate(resultado)


def generar_documento_tecnico(
    prd_markdown: str,
    preferencias: str,
    contexto: str,
    fuentes_disponibles: list[str],
    llm: ChatGoogleGenerativeAI,
) -> DocumentoTecnico:
    """Genera y valida el documento técnico, limitando citas a fuentes recuperadas."""
    cadena = DOCUMENTO_TECNICO_PROMPT | llm.with_structured_output(DocumentoTecnico)
    resultado = cadena.invoke(
        {
            "prd": prd_markdown,
            "preferencias": preferencias,
            "contexto": contexto,
        }
    )
    documento = DocumentoTecnico.model_validate(resultado)
    if not documento.fuentes:
        raise ValueError("El documento técnico no incluye fuentes recuperadas.")

    fuentes_permitidas = set(fuentes_disponibles)
    fuentes_desconocidas = sorted(
        {
            fuente.fuente
            for fuente in documento.fuentes
            if fuente.fuente not in fuentes_permitidas
        }
    )
    if fuentes_desconocidas:
        raise ValueError(
            "El modelo ha citado fuentes que no se recuperaron: "
            + ", ".join(fuentes_desconocidas)
        )
    return documento
