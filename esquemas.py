"""Estructuras de los documentos y de la entrevista técnica de SpecLab.

Las clases internas describen sus elementos. Los campos son obligatorios;
Pydantic comprueba los tipos, pero no la corrección del contenido generado.
"""
from typing import Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, model_validator


class PRD(BaseModel):
    """Documento de requisitos del producto."""

    class CasoUso(BaseModel):
        identificador: str
        nombre: str
        actor: str
        descripcion: str

    class HistoriaUsuario(BaseModel):
        identificador: str
        titulo: str
        caso_uso_asociado: str
        enunciado: str
        criterios_aceptacion: list[str]

    introduccion: str
    objetivos: list[str]
    casos_uso: list[CasoUso]
    historias_usuario: list[HistoriaUsuario]


class DocumentoTecnico(BaseModel):
    """Tecnologías y criterios de desarrollo propuestos para el producto."""

    class TecnologiaSeleccionada(BaseModel):
        nombre: str
        funcion: str
        justificacion: str
        estado: str

    class FuenteTecnica(BaseModel):
        fuente: str
        uso: str

    contexto_restricciones: str
    tecnologias: list[TecnologiaSeleccionada]
    organizacion_integracion: str
    reglas_desarrollo: list[str]
    fuentes: list[FuenteTecnica]
    decisiones_pendientes: list[str]
    motivo_sin_fuentes: str = ""


class Especificacion(BaseModel):
    """Comportamiento esperado de una historia concreta."""

    class Requisito(BaseModel):
        identificador: str
        descripcion: str

    class CriterioAceptacion(BaseModel):
        dado: str
        cuando: str
        entonces: str

    historia: PRD.HistoriaUsuario
    alcance: str
    fuera_de_alcance: list[str]
    escenarios_principales: list[str]
    escenarios_alternativos: list[str]
    requisitos_funcionales: list[Requisito]
    criterios_aceptacion: list[CriterioAceptacion]
    casos_limite: list[str]
    supuestos_pendientes: list[str]


class BorradorEspecificacion(BaseModel):
    """Salida del modelo; la historia original la aporta la aplicación."""

    alcance: str
    fuera_de_alcance: list[str]
    escenarios_principales: list[str]
    escenarios_alternativos: list[str]
    requisitos_funcionales: list[Especificacion.Requisito]
    criterios_aceptacion: list[Especificacion.CriterioAceptacion]
    casos_limite: list[str]
    supuestos_pendientes: list[str]


class BorradorPlan(BaseModel):
    """Propuesta de implementación de una historia."""

    resumen: str
    contexto_tecnico: str
    componentes: list[str]
    fases: list[str]
    dependencias: list[str]
    verificacion: list[str]
    supuestos_pendientes: list[str]
    fuentes: list[DocumentoTecnico.FuenteTecnica]
    motivo_sin_fuentes: str = ""


class Plan(BorradorPlan):
    historia: PRD.HistoriaUsuario


class Tarea(BaseModel):
    """Acción concreta y verificable de una historia."""

    identificador: str
    fase: int
    descripcion: str
    requisitos: list[str]
    depende_de: list[str]
    verificacion: str


class BorradorTareas(BaseModel):
    """Salida del modelo; la historia y las fases las aporta la aplicación."""

    tareas: list[Tarea]
    supuestos_pendientes: list[str]


class ListaTareas(BorradorTareas):
    historia: PRD.HistoriaUsuario
    fases: list[str]


EstadoDecision = Literal["confirmada", "por evaluar", "pendiente", "descartada"]


def normalizar_tema(tema: str) -> str:
    sin_tildes = "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", tema.casefold())
        if not unicodedata.combining(caracter)
    )
    return " ".join(sin_tildes.split())


class DecisionTecnica(BaseModel):
    """Cambio en un único tema, expresado sin depender de 'sí' o 'la primera'."""

    model_config = ConfigDict(str_strip_whitespace=True, str_min_length=1)
    tema: str
    estado: EstadoDecision
    detalle: str


class TurnoTecnico(BaseModel):
    """Respuesta para el chat y cambios interpretados en la misma llamada."""

    model_config = ConfigDict(str_strip_whitespace=True, str_min_length=1)
    respuesta: str
    cambios: list[DecisionTecnica]

    @model_validator(mode="after")
    def temas_unicos(self):
        temas = [normalizar_tema(c.tema) for c in self.cambios]
        if len(temas) != len(set(temas)):
            raise ValueError("Hay dos decisiones sobre un mismo tema en el turno.")
        return self


class DecisionesPlan(BaseModel):
    """Interpretación de las decisiones actuales para orientar la recuperación."""

    decisiones: list[DecisionTecnica]

    @model_validator(mode="after")
    def temas_unicos(self):
        temas = [normalizar_tema(c.tema) for c in self.decisiones]
        if len(temas) != len(set(temas)):
            raise ValueError("Hay dos decisiones sobre un mismo tema en el plan.")
        return self
