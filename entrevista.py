"""Estado técnico de una sesión. El historial conserva también los turnos sustituidos."""

import unicodedata

from esquemas import TurnoTecnico


def _normalizar_tema(tema: str) -> str:
    sin_tildes = "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", tema.casefold())
        if not unicodedata.combining(caracter)
    )
    return " ".join(sin_tildes.split())


def aplicar_turno(vigentes: dict, turno: TurnoTecnico, pregunta: str, respuesta: str) -> dict:
    """Una corrección reemplaza su tema y conserva los restantes."""
    resultado = vigentes.copy()
    for cambio in turno.cambios:
        clave = _normalizar_tema(cambio.tema)
        resultado[clave] = {
            **cambio.model_dump(),
            "pregunta": pregunta,
            "respuesta": respuesta,
        }
    return resultado


def _resumen(dato: dict) -> str:
    return f"{dato['tema']} ({dato['estado']}): {dato['detalle']}"


def resumir_decisiones(vigentes: dict) -> list[str]:
    """La búsqueda solo recibe la interpretación vigente de cada tema."""
    return [_resumen(dato) for dato in vigentes.values()]


def contexto_generador(vigentes: dict, preferencias: list[str]) -> str:
    """Incluye la evidencia de cada interpretación sin rescatar acuerdos sustituidos."""
    decisiones = [
        f"- {_resumen(dato)}\n  Pregunta o contexto: {dato['pregunta']}\n"
        f"  Respuesta del usuario: {dato['respuesta']}"
        for dato in vigentes.values()
    ]
    aclaraciones = [
        "- Aclaración sin decisión estructurada (no asumir como confirmada): "
        f"{preferencia}"
        for preferencia in preferencias
    ]
    return "\n\n".join([*decisiones, *aclaraciones])
