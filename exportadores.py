"""Exportaciones deterministas desde datos validados: no requieren un LLM."""

from esquemas import PRD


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
    lineas.extend(["", "## Casos de uso", ""])

    for caso in prd.casos_uso:
        lineas.extend(
            [
                f"### {caso.identificador}: {caso.nombre}",
                "",
                f"**Actor:** {caso.actor}",
                "",
                caso.descripcion,
                "",
            ]
        )

    lineas.extend(["## Historias de usuario", ""])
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


def documento_tecnico_a_markdown(documento) -> str:
    pass


def historias_a_csv(prd) -> str:
    pass
