"""Instancias compartidas del agente (se crean la primera vez que se necesitan)."""

import threading

from agent.config import get_settings
from agent.llm import build_chain
from agent.runner import AgentRunner
from agent.store import AgentStore, build_store
from agent.tools import ModelServicePort
from api.deps import get_service

_lock = threading.Lock()
_store: AgentStore | None = None
_runner: AgentRunner | None = None


def get_store() -> AgentStore:
    """El almacén no depende del modelo de lenguaje: la cola de acciones se puede consultar siempre."""
    global _store
    with _lock:
        if _store is None:
            _store = build_store()
        return _store


def get_runner() -> AgentRunner:
    """Crea el agente. Lanza NotConfigured si no hay ningún proveedor de lenguaje configurado."""
    global _runner
    store = get_store()
    with _lock:
        if _runner is None:
            settings = get_settings()
            _runner = AgentRunner(build_chain(settings), store, ModelServicePort(get_service()), settings)
        return _runner


def reset() -> None:
    """Olvida las instancias (para volver a leer la configuración)."""
    global _store, _runner
    with _lock:
        _store = _runner = None
