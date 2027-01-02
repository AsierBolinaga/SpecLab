"""Exportaciones deterministas desde datos validados: no requieren un LLM."""

import csv
from io import StringIO
import re
import unicodedata

from markdown_it import MarkdownIt

from esquemas import DocumentoTecnico, Especificacion, ListaTareas, Plan, PRD


def secciones_markdown(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """Separa los encabezados de nivel 2 sin dividir bloques de código o comentarios."""
    lineas = markdown.splitlines(keepends=True)
    tokens = MarkdownIt("commonmark").parse(markdown)
    encabezados = [
        (token.map, tokens[indice + 1].content)
        for indice, token in enumerate(tokens)
        if token.type == "heading_open" and token.tag == "h2"
        and token.level == 0 and token.map is not None
    ]
    if not encabezados:
        return markdown, []
    preambulo = "".join(lineas[:encabezados[0][0][0]])
    secciones = []
    for indice, (posicion, titulo) in enumerate(encabezados):
        fin = encabezados[indice + 1][0][0] if indice + 1 < len(encabezados) else len(lineas)
        secciones.append((titulo, "".join(lineas[posicion[1]:fin])))
    return preambulo, secciones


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
    if not documento.fuentes:
        lineas.append(
            "**Advertencia:** El documento técnico no cita fuentes recuperadas. "
            f"Motivo indicado por el modelo: {documento.motivo_sin_fuentes}"
        )

    lineas.extend(["", "## Decisiones pendientes", ""])
    lineas.extend(f"- {decision}" for decision in documento.decisiones_pendientes)
    return "\n".join(lineas).rstrip() + "\n"


def especificacion_a_markdown(especificacion: Especificacion) -> str:
    historia = especificacion.historia
    lineas = [
        f"# Especificación · {historia.identificador} · {historia.titulo}",
        "",
        "## Historia de usuario y alcance",
        "",
        historia.enunciado,
        "",
        f"**Caso de uso asociado:** {historia.caso_uso_asociado}",
        "",
        "**Criterios originales del PRD:**",
        "",
        *(f"- {criterio}" for criterio in historia.criterios_aceptacion),
        "",
        "**Alcance:**",
        "",
        especificacion.alcance,
        "",
        "**Fuera de alcance:**",
        "",
        *(f"- {item}" for item in especificacion.fuera_de_alcance or ["No indicado."]),
        "",
        "## Escenarios de uso",
        "",
        *(f"- **Principal:** {item}" for item in especificacion.escenarios_principales),
        *(f"- **Alternativo:** {item}" for item in especificacion.escenarios_alternativos),
        "",
        "## Requisitos funcionales",
        "",
        *(f"- **{item.identificador}:** {item.descripcion}"
          for item in especificacion.requisitos_funcionales),
        "",
        "## Criterios de aceptación",
        "",
        *(f"{indice}. **Given** {item.dado}, **When** {item.cuando}, "
          f"**Then** {item.entonces}"
          for indice, item in enumerate(especificacion.criterios_aceptacion, start=1)),
        "",
        "## Casos límite",
        "",
        *(f"- {item}" for item in especificacion.casos_limite or ["Pendientes de concretar."]),
        "",
        "## Supuestos y cuestiones pendientes",
        "",
        *(f"- {item}" for item in especificacion.supuestos_pendientes or ["Ninguno indicado."]),
    ]
    return "\n".join(lineas).rstrip() + "\n"


def nombre_archivo_especificacion(historia: PRD.HistoriaUsuario) -> str:
    titulo = unicodedata.normalize("NFKD", historia.titulo.casefold())
    titulo = "".join(caracter for caracter in titulo if not unicodedata.combining(caracter))
    titulo = re.sub(r"[^a-z0-9]+", "_", titulo).strip("_")[:100].rstrip("_") or "historia"
    numero = int(historia.identificador.removeprefix("HU-"))
    return f"{numero:03d}_{titulo}_spec.md"


def nombre_archivo_plan(historia: PRD.HistoriaUsuario) -> str:
    return nombre_archivo_especificacion(historia).removesuffix("_spec.md") + "_plan.md"


def nombre_archivo_tareas(historia: PRD.HistoriaUsuario) -> str:
    return nombre_archivo_especificacion(historia).removesuffix("_spec.md") + "_tasks.md"


def _una_linea(texto: str) -> str:
    # Un salto de línea rompería la lista o el encabezado que lo contiene.
    return " ".join(texto.split())


def tareas_a_markdown(tareas: ListaTareas) -> str:
    historia = tareas.historia
    lineas = [
        f"# Tareas · {historia.identificador} · {historia.titulo}", "",
        f"[Especificación]({nombre_archivo_especificacion(historia)}) · "
        f"[Plan]({nombre_archivo_plan(historia)})",
    ]
    for numero, fase in enumerate(tareas.fases, start=1):
        lineas.extend(["", f"## Fase {numero} · {_una_linea(fase)}", ""])
        for tarea in (t for t in tareas.tareas if t.fase == numero):
            lineas.extend([
                f"- [ ] {tarea.identificador} [{historia.identificador}] "
                f"{_una_linea(tarea.descripcion)}",
                f"  - Requisitos: {', '.join(tarea.requisitos)}",
                f"  - Depende de: {', '.join(tarea.depende_de) or 'ninguna'}",
                f"  - Verificación: {_una_linea(tarea.verificacion)}",
            ])
    lineas.extend([
        "", "## Supuestos y cuestiones pendientes", "",
        *(f"- {_una_linea(item)}" for item in tareas.supuestos_pendientes or ["Ninguno indicado."]),
    ])
    return "\n".join(lineas).rstrip() + "\n"


def plan_a_markdown(plan: Plan) -> str:
    historia = plan.historia
    lineas = [
        f"# Plan · {historia.identificador} · {historia.titulo}", "",
        f"[Especificación]({nombre_archivo_especificacion(historia)})", "",
        "## Resumen", "", plan.resumen, "",
        "## Contexto técnico", "", plan.contexto_tecnico, "",
        "## Componentes afectados", "", *(f"- {item}" for item in plan.componentes), "",
        "## Fases", "", *(f"{i}. {item}" for i, item in enumerate(plan.fases, 1)), "",
        "## Dependencias", "", *(f"- {item}" for item in plan.dependencias or ["Ninguna indicada."]), "",
        "## Verificación", "", *(f"- {item}" for item in plan.verificacion), "",
        "## Supuestos y cuestiones pendientes", "",
        *(f"- {item}" for item in plan.supuestos_pendientes or ["Ninguno indicado."]), "",
        "## Fuentes técnicas", "",
        *(f"- **{fuente.fuente}:** {fuente.uso}" for fuente in plan.fuentes),
    ]
    if not plan.fuentes:
        lineas.append(
            "**Advertencia:** El plan no cita fuentes recuperadas. "
            f"Motivo indicado por el modelo: {plan.motivo_sin_fuentes}"
        )
    return "\n".join(lineas).rstrip() + "\n"


def prefijo_proyecto(nombre: str) -> str:
    nombre = unicodedata.normalize("NFKD", nombre.strip().casefold())
    nombre = "".join(caracter for caracter in nombre if not unicodedata.combining(caracter))
    nombre = "".join(caracter if caracter.isalnum() else "_" for caracter in nombre)
    nombre = re.sub(r"_+", "_", nombre).strip("_")[:60].rstrip("_")
    if not nombre:
        raise ValueError("El nombre del proyecto debe incluir alguna letra o número.")
    return nombre


def nombre_archivo_proyecto(nombre: str, archivo: str) -> str:
    return f"{prefijo_proyecto(nombre)}_{archivo}"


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
