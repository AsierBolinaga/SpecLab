"""Comprobaciones de contenido antes de publicar un documento en la sesión."""

import re

from esquemas import DocumentoTecnico, Especificacion, ListaTareas, Plan, PRD


class ErrorDocumento(ValueError):
    """Diagnóstico de campo apto para la interfaz, sin volcar datos del proveedor."""


def _comprobar_campos(datos, ruta: str) -> None:
    """Los modelos admiten borradores. Al publicar se exige contenido útil."""
    if isinstance(datos, dict):
        for nombre, valor in datos.items():
            _comprobar_campos(valor, f"{ruta}.{nombre}")
    elif isinstance(datos, list):
        if not datos and ruta != "tecnico.decisiones_pendientes":
            raise ErrorDocumento(f"{ruta} necesita al menos un elemento.")
        for indice, valor in enumerate(datos, start=1):
            _comprobar_campos(valor, f"{ruta}[{indice}]")
    elif isinstance(datos, str) and not datos.strip():
        raise ErrorDocumento(f"{ruta} está vacío.")


def ids_prd(prd: PRD | None) -> set[str]:
    if prd is None:
        return set()
    return {elemento.identificador for elemento in [*prd.casos_uso, *prd.historias_usuario]}


def _clave(texto: str) -> str:
    return " ".join(texto.casefold().split())


def _validar_ids(elementos, anteriores, prefijo, campo, anclas, reservados):
    """Detecta IDs inválidos y renumeraciones apoyándose en anclas de contenido."""
    activos = {elemento.identificador for elemento in anteriores}
    vistos = set()
    for pos, elemento in enumerate(elementos, start=1):
        ruta = f"prd.{campo}[{pos}].identificador"
        codigo = elemento.identificador
        if not re.fullmatch(rf"{prefijo}-(?:0[1-9]|[1-9][0-9]+)", codigo):
            raise ErrorDocumento(f"{ruta} debe tener el formato {prefijo}-01.")
        if codigo in vistos:
            raise ErrorDocumento(f"{ruta} repite el ID {codigo}.")
        if codigo in reservados and codigo not in activos:
            raise ErrorDocumento(f"{ruta} reutiliza el ID retirado {codigo}.")
        vistos.add(codigo)

    ids_actuales = {elemento.identificador for elemento in elementos}
    for anterior in anteriores:
        coincidencias_completas = [
            elemento
            for elemento in elementos
            if all(
                _clave(getattr(elemento, atributo))
                == _clave(getattr(anterior, atributo))
                for atributo in anclas
            )
        ]
        renumerado = next(
            (
                elemento
                for elemento in coincidencias_completas
                if elemento.identificador != anterior.identificador
            ),
            None,
        )
        if renumerado is None and anterior.identificador not in ids_actuales:
            for atributo in anclas:
                coincidencias = [
                    elemento
                    for elemento in elementos
                    if _clave(getattr(elemento, atributo))
                    == _clave(getattr(anterior, atributo))
                ]
                if len(coincidencias) == 1:
                    renumerado = coincidencias[0]
                    break
        if renumerado is not None:
            pos = next(
                indice
                for indice, elemento in enumerate(elementos, start=1)
                if elemento is renumerado
            )
            raise ErrorDocumento(
                f"prd.{campo}[{pos}] cambió de {anterior.identificador} a "
                f"{renumerado.identificador}. Conserva el ID anterior."
            )


def _resumen_elementos(etiqueta: str, elementos: list[str]) -> str:
    if not elementos:
        return ""
    return f"{etiqueta}: {', '.join(elementos)}"


def resumir_cambios_prd(anterior: PRD | None, nuevo: PRD) -> str:
    """Resume altas, bajas y cambios de contenido por identificador."""
    if anterior is None:
        return "Es la primera versión del PRD."

    cambios = []
    for nombre, antes, despues in (
        ("casos de uso", anterior.casos_uso, nuevo.casos_uso),
        ("historias", anterior.historias_usuario, nuevo.historias_usuario),
    ):
        mapa_antes = {elemento.identificador: elemento for elemento in antes}
        mapa_despues = {elemento.identificador: elemento for elemento in despues}
        anadidos = sorted(mapa_despues.keys() - mapa_antes.keys())
        eliminados = sorted(mapa_antes.keys() - mapa_despues.keys())
        modificados = sorted(
            identificador
            for identificador in mapa_antes.keys() & mapa_despues.keys()
            if mapa_antes[identificador].model_dump()
            != mapa_despues[identificador].model_dump()
        )
        cambios.extend(
            texto
            for texto in (
                _resumen_elementos(f"{nombre} añadidos", anadidos),
                _resumen_elementos(f"{nombre} eliminados", eliminados),
                _resumen_elementos(f"{nombre} modificados", modificados),
            )
            if texto
        )
    return "; ".join(cambios) if cambios else "Sin cambios respecto a la versión anterior."


def validar_prd(prd: PRD, anterior: PRD | None = None, reservados=()) -> None:
    _comprobar_campos(prd.model_dump(), "prd")
    _validar_ids(prd.casos_uso, anterior.casos_uso if anterior else [],
                 "CU", "casos_uso", ("nombre", "descripcion"), reservados)
    _validar_ids(prd.historias_usuario, anterior.historias_usuario if anterior else [],
                 "HU", "historias_usuario", ("titulo", "enunciado"), reservados)
    casos = {caso.identificador for caso in prd.casos_uso}
    for historia in prd.historias_usuario:
        if historia.caso_uso_asociado not in casos:
            raise ErrorDocumento(
                f"{historia.identificador}.caso_uso_asociado apunta a un caso inexistente."
            )


def validar_tecnico(documento: DocumentoTecnico, fuentes: list[str]) -> None:
    _comprobar_campos(
        documento.model_dump(exclude={"fuentes", "motivo_sin_fuentes"}), "tecnico"
    )
    if not documento.fuentes:
        _comprobar_campos(documento.motivo_sin_fuentes, "tecnico.motivo_sin_fuentes")
    elif documento.motivo_sin_fuentes.strip():
        raise ErrorDocumento("tecnico.motivo_sin_fuentes debe estar vacío si hay fuentes.")
    disponibles = set(fuentes)
    for indice, cita in enumerate(documento.fuentes, start=1):
        _comprobar_campos(cita.model_dump(), f"tecnico.fuentes[{indice}]")
        if cita.fuente not in disponibles:
            raise ErrorDocumento(
                f"tecnico.fuentes[{indice}] contiene referencias que no se recuperaron."
            )


def validar_especificacion(
    especificacion: Especificacion, historia: PRD.HistoriaUsuario, *,
    anterior: Especificacion | None = None, reservados=(),
) -> None:
    if especificacion.historia != historia:
        raise ErrorDocumento("La historia de la especificación no coincide con el PRD.")
    datos = especificacion.model_dump()
    for campo in ("alcance", "escenarios_principales", "requisitos_funcionales",
                  "criterios_aceptacion"):
        _comprobar_campos(datos[campo], f"especificacion.{campo}")
    for campo in ("fuera_de_alcance", "escenarios_alternativos", "casos_limite",
                  "supuestos_pendientes"):
        for indice, valor in enumerate(datos[campo], start=1):
            _comprobar_campos(valor, f"especificacion.{campo}[{indice}]")
    vistos = set()
    anteriores = {
        requisito.identificador: requisito
        for requisito in anterior.requisitos_funcionales
    } if anterior else {}
    for requisito in especificacion.requisitos_funcionales:
        if not re.fullmatch(r"RF-(?:00[1-9]|0[1-9][0-9]|[1-9][0-9]{2,})",
                            requisito.identificador):
            raise ErrorDocumento("Los requisitos deben usar identificadores como RF-001.")
        if requisito.identificador in vistos:
            raise ErrorDocumento(f"El requisito {requisito.identificador} está duplicado.")
        if requisito.identificador in reservados and requisito.identificador not in anteriores:
            raise ErrorDocumento(f"El requisito {requisito.identificador} reutiliza un ID retirado.")
        vistos.add(requisito.identificador)
    if anterior:
        for previo in anterior.requisitos_funcionales:
            coincidencias = [
                requisito for requisito in especificacion.requisitos_funcionales
                if _clave(requisito.descripcion) == _clave(previo.descripcion)
            ]
            anteriores_iguales = [
                requisito for requisito in anterior.requisitos_funcionales
                if _clave(requisito.descripcion) == _clave(previo.descripcion)
            ]
            if (len(coincidencias) == len(anteriores_iguales) == 1
                    and coincidencias[0].identificador != previo.identificador):
                raise ErrorDocumento(
                    f"El requisito {previo.identificador} cambió a "
                    f"{coincidencias[0].identificador}. Conserva el ID anterior."
                )


def validar_plan(plan: Plan, historia: PRD.HistoriaUsuario, fuentes: list[str]) -> None:
    if plan.historia != historia:
        raise ErrorDocumento("La historia del plan no coincide con la especificación.")
    datos = plan.model_dump()
    for campo in ("resumen", "contexto_tecnico", "componentes", "fases", "verificacion"):
        _comprobar_campos(datos[campo], f"plan.{campo}")
    if not plan.fuentes:
        _comprobar_campos(plan.motivo_sin_fuentes, "plan.motivo_sin_fuentes")
    elif plan.motivo_sin_fuentes.strip():
        raise ErrorDocumento("plan.motivo_sin_fuentes debe estar vacío si hay fuentes.")
    for campo in ("dependencias", "supuestos_pendientes"):
        for indice, valor in enumerate(datos[campo], start=1):
            _comprobar_campos(valor, f"plan.{campo}[{indice}]")
    for indice, cita in enumerate(plan.fuentes, start=1):
        _comprobar_campos(cita.model_dump(), f"plan.fuentes[{indice}]")
        if cita.fuente not in fuentes:
            raise ErrorDocumento(f"plan.fuentes[{indice}] cita una fuente no recuperada.")


def validar_tareas(tareas: ListaTareas, especificacion: Especificacion, plan: Plan) -> None:
    """Comprueba la trazabilidad con la especificación y el plan, no el sentido del texto.

    Reúne todos los errores para que el modelo pueda corregirlos de una vez.
    """
    if tareas.historia != especificacion.historia:
        raise ErrorDocumento("La historia de las tareas no coincide con la especificación.")
    if tareas.fases != plan.fases:
        raise ErrorDocumento("Las fases de las tareas no coinciden con las del plan.")
    if not tareas.tareas:
        raise ErrorDocumento("tareas.tareas necesita al menos un elemento.")
    requisitos = {r.identificador for r in especificacion.requisitos_funcionales}
    errores: list[str] = []
    anteriores: list[str] = []
    cubiertos: set[str] = set()
    fase_anterior = 1
    for posicion, tarea in enumerate(tareas.tareas, start=1):
        identificador = f"T{posicion:03d}"
        if tarea.identificador != identificador:
            errores.append(
                f"Las tareas deben numerarse T001, T002…: se esperaba {identificador}."
            )
        for campo in ("descripcion", "verificacion"):
            if not getattr(tarea, campo).strip():
                errores.append(f"{identificador}.{campo} está vacío.")
        if not 1 <= tarea.fase <= len(plan.fases):
            errores.append(f"{identificador}.fase no corresponde a ninguna fase del plan.")
        elif tarea.fase < fase_anterior:
            errores.append(f"{identificador} está fuera del orden de las fases del plan.")
        else:
            fase_anterior = tarea.fase
        if not tarea.requisitos:
            errores.append(f"{identificador} no indica los requisitos que cubre.")
        inexistentes = [r for r in tarea.requisitos if r not in requisitos]
        if inexistentes:
            errores.append(
                f"{identificador} cita requisitos inexistentes: {', '.join(inexistentes)}."
            )
        # Solo se admiten dependencias anteriores, lo que impide ciclos.
        invalidas = [d for d in tarea.depende_de if d not in anteriores]
        if invalidas:
            errores.append(
                f"{identificador} depende de tareas que no son anteriores: {', '.join(invalidas)}."
            )
        anteriores.append(identificador)
        cubiertos.update(tarea.requisitos)
    sin_cubrir = sorted(requisitos - cubiertos)
    if sin_cubrir:
        errores.append(f"Hay requisitos sin tareas: {', '.join(sin_cubrir)}.")
    vacias = sorted(set(range(1, len(plan.fases) + 1)) - {t.fase for t in tareas.tareas})
    if vacias:
        errores.append(
            f"Hay fases del plan sin tareas: {', '.join(str(numero) for numero in vacias)}."
        )
    for indice, valor in enumerate(tareas.supuestos_pendientes, start=1):
        if not valor.strip():
            errores.append(f"tareas.supuestos_pendientes[{indice}] está vacío.")
    if errores:
        raise ErrorDocumento(" ".join(errores))


def cambios_ambiguos_requisitos(anterior: Especificacion, nuevo: Especificacion) -> list[tuple[str, str, str]]:
    antes = {r.identificador: r.descripcion for r in anterior.requisitos_funcionales}
    despues = {r.identificador: r.descripcion for r in nuevo.requisitos_funcionales}
    cambios = [
        (identificador, antes[identificador], despues[identificador])
        for identificador in sorted(antes.keys() & despues.keys())
        if antes[identificador].strip() != despues[identificador].strip()
    ]
    retirados = antes.keys() - despues.keys()
    nuevos = despues.keys() - antes.keys()
    cambios.extend((identificador, antes[identificador], "(eliminado)")
                   for identificador in sorted(retirados))
    cambios.extend((identificador, "(nuevo)", despues[identificador])
                   for identificador in sorted(nuevos))
    return cambios
