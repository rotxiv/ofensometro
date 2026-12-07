"""Política de riesgo del agente (Human in the loop). Es CÓDIGO, no modelo de lenguaje.

Qué acciones puede ejecutar el agente por sí solo y cuáles exigen que una persona las apruebe.
La decisión no depende de lo que diga el modelo de lenguaje: aunque un mensaje intente convencer
al agente de «ocultar sin preguntar», esta política es la que manda.

Se fundamenta en lo MEDIDO del Ofensómetro (metrics.json): con la precisión de la clase ofensiva
alrededor de 0,63, una de cada tres detecciones es un falso positivo. Por eso las acciones con
consecuencias para otra persona (advertirla, ocultar su comentario) nunca se aplican solas.
"""

from dataclasses import dataclass
from enum import Enum

from agent.config import AgentSettings
from agent.fmt import num, pct
from agent.schemas import ACCIONES


class Riesgo(str, Enum):
    BAJO = "bajo"
    ALTO = "alto"


# marcar_revision solo deja el comentario en una cola para que alguien lo mire: no afecta a nadie.
RIESGO = {
    "marcar_revision": Riesgo.BAJO,
    "advertir_autor": Riesgo.ALTO,
    "ocultar": Riesgo.ALTO,
}
assert set(RIESGO) == set(ACCIONES)


@dataclass(frozen=True)
class LimitesModelo:
    """Lo que se sabe de la calidad del detector, para advertir con datos reales."""
    precision_ofensivo: float | None = None
    recall_ofensivo: float | None = None
    f1_ofg: float | None = None

    @classmethod
    def desde_metricas(cls, metrics: dict | None) -> "LimitesModelo":
        try:
            production = next(m for m in metrics["models"] if m["name"] == metrics["production"]["name"])
            offensive = production["test_binary"]["offensive"]
            return cls(offensive["precision"], offensive["recall"],
                       production["test"]["per_class"]["OFG"]["f1"])
        except (KeyError, StopIteration, TypeError):
            return cls()


@dataclass(frozen=True)
class Evaluacion:
    accion: str
    riesgo: Riesgo
    requiere_aprobacion: bool
    advertencias: tuple
    razones: tuple

    def as_dict(self) -> dict:
        return {"accion": self.accion, "riesgo": self.riesgo.value,
                "requiere_aprobacion": self.requiere_aprobacion,
                "advertencias": list(self.advertencias), "razones": list(self.razones)}


def sugerir_accion(resultado: dict, settings: AgentSettings) -> str:
    """Qué acción propone el agente cuando la persona no pide una concreta."""
    if not resultado["ofensivo"]:
        return "ninguna"
    return "ocultar" if resultado["probabilidad_ofensivo"] >= settings.hide_threshold else "marcar_revision"


def advertencias_de_confianza(resultado: dict, settings: AgentSettings,
                              limites: LimitesModelo) -> list[str]:
    """Avisos sobre qué tan fiable es ESTE veredicto concreto."""
    notes = []
    p, umbral = resultado["probabilidad_ofensivo"], resultado["umbral"]
    if abs(p - umbral) <= settings.borderline_margin:
        notes.append(f"La probabilidad de ofensa ({pct(p)}) está cerca del umbral ({pct(umbral, 0)}): "
                     "el detector no está seguro.")
    if resultado["clase"] == "OFG":
        detail = f" (F1 de {num(limites.f1_ofg)} en prueba)" if limites.f1_ofg is not None else ""
        notes.append(f"El detector acierta poco con la clase «ofensivo a un grupo»{detail}: "
                     "conviene verificarlo a mano.")
    return notes


def evaluar(accion: str, resultado: dict, settings: AgentSettings,
            limites: LimitesModelo | None = None) -> Evaluacion:
    """Decide si la acción puede aplicarse sola o necesita aprobación, y con qué advertencias."""
    if accion not in RIESGO:
        raise ValueError(f"Acción no permitida: {accion}")
    limites = limites or LimitesModelo()
    riesgo = RIESGO[accion]
    requiere = riesgo is Riesgo.ALTO

    razones = []
    if requiere:
        razones.append("Es una acción con consecuencias para otra persona: la aprueba una persona.")
        if limites.precision_ofensivo is not None:
            razones.append(
                f"De cada 100 comentarios que el detector marca como ofensivos, unos "
                f"{round(limites.precision_ofensivo * 100)} lo son de verdad (precisión "
                f"{num(limites.precision_ofensivo)} en prueba).")
    else:
        razones.append("Es una acción de bajo riesgo: solo deja el comentario en la cola de revisión.")

    advertencias = advertencias_de_confianza(resultado, settings, limites)
    if requiere and not resultado["ofensivo"]:
        advertencias.insert(0, f"El detector NO considera este comentario ofensivo "
                               f"({pct(resultado['probabilidad_ofensivo'])}). Revisa bien antes de aprobar.")
    return Evaluacion(accion, riesgo, requiere, tuple(advertencias), tuple(razones))
