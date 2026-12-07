"""Construcción de la cadena de proveedores a partir de la configuración."""

import logging

from agent.config import AgentSettings
from agent.errors import NotConfigured
from agent.llm.chain import LLMChain
from agent.llm.cloudflare import CloudflareClient
from agent.llm.gemini import GeminiClient

log = logging.getLogger("agent.llm")

__all__ = ["LLMChain", "build_chain"]


def build_chain(settings: AgentSettings) -> LLMChain:
    """Crea los clientes de los proveedores configurados, en el orden de LLM_PROVIDER."""
    clients = []
    for name in settings.providers:
        if name == "cloudflare" and settings.cloudflare.configured:
            clients.append(CloudflareClient(settings.cloudflare, settings.llm_timeout,
                                            settings.llm_max_tokens))
        elif name == "gemini" and settings.gemini.configured:
            clients.append(GeminiClient(settings.gemini, settings.llm_timeout,
                                        settings.llm_max_tokens))
        else:
            log.warning("Proveedor '%s' omitido: no está configurado o no se reconoce", name)
    if not clients:
        raise NotConfigured(
            "El asistente no tiene un modelo de lenguaje configurado. Define "
            "CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN, o GEMINI_API_KEY, en el .env del backend.")
    return LLMChain(clients, settings.llm_deadline)
