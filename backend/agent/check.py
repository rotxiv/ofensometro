"""Comprueba que tus proveedores de modelo de lenguaje funcionan con el agente.

    python -m agent.check

Para cada proveedor configurado envía UNA petición real de enrutamiento (la misma que hace el
agente), valida la respuesta y muestra qué forma de petición aceptó el modelo. Consume una llamada
de tu cuota por proveedor. No imprime nunca las llaves.
"""

import sys
import time

from agent.config import get_settings
from agent.errors import LLMError
from agent.llm.cloudflare import CloudflareClient
from agent.llm.gemini import GeminiClient
from agent.router import SYSTEM_PROMPT, USER_TEMPLATE
from agent.schemas import DECISION_SCHEMA, Decision

MESSAGE = "¿Es ofensivo este comentario? «Eres un inútil, nadie te soporta»"
EXPECTED = "clasificar"

HINTS = {
    "auth": "Revisa la llave o el token y sus permisos (Cloudflare: Workers AI Read y Edit).",
    "rate_limit": "Cuota o ritmo excedidos: espera un poco o revisa los límites de tu cuenta.",
    "bad_request": "El proveedor rechazó la petición: revisa el nombre del modelo "
                   "(CLOUDFLARE_MODEL / GEMINI_MODEL); puede haber cambiado o no estar en tu plan.",
    "timeout": "El proveedor no respondió a tiempo: reintenta o sube LLM_TIMEOUT_SECONDS.",
    "network": "No hay conexión con el proveedor: revisa tu internet.",
    "unavailable": "Error del lado del proveedor: reintenta en unos minutos.",
    "invalid_response": "El modelo respondió algo que no es el JSON esperado: prueba otro modelo.",
}


def check(client) -> bool:
    print(f"\n[{client.name}] modelo: {client.model}")
    began = time.monotonic()
    try:
        data = Decision.model_validate(client.complete_json(
            SYSTEM_PROMPT, USER_TEMPLATE.format(mensaje=MESSAGE), DECISION_SCHEMA,
            schema_name="decision_router"))
    except LLMError as error:
        print(f"  ✗ FALLÓ ({error.kind}): {error}")
        print(f"    → {HINTS.get(error.kind, '')}")
        return False
    except ValueError as error:
        print(f"  ✗ La respuesta no cumple el esquema del router: {str(error)[:200]}")
        print("    → Prueba otro modelo.")
        return False
    ms = int((time.monotonic() - began) * 1000)
    print(f"  ✓ respondió en {ms} ms, forma de petición: {client.variant or 'n/d'}")
    print(f"    ruta={data.ruta} confianza={data.confianza} comentarios={data.comentarios}")
    if data.ruta != EXPECTED:
        print(f"    ⚠ Se esperaba la ruta «{EXPECTED}»: el modelo funciona pero enruta distinto.")
    return True


def main() -> int:
    settings = get_settings()
    clients = []
    if settings.cloudflare.configured:
        clients.append(CloudflareClient(settings.cloudflare, settings.llm_timeout, settings.llm_max_tokens))
    if settings.gemini.configured:
        clients.append(GeminiClient(settings.gemini, settings.llm_timeout, settings.llm_max_tokens))

    print("Orden configurado (LLM_PROVIDER):", ", ".join(settings.providers) or "(vacío)")
    print("Cloudflare:", "configurado" if settings.cloudflare.configured else
          "FALTA CLOUDFLARE_ACCOUNT_ID o CLOUDFLARE_API_TOKEN")
    print("Gemini    :", "configurado" if settings.gemini.configured else "FALTA GEMINI_API_KEY")
    if not clients:
        print("\nNo hay ningún proveedor configurado: copia .env.example a .env y completa las llaves.")
        return 2
    results = [check(client) for client in clients]
    print(f"\n{sum(results)} de {len(results)} proveedores funcionan.")
    return 0 if any(results) else 1


if __name__ == "__main__":
    sys.exit(main())
