"""Herramientas del agente: lo único que puede HACER, con límites y registro.

Cada solicitud recibe su propio `ToolBox`, que
  * solo deja ejecutar las herramientas permitidas para la ruta elegida,
  * cuenta las llamadas y se detiene al llegar al máximo (AGENT_MAX_TOOL_CALLS),
  * valida las entradas con las mismas reglas que la API,
  * registra en la traza cada llamada: argumentos, resultado, error y tiempo.

El Ofensómetro se expone como herramienta mediante `ModelServicePort`, que usa el mismo servicio
y el mismo modelo que `POST /api/predict`; no hay un segundo clasificador.
"""

import time
from typing import Any

from agent.config import AgentSettings
from agent.errors import ToolError
from agent.store import AgentStore, now
from agent.trace import Recorder
from api.schemas import check_comment
from api.service import ModelService

# Catálogo (lo muestra GET /api/agent/estado y la documentación).
HERRAMIENTAS = {
    "clasificar_comentario": {
        "descripcion": "Clasifica UN comentario con el Ofensómetro (clase, probabilidad y palabras clave).",
        "efectos": False},
    "clasificar_comentarios": {
        "descripcion": "Clasifica varios comentarios (hasta AGENT_MAX_BATCH) con el Ofensómetro.",
        "efectos": False},
    "consultar_metricas": {
        "descripcion": "Resume qué tan fiable es el Ofensómetro (métricas del conjunto de prueba).",
        "efectos": False},
    "aplicar_accion": {
        "descripcion": "Aplica una acción de moderación ya propuesta (la registra en la cola simulada).",
        "efectos": True},
}

# Qué herramientas puede usar cada ruta (lista de permitidas).
PERMITIDAS = {
    "clasificar": {"clasificar_comentario"},
    "revisar_lote": {"clasificar_comentarios"},
    "moderar": {"clasificar_comentario", "aplicar_accion"},
    "consultar_modelo": {"consultar_metricas"},
    "decision_humana": {"aplicar_accion"},
}


class ModelServicePort:
    """El Ofensómetro visto como herramienta: traduce fallos del servicio a ToolError."""

    def __init__(self, service: ModelService):
        self.service = service

    def _ready(self) -> None:
        if not self.service.loaded:
            raise ToolError("El detector de ofensas no está disponible: el modelo no está "
                            "entrenado o no se pudo cargar.")

    def classify(self, texts: list[str], *, explain: bool) -> list[dict]:
        self._ready()
        try:
            predictions = self.service.classify(texts)
            results = []
            for text, prediction in zip(texts, predictions):
                name, _ = self.service.describe_class(prediction.clase)
                result = {"comentario": text, **prediction.as_dict(), "nombre_clase": name,
                          "umbral": self.service.threshold}
                if explain:
                    steps, explanation = self.service.inspect(text, prediction)
                    result["palabras"] = [{"palabra": t["palabra"], "peso": t["peso"]}
                                          for t in explanation["ofensivo"][:5]]
                    result["senales"] = steps["senales"]
                results.append(result)
            return results
        except ToolError:
            raise
        except Exception as error:  # noqa: BLE001
            raise ToolError(f"El detector de ofensas falló ({type(error).__name__}).") from error

    def metrics(self) -> dict:
        self._ready()
        return self.service.metrics or {}


class ToolBox:
    """Las herramientas disponibles para UNA solicitud, con presupuesto y registro."""

    def __init__(self, port: ModelServicePort, store: AgentStore, settings: AgentSettings,
                 recorder: Recorder, route: str):
        self.port, self.store, self.settings, self.recorder = port, store, settings, recorder
        self.allowed = PERMITIDAS[route]
        self.calls = 0

    def call(self, name: str, **arguments) -> Any:
        if name not in self.allowed:
            self._log(name, arguments, ok=False, error="herramienta no permitida en esta ruta", ms=0)
            raise ToolError("Esta solicitud no puede usar esa herramienta.")
        if self.calls >= self.settings.max_tool_calls:
            self._log(name, arguments, ok=False, error="presupuesto de herramientas agotado", ms=0)
            raise ToolError("Se alcanzó el máximo de herramientas por solicitud.")
        self.calls += 1
        began = time.monotonic()
        try:
            result = getattr(self, f"_{name}")(**arguments)
        except ToolError as error:
            self._log(name, arguments, ok=False, error=str(error), ms=_ms(began))
            raise
        except Exception as error:  # noqa: BLE001
            self._log(name, arguments, ok=False, error=f"{type(error).__name__}", ms=_ms(began))
            raise ToolError(f"La herramienta {name} falló ({type(error).__name__}).") from error
        self._log(name, arguments, ok=True, result=result, ms=_ms(began))
        return result

    # -- herramientas -----------------------------------------------------------------------

    def _clasificar_comentario(self, texto: str) -> dict:
        return self.port.classify([_valid(texto)], explain=True)[0]

    def _clasificar_comentarios(self, textos: list[str]) -> dict:
        if not textos:
            raise ToolError("No hay comentarios para clasificar.")
        if len(textos) > self.settings.max_batch:
            raise ToolError(f"Son demasiados comentarios (máximo {self.settings.max_batch}).")
        results = self.port.classify([_valid(t) for t in textos], explain=False)
        offensive = sum(r["ofensivo"] for r in results)
        return {"resultados": results,
                "resumen": {"total": len(results), "ofensivos": offensive,
                            "no_ofensivos": len(results) - offensive}}

    def _consultar_metricas(self) -> dict:
        return self.port.metrics()

    def _aplicar_accion(self, accion_id: str, aprobacion: str, accion: str | None = None,
                        motivo: str | None = None, editada: bool = False,
                        nota: str | None = None) -> dict:
        changes = {"estado": "ejecutada", "aprobacion": aprobacion, "decidido_en": now(),
                   "editada": editada, "nota": nota}
        if accion:
            changes["accion"] = accion
        if motivo:
            changes["motivo"] = motivo
        updated = self.store.transition_action(accion_id, "pendiente_aprobacion", **changes)
        if updated is None:
            raise ToolError("La acción ya no está pendiente.")
        return updated

    # -- registro ---------------------------------------------------------------------------

    def _log(self, name: str, arguments: dict, *, ok: bool, ms: int, result: Any = None,
             error: str | None = None) -> None:
        self.recorder.add("herramienta", nombre=name, argumentos=_brief(arguments), ok=ok,
                          resultado=_summary(name, result) if ok else None, error=error, ms=ms)


def _valid(text: str) -> str:
    try:
        return check_comment(text)
    except ValueError as error:
        raise ToolError(f"Comentario no válido: {error}") from None


def _ms(since: float) -> int:
    return int((time.monotonic() - since) * 1000)


def _brief(arguments: dict) -> dict:
    """Argumentos para la traza, con los textos recortados."""
    out = {}
    for key, value in arguments.items():
        if isinstance(value, str):
            out[key] = value if len(value) <= 120 else value[:117] + "..."
        elif isinstance(value, list):
            out[key] = [(v if len(str(v)) <= 80 else str(v)[:77] + "...") for v in value]
        else:
            out[key] = value
    return out


def _summary(name: str, result: Any) -> Any:
    """Lo mínimo del resultado que hace falta para reproducir la demostración."""
    if name == "clasificar_comentario":
        return {k: result[k] for k in ("clase", "ofensivo", "probabilidad_ofensivo")}
    if name == "clasificar_comentarios":
        return result["resumen"]
    if name == "consultar_metricas":
        return {"version": result.get("version"), "data_source": result.get("data_source")}
    if name == "aplicar_accion":
        return {"accion_id": result["id"], "accion": result["accion"], "estado": result["estado"]}
    return None
