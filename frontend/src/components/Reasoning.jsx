import { ROUTES } from "../lib/names.js";
import { percent } from "../lib/format.js";

// «Cómo decidió el agente»: la ruta que eligió el modelo de lenguaje, las herramientas que se
// ejecutaron y, en el desplegable interior, la traza completa para poder reproducirla.
export default function Reasoning({ reply }) {
  const router = reply.pasos.find((step) => step.tipo === "router");
  const tools = reply.pasos.filter((step) => step.tipo === "herramienta");
  const paused = reply.pasos.some((step) => step.tipo === "pausa");
  const human = reply.pasos.find((step) => step.tipo === "decision_humana");
  const provider = reply.proveedor;

  return (
    <details className="disclosure reasoning">
      <summary>Cómo decidió el agente</summary>
      <dl className="steps">
        <div>
          <dt>Ruta elegida</dt>
          <dd>
            {ROUTES[reply.ruta] ?? "—"}
            {reply.confianza !== null && <span className="muted"> (confianza {percent(reply.confianza, 0)})</span>}
          </dd>
        </div>
        <div>
          <dt>Modelo de lenguaje</dt>
          <dd>
            {provider ? `${provider.nombre}, ${provider.modelo}` : "no respondió"}
            {provider?.guion && <span className="tag">guion, sin modelo real</span>}
          </dd>
        </div>
        <div>
          <dt>Patrones en juego</dt>
          <dd>
            <ul className="chips tight">
              <li className="chip plain">Router y especialistas</li>
              {(paused || human) && <li className="chip plain">Human in the loop</li>}
            </ul>
          </dd>
        </div>
        <div>
          <dt>Herramientas</dt>
          <dd>
            {tools.length === 0 ? <span className="muted">ninguna</span> : (
              <ul className="plain-list tight">
                {tools.map((tool) => (
                  <li key={tool.n}>
                    <code>{tool.nombre}</code> {tool.ok ? "correcta" : `falló: ${tool.error}`}
                    <span className="muted"> ({tool.ms} ms)</span>
                  </li>
                ))}
              </ul>
            )}
          </dd>
        </div>
        {router?.ajustes?.length > 0 && (
          <div>
            <dt>Ajustes del código</dt>
            <dd>
              <ul className="plain-list tight">
                {router.ajustes.map((adjustment) => <li key={adjustment}>{adjustment}</li>)}
              </ul>
            </dd>
          </div>
        )}
        <div>
          <dt>Traza</dt>
          <dd><code>{reply.traza_id}</code></dd>
        </div>
      </dl>
      <details className="disclosure">
        <summary>Ver la traza completa</summary>
        <pre className="trace-json">{JSON.stringify(reply.pasos, null, 2)}</pre>
      </details>
    </details>
  );
}
