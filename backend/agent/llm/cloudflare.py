"""Cliente de Cloudflare Workers AI mediante su endpoint compatible con OpenAI.

    POST https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/v1/chat/completions

Necesita el ID de la cuenta y un token con permisos de Workers AI. No todos los modelos admiten
el modo JSON con esquema, así que la petición se intenta en varias formas, de la más estricta a la
más simple, y el cliente recuerda cuál funcionó para no repetir intentos fallidos.
"""

from agent.config import CloudflareSettings
from agent.errors import LLMError
from agent.llm.base import extract_json, post_json

BASE = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"


class CloudflareClient:
    name = "cloudflare"

    def __init__(self, settings: CloudflareSettings, timeout: float, max_tokens: int):
        self.settings = settings
        self.model = settings.model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.variant = ""        # la forma de petición que funcionó la última vez
        self._start = 0

    def _variants(self, schema: dict, schema_name: str) -> list[tuple[str, dict]]:
        structured = {"type": "json_schema",
                      "json_schema": {"name": schema_name, "schema": schema, "strict": True}}
        variants = []
        if self.settings.reasoning_effort:
            variants.append(("esquema+razonamiento",
                             {"response_format": structured,
                              "reasoning_effort": self.settings.reasoning_effort}))
        variants += [("esquema", {"response_format": structured}),
                     ("json", {"response_format": {"type": "json_object"}}),
                     ("texto", {})]
        return variants

    def complete_json(self, system: str, user: str, schema: dict, *, schema_name: str) -> dict:
        url = BASE.format(account=self.settings.account_id)
        headers = {"Authorization": f"Bearer {self.settings.api_token}"}
        base = {"model": self.model, "temperature": 0, "max_tokens": self.max_tokens,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}]}
        variants = self._variants(schema, schema_name)
        last_error = None
        for index in range(self._start, len(variants)):
            label, extra = variants[index]
            try:
                reply = post_json(url, headers, {**base, **extra}, self.timeout, self.name)
            except LLMError as error:
                if error.kind != "bad_request":
                    raise                      # cuota, llave, red...: otra forma de petición no ayuda
                last_error = error             # el modelo no admite esta forma: probar la siguiente
                continue
            self._start, self.variant = index, label
            return extract_json(self._content(reply), self.name)
        raise last_error or LLMError("bad_request", "petición rechazada", provider=self.name)

    @staticmethod
    def _content(reply: dict) -> str:
        try:
            content = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("invalid_response", "respuesta sin mensaje", provider="cloudflare") from None
        if isinstance(content, list):          # algunos modelos devuelven una lista de partes
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        if not content:
            raise LLMError("invalid_response", "el modelo no devolvió contenido (¿se cortó por "
                           "max_tokens?)", provider="cloudflare")
        return content
