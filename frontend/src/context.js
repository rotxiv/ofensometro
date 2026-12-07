import { createContext, useContext } from "react";

// Lo que casi todas las pantallas necesitan: las clases (nombre, descripción, si ofenden).
// conversación con el asistente, que vive aquí para no perderse al cambiar de pantalla.
export const AppContext = createContext({ labels: [] });

export function useApp() {
  const context = useContext(AppContext);
  const { labels } = context;
  const byCode = Object.fromEntries(labels.map((l) => [l.codigo, l]));
  return { ...context, byCode };
}
