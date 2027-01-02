"""Markdown que SpecLab puede volver a cargar sin llamar al modelo.

Cada archivo contiene el Markdown legible y, al final, un comentario HTML con
los datos estructurados. Los visores de Markdown no muestran el comentario. Al
cargar, el texto visible debe coincidir con el que generan esos datos.
"""

from dataclasses import dataclass, field
import hashlib
from io import BytesIO
import json
import re
from typing import Literal
import zipfile
import zlib

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError

from esquemas import (
    DecisionesPlan, DocumentoTecnico, Especificacion, EstadoDecision, ListaTareas, Plan, PRD,
    normalizar_tema,
)
from exportadores import (
    documento_tecnico_a_markdown,
    especificacion_a_markdown,
    historias_a_csv,
    nombre_archivo_especificacion,
    nombre_archivo_plan,
    nombre_archivo_proyecto,
    nombre_archivo_tareas,
    plan_a_markdown,
    prd_a_markdown,
    prefijo_proyecto,
    tareas_a_markdown,
)
from validacion import (
    ErrorDocumento, ids_prd, validar_especificacion, validar_plan, validar_prd, validar_tareas,
    validar_tecnico,
)

FORMATO = "speclab"
VERSION = 1
_INICIO = "<!-- speclab:datos"
_FIN = "-->"
_PATRON_ID = re.compile(r"(?:CU|HU)-(?:0[1-9]|[1-9][0-9]+)")
_PATRON_RF = re.compile(r"RF-(?:00[1-9]|0[1-9][0-9]|[1-9][0-9]{2,})")
_NOMBRES = {"prd": "un PRD", "tecnico": "un documento técnico",
            "especificacion": "una especificación", "plan": "un plan",
            "tareas": "una lista de tareas"}
_LIMITE_ZIP = 50 * 1024 * 1024
_MAX_ARCHIVOS_ZIP = 1000
_PATRON_SPEC_ZIP = re.compile(r"(?:\w{1,60}_)?[0-9]{3,}_[a-z0-9_]+_spec\.md")
_PATRON_PLAN_ZIP = re.compile(r"(?:\w{1,60}_)?[0-9]{3,}_[a-z0-9_]+_plan\.md")
_PATRON_TAREAS_ZIP = re.compile(r"(?:\w{1,60}_)?[0-9]{3,}_[a-z0-9_]+_tasks\.md")
_PATRON_PREFIJO_ZIP = re.compile(r"\w{1,60}")


class ErrorCarga(ValueError):
    """Motivo apto para la interfaz por el que no se puede cargar un proyecto."""


class _Cabecera(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formato: Literal["speclab"] = FORMATO
    version: int = VERSION
    proyecto: str = Field(min_length=1)


class _DatosPRD(_Cabecera):
    tipo: Literal["prd"] = "prd"
    prd: PRD
    ids_retirados: list[str]
    nombre_proyecto: str | None = Field(default=None, max_length=100)


class DecisionGuardada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tema: str = Field(min_length=1)
    estado: EstadoDecision
    detalle: str = Field(min_length=1)
    pregunta: str
    respuesta: str = Field(min_length=1)


class FuenteGuardada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    chunk_index: int
    contenido: str


class _DatosTecnico(_Cabecera):
    tipo: Literal["tecnico"] = "tecnico"
    prd_revision: str = Field(min_length=1)
    documento: DocumentoTecnico
    decisiones: list[DecisionGuardada]
    aclaraciones: list[str]
    fuentes_recuperadas: list[FuenteGuardada]


class MensajeEspecificacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rol: Literal["user", "assistant"]
    contenido: str = Field(min_length=1)


class _DatosEspecificacion(_Cabecera):
    tipo: Literal["especificacion"] = "especificacion"
    prd_revision: str = Field(min_length=1)
    tecnico_revision: str = Field(min_length=1)
    especificacion: Especificacion
    mensajes: list[MensajeEspecificacion]
    ids_retirados: list[str] = Field(default_factory=list)


class _DatosPlan(_Cabecera):
    tipo: Literal["plan"] = "plan"
    prd_revision: str = Field(min_length=1)
    tecnico_revision: str = Field(min_length=1)
    especificacion_revision: str = Field(min_length=1)
    plan: Plan
    mensajes: list[MensajeEspecificacion]
    fuentes_recuperadas: list[FuenteGuardada]
    decisiones_rag: DecisionesPlan | None = None
    _motivo_migrado: str | None = PrivateAttr(default=None)


class _DatosTareas(_Cabecera):
    tipo: Literal["tareas"] = "tareas"
    prd_revision: str = Field(min_length=1)
    tecnico_revision: str = Field(min_length=1)
    especificacion_revision: str = Field(min_length=1)
    plan_revision: str = Field(min_length=1)
    tareas: ListaTareas
    mensajes: list[MensajeEspecificacion]


@dataclass
class TecnicoCargado:
    documento: DocumentoTecnico
    decisiones: dict
    aclaraciones: list[str]
    fuentes_recuperadas: list[dict]


@dataclass
class EspecificacionCargada:
    documento: Especificacion
    mensajes: list[dict]
    ids_reservados: set[str] = field(default_factory=set)


@dataclass
class PlanCargado:
    documento: Plan
    mensajes: list[dict]
    fuentes_recuperadas: list[dict]
    decisiones_rag: DecisionesPlan | None = None


@dataclass
class TareasCargadas:
    documento: ListaTareas
    mensajes: list[dict]


@dataclass(frozen=True)
class MigracionPlan:
    historia: str
    motivo_original: str


@dataclass
class ProyectoCargado:
    proyecto_id: str
    prd: PRD
    ids_reservados: set[str]
    tecnico: TecnicoCargado | None
    especificaciones: dict[str, EspecificacionCargada] = field(default_factory=dict)
    historias_csv: str | None = None
    nombre_proyecto: str | None = None
    planes: dict[str, PlanCargado] = field(default_factory=dict)
    migraciones_planes: list[MigracionPlan] = field(default_factory=list)
    tareas: dict[str, TareasCargadas] = field(default_factory=dict)


def _huella_modelo(modelo: BaseModel, *, excluir: set[str] | None = None) -> str:
    canonico = json.dumps(
        modelo.model_dump(mode="json", exclude=excluir),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def huella_prd(prd: PRD) -> str:
    """Identifica el contenido exacto de una revisión del PRD."""
    return _huella_modelo(prd)


def huella_tecnico(documento: DocumentoTecnico) -> str:
    excluir = {"motivo_sin_fuentes"} if not documento.motivo_sin_fuentes else None
    return _huella_modelo(documento, excluir=excluir)


def huella_especificacion(especificacion: Especificacion) -> str:
    return _huella_modelo(especificacion)


def huella_plan(plan: Plan) -> str:
    return _huella_modelo(plan)


def _componer(markdown: str, datos: BaseModel) -> str:
    # En JSON, < y > solo pueden aparecer dentro de cadenas. Escaparlos impide
    # que el contenido cierre el comentario o imite el marcador de inicio.
    excluir = set()
    if isinstance(datos, _DatosPRD) and datos.nombre_proyecto is None:
        excluir.add("nombre_proyecto")
    if isinstance(datos, _DatosEspecificacion) and not datos.ids_retirados:
        excluir.add("ids_retirados")
    if isinstance(datos, _DatosPlan) and datos.decisiones_rag is None:
        excluir.add("decisiones_rag")
    bloque = (
        json.dumps(datos.model_dump(mode="json", exclude=excluir), ensure_ascii=False, indent=2)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return f"{markdown.rstrip()}\n\n{_INICIO}\n{bloque}\n{_FIN}\n"


def exportar_prd(
    prd: PRD, proyecto_id: str, ids_reservados, *, nombre_proyecto: str | None = None
) -> str:
    if nombre_proyecto is not None:
        nombre_proyecto = nombre_proyecto.strip()
        prefijo_proyecto(nombre_proyecto)
    datos = _DatosPRD(
        proyecto=proyecto_id,
        prd=prd,
        ids_retirados=sorted(set(ids_reservados) - ids_prd(prd)),
        nombre_proyecto=nombre_proyecto,
    )
    return _componer(prd_a_markdown(prd), datos)


def exportar_tecnico(
    documento: DocumentoTecnico,
    proyecto_id: str,
    prd: PRD,
    decisiones: dict,
    aclaraciones: list[str],
    fuentes_recuperadas: list[dict],
) -> str:
    """Guarda también el contexto con el que se generó el documento."""
    datos = _DatosTecnico(
        proyecto=proyecto_id,
        prd_revision=huella_prd(prd),
        documento=documento,
        decisiones=list(decisiones.values()),
        aclaraciones=aclaraciones,
        fuentes_recuperadas=fuentes_recuperadas,
    )
    return _componer(documento_tecnico_a_markdown(documento), datos)


def exportar_especificacion(
    especificacion: Especificacion,
    proyecto_id: str,
    prd: PRD,
    tecnico: DocumentoTecnico,
    mensajes: list[dict],
    *,
    ids_reservados=(),
) -> str:
    activos = {requisito.identificador for requisito in especificacion.requisitos_funcionales}
    datos = _DatosEspecificacion(
        proyecto=proyecto_id,
        prd_revision=huella_prd(prd),
        tecnico_revision=huella_tecnico(tecnico),
        especificacion=especificacion,
        mensajes=mensajes,
        ids_retirados=sorted(set(ids_reservados) - activos),
    )
    return _componer(especificacion_a_markdown(especificacion), datos)


def exportar_plan(
    plan: Plan, proyecto_id: str, prd: PRD, tecnico: DocumentoTecnico,
    especificacion: Especificacion, mensajes: list[dict], fuentes_recuperadas: list[dict],
    *, decisiones_rag: DecisionesPlan | None = None,
) -> str:
    datos = _DatosPlan(
        proyecto=proyecto_id, prd_revision=huella_prd(prd),
        tecnico_revision=huella_tecnico(tecnico),
        especificacion_revision=huella_especificacion(especificacion),
        plan=plan, mensajes=mensajes, fuentes_recuperadas=fuentes_recuperadas,
        decisiones_rag=decisiones_rag,
    )
    return _componer(plan_a_markdown(plan), datos)


def exportar_tareas(
    tareas: ListaTareas, proyecto_id: str, prd: PRD, tecnico: DocumentoTecnico,
    especificacion: Especificacion, plan: Plan, mensajes: list[dict],
) -> str:
    datos = _DatosTareas(
        proyecto=proyecto_id, prd_revision=huella_prd(prd),
        tecnico_revision=huella_tecnico(tecnico),
        especificacion_revision=huella_especificacion(especificacion),
        plan_revision=huella_plan(plan), tareas=tareas, mensajes=mensajes,
    )
    return _componer(tareas_a_markdown(tareas), datos)


def _normalizar(texto: str) -> str:
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").strip()
    return "\n".join(linea.rstrip() for linea in texto.split("\n"))


def _separar(texto: str) -> tuple[str, dict]:
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    posicion = texto.rfind(_INICIO)
    if posicion == -1:
        raise ErrorCarga(
            "la versión del archivo no es compatible con esta versión de SpecLab."
        )
    resto = texto[posicion + len(_INICIO):]
    fin = resto.rfind(_FIN)
    if fin == -1 or resto[fin + len(_FIN):].strip():
        raise ErrorCarga("el bloque de datos de SpecLab está incompleto.")
    try:
        datos = json.loads(resto[:fin])
    except json.JSONDecodeError:
        raise ErrorCarga("el bloque de datos de SpecLab no es JSON válido.") from None
    if not isinstance(datos, dict):
        raise ErrorCarga("el bloque de datos de SpecLab no tiene la estructura esperada.")
    return texto[:posicion], datos


def _leer(texto: str, tipo: str, modelo: type[BaseModel]):
    visible, datos = _separar(texto)
    if datos.get("formato") != FORMATO:
        raise ErrorCarga("el bloque de datos no pertenece a SpecLab.")
    if datos.get("version") != VERSION:
        raise ErrorCarga(
            f"usa la versión {datos.get('version')!r} del formato y esta "
            f"aplicación lee la versión {VERSION}."
        )
    if datos.get("tipo") != tipo:
        encontrado = _NOMBRES.get(datos.get("tipo"), "otro tipo de documento")
        raise ErrorCarga(f"es {encontrado}, no {_NOMBRES[tipo]}.")
    try:
        return visible, modelo.model_validate(datos)
    except ValidationError as error:
        detalle = error.errors()[0]
        ruta = ".".join(str(parte) for parte in detalle["loc"])
        raise ErrorCarga(
            f"los datos no tienen la estructura esperada ({ruta}: {detalle['msg']})."
        ) from None


def _comprobar_texto(visible: str, esperado: str) -> None:
    # Si el texto se editó a mano, cargar los datos internos ignoraría ese cambio.
    if _normalizar(visible) != _normalizar(esperado):
        raise ErrorCarga(
            "el texto visible no coincide con sus datos internos; parece editado "
            "después de descargarlo. Carga el archivo original."
        )


def leer_prd(texto: str) -> _DatosPRD:
    visible, datos = _leer(texto, "prd", _DatosPRD)
    if datos.nombre_proyecto is not None:
        try:
            prefijo_proyecto(datos.nombre_proyecto)
        except ValueError as error:
            raise ErrorCarga(f"el nombre del proyecto no es válido: {error}") from None
    try:
        validar_prd(datos.prd)
    except ErrorDocumento as error:
        raise ErrorCarga(f"el PRD no es válido: {error}") from None
    retirados = set(datos.ids_retirados)
    invalidos = sorted(i for i in retirados if not _PATRON_ID.fullmatch(i))
    if invalidos:
        raise ErrorCarga(f"contiene IDs retirados con formato no válido: {', '.join(invalidos)}.")
    repetidos = sorted(retirados & ids_prd(datos.prd))
    if repetidos:
        raise ErrorCarga(f"marca como retirados IDs que siguen activos: {', '.join(repetidos)}.")
    _comprobar_texto(visible, prd_a_markdown(datos.prd))
    return datos


def leer_tecnico(texto: str) -> _DatosTecnico:
    visible, datos = _leer(texto, "tecnico", _DatosTecnico)
    # Se comprueba que las citas estén entre los fragmentos guardados con el
    # documento; al cargar no se vuelve a consultar el corpus.
    try:
        validar_tecnico(datos.documento, [f.source for f in datos.fuentes_recuperadas])
    except ErrorDocumento as error:
        raise ErrorCarga(f"el documento técnico no es válido: {error}") from None
    temas = [normalizar_tema(decision.tema) for decision in datos.decisiones]
    if len(temas) != len(set(temas)):
        raise ErrorCarga("contiene dos decisiones vigentes sobre el mismo tema.")
    _comprobar_texto(visible, documento_tecnico_a_markdown(datos.documento))
    return datos


def leer_especificacion(texto: str) -> _DatosEspecificacion:
    visible, datos = _leer(texto, "especificacion", _DatosEspecificacion)
    retirados = datos.ids_retirados
    if len(retirados) != len(set(retirados)) or any(not _PATRON_RF.fullmatch(i) for i in retirados):
        raise ErrorCarga("los IDs retirados de requisitos no son válidos.")
    try:
        validar_especificacion(
            datos.especificacion, datos.especificacion.historia, reservados=retirados,
        )
    except ErrorDocumento as error:
        raise ErrorCarga(f"la especificación no es válida: {error}") from None
    if any(not mensaje.contenido.strip() for mensaje in datos.mensajes):
        raise ErrorCarga("la entrevista contiene un mensaje vacío.")
    esperado = especificacion_a_markdown(datos.especificacion)
    anterior = esperado.replace(
        "## Casos límite\n\n- Pendientes de concretar.",
        "## Casos límite\n\n- Ninguno identificado.",
        1,
    )
    if datos.especificacion.casos_limite or _normalizar(visible) != _normalizar(anterior):
        _comprobar_texto(visible, esperado)
    return datos


def leer_plan(texto: str, *, permitir_migracion: bool = False) -> _DatosPlan:
    visible, datos = _leer(texto, "plan", _DatosPlan)
    _comprobar_texto(visible, plan_a_markdown(datos.plan))
    motivo = datos.plan.motivo_sin_fuentes if datos.plan.fuentes and datos.plan.motivo_sin_fuentes.strip() else None
    candidato = datos.plan.model_copy(update={"motivo_sin_fuentes": ""}) if motivo else datos.plan
    try:
        validar_plan(candidato, candidato.historia, [f.source for f in datos.fuentes_recuperadas])
    except ErrorDocumento as error:
        raise ErrorCarga(f"el plan no es válido: {error}") from None
    if any(not mensaje.contenido.strip() for mensaje in datos.mensajes):
        raise ErrorCarga("la entrevista contiene un mensaje vacío.")
    if motivo:
        if not permitir_migracion:
            raise ErrorCarga(
                "contiene fuentes y un motivo de ausencia de fuentes; "
                "requiere confirmación para migrar el plan."
            )
        datos.plan = candidato
        datos._motivo_migrado = motivo
    return datos


def leer_tareas(texto: str) -> _DatosTareas:
    """La trazabilidad se valida al cargar el proyecto, con su especificación y su plan."""
    visible, datos = _leer(texto, "tareas", _DatosTareas)
    _comprobar_texto(visible, tareas_a_markdown(datos.tareas))
    if any(not mensaje.contenido.strip() for mensaje in datos.mensajes):
        raise ErrorCarga("la entrevista contiene un mensaje vacío.")
    return datos


def _con_nombre(nombre: str, lector, texto: str):
    try:
        return lector(texto)
    except ErrorCarga as error:
        raise ErrorCarga(f"{nombre}: {error}") from None


def cargar_proyecto(
    texto_prd: str,
    texto_tecnico: str | None = None,
    textos_especificaciones: list[str] | None = None,
    textos_planes: list[str] | None = None,
    textos_tareas: list[str] | None = None,
    *,
    permitir_migracion: bool = False,
) -> ProyectoCargado:
    """Valida todos los archivos antes de devolver nada; no modifica la sesión."""
    prd = _con_nombre("PRD", leer_prd, texto_prd)
    proyecto = ProyectoCargado(
        proyecto_id=prd.proyecto,
        prd=prd.prd,
        ids_reservados=set(prd.ids_retirados) | ids_prd(prd.prd),
        tecnico=None,
        nombre_proyecto=prd.nombre_proyecto,
    )
    if texto_tecnico is None:
        if textos_especificaciones or textos_planes or textos_tareas:
            raise ErrorCarga(
                "Para cargar especificaciones, planes o tareas también se necesita el documento técnico."
            )
        return proyecto

    tecnico = _con_nombre("Documento técnico", leer_tecnico, texto_tecnico)
    if tecnico.proyecto != prd.proyecto:
        raise ErrorCarga("El PRD y el documento técnico pertenecen a proyectos distintos.")
    if tecnico.prd_revision != huella_prd(prd.prd):
        raise ErrorCarga(
            "El documento técnico se generó con otra revisión de este PRD. "
            "Carga solo el PRD y vuelve a generar el documento técnico."
        )
    proyecto.tecnico = TecnicoCargado(
        documento=tecnico.documento,
        decisiones={
            normalizar_tema(decision.tema): decision.model_dump()
            for decision in tecnico.decisiones
        },
        aclaraciones=list(tecnico.aclaraciones),
        fuentes_recuperadas=[fuente.model_dump() for fuente in tecnico.fuentes_recuperadas],
    )
    for indice, texto_especificacion in enumerate(textos_especificaciones or [], start=1):
        nombre = f"Especificación {indice}"
        especificacion = _con_nombre(
            nombre, leer_especificacion, texto_especificacion
        )
        if especificacion.proyecto != prd.proyecto:
            raise ErrorCarga(f"{nombre}: pertenece a otro proyecto.")
        if especificacion.prd_revision != huella_prd(prd.prd):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del PRD.")
        if especificacion.tecnico_revision != huella_tecnico(tecnico.documento):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del documento técnico.")
        historia = next(
            (h for h in prd.prd.historias_usuario
             if h.identificador == especificacion.especificacion.historia.identificador),
            None,
        )
        if historia is None or historia != especificacion.especificacion.historia:
            raise ErrorCarga(f"{nombre}: la historia no coincide con el PRD.")
        if historia.identificador in proyecto.especificaciones:
            raise ErrorCarga(
                f"{nombre}: hay varias especificaciones para {historia.identificador}. "
                "Carga solo una versión por historia."
            )
        proyecto.especificaciones[historia.identificador] = EspecificacionCargada(
            documento=especificacion.especificacion,
            mensajes=[mensaje.model_dump() for mensaje in especificacion.mensajes],
            ids_reservados=set(especificacion.ids_retirados) | {
                requisito.identificador
                for requisito in especificacion.especificacion.requisitos_funcionales
            },
        )
    for indice, texto_plan in enumerate(textos_planes or [], start=1):
        nombre = f"Plan {indice}"
        plan = _con_nombre(
            nombre, lambda texto: leer_plan(texto, permitir_migracion=permitir_migracion), texto_plan
        )
        if plan.proyecto != prd.proyecto:
            raise ErrorCarga(f"{nombre}: pertenece a otro proyecto.")
        if plan.prd_revision != huella_prd(prd.prd):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del PRD.")
        if plan.tecnico_revision != huella_tecnico(tecnico.documento):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del documento técnico.")
        identificador = plan.plan.historia.identificador
        especificacion = proyecto.especificaciones.get(identificador)
        if especificacion is None:
            raise ErrorCarga(f"{nombre}: necesita la especificación de {identificador}.")
        if plan.plan.historia != especificacion.documento.historia:
            raise ErrorCarga(f"{nombre}: la historia no coincide con la especificación.")
        if plan.especificacion_revision != huella_especificacion(especificacion.documento):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión de la especificación.")
        if identificador in proyecto.planes:
            raise ErrorCarga(f"{nombre}: hay varios planes para {identificador}.")
        proyecto.planes[identificador] = PlanCargado(
            documento=plan.plan,
            mensajes=[mensaje.model_dump() for mensaje in plan.mensajes],
            fuentes_recuperadas=[fuente.model_dump() for fuente in plan.fuentes_recuperadas],
            decisiones_rag=plan.decisiones_rag,
        )
        if plan._motivo_migrado is not None:
            proyecto.migraciones_planes.append(MigracionPlan(identificador, plan._motivo_migrado))
    for indice, texto_tareas in enumerate(textos_tareas or [], start=1):
        nombre = f"Tareas {indice}"
        datos = _con_nombre(nombre, leer_tareas, texto_tareas)
        if datos.proyecto != prd.proyecto:
            raise ErrorCarga(f"{nombre}: pertenece a otro proyecto.")
        if datos.prd_revision != huella_prd(prd.prd):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del PRD.")
        if datos.tecnico_revision != huella_tecnico(tecnico.documento):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del documento técnico.")
        identificador = datos.tareas.historia.identificador
        especificacion = proyecto.especificaciones.get(identificador)
        plan_cargado = proyecto.planes.get(identificador)
        if especificacion is None or plan_cargado is None:
            raise ErrorCarga(
                f"{nombre}: necesita la especificación y el plan de {identificador}."
            )
        if datos.especificacion_revision != huella_especificacion(especificacion.documento):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión de la especificación.")
        if datos.plan_revision != huella_plan(plan_cargado.documento):
            raise ErrorCarga(f"{nombre}: se generó con otra revisión del plan.")
        if identificador in proyecto.tareas:
            raise ErrorCarga(f"{nombre}: hay varias listas de tareas para {identificador}.")
        try:
            validar_tareas(datos.tareas, especificacion.documento, plan_cargado.documento)
        except ErrorDocumento as error:
            raise ErrorCarga(f"{nombre}: las tareas no son válidas: {error}") from None
        proyecto.tareas[identificador] = TareasCargadas(
            documento=datos.tareas,
            mensajes=[mensaje.model_dump() for mensaje in datos.mensajes],
        )
    return proyecto


def exportar_proyecto_zip(
    texto_prd: str,
    texto_tecnico: str | None,
    especificaciones: dict[str, str],
    historias_csv: str | None = None,
    *, planes: dict[str, str] | None = None,
    tareas: dict[str, str] | None = None,
) -> bytes:
    """Crea un ZIP solo cuando todos sus documentos pueden recuperarse juntos."""
    try:
        proyecto = cargar_proyecto(
            texto_prd, texto_tecnico, list(especificaciones.values()), list((planes or {}).values()),
            list((tareas or {}).values()),
        )
    except ErrorCarga as error:
        for patron, documentos in (
            (r"Especificación (\d+):", especificaciones),
            (r"Plan (\d+):", planes or {}),
            (r"Tareas (\d+):", tareas or {}),
        ):
            coincidencia = re.match(patron, str(error))
            if coincidencia:
                historia = list(documentos)[int(coincidencia.group(1)) - 1]
                raise ErrorCarga(f"{historia}: {error}") from None
        raise

    if list(especificaciones) != list(proyecto.especificaciones):
        raise ErrorCarga("Las especificaciones no coinciden con sus historias.")
    if list(planes or {}) != list(proyecto.planes):
        raise ErrorCarga("Los planes no coinciden con sus historias.")
    if list(tareas or {}) != list(proyecto.tareas):
        raise ErrorCarga("Las tareas no coinciden con sus historias.")
    if historias_csv is not None and historias_csv != historias_a_csv(proyecto.prd):
        raise ErrorCarga("El CSV de historias no corresponde al PRD actual.")

    archivos = {"prd.md": texto_prd}
    if texto_tecnico is not None:
        archivos["documento técnico.md"] = texto_tecnico
    for (identificador, texto), cargada in zip(
        especificaciones.items(), proyecto.especificaciones.values()
    ):
        nombre = nombre_archivo_especificacion(cargada.documento.historia)
        if nombre in archivos:
            raise ErrorCarga(f"El nombre del archivo de {identificador} está duplicado.")
        archivos[nombre] = texto
    for (identificador, texto), cargada in zip((planes or {}).items(), proyecto.planes.values()):
        nombre = nombre_archivo_plan(cargada.documento.historia)
        if nombre in archivos:
            raise ErrorCarga(f"El nombre del archivo de {identificador} está duplicado.")
        archivos[nombre] = texto
    for (identificador, texto), cargada in zip((tareas or {}).items(), proyecto.tareas.values()):
        nombre = nombre_archivo_tareas(cargada.documento.historia)
        if nombre in archivos:
            raise ErrorCarga(f"El nombre del archivo de {identificador} está duplicado.")
        archivos[nombre] = texto
    if historias_csv is not None:
        archivos["historias-usuario.csv"] = historias_csv

    contenidos = {nombre: texto.encode("utf-8") for nombre, texto in archivos.items()}
    if len(contenidos) > _MAX_ARCHIVOS_ZIP or sum(map(len, contenidos.values())) > _LIMITE_ZIP:
        raise ErrorCarga("Los documentos superan el límite del ZIP: 1000 archivos y 50 MiB.")
    salida = BytesIO()
    with zipfile.ZipFile(salida, "w", compression=zipfile.ZIP_DEFLATED) as paquete:
        for nombre, contenido in contenidos.items():
            paquete.writestr(nombre, contenido)
    if salida.tell() > _LIMITE_ZIP:
        raise ErrorCarga("El ZIP supera el límite de 50 MiB.")
    return salida.getvalue()


def _nombre_zip_valido(nombre: str, base: str) -> bool:
    if nombre == base:
        return True
    sufijo = f"_{base}"
    return nombre.endswith(sufijo) and bool(_PATRON_PREFIJO_ZIP.fullmatch(nombre[:-len(sufijo)]))


def cargar_proyecto_zip(contenido: bytes, *, permitir_migracion: bool = False) -> ProyectoCargado:
    """Lee un ZIP de SpecLab en memoria y valida todo antes de devolver el proyecto."""
    if len(contenido) > _LIMITE_ZIP:
        raise ErrorCarga("El ZIP supera el límite de 50 MiB.")
    archivos: dict[str, str] = {}
    try:
        with zipfile.ZipFile(BytesIO(contenido)) as paquete:
            entradas = paquete.infolist()
            if len(entradas) > _MAX_ARCHIVOS_ZIP:
                raise ErrorCarga("El ZIP contiene más de 1000 archivos.")
            if sum(entrada.file_size for entrada in entradas) > _LIMITE_ZIP:
                raise ErrorCarga("Los documentos del ZIP superan 50 MiB sin comprimir.")
            for entrada in entradas:
                nombre = entrada.filename
                if nombre in archivos:
                    raise ErrorCarga(f"El ZIP contiene un archivo duplicado: {nombre}.")
                if not (
                    any(_nombre_zip_valido(nombre, base) for base in
                        ("prd.md", "documento técnico.md", "documento-tecnico.md",
                         "historias-usuario.csv"))
                    or _PATRON_SPEC_ZIP.fullmatch(nombre)
                    or _PATRON_PLAN_ZIP.fullmatch(nombre)
                    or _PATRON_TAREAS_ZIP.fullmatch(nombre)
                ):
                    raise ErrorCarga(f"El ZIP contiene un archivo no reconocido: {nombre}.")
                if entrada.flag_bits & 1:
                    raise ErrorCarga(f"El archivo {nombre} está cifrado.")
                archivos[nombre] = paquete.read(entrada).decode("utf-8-sig")
    except (zipfile.BadZipFile, EOFError, RuntimeError, NotImplementedError, zlib.error):
        raise ErrorCarga("El ZIP está dañado o utiliza una compresión no admitida.") from None
    except UnicodeDecodeError:
        raise ErrorCarga("Los documentos del ZIP deben estar codificados en UTF-8.") from None

    def buscar_nombre(base: str, *alternativas: str) -> str | None:
        nombres = [
            nombre for nombre in archivos
            if any(_nombre_zip_valido(nombre, opcion) for opcion in (base, *alternativas))
        ]
        if len(nombres) > 1:
            raise ErrorCarga(f"El ZIP contiene varios archivos de tipo {base}.")
        return nombres[0] if nombres else None

    nombre_prd = buscar_nombre("prd.md")
    nombre_tecnico = buscar_nombre("documento técnico.md", "documento-tecnico.md")
    nombre_csv = buscar_nombre("historias-usuario.csv")
    if nombre_prd is None:
        raise ErrorCarga("El ZIP no contiene prd.md.")
    nombres_spec = [nombre for nombre in archivos if _PATRON_SPEC_ZIP.fullmatch(nombre)]
    nombres_plan = [nombre for nombre in archivos if _PATRON_PLAN_ZIP.fullmatch(nombre)]
    nombres_tareas = [nombre for nombre in archivos if _PATRON_TAREAS_ZIP.fullmatch(nombre)]
    proyecto = cargar_proyecto(
        archivos[nombre_prd], archivos[nombre_tecnico] if nombre_tecnico is not None else None,
        [archivos[nombre] for nombre in nombres_spec],
        [archivos[nombre] for nombre in nombres_plan],
        [archivos[nombre] for nombre in nombres_tareas],
        permitir_migracion=permitir_migracion,
    )

    def nombre_esperado(base: str) -> set[str]:
        nombres = {base}
        if proyecto.nombre_proyecto is not None:
            nombres.add(nombre_archivo_proyecto(proyecto.nombre_proyecto, base))
        return nombres

    for nombre, bases in ((nombre_prd, ("prd.md",)),
                          (nombre_tecnico, ("documento técnico.md", "documento-tecnico.md")),
                          (nombre_csv, ("historias-usuario.csv",))):
        if nombre is not None and nombre not in set().union(*(nombre_esperado(base) for base in bases)):
            raise ErrorCarga(f"El nombre {nombre} no corresponde al proyecto.")
    for nombre, cargada in zip(nombres_spec, proyecto.especificaciones.values()):
        if nombre not in nombre_esperado(nombre_archivo_especificacion(cargada.documento.historia)):
            raise ErrorCarga(f"El nombre {nombre} no corresponde a su historia.")
    for nombre, cargada in zip(nombres_plan, proyecto.planes.values()):
        if nombre not in nombre_esperado(nombre_archivo_plan(cargada.documento.historia)):
            raise ErrorCarga(f"El nombre {nombre} no corresponde a su historia.")
    for nombre, cargada in zip(nombres_tareas, proyecto.tareas.values()):
        if nombre not in nombre_esperado(nombre_archivo_tareas(cargada.documento.historia)):
            raise ErrorCarga(f"El nombre {nombre} no corresponde a su historia.")
    csv = archivos[nombre_csv] if nombre_csv is not None else None
    if csv is not None and csv != historias_a_csv(proyecto.prd):
        raise ErrorCarga("El CSV de historias no corresponde al PRD del ZIP.")
    proyecto.historias_csv = csv
    return proyecto
