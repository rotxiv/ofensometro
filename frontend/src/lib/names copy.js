// Nombres que entiende una persona para lo que en el modelo son identificadores.

export const NORMALIZERS = { stem: "Raíz (stemming)", lemma: "Lema (spaCy)", "-": "—" };
export const STOPWORD_LISTS = {
  spacy_full: "Lista completa de spaCy",
  adjusted: "Lista ajustada al dominio",
  "-": "—",
};
export const NGRAMS = { "1-1": "Palabras sueltas", "1-2": "Palabras y pares", "-": "—" };
export const STAGES = { cribado: "Cribado", ajuste: "Ajuste", "línea base": "Línea base" };
export const MODELS = {
  complement_nb: "Naive Bayes complementario",
  logistic_regression: "Regresión logística",
  baseline: "Línea base",
};
export const FACTORS = {
  normalizer: ["Raíz o lema", NORMALIZERS],
  stopword_list: ["Stop words", STOPWORD_LISTS],
  ngram_range: ["Palabras sueltas o pares", NGRAMS],
  model: ["Modelo", MODELS],
};

export function hyperparameters(object) {
  const entries = Object.entries(object ?? {});
  if (entries.length === 0) return "valores por defecto";
  return entries.map(([k, v]) => `${k} = ${v === null ? "ninguno" : v}`).join(", ");
}

// -- Agente de moderación --------------------------------------------------------------------
export const ROUTES = {
  clasificar: "Clasificar un comentario",
  revisar_lote: "Revisar varios comentarios",
  moderar: "Moderar un comentario",
  consultar_modelo: "Consultar el detector",
  aclarar: "Pedir información",
  fuera_de_alcance: "Fuera de alcance",
};
export const ACTIONS = {
  marcar_revision: "Marcar para revisión",
  advertir_autor: "Advertir al autor",
  ocultar: "Ocultar el comentario",
};
export const ACTION_STATES = {
  pendiente_aprobacion: "Pendiente de aprobación",
  ejecutada: "Ejecutada",
  rechazada: "Rechazada",
};
// estado de la respuesta -> [texto, tono]
export const REPLY_STATES = {
  completada: ["Listo", "clean"],
  pendiente_aprobacion: ["Espera tu aprobación", "wait"],
  requiere_informacion: ["Necesito más información", "info"],
  fuera_de_alcance: ["Fuera de alcance", "info"],
  error_herramienta: ["No se pudo completar", "risk"],
  error_modelo_lenguaje: ["No se pudo completar", "risk"],
};
export const APPROVALS = { automatica: "automáticamente", humana: "por una persona" };

