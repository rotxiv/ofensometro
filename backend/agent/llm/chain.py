"""Cadena de proveedores con respaldo: si el principal falla, prueba con el siguiente."""

import logging
import time
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from agent.errors import LLMError, LLMUnavailable
from agent.llm.base import Attempt, Completion

log = logging.getLogger("agent.llm")


class LLMChain:
    def __init__(self, clients: list, deadline: float = 45.0):
        self.clients = clients
        self.deadline = deadline

    @property
    def description(self) -> list[dict]:
        return [{"nombre": c.name, "modelo": c.model} for c in self.clients]

    @property
    def scripted(self) -> bool:
        return all(c.name == "guion" for c in self.clients)

    def complete_json(self, system: str, user: str, schema: dict, *, schema_name: str,
                      validate: Callable[[dict], Any]) -> Completion:
        """Pide la decisión a cada proveedor, por orden, hasta que uno responda algo VÁLIDO.

        `validate` convierte y comprueba el JSON (por ejemplo, con Pydantic): una respuesta que
        no cumple cuenta como fallo del proveedor y se pasa al siguiente.
        """
        attempts: list[Attempt] = []
        started = time.monotonic()
        for client in self.clients:
            if attempts and time.monotonic() - started > self.deadline:
                log.warning("Se agotó el tiempo total (%.0f s) antes de probar %s",
                            self.deadline, client.name)
                break
            began = time.monotonic()
            try:
                data = validate(client.complete_json(system, user, schema, schema_name=schema_name))
            except LLMError as error:
                attempts.append(Attempt(client.name, client.model, False, _ms(began),
                                        error.kind, str(error)))
            except (ValueError, ValidationError) as error:
                attempts.append(Attempt(client.name, client.model, False, _ms(began),
                                        "invalid_response", f"respuesta no válida: {str(error)[:160]}"))
            else:
                attempts.append(Attempt(client.name, client.model, True, _ms(began),
                                        variant=getattr(client, "variant", "")))
                return Completion(data, client.name, client.model, _ms(started), attempts)
            log.warning("Proveedor %s falló: %s", client.name, attempts[-1].detail)
        raise LLMUnavailable(attempts)


def _ms(since: float) -> int:
    return int((time.monotonic() - since) * 1000)
