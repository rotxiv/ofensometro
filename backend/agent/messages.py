"""Textos que ve la persona. Son plantillas con los resultados reales: no los redacta el modelo
de lenguaje, así que son siempre coherentes con lo que hizo el agente."""

from agent.fmt import num, pct

ACCION = {  # (infinitivo, pasado)
    "marcar_revision": ("marcar para revisión", "dejé el comentario marcado para revisión"),
    "advertir_autor": ("advertir al autor", "registré la advertencia al autor"),
    "ocultar": ("ocultar", "oculté el comentario"),
}
DATOS = {"offendes": "OffendES", "sintetico": "datos sintéticos de demostración"}

FUERA_DE_ALCANCE = (
    "Solo puedo ayudarte con la moderación de comentarios en español: evaluar si un comentario es "
    "ofensivo, revisar varios a la vez, proponer acciones de moderación (que tú apruebas) o explicar "
    "qué tan fiable es el detector.")
ACLARAR_SIN_COMENTARIO = "¿Cuál es el comentario que quieres revisar? Pégalo en tu mensaje."
ACLARAR_VARIOS = ("Para proponer una acción necesito un solo comentario. "
                  "¿Con cuál de ellos quieres empezar?")
ACLARAR_DUDA = ("No estoy seguro de lo que necesitas. ¿Quieres que evalúe un comentario, que revise "
                "varios o que te explique qué tan fiable es el detector?")


def veredicto(result: dict) -> str:
    return "ofensivo" if result["ofensivo"] else "no ofensivo"


def clasificar(result: dict) -> str:
    text = (f"El comentario es {veredicto(result)} (probabilidad de ofensa: "
            f"{pct(result['probabilidad_ofensivo'])}). Clase más probable: {result['nombre_clase']}.")
    words = [w["palabra"] for w in result.get("palabras", [])][:4]
    if result["ofensivo"] and words:
        text += " Palabras que más pesaron: " + ", ".join(words) + "."
    return text


def lote(summary: dict) -> str:
    total, off, clean = summary["total"], summary["ofensivos"], summary["no_ofensivos"]
    return (f"Revisé {total} {'comentario' if total == 1 else 'comentarios'}: "
            f"{off} {'ofensivo' if off == 1 else 'ofensivos'} y "
            f"{clean} {'no ofensivo' if clean == 1 else 'no ofensivos'}.")


def moderar_sin_accion(result: dict) -> str:
    return (f"El detector considera el comentario {veredicto(result)} "
            f"({pct(result['probabilidad_ofensivo'])}), así que no propongo ninguna acción.")


def moderar_pendiente(action: str, result: dict) -> str:
    return (f"Propongo {ACCION[action][0]} este comentario. El detector lo considera "
            f"{veredicto(result)} ({pct(result['probabilidad_ofensivo'])}), pero es una acción con "
            "consecuencias y necesita tu aprobación antes de aplicarse. Revisa la evidencia y "
            "aprueba, rechaza o edita.")


def moderar_aplicada(action: str) -> str:
    return f"Listo: {ACCION[action][1]}. Es una acción de bajo riesgo y se aplicó automáticamente."


def modelo(metrics: dict) -> str:
    try:
        production = next(m for m in metrics["models"] if m["name"] == metrics["production"]["name"])
        offensive = production["test_binary"]["offensive"]
        ofg = production["test"]["per_class"]["OFG"]["f1"]
        text = (f"El detector es {production['label']}, entrenado con "
                f"{DATOS.get(metrics.get('data_source'), metrics.get('data_source'))} y probado con "
                f"{metrics['dataset']['test_size']} comentarios. En la prueba, el F1 macro (las cuatro "
                f"clases con el mismo peso) fue {num(production['test']['f1_macro'], 3)}. Para detectar "
                f"lo ofensivo: precisión {pct(offensive['precision'])} y recall {pct(offensive['recall'])}, "
                f"es decir, de cada 100 comentarios que marca como ofensivos, unos "
                f"{round(offensive['precision'] * 100)} lo son de verdad. Con «ofensivo a un grupo» "
                f"acierta poco (F1 {num(ofg)}). Por eso las acciones con consecuencias necesitan tu "
                "aprobación.")
        if metrics.get("demo_mode"):
            text += " Atención: este es un modelo de demostración entrenado con datos sintéticos."
        return text
    except (KeyError, StopIteration, TypeError):
        return "No pude leer las métricas del detector."


def decision_humana(decision: str, action: str, edited: bool) -> str:
    if decision == "rechazar":
        return "Acción rechazada. No se aplicó ningún cambio."
    prefix = "Aprobada con tu edición" if edited else "Aprobada"
    return f"{prefix}: {ACCION[action][1]}. Quedó registrada en la cola de moderación."


def error_herramienta(detail: str) -> str:
    return (f"No pude completar la tarea: {detail} No hice ningún cambio. "
            "Inténtalo de nuevo en unos minutos.")


def error_modelo_lenguaje() -> str:
    return ("No pude interpretar tu mensaje porque el servicio de lenguaje no respondió. "
            "No hice ningún cambio. Inténtalo de nuevo en unos minutos.")
