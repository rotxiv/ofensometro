"""Piezas comunes de los clientes de modelo de lenguaje: HTTP, JSON y registro de intentos."""

import json
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from agent.errors import LLMError


@dataclass
class Attempt:
    """Lo que ocurrió al intentar con un proveedor (se guarda en la traza)."""
    provider: str
    model: str
    ok: bool
    ms: int
    error_kind: str = ""
    detail: str = ""
    variant: str = ""      # qué forma de la petición funcionó (con esquema, sin esquema...)


@dataclass
class Completion:
    data: Any
    provider: str
    model: str
    ms: int
    attempts: list = field(default_factory=list)


class LLMClient(Protocol):
    name: str
    model: str

    def complete_json(self, system: str, user: str, schema: dict, *, schema_name: str) -> dict:
        """Devuelve un objeto JSON (dict) que responde al esquema. Lanza LLMError si falla."""


def post_json(url: str, headers: dict, payload: dict, timeout: float, provider: str) -> dict:
    """POST con JSON usando solo la biblioteca estándar; traduce los fallos a LLMError."""
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        raise LLMError(_kind_for(error.code), f"HTTP {error.code}: {_error_message(body)}",
                       provider=provider, status=error.code) from None
    except (socket.timeout, TimeoutError):
        raise LLMError("timeout", f"sin respuesta en {timeout:.0f} s", provider=provider) from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, (socket.timeout, TimeoutError)):
            raise LLMError("timeout", f"sin respuesta en {timeout:.0f} s", provider=provider) from None
        raise LLMError("network", f"no se pudo conectar ({error.reason})", provider=provider) from None
    except json.JSONDecodeError:
        raise LLMError("invalid_response", "la respuesta no es JSON", provider=provider) from None


def _kind_for(status: int) -> str:
    if status == 429:
        return "rate_limit"
    if status in (401, 403):
        return "auth"
    if status >= 500:
        return "unavailable"
    return "bad_request"


def _error_message(body: str) -> str:
    """Extrae el mensaje legible de los formatos de error de Cloudflare, OpenAI y Google."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body[:200]
    if isinstance(data.get("errors"), list) and data["errors"]:           # Cloudflare
        first = data["errors"][0]
        return str(first.get("message", first))[:200]
    error = data.get("error")                                              # OpenAI y Google
    if isinstance(error, dict):
        return str(error.get("message", error))[:200]
    return str(error or body)[:200]


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_json(text: str, provider: str) -> dict:
    """Obtiene el objeto JSON de la respuesta, aunque venga con ```json o con texto alrededor."""
    cleaned = _FENCE.sub("", (text or "").strip())
    for candidate in (cleaned, _outer_braces(cleaned)):
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    raise LLMError("invalid_response", "la respuesta no contiene un objeto JSON", provider=provider)


def _outer_braces(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else ""
