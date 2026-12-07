"""Dónde se guardan las trazas y las acciones de moderación.

Con PostgreSQL (DATABASE_URL) quedan en la base; sin ella, en memoria mientras corre el proceso.
En ambos casos la traza también se escribe en un archivo JSONL (ver trace.py), que sirve para
reproducir una demostración aunque no haya base de datos.
"""

import copy
import logging
import threading
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy import insert, select, update

from agent.tables import ACTIONS, TRACES
from src import db

log = logging.getLogger("agent.store")


def now() -> datetime:
    return datetime.now(timezone.utc)


class AgentStore(Protocol):
    kind: str

    def add_trace(self, trace: dict) -> None: ...
    def update_trace(self, trace_id: str, **changes) -> None: ...
    def get_trace(self, trace_id: str) -> dict | None: ...
    def list_traces(self, limit: int) -> list[dict]: ...
    def create_action(self, action: dict) -> dict: ...
    def get_action(self, action_id: str) -> dict | None: ...
    def transition_action(self, action_id: str, from_state: str, **changes) -> dict | None: ...
    def list_actions(self, state: str | None, limit: int) -> list[dict]: ...


class MemoryStore:
    kind = "memoria"

    def __init__(self):
        self._traces: dict[str, dict] = {}
        self._actions: dict[str, dict] = {}
        self._lock = threading.Lock()

    def add_trace(self, trace: dict) -> None:
        with self._lock:
            self._traces[trace["id"]] = copy.deepcopy(trace)

    def update_trace(self, trace_id: str, **changes) -> None:
        with self._lock:
            if trace_id in self._traces:
                self._traces[trace_id].update(copy.deepcopy(changes))

    def get_trace(self, trace_id: str) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._traces.get(trace_id))

    def list_traces(self, limit: int) -> list[dict]:
        with self._lock:
            ordered = sorted(self._traces.values(), key=lambda t: t["fecha"], reverse=True)
            return copy.deepcopy(ordered[:limit])

    def create_action(self, action: dict) -> dict:
        with self._lock:
            self._actions[action["id"]] = copy.deepcopy(action)
        return copy.deepcopy(action)

    def get_action(self, action_id: str) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._actions.get(action_id))

    def transition_action(self, action_id: str, from_state: str, **changes) -> dict | None:
        """Cambia el estado SOLO si sigue en `from_state`; evita aprobar dos veces la misma acción."""
        with self._lock:
            current = self._actions.get(action_id)
            if current is None or current["estado"] != from_state:
                return None
            current.update(copy.deepcopy(changes))
            return copy.deepcopy(current)

    def list_actions(self, state: str | None, limit: int) -> list[dict]:
        with self._lock:
            rows = [a for a in self._actions.values() if state in (None, a["estado"])]
            rows.sort(key=lambda a: a["fecha"], reverse=True)
            return copy.deepcopy(rows[:limit])


class DbStore:
    kind = "postgresql"

    def __init__(self, repository: db.Repository):
        self.engine = repository.engine
        # Crea las tablas si faltan (instalaciones anteriores al agente no tienen db/init.sql nuevo).
        db.metadata.create_all(self.engine, tables=[TRACES, ACTIONS])

    def add_trace(self, trace: dict) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(TRACES), [trace])

    def update_trace(self, trace_id: str, **changes) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(TRACES).where(TRACES.c.id == trace_id).values(**changes))

    def get_trace(self, trace_id: str) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(TRACES).where(TRACES.c.id == trace_id)).first()
            return dict(row._mapping) if row else None

    def list_traces(self, limit: int) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(TRACES).order_by(TRACES.c.fecha.desc()).limit(limit))
            return [dict(r._mapping) for r in rows]

    def create_action(self, action: dict) -> dict:
        with self.engine.begin() as conn:
            conn.execute(insert(ACTIONS), [action])
        return action

    def get_action(self, action_id: str) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(ACTIONS).where(ACTIONS.c.id == action_id)).first()
            return dict(row._mapping) if row else None

    def transition_action(self, action_id: str, from_state: str, **changes) -> dict | None:
        statement = (update(ACTIONS)
                     .where(ACTIONS.c.id == action_id, ACTIONS.c.estado == from_state)
                     .values(**changes).returning(*ACTIONS.columns))
        with self.engine.begin() as conn:
            row = conn.execute(statement).first()
            return dict(row._mapping) if row else None

    def list_actions(self, state: str | None, limit: int) -> list[dict]:
        query = select(ACTIONS).order_by(ACTIONS.c.fecha.desc()).limit(limit)
        if state:
            query = query.where(ACTIONS.c.estado == state)
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(query)]


def build_store() -> AgentStore:
    """PostgreSQL si hay base disponible; si no, memoria (con un aviso)."""
    repository = db.get_repository()
    if repository is not None:
        try:
            if repository.is_reachable():
                return DbStore(repository)
            log.warning("La base de datos no responde: el agente guardará en memoria")
        except Exception as error:  # noqa: BLE001
            log.warning("No se pudo preparar la base para el agente (%s): se usará memoria", error)
    return MemoryStore()
