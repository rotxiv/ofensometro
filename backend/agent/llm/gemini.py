"""Cliente de la API de Gemini (Google AI Studio) por REST.

    POST https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent

Usa salida estructurada (esquema JSON). Como el contenido a moderar puede ser ofensivo, los filtros
de seguridad de Gemini podrían bloquearlo: se pide el umbral más permisivo que ofrece la API y,
si aun así bloquea, el agente pasa al siguiente proveedor.
"""

from agent.config import GeminiSettings
from agent.errors import LLMError
from agent.llm.base import extract_json, post_json

BASE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
CATEGORIES = ("HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH",
              "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")


class GeminiClient:
    name = "gemini"

    def __init__(self, settings: GeminiSettings, timeout: float, max_tokens: int):
        self.settings = settings
        self.model = settings.model.removeprefix("models/")
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.variant = ""
        self._start = 0

    def _variants(self, schema: dict) -> list[tuple[str, dict]]:
        safety = {"safetySettings": [{"category": c, "threshold": self.settings.safety_threshold}
                                     for c in CATEGORIES]} if self.settings.safety_threshold else {}
        structured = {"responseMimeType": "application/json", "responseJsonSchema": schema}
        variants = []
        if safety:
            variants.append(("esquema+seguridad", {"config": structured, **safety}))
        variants += [("esquema", {"config": structured}),
                     ("json", {"config": {"responseMimeType": "application/json"}})]
        return variants

    def complete_json(self, system: str, user: str, schema: dict, *, schema_name: str) -> dict:
        url = BASE.format(model=self.model)
        headers = {"x-goog-api-key": self.settings.api_key}
        variants = self._variants(schema)
        last_error = None
        for index in range(self._start, len(variants)):
            label, extra = variants[index]
            payload = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": self.max_tokens,
                                     **extra["config"]},
            }
            if "safetySettings" in extra:
                payload["safetySettings"] = extra["safetySettings"]
            try:
                reply = post_json(url, headers, payload, self.timeout, self.name)
            except LLMError as error:
                if error.kind != "bad_request":
                    raise
                last_error = error
                continue
            self._start, self.variant = index, label
            return extract_json(self._text(reply), self.name)
        raise last_error or LLMError("bad_request", "petición rechazada", provider=self.name)

    @staticmethod
    def _text(reply: dict) -> str:
        candidates = reply.get("candidates") or []
        if not candidates:
            reason = (reply.get("promptFeedback") or {}).get("blockReason", "sin candidatos")
            raise LLMError("invalid_response", f"Gemini no generó respuesta ({reason})",
                           provider="gemini")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text:
            finish = candidates[0].get("finishReason", "desconocido")
            raise LLMError("invalid_response", f"Gemini terminó sin texto ({finish})",
                           provider="gemini")
        return text
