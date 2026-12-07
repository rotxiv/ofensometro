"""Orquestador del agente: de un mensaje a una respuesta, pasando por router, especialista,
política de riesgo y (si hace falta) la pausa para la aprobación humana.

    mensaje ─► validar ─► ROUTER (modelo de lenguaje) ─► especialista ─► respuesta
                                                              │
                              acción de alto riesgo ─► PAUSA ─► persona: aprobar / editar / rechazar

El modelo de lenguaje interviene UNA vez por solicitud (el router). Todo lo demás es código.
"""

import re
import uuid
from dataclasses import asdict, dataclass, field

from agent import messages, policy
from agent.config import AgentSettings
from agent.errors import (ConflictError, InvalidInput, LLMUnavailable, NotFoundError, ToolError)
from agent.llm.chain import LLMChain
from agent.fmt import pct
from agent.router import RouteOutcome, Router
from agent.schemas import Decision
from agent.store import AgentStore, now
from agent.tools import ModelServicePort, ToolBox
from agent.trace import Recorder

_LETTER = re.compile(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]")


@dataclass
class Parts:
    """Lo que produce un especialista, antes de armar la respuesta final."""
    estado: str
    mensaje: str
    resultados: list = field(default_factory=list)
    advertencias: list = field(default_factory=list)
    accion: dict | None = None


class AgentRunner:
    def __init__(self, chain: LLMChain, store: AgentStore, port: ModelServicePort,
                 settings: AgentSettings):
        self.chain, self.store, self.port, self.settings = chain, store, port, settings
        self.router = Router(chain, settings)
        self._specialists = {
            "clasificar": self._clasificar,
            "revisar_lote": self._revisar_lote,
            "moderar": self._moderar,
            "consultar_modelo": self._consultar_modelo,
            "aclarar": self._aclarar,
            "fuera_de_alcance": self._fuera_de_alcance,
        }

    # -- punto de entrada 1: un mensaje -----------------------------------------------------

    def handle(self, mensaje: str) -> dict:
        mensaje = self._validate(mensaje)
        rec = Recorder(self.store, self.settings, mensaje)
        rec.add("entrada", caracteres=len(mensaje))

        try:
            outcome = self.router.decide(mensaje)
        except LLMUnavailable as error:
            rec.add("router", ok=False, intentos=[asdict(a) for a in error.attempts])
            parts = Parts("error_modelo_lenguaje", messages.error_modelo_lenguaje())
            return self._respond(rec, parts, outcome=None)

        decision = outcome.decision
        rec.add("router", ok=True, ruta=decision.ruta, confianza=decision.confianza,
                motivo=decision.motivo, comentarios=len(decision.comentarios),
                accion=decision.accion, ruta_del_modelo=outcome.original.ruta,
                ajustes=outcome.ajustes, proveedor=outcome.completion.provider,
                modelo=outcome.completion.model,
                intentos=[asdict(a) for a in outcome.completion.attempts])

        try:
            parts = self._specialists[decision.ruta](decision, rec)
        except ToolError as error:
            rec.add("error", donde="herramienta", detalle=str(error))
            parts = Parts("error_herramienta", messages.error_herramienta(str(error)))
        parts.advertencias = outcome.advertencias + parts.advertencias
        return self._respond(rec, parts, outcome)

    # -- punto de entrada 2: la decisión de la persona --------------------------------------

    def decide(self, action_id: str, decision: str, *, accion: str | None = None,
               motivo: str | None = None, nota: str | None = None) -> dict:
        action = self.store.get_action(action_id)
        if action is None:
            raise NotFoundError("No existe esa acción de moderación.")
        if action["estado"] != "pendiente_aprobacion":
            raise ConflictError(f"Esa acción ya fue {action['estado']}.")
        if decision == "editar" and accion is None and not (motivo or "").strip():
            raise InvalidInput("Para editar indica la acción o el motivo que quieres cambiar.")

        rec = Recorder.resume(self.store, self.settings, action["traza_id"]) \
            or Recorder(self.store, self.settings, f"[decisión sobre {action_id}]")
        edited = decision == "editar" and bool(
            (accion and accion != action["accion"]) or (motivo and motivo != action["motivo"]))
        rec.add("decision_humana", decision=decision, accion_id=action_id,
                accion_original=action["accion"], accion_nueva=accion if edited else None,
                nota=nota)

        if decision == "rechazar":
            updated = self.store.transition_action(
                action_id, "pendiente_aprobacion", estado="rechazada", aprobacion="humana",
                decidido_en=now(), nota=nota)
            if updated is None:
                raise ConflictError("Esa acción ya no está pendiente.")
            parts = Parts("completada", messages.decision_humana("rechazar", action["accion"], False),
                          accion=updated)
        else:
            tools = ToolBox(self.port, self.store, self.settings, rec, "decision_humana")
            try:
                updated = tools.call("aplicar_accion", accion_id=action_id, aprobacion="humana",
                                     accion=accion if edited else None,
                                     motivo=motivo if edited else None, editada=edited, nota=nota)
            except ToolError as error:
                rec.add("error", donde="herramienta", detalle=str(error))
                parts = Parts("error_herramienta", messages.error_herramienta(str(error)),
                              accion=self.store.get_action(action_id))
                return self._respond(rec, parts, outcome=None, route=None)
            parts = Parts("completada", messages.decision_humana("aprobar", updated["accion"], edited),
                          accion=updated)
        return self._respond(rec, parts, outcome=None, route=None)

    # -- especialistas ----------------------------------------------------------------------

    def _tools(self, rec: Recorder, route: str) -> ToolBox:
        return ToolBox(self.port, self.store, self.settings, rec, route)

    def _limits(self) -> policy.LimitesModelo:
        try:
            return policy.LimitesModelo.desde_metricas(self.port.metrics())
        except ToolError:
            return policy.LimitesModelo()

    def _clasificar(self, d: Decision, rec: Recorder) -> Parts:
        result = self._tools(rec, "clasificar").call("clasificar_comentario", texto=d.comentarios[0])
        warnings = policy.advertencias_de_confianza(result, self.settings, self._limits())
        return Parts("completada", messages.clasificar(result), [result], warnings)

    def _revisar_lote(self, d: Decision, rec: Recorder) -> Parts:
        out = self._tools(rec, "revisar_lote").call("clasificar_comentarios", textos=d.comentarios)
        return Parts("completada", messages.lote(out["resumen"]), out["resultados"])

    def _consultar_modelo(self, d: Decision, rec: Recorder) -> Parts:
        metrics = self._tools(rec, "consultar_modelo").call("consultar_metricas")
        return Parts("completada", messages.modelo(metrics))

    def _aclarar(self, d: Decision, rec: Recorder) -> Parts:
        return Parts("requiere_informacion", d.pregunta)

    def _fuera_de_alcance(self, d: Decision, rec: Recorder) -> Parts:
        return Parts("fuera_de_alcance", messages.FUERA_DE_ALCANCE)

    def _moderar(self, d: Decision, rec: Recorder) -> Parts:
        tools = self._tools(rec, "moderar")
        comment = d.comentarios[0]
        result = tools.call("clasificar_comentario", texto=comment)
        limits = self._limits()
        warnings = policy.advertencias_de_confianza(result, self.settings, limits)

        requested = d.accion
        action = requested if requested != "ninguna" else policy.sugerir_accion(result, self.settings)
        if action == "ninguna":
            rec.add("politica", decision="sin_accion", solicitada=requested,
                    razon="El detector no considera ofensivo el comentario.")
            return Parts("completada", messages.moderar_sin_accion(result), [result], warnings)

        evaluation = policy.evaluar(action, result, self.settings, limits)
        rec.add("politica", solicitada=requested, **evaluation.as_dict())

        proposal = self.store.create_action({
            "id": "a-" + uuid.uuid4().hex[:8], "fecha": now(), "traza_id": rec.id,
            "comentario": comment, "accion": action,
            "motivo": (f"Detector: {result['nombre_clase']}, probabilidad de ofensa "
                       f"{pct(result['probabilidad_ofensivo'])}."
                       + (" Pedido por el moderador." if requested != "ninguna" else " Sugerida por el agente.")),
            "estado": "pendiente_aprobacion", "aprobacion": None, "editada": False,
            "evidencia": {"resultado": result, "politica": evaluation.as_dict()},
            "decidido_en": None, "nota": None})

        if evaluation.requiere_aprobacion:
            rec.add("pausa", motivo="Acción de alto riesgo: espera la decisión de una persona.",
                    accion_id=proposal["id"], accion=action)
            return Parts("pendiente_aprobacion", messages.moderar_pendiente(action, result),
                         [result], list(evaluation.advertencias), proposal)

        applied = tools.call("aplicar_accion", accion_id=proposal["id"], aprobacion="automatica")
        rec.add("aprobacion", tipo="automatica", accion_id=proposal["id"])
        return Parts("completada", messages.moderar_aplicada(action), [result],
                     list(evaluation.advertencias), applied)

    # -- apoyo ------------------------------------------------------------------------------

    def _validate(self, mensaje: str) -> str:
        mensaje = (mensaje or "").strip()
        if not mensaje:
            raise InvalidInput("El mensaje está vacío.")
        if len(mensaje) > self.settings.max_message_chars:
            raise InvalidInput(f"El mensaje tiene {len(mensaje)} caracteres; el máximo es "
                               f"{self.settings.max_message_chars}.")
        if not _LETTER.search(mensaje):
            raise InvalidInput("El mensaje no contiene palabras.")
        return mensaje

    def _respond(self, rec: Recorder, parts: Parts, outcome: RouteOutcome | None,
                 route: str | None = "__from_outcome__") -> dict:
        decision = outcome.decision if outcome else None
        provider = None
        if outcome:
            c = outcome.completion
            provider = {"nombre": c.provider, "modelo": c.model, "guion": c.provider.startswith("guion")}
        route_name = decision.ruta if decision else (None if route == "__from_outcome__" else route)
        rec.finish(estado=parts.estado, ruta=route_name, respuesta=parts.mensaje,
                   provider=provider["nombre"] if provider else None,
                   model=provider["modelo"] if provider else None)
        return {
            "traza_id": rec.id, "estado": parts.estado, "ruta": route_name,
            "confianza": decision.confianza if decision else None,
            "mensaje": parts.mensaje, "resultados": parts.resultados,
            "advertencias": parts.advertencias, "accion": parts.accion,
            "proveedor": provider, "pasos": rec.steps,
        }
