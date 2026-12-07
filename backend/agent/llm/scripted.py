"""Cliente «de guion»: devuelve respuestas preparadas en lugar de llamar a un modelo real.

NO es un modelo de lenguaje: sirve para ejecutar el agente sin red ni llaves (desarrollo y casos
reproducibles). La traza lo identifica siempre como proveedor «guion».
"""

from collections.abc import Callable
from typing import Any

from agent.errors import LLMError


class ScriptedLLM:
    name = "guion"
    model = "guion"
    variant = "guion"

    def __init__(self, script: "list[Any] | Callable[[str], Any]", name: str = "guion"):
        """`script`: lista de respuestas (dict o excepción) que se entregan en orden, o una
        función que recibe el mensaje del usuario y devuelve la respuesta."""
        self._script = script
        self.name = name
        self.calls: list[str] = []

    def complete_json(self, system: str, user: str, schema: dict, *, schema_name: str) -> dict:
        self.calls.append(user)
        if callable(self._script):
            answer = self._script(user)
        elif self._script:
            answer = self._script.pop(0)
        else:
            raise LLMError("unavailable", "el guion no tiene más respuestas", provider=self.name)
        if isinstance(answer, Exception):
            raise answer
        return answer
