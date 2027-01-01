"""Markdown que SpecLab puede volver a cargar sin llamar al modelo.

Cada archivo contiene el Markdown legible y, al final, un comentario HTML con
los datos estructurados. Los visores de Markdown no muestran el comentario. Al
cargar, el texto visible debe coincidir con el que generan esos datos.
"""

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from entrevista import normalizar_tema
from esquemas import DocumentoTecnico, Especificacion, EstadoDecision, PRD
from exportadores import documento_tecnico_a_markdown, especificacion_a_markdown, prd_a_markdown
from validacion import ErrorDocumento, ids_prd, validar_especificacion, validar_prd, validar_tecnico

FORMATO = "speclab"
VERSION = 1
_INICIO = "<!-- speclab:datos"
_FIN = "-->"
_PATRON_ID = re.compile(r"(?:CU|HU)-(?:0[1-9]|[1-9][0-9]+)")
_NOMBRES = {"prd": "un PRD", "tecnico": "un documento técnico",
            "especificacion": "una especificación"}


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


@dataclass
class ProyectoCargado:
    proyecto_id: str
    prd: PRD
    ids_reservados: set[str]
    tecnico: TecnicoCargado | None
    especificaciones: dict[str, EspecificacionCargada] = field(default_factory=dict)


def _huella_modelo(modelo: BaseModel) -> str:
    canonico = json.dumps(
        modelo.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def huella_prd(prd: PRD) -> str:
    """Identifica el contenido exacto de una revisión del PRD."""
    return _huella_modelo(prd)


def huella_tecnico(documento: DocumentoTecnico) -> str:
    return _huella_modelo(documento)


def _componer(markdown: str, datos: BaseModel) -> str:
    # En JSON, < y > solo pueden aparecer dentro de cadenas. Escaparlos impide
    # que el contenido cierre el comentario o imite el marcador de inicio.
    bloque = (
        json.dumps(datos.model_dump(mode="json"), ensure_ascii=False, indent=2)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return f"{markdown.rstrip()}\n\n{_INICIO}\n{bloque}\n{_FIN}\n"


def exportar_prd(prd: PRD, proyecto_id: str, ids_reservados) -> str:
    datos = _DatosPRD(
        proyecto=proyecto_id,
        prd=prd,
        ids_retirados=sorted(set(ids_reservados) - ids_prd(prd)),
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
) -> str:
    datos = _DatosEspecificacion(
        proyecto=proyecto_id,
        prd_revision=huella_prd(prd),
        tecnico_revision=huella_tecnico(tecnico),
        especificacion=especificacion,
        mensajes=mensajes,
    )
    return _componer(especificacion_a_markdown(especificacion), datos)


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
    try:
        validar_especificacion(datos.especificacion, datos.especificacion.historia)
    except ErrorDocumento as error:
        raise ErrorCarga(f"la especificación no es válida: {error}") from None
    if any(not mensaje.contenido.strip() for mensaje in datos.mensajes):
        raise ErrorCarga("la entrevista contiene un mensaje vacío.")
    _comprobar_texto(visible, especificacion_a_markdown(datos.especificacion))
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
) -> ProyectoCargado:
    """Valida todos los archivos antes de devolver nada; no modifica la sesión."""
    prd = _con_nombre("PRD", leer_prd, texto_prd)
    proyecto = ProyectoCargado(
        proyecto_id=prd.proyecto,
        prd=prd.prd,
        ids_reservados=set(prd.ids_retirados) | ids_prd(prd.prd),
        tecnico=None,
    )
    if texto_tecnico is None:
        if textos_especificaciones:
            raise ErrorCarga("Para cargar una especificación también se necesita el documento técnico.")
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
        )
    return proyecto
