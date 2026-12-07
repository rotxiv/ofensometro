"""Registro de cada solicitud: ruta elegida, herramientas ejecutadas, resultados y errores.

Sirve para reproducir y auditar una demostración. Cada solicitud tiene una traza (con un id que
también ve la persona) formada por pasos numerados. Se guarda en el almacén (PostgreSQL o memoria)
y se añade a un archivo JSONL, de modo que existe un registro aunque no haya base de datos.
"""

import json
import logging
import threading
import time
import uuid
from typing import Any

from agent.config import AgentSettings
from agent.store import AgentStore, now

log = logging.getLogger("agent.trace")
_file_lock = threading.Lock()


class Recorder:
    def __init__(self, store: AgentStore, settings: AgentSettings, mensaje: str):
        self.store, self.settings = store, settings
        self.id = "t-" + uuid.uuid4().hex[:10]
        self.fecha = now()
        self.mensaje = mensaje
        self.steps: list[dict] = []
        self.resumed = False
        self._began = time.monotonic()

    @classmethod
    def resume(cls, store: AgentStore, settings: AgentSettings, trace_id: str) -> "Recorder | None":
        """Reabre una traza existente para anotar lo que ocurre después (la decisión humana)."""
        trace = store.get_trace(trace_id)
        if trace is None:
            return None
        recorder = cls(store, settings, trace["mensaje"])
        recorder.id, recorder.fecha = trace_id, trace["fecha"]
        recorder.steps, recorder.resumed = list(trace["pasos"]), True
        return recorder

    def add(self, kind: str, **data: Any) -> dict:
        step = {"n": len(self.steps) + 1, "tipo": kind,
                "t_ms": int((time.monotonic() - self._began) * 1000), **data}
        self.steps.append(step)
        return step

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self._began) * 1000)

    def finish(self, *, estado: str, ruta: str | None, respuesta: str,
               provider: str | None = None, model: str | None = None) -> None:
        if self.resumed:
            self.store.update_trace(self.id, pasos=self.steps, estado=estado, respuesta=respuesta)
            record = {"id": self.id, "estado": estado, "pasos": self.steps}
            event = "decision_humana"
        else:
            record = {"id": self.id, "fecha": self.fecha, "mensaje": self.mensaje, "ruta": ruta,
                      "estado": estado, "proveedor": provider, "modelo_llm": model,
                      "duracion_ms": self.elapsed_ms(), "pasos": self.steps, "respuesta": respuesta}
            self.store.add_trace(record)
            event = "solicitud"
        log.info("traza %s | ruta=%s | estado=%s | %d pasos | %d ms", self.id, ruta, estado,
                 len(self.steps), self.elapsed_ms())
        self._append_file(event, record)

    def _append_file(self, event: str, record: dict) -> None:
        """Añade una línea al JSONL. Un fallo al escribir nunca interrumpe la respuesta."""
        try:
            path = self.settings.trace_file
            path.parent.mkdir(parents=True, exist_ok=True)
            line = json.dumps({"evento": event, **record}, ensure_ascii=False, default=str)
            with _file_lock, path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError as error:
            log.warning("No se pudo escribir el registro JSONL: %s", error)
