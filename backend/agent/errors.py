"""Errores propios del agente. Todos llevan un mensaje pensado para mostrarse a la persona."""


class AgentError(Exception):
    """Base de los errores del agente."""


class ToolError(AgentError):
    """Una herramienta no pudo ejecutarse (entrada inválida, servicio caído, presupuesto agotado)."""


class NotConfigured(AgentError):
    """No hay ningún modelo de lenguaje configurado."""


class LLMError(AgentError):
    """Un proveedor de modelo de lenguaje falló. `kind` permite decidir qué hacer:

    rate_limit  cuota o ritmo excedidos (429)
    auth        llave o permisos inválidos (401/403)
    timeout     no respondió a tiempo
    network     no se pudo conectar
    unavailable error del servidor del proveedor (5xx)
    bad_request el proveedor rechazó la petición (400/404/422)
    invalid_response respondió algo que no es el JSON esperado
    """

    def __init__(self, kind: str, message: str, *, provider: str = "", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.provider = provider
        self.status = status


class LLMUnavailable(AgentError):
    """Todos los proveedores fallaron. `attempts` conserva qué pasó con cada uno."""

    def __init__(self, attempts: list):
        self.attempts = attempts
        detail = "; ".join(f"{a.provider}: {a.detail or a.error_kind}" for a in attempts) or "sin proveedores"
        super().__init__(f"Ningún proveedor de lenguaje respondió ({detail}).")


class InvalidInput(AgentError):
    """La solicitud del usuario no es válida (vacía, demasiado larga, datos que faltan)."""


class NotFoundError(AgentError):
    """Se pidió algo que no existe (por ejemplo, una acción con un id desconocido)."""


class ConflictError(AgentError):
    """La operación no corresponde al estado actual (por ejemplo, aprobar dos veces)."""
