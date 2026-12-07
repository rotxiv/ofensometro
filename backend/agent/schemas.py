"""Contratos del agente: la decisión del router y las entradas y salidas de sus endpoints."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Ruta = Literal["clasificar", "revisar_lote", "moderar", "consultar_modelo", "aclarar",
               "fuera_de_alcance"]
RUTAS = ("clasificar", "revisar_lote", "moderar", "consultar_modelo", "aclarar", "fuera_de_alcance")

Accion = Literal["marcar_revision", "advertir_autor", "ocultar"]
ACCIONES = ("marcar_revision", "advertir_autor", "ocultar")

Estado = Literal["completada", "pendiente_aprobacion", "requiere_informacion", "fuera_de_alcance",
                 "error_herramienta", "error_modelo_lenguaje"]

# Esquema que se le exige al modelo de lenguaje. Es plano y sin referencias ni opcionales para que
# lo acepten tanto Cloudflare como Gemini.
DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "ruta": {"type": "string", "enum": list(RUTAS)},
        "confianza": {"type": "number"},
        "motivo": {"type": "string"},
        "comentarios": {"type": "array", "items": {"type": "string"}},
        "accion": {"type": "string", "enum": ["ninguna", *ACCIONES]},
        "pregunta": {"type": "string"},
    },
    "required": ["ruta", "confianza", "motivo", "comentarios", "accion", "pregunta"],
}


class Decision(BaseModel):
    """Lo que decide el router (modelo de lenguaje) para un mensaje."""
    ruta: Ruta
    confianza: float = Field(ge=0, le=1)
    motivo: str = ""
    comentarios: list[str] = Field(default_factory=list)
    accion: Literal["ninguna", "marcar_revision", "advertir_autor", "ocultar"] = "ninguna"
    pregunta: str = ""

    @field_validator("ruta", mode="before")
    @classmethod
    def _route(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("confianza", mode="before")
    @classmethod
    def _confidence(cls, value):
        # Algunos modelos responden 85 en lugar de 0,85.
        return value / 100 if isinstance(value, (int, float)) and 1 < value <= 100 else value

    @field_validator("accion", mode="before")
    @classmethod
    def _action(cls, value):
        value = value.strip().lower() if isinstance(value, str) else "ninguna"
        return value if value in ("ninguna", *ACCIONES) else "ninguna"

    @field_validator("comentarios", mode="before")
    @classmethod
    def _comments(cls, value):
        if isinstance(value, str):
            value = [value]
        return [str(item) for item in value or [] if str(item).strip()]

    @field_validator("motivo", "pregunta", mode="before")
    @classmethod
    def _text(cls, value):
        return value if isinstance(value, str) else ""


# -- entradas de la API ---------------------------------------------------------------------

class MensajeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "examples": [{"mensaje": "¿Es ofensivo este comentario? «Eres un inútil, nadie te soporta»"}]})

    mensaje: str = Field(description="Lo que le pides al asistente, en lenguaje natural.")


class DecisionHumanaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["aprobar", "rechazar", "editar"]
    accion: Accion | None = Field(
        default=None, description="Solo con «editar»: la acción que prefieres aplicar.")
    motivo: str | None = Field(default=None, max_length=300,
                               description="Solo con «editar»: el motivo corregido.")
    nota: str | None = Field(default=None, max_length=300,
                             description="Comentario opcional de quien decide.")


# -- salidas de la API ----------------------------------------------------------------------

class AccionOut(BaseModel):
    id: str
    fecha: datetime
    traza_id: str
    comentario: str
    accion: str
    motivo: str
    estado: Literal["pendiente_aprobacion", "ejecutada", "rechazada"]
    aprobacion: str | None = Field(description="automatica, humana o null si aún está pendiente")
    editada: bool
    evidencia: dict[str, Any]
    decidido_en: datetime | None
    nota: str | None


class AgentResponse(BaseModel):
    traza_id: str
    estado: Estado
    ruta: str | None
    confianza: float | None
    mensaje: str = Field(description="La respuesta para la persona, en texto plano.")
    resultados: list[dict[str, Any]] = Field(description="Resultado del Ofensómetro por comentario.")
    advertencias: list[str]
    accion: AccionOut | None
    proveedor: dict[str, Any] | None
    pasos: list[dict[str, Any]] = Field(description="Cómo decidió el agente, paso a paso.")


class TrazaOut(BaseModel):
    id: str
    fecha: datetime
    mensaje: str
    ruta: str | None
    estado: str
    proveedor: str | None
    modelo_llm: str | None
    duracion_ms: int | None
    pasos: list[dict[str, Any]]
    respuesta: str | None
