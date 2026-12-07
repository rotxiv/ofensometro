import { useApp } from "../context.js";
import { percent, shorten } from "../lib/format.js";
import { REPLY_STATES } from "../lib/names.js";
import ApprovalCard from "./ApprovalCard.jsx";
import Reasoning from "./Reasoning.jsx";

function Results({ results }) {
  const { byCode } = useApp();
  if (results.length === 0) return null;
  return (
    <div className="table-wrap">
      <table className="table dense">
        <caption className="visually-hidden">Resultado del detector por comentario</caption>
        <thead>
          <tr>
            <th scope="col">Comentario</th>
            <th scope="col">Veredicto</th>
            <th scope="col" className="num">Prob. ofensivo</th>
            <th scope="col">Clase</th>
          </tr>
        </thead>
        <tbody>
          {results.map((r, index) => (
            <tr key={index}>
              <td title={r.comentario}>{shorten(r.comentario, 90)}</td>
              <td><span className={`badge ${r.ofensivo ? "is-risk" : "is-clean"}`}>{r.ofensivo ? "Ofensivo" : "No ofensivo"}</span></td>
              <td className="num">{percent(r.probabilidad_ofensivo)}</td>
              <td>{byCode[r.clase]?.nombre ?? r.nombre_clase}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// La respuesta del agente: texto, resultados del detector, avisos, acción propuesta y la
// explicación de cómo decidió.
export default function AgentReply({ reply, onDecided }) {
  const [label, tone] = REPLY_STATES[reply.estado] ?? [reply.estado, "info"];
  return (
    <article className="reply">
      <header className="reply-head">
        <span className={`badge is-${tone}`}>{label}</span>
        {reply.proveedor?.guion && <span className="tag">modo guion</span>}
      </header>

      <p className="reply-text">{reply.mensaje}</p>

      {reply.advertencias.length > 0 && (
        <ul className="warnings">
          {reply.advertencias.map((text) => <li key={text}>{text}</li>)}
        </ul>
      )}

      <Results results={reply.resultados} />

      {reply.accion && <ApprovalCard action={reply.accion} onDecided={onDecided} />}
      {reply.decisionMensaje && <p className="note" role="status">{reply.decisionMensaje}</p>}

      <Reasoning reply={reply} />
    </article>
  );
}
