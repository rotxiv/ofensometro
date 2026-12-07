"""Tablas del agente. Comparten el `metadata` de src/db.py y reflejan db/init.sql."""

from sqlalchemy import Boolean, Column, DateTime, Integer, Table, Text
from sqlalchemy.dialects.postgresql import JSONB

from src.db import metadata

TRACES = Table(
    "agente_trazas", metadata,
    Column("id", Text, primary_key=True),
    Column("fecha", DateTime(timezone=True), nullable=False),
    Column("mensaje", Text, nullable=False),
    Column("ruta", Text),
    Column("estado", Text, nullable=False),
    Column("proveedor", Text),
    Column("modelo_llm", Text),
    Column("duracion_ms", Integer),
    Column("pasos", JSONB, nullable=False),
    Column("respuesta", Text),
)

ACTIONS = Table(
    "acciones_moderacion", metadata,
    Column("id", Text, primary_key=True),
    Column("fecha", DateTime(timezone=True), nullable=False),
    Column("traza_id", Text, nullable=False),
    Column("comentario", Text, nullable=False),
    Column("accion", Text, nullable=False),
    Column("motivo", Text, nullable=False),
    Column("estado", Text, nullable=False),
    Column("aprobacion", Text),
    Column("editada", Boolean, nullable=False, default=False),
    Column("evidencia", JSONB, nullable=False),
    Column("decidido_en", DateTime(timezone=True)),
    Column("nota", Text),
)
