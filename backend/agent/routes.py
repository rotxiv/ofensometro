"""Endpoints del agente, bajo /api/agent."""

from typing import Annotated

from fastapi import APIRouter, Query

from agent import runtime
from agent.config import get_settings
from agent.errors import (ConflictError, InvalidInput, NotConfigured, NotFoundError)
from agent.policy import RIESGO
from agent.schemas import (AccionOut, AgentResponse, DecisionHumanaRequest, MensajeRequest, RUTAS,
                           TrazaOut)
from agent.tools import HERRAMIENTAS, PERMITIDAS
from api.errors import ERROR_RESPONSES, ApiError

router = APIRouter(prefix="/agent", tags=["agente"])

EXTRA = {**ERROR_RESPONSES, 404: {"description": "No existe"}, 409: {"description": "Ya decidida"}}


def _runner():
    try:
        return runtime.get_runner()
    except NotConfigured as error:
        raise ApiError(503, str(error)) from None


@router.get("/estado")
def estado():
    """Configuración del agente: proveedores de lenguaje, límites, herramientas y política."""
    settings = get_settings()
    providers = [
        {"nombre": "cloudflare", "modelo": settings.cloudflare.model,
         "configurado": settings.cloudflare.configured},
        {"nombre": "gemini", "modelo": settings.gemini.model, "configurado": settings.gemini.configured},
    ]
    ordered = sorted(providers, key=lambda p: settings.providers.index(p["nombre"])
                     if p["nombre"] in settings.providers else 99)
    return {
        "listo": any(p["configurado"] and p["nombre"] in settings.providers for p in providers),
        "proveedores": ordered,
        "orden": list(settings.providers),
        "limites": {"llamadas_a_herramientas": settings.max_tool_calls,
                    "comentarios_por_mensaje": settings.max_batch,
                    "caracteres_por_mensaje": settings.max_message_chars,
                    "confianza_minima_del_router": settings.min_confidence},
        "rutas": list(RUTAS),
        "herramientas": [{"nombre": n, **info, "rutas": sorted(r for r, t in PERMITIDAS.items() if n in t)}
                         for n, info in HERRAMIENTAS.items()],
        "politica": {accion: {"riesgo": riesgo.value, "requiere_aprobacion": riesgo.value == "alto"}
                     for accion, riesgo in RIESGO.items()},
    }


@router.post("/mensajes", response_model=AgentResponse, responses=EXTRA)
def enviar_mensaje(body: MensajeRequest):
    """Envía un mensaje al asistente. Puede responder, pedir información, rechazar el pedido o
    dejar una acción pendiente de aprobación."""
    runner = _runner()
    try:
        return runner.handle(body.mensaje)
    except InvalidInput as error:
        raise ApiError(422, str(error)) from None


@router.post("/acciones/{accion_id}/decision", response_model=AgentResponse, responses=EXTRA)
def decidir_accion(accion_id: str, body: DecisionHumanaRequest):
    """La persona aprueba, rechaza o edita una acción pendiente."""
    runner = _runner()
    try:
        return runner.decide(accion_id, body.decision, accion=body.accion, motivo=body.motivo,
                             nota=body.nota)
    except NotFoundError as error:
        raise ApiError(404, str(error)) from None
    except ConflictError as error:
        raise ApiError(409, str(error)) from None
    except InvalidInput as error:
        raise ApiError(422, str(error)) from None


@router.get("/acciones", response_model=list[AccionOut])
def listar_acciones(
        estado: Annotated[str | None, Query(pattern="^(pendiente_aprobacion|ejecutada|rechazada)$")] = None,
        limite: Annotated[int, Query(ge=1, le=200)] = 50):
    """La cola de moderación (simulada): acciones propuestas y su estado."""
    return runtime.get_store().list_actions(estado, limite)


@router.get("/trazas", response_model=list[TrazaOut])
def listar_trazas(limite: Annotated[int, Query(ge=1, le=100)] = 20):
    """Registro de las últimas solicitudes: ruta, herramientas, resultados y errores."""
    return runtime.get_store().list_traces(limite)


@router.get("/trazas/{traza_id}", response_model=TrazaOut, responses=EXTRA)
def ver_traza(traza_id: str):
    trace = runtime.get_store().get_trace(traza_id)
    if trace is None:
        raise ApiError(404, "No existe esa traza.")
    return trace
