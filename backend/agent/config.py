"""Configuración del agente: proveedores de modelo de lenguaje, límites y política.

Todo sale de variables de entorno (o del .env del backend), con valores por defecto razonables.
Las llaves de API nunca se escriben en el código ni en los registros.
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from src.config import ARTIFACTS_DIR  # importar src.config también carga el .env del backend


def _text(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class CloudflareSettings:
    account_id: str
    api_token: str
    model: str
    reasoning_effort: str      # low | medium | high; vacío = no enviarlo

    @property
    def configured(self) -> bool:
        return bool(self.account_id and self.api_token)


@dataclass(frozen=True)
class GeminiSettings:
    api_key: str
    model: str
    safety_threshold: str      # p. ej. BLOCK_ONLY_HIGH; vacío = no enviar ajustes de seguridad

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


@dataclass(frozen=True)
class AgentSettings:
    providers: tuple          # orden de preferencia: el primero es el principal
    cloudflare: CloudflareSettings
    gemini: GeminiSettings
    llm_timeout: float        # segundos por intento
    llm_deadline: float       # segundos para toda la cadena de respaldo
    llm_max_tokens: int
    max_tool_calls: int       # llamadas a herramientas por solicitud
    max_batch: int            # comentarios por mensaje en la ruta de lote
    max_message_chars: int
    min_confidence: float     # por debajo, el router pide aclarar en vez de actuar
    hide_threshold: float     # desde esta probabilidad se sugiere ocultar (siempre con aprobación)
    borderline_margin: float  # distancia al umbral que se considera «cerca»
    trace_file: Path

    @classmethod
    def from_environment(cls) -> "AgentSettings":
        providers = tuple(p.strip().lower() for p in
                          _text("LLM_PROVIDER", "cloudflare,gemini").split(",") if p.strip())
        return cls(
            providers=providers,
            cloudflare=CloudflareSettings(
                account_id=_text("CLOUDFLARE_ACCOUNT_ID"),
                api_token=_text("CLOUDFLARE_API_TOKEN"),
                model=_text("CLOUDFLARE_MODEL", "@cf/openai/gpt-oss-20b"),
                reasoning_effort=_text("CLOUDFLARE_REASONING_EFFORT", "low"),
            ),
            gemini=GeminiSettings(
                api_key=_text("GEMINI_API_KEY"),
                model=_text("GEMINI_MODEL", "gemini-3.5-flash-lite"),
                safety_threshold=_text("GEMINI_SAFETY_THRESHOLD", "BLOCK_ONLY_HIGH"),
            ),
            llm_timeout=_number("LLM_TIMEOUT_SECONDS", 20),
            llm_deadline=_number("LLM_DEADLINE_SECONDS", 45),
            llm_max_tokens=int(_number("LLM_MAX_TOKENS", 700)),
            max_tool_calls=int(_number("AGENT_MAX_TOOL_CALLS", 3)),
            max_batch=int(_number("AGENT_MAX_BATCH", 20)),
            max_message_chars=int(_number("AGENT_MAX_MESSAGE_CHARS", 4000)),
            min_confidence=_number("AGENT_MIN_CONFIDENCE", 0.6),
            hide_threshold=_number("AGENT_HIDE_THRESHOLD", 0.8),
            borderline_margin=_number("AGENT_BORDERLINE_MARGIN", 0.10),
            trace_file=Path(_text("AGENT_TRACE_FILE", str(ARTIFACTS_DIR / "agente_trazas.jsonl"))),
        )


@lru_cache
def get_settings() -> AgentSettings:
    return AgentSettings.from_environment()
