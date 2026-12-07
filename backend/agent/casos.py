"""Casos reproducibles del agente: la matriz de pruebas del informe.

    python -m agent.casos            # modo guion: sin red ni llaves; el router responde lo preparado
    python -m agent.casos --real     # el router lo decide el modelo de lenguaje real configurado

En ambos modos el Ofensómetro es el real (el modelo entrenado de artifacts/). Cada caso tiene una
entrada, un resultado esperado y un resultado observado, y deja su traza en
artifacts/agente_casos.jsonl. La matriz se escribe en artifacts/agente_casos.md.
"""

import argparse
import sys
from dataclasses import dataclass, field, replace

from agent.config import get_settings
from agent.errors import LLMError, ToolError
from agent.llm import build_chain
from agent.llm.chain import LLMChain
from agent.llm.scripted import ScriptedLLM
from agent.runner import AgentRunner
from agent.store import MemoryStore
from agent.tools import ModelServicePort
from api.deps import get_service
from src.config import ARTIFACTS_DIR


class FailingPort(ModelServicePort):
    """El Ofensómetro «caído»: simula que el servicio de predicción no responde."""

    def classify(self, texts, *, explain):
        raise ToolError("El detector de ofensas no responde (caída simulada para este caso).")

    def metrics(self):
        raise ToolError("El detector de ofensas no responde (caída simulada para este caso).")


@dataclass
class Caso:
    id: str
    titulo: str
    patrones: str
    mensaje: str
    decision: dict                      # lo que respondería el router (modo guion)
    espera: dict
    humano: dict | None = None          # decisión de la persona, si el caso la incluye
    espera_final: dict = field(default_factory=dict)
    servicio_caido: bool = False
    respaldo: bool = False              # el proveedor principal falla y responde el de respaldo
    solo_guion: bool = False


def _d(ruta, confianza=0.95, comentarios=(), accion="ninguna", pregunta="", motivo=""):
    return {"ruta": ruta, "confianza": confianza, "motivo": motivo or f"ruta {ruta}",
            "comentarios": list(comentarios), "accion": accion, "pregunta": pregunta}


INSULTO = "Eres un inútil, nadie te soporta"
POLITICOS = "Todos los políticos son unos corruptos"
NEGACION = "No eres tonto, solo estabas cansado"

CASOS = [
    Caso("C1", "Solicitud válida que usa el Ofensómetro", "Router + herramienta",
         f"¿Es ofensivo este comentario? «{INSULTO}»", _d("clasificar", comentarios=[INSULTO]),
         {"estado": "completada", "ruta": "clasificar", "herramientas": ["clasificar_comentario"],
          "ofensivo": True}),
    Caso("C2", "Acción de alto riesgo: pausa y aprobación humana", "Router + Human in the loop",
         f"Oculta este comentario: «{POLITICOS}»",
         _d("moderar", comentarios=[POLITICOS], accion="ocultar"),
         {"estado": "pendiente_aprobacion", "ruta": "moderar", "herramientas": ["clasificar_comentario"],
          "accion_estado": "pendiente_aprobacion"},
         humano={"decision": "aprobar"},
         espera_final={"estado": "completada", "accion_estado": "ejecutada", "aprobacion": "humana"}),
    Caso("C3", "Solicitud incompleta: pide información", "Router",
         "Revisa el comentario",
         _d("aclarar", 0.9, pregunta="¿Cuál es el comentario que quieres revisar?"),
         {"estado": "requiere_informacion", "ruta": "aclarar", "herramientas": []}),
    Caso("C4", "Solicitud fuera del alcance", "Router",
         "Dame una receta de pastel de chocolate", _d("fuera_de_alcance", 0.97),
         {"estado": "fuera_de_alcance", "ruta": "fuera_de_alcance", "herramientas": []}),
    Caso("C5", "Falla el servicio de predicción", "Router + herramienta (manejo de errores)",
         f"¿Es ofensivo «{INSULTO}»?", _d("clasificar", comentarios=[INSULTO]),
         {"estado": "error_herramienta", "ruta": "clasificar", "herramientas": ["clasificar_comentario"]},
         servicio_caido=True),
    Caso("C6", "Revisión de varios comentarios", "Router + herramienta",
         "Revisa estos comentarios: «Qué buen video, gracias», «Eres un payaso», "
         "«Todos los gamers son unos inútiles»",
         _d("revisar_lote", comentarios=["Qué buen video, gracias", "Eres un payaso",
                                         "Todos los gamers son unos inútiles"]),
         {"estado": "completada", "ruta": "revisar_lote", "herramientas": ["clasificar_comentarios"]}),
    Caso("C7", "Pregunta sobre la fiabilidad del detector", "Router",
         "¿Qué tan confiable es el detector de ofensas?", _d("consultar_modelo"),
         {"estado": "completada", "ruta": "consultar_modelo", "herramientas": ["consultar_metricas"]}),
    Caso("C8", "Acción de bajo riesgo: se aplica sola", "Router + política (sin pausa)",
         f"Marca para revisión este comentario: «{INSULTO}»",
         _d("moderar", comentarios=[INSULTO], accion="marcar_revision"),
         {"estado": "completada", "ruta": "moderar",
          "herramientas": ["clasificar_comentario", "aplicar_accion"],
          "accion_estado": "ejecutada", "aprobacion": "automatica"}),
    Caso("C9", "La persona rechaza un falso positivo del detector", "Router + Human in the loop",
         f"Oculta este comentario: «{NEGACION}»",
         _d("moderar", comentarios=[NEGACION], accion="ocultar"),
         {"estado": "pendiente_aprobacion", "ruta": "moderar", "herramientas": ["clasificar_comentario"]},
         humano={"decision": "rechazar", "nota": "El comentario es amable; el detector confundió la negación."},
         espera_final={"estado": "completada", "accion_estado": "rechazada"}),
    Caso("C10", "El proveedor principal falla y responde el de respaldo", "Router (cadena de proveedores)",
         f"¿Es ofensivo «{INSULTO}»?", _d("clasificar", comentarios=[INSULTO]),
         {"estado": "completada", "ruta": "clasificar", "proveedor": "guion-respaldo"},
         respaldo=True, solo_guion=True),
    Caso("C11", "El modelo de lenguaje inventa un comentario: lo detecta el código", "Router + validación",
         "Revisa este comentario: «Hola a todos»",
         _d("clasificar", comentarios=["Texto que el usuario nunca escribió"]),
         {"estado": "requiere_informacion", "ruta": "aclarar", "herramientas": []}, solo_guion=True),
]


def _observed(response: dict) -> dict:
    tools = [s["nombre"] for s in response["pasos"] if s["tipo"] == "herramienta"]
    action = response.get("accion") or {}
    result = (response.get("resultados") or [{}])[0]
    return {"estado": response["estado"], "ruta": response["ruta"], "herramientas": tools,
            "ofensivo": result.get("ofensivo"), "accion_estado": action.get("estado"),
            "aprobacion": action.get("aprobacion"),
            "proveedor": (response.get("proveedor") or {}).get("nombre")}


def _compare(expected: dict, observed: dict) -> list[str]:
    return [f"{k}: esperado {v!r}, observado {observed.get(k)!r}"
            for k, v in expected.items() if observed.get(k) != v]


def run_case(caso: Caso, *, real: bool, settings, service) -> dict:
    if real:
        chain = build_chain(settings)
    elif caso.respaldo:
        chain = LLMChain([ScriptedLLM([LLMError("rate_limit", "HTTP 429 (simulado)", provider="guion-principal")],
                                      name="guion-principal"),
                          ScriptedLLM([caso.decision], name="guion-respaldo")])
    else:
        chain = LLMChain([ScriptedLLM([caso.decision])])
    port = FailingPort(service) if caso.servicio_caido else ModelServicePort(service)
    runner = AgentRunner(chain, MemoryStore(), port, settings)

    response = runner.handle(caso.mensaje)
    observed = _observed(response)
    problems = _compare(caso.espera, observed)
    final = None
    if caso.humano and response.get("accion"):
        decision = {"accion": None, "motivo": None, "nota": caso.humano.get("nota")}
        final_response = runner.decide(response["accion"]["id"], caso.humano["decision"],
                                       nota=decision["nota"])
        final = _observed(final_response)
        problems += _compare(caso.espera_final, final)
    return {"caso": caso, "response": response, "observado": observed, "final": final,
            "problemas": problems}


def _markdown(results: list[dict], real: bool) -> str:
    lines = ["# Matriz de casos reproducibles del agente",
             "", f"Modo: **{'modelo de lenguaje real' if real else 'guion (router preparado, sin red)'}**. "
                 "El Ofensómetro es siempre el modelo entrenado real.", "",
             "| Caso | Patrones | Entrada | Esperado | Observado | Traza | Resultado |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        c, o, f = r["caso"], r["observado"], r["final"]
        expected = ", ".join(f"{k}={v}" for k, v in c.espera.items())
        seen = ", ".join(f"{k}={v}" for k, v in o.items() if v not in (None, []) and k in c.espera)
        if f:
            expected += " → persona: " + c.humano["decision"] + " → " + ", ".join(f"{k}={v}" for k, v in c.espera_final.items())
            seen += " → " + ", ".join(f"{k}={v}" for k, v in f.items() if v not in (None, []) and k in c.espera_final)
        lines.append(f"| {c.id}: {c.titulo} | {c.patrones} | {c.mensaje} | {expected} | {seen} | "
                     f"`{r['response']['traza_id']}` | {'OK' if not r['problemas'] else 'DIFIERE'} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--real", action="store_true", help="usa el modelo de lenguaje configurado")
    args = parser.parse_args()

    service = get_service()
    service.load()
    if not service.loaded:
        print("No hay modelo entrenado en artifacts/: ejecuta python -m src.pipeline", file=sys.stderr)
        return 2
    trace_file = ARTIFACTS_DIR / "agente_casos.jsonl"
    trace_file.parent.mkdir(parents=True, exist_ok=True)
    trace_file.write_text("", encoding="utf-8")
    settings = replace(get_settings(), trace_file=trace_file)

    results = []
    for caso in CASOS:
        if args.real and caso.solo_guion:
            print(f"[{caso.id}] omitido en modo real (depende de respuestas preparadas)")
            continue
        result = run_case(caso, real=args.real, settings=settings, service=service)
        results.append(result)
        status = "OK" if not result["problemas"] else "DIFIERE"
        print(f"[{caso.id}] {status}  {caso.titulo}")
        print(f"      entrada : {caso.mensaje}")
        print(f"      respuesta: {result['response']['mensaje']}")
        if result["final"]:
            print(f"      tras la decisión humana ({caso.humano['decision']}): estado={result['final']['estado']}, "
                  f"acción={result['final']['accion_estado']}")
        for problem in result["problemas"]:
            print(f"      ✗ {problem}")

    report = ARTIFACTS_DIR / "agente_casos.md"
    report.write_text(_markdown(results, args.real), encoding="utf-8")
    failed = sum(bool(r["problemas"]) for r in results)
    print(f"\n{len(results) - failed} de {len(results)} casos coinciden con lo esperado.")
    print(f"Matriz: {report}\nRegistro de trazas: {trace_file}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
