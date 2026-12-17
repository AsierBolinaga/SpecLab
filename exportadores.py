"""Exportaciones deterministas desde datos validados: no requieren un LLM."""

import csv
from io import StringIO

from esquemas import DocumentoTecnico, PRD


def _celda_tabla(valor: str) -> str:
    return valor.replace("|", r"\|").replace("\r\n", "\n").replace("\n", "<br>")


def prd_a_markdown(prd: PRD) -> str:
    """Convierte un PRD validado a Markdown sin volver a llamar al modelo."""
    lineas = [
        "# PRD",
        "",
        "## Introducción",
        "",
        prd.introduccion,
        "",
        "## Objetivos",
        "",
    ]
    lineas.extend(f"- {objetivo}" for objetivo in prd.objetivos)
    lineas.extend(
        [
            "",
            "## Casos de uso",
            "",
            "| Identificador | Nombre | Actor | Descripción |",
            "|---|---|---|---|",
        ]
    )

    for caso in prd.casos_uso:
        celdas = (
            caso.identificador,
            caso.nombre,
            caso.actor,
            caso.descripcion,
        )
        lineas.append("| " + " | ".join(_celda_tabla(celda) for celda in celdas) + " |")

    lineas.extend(["", "## Historias de usuario", ""])
    for historia in prd.historias_usuario:
        lineas.extend(
            [
                f"### {historia.identificador}: {historia.titulo}",
                "",
                f"**Caso de uso asociado:** {historia.caso_uso_asociado}",
                "",
                historia.enunciado,
                "",
                "**Criterios de aceptación:**",
                "",
            ]
        )
        lineas.extend(
            f"- {criterio}" for criterio in historia.criterios_aceptacion
        )
        lineas.append("")

    return "\n".join(lineas).rstrip() + "\n"


def documento_tecnico_a_markdown(documento: DocumentoTecnico) -> str:
    """Convierte una propuesta técnica validada a Markdown."""
    lineas = [
        "# Documento técnico",
        "",
        "## Contexto y restricciones",
        "",
        documento.contexto_restricciones,
        "",
        "## Tecnologías seleccionadas",
        "",
    ]
    for tecnologia in documento.tecnologias:
        lineas.extend(
            [
                f"### {tecnologia.nombre}",
                "",
                f"**Función:** {tecnologia.funcion}",
                "",
                f"**Estado:** {tecnologia.estado}",
                "",
                f"**Justificación:** {tecnologia.justificacion}",
                "",
            ]
        )

    lineas.extend(
        [
            "## Organización e integración",
            "",
            documento.organizacion_integracion,
            "",
            "## Reglas de desarrollo",
            "",
        ]
    )
    lineas.extend(f"- {regla}" for regla in documento.reglas_desarrollo)
    lineas.extend(["", "## Fuentes técnicas", ""])
    for fuente in documento.fuentes:
        lineas.extend(
            [
                f"- **{fuente.fuente}:** {fuente.uso}",
            ]
        )

    lineas.extend(["", "## Decisiones pendientes", ""])
    lineas.extend(f"- {decision}" for decision in documento.decisiones_pendientes)
    return "\n".join(lineas).rstrip() + "\n"


def historias_a_csv(prd: PRD) -> str:
    """Convierte las historias de un PRD validado a filas CSV."""
    salida = StringIO(newline="")
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(
        [
            "Identificador",
            "Summary",
            "Caso de uso asociado",
            "Enunciado",
            "Criterios de aceptación",
        ]
    )
    for historia in prd.historias_usuario:
        escritor.writerow(
            [
                historia.identificador,
                historia.titulo,
                historia.caso_uso_asociado,
                historia.enunciado,
                "\n".join(historia.criterios_aceptacion),
            ]
        )
    return salida.getvalue()
