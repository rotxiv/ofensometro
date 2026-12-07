import { api } from "../api.js";
import ApprovalCard from "../components/ApprovalCard.jsx";
import { Loading, Problem } from "../components/State.jsx";
import { useRequest } from "../hooks/useRequest.js";
import { dateTime, shorten } from "../lib/format.js";
import { ACTION_STATES, ACTIONS, APPROVALS, REPLY_STATES, ROUTES } from "../lib/names.js";

function Queue({ pending, onDecided }) {
  if (pending.loading) return <Loading what="las acciones pendientes" />;
  if (pending.error) return <Problem error={pending.error} onRetry={pending.reload} />;
  if (pending.data.length === 0) {
    return <p className="muted">No hay acciones esperando tu aprobación.</p>;
  }
  return pending.data.map((action) => <ApprovalCard key={action.id} action={action} onDecided={onDecided} />);
}

function Resolved({ rows }) {
  if (rows.length === 0) return <p className="muted">Todavía no se ha resuelto ninguna acción.</p>;
  return (
    <div className="table-wrap">
      <table className="table dense">
        <caption className="visually-hidden">Acciones de moderación resueltas</caption>
        <thead>
          <tr>
            <th scope="col">Fecha</th>
            <th scope="col">Comentario</th>
            <th scope="col">Acción</th>
            <th scope="col">Estado</th>
            <th scope="col">Cómo se resolvió</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id}>
              <td>{dateTime(a.fecha)}</td>
              <td title={a.comentario}>{shorten(a.comentario, 70)}</td>
              <td>{ACTIONS[a.accion] ?? a.accion}</td>
              <td><span className={`badge is-${a.estado === "ejecutada" ? "clean" : "info"}`}>{ACTION_STATES[a.estado]}</span></td>
              <td>
                {a.estado === "rechazada" ? "Rechazada por una persona"
                  : `${APPROVALS[a.aprobacion] ?? ""}${a.editada ? " (editada)" : ""}`}
                {a.nota && <span className="muted"> · {a.nota}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Traces({ traces }) {
  if (traces.loading) return <Loading what="el registro" />;
  if (traces.error) return <Problem error={traces.error} onRetry={traces.reload} />;
  if (traces.data.length === 0) return <p className="muted">Todavía no hay solicitudes registradas.</p>;
  return (
    <ul className="trace-list">
      {traces.data.map((t) => (
        <li key={t.id}>
          <details className="disclosure">
            <summary>
              <span className="trace-when">{dateTime(t.fecha)}</span>{" "}
              <span className={`badge is-${REPLY_STATES[t.estado]?.[1] ?? "info"}`}>{REPLY_STATES[t.estado]?.[0] ?? t.estado}</span>{" "}
              <span>{ROUTES[t.ruta] ?? "—"}</span>
              <span className="muted"> · {shorten(t.mensaje, 70)}</span>
            </summary>
            <p className="small">
              <code>{t.id}</code>, {t.proveedor ? `${t.proveedor} (${t.modelo_llm})` : "sin modelo de lenguaje"},{" "}
              {t.duracion_ms ?? "—"} ms
            </p>
            <p>{t.respuesta}</p>
            <pre className="trace-json">{JSON.stringify(t.pasos, null, 2)}</pre>
          </details>
        </li>
      ))}
    </ul>
  );
}

export default function Moderation() {
  const pending = useRequest(() => api.agentActions("pendiente_aprobacion"), []);
  const all = useRequest(() => api.agentActions(), []);
  const traces = useRequest(() => api.agentTraces(20), []);
  const refresh = () => { pending.reload(); all.reload(); traces.reload(); };

  return (
    <div className="page">
      <h1>Moderación</h1>
      <p className="lead">
        La cola de acciones que propone el asistente. Las de alto riesgo esperan aquí tu decisión; la
        cola es simulada: aplicar una acción la registra, no la ejecuta en una plataforma real.
      </p>
      <button type="button" className="button secondary" onClick={refresh}>Actualizar</button>

      <section className="block">
        <h2>Pendientes de aprobación</h2>
        <Queue pending={pending} onDecided={refresh} />
      </section>

      <section className="block">
        <h2>Acciones resueltas</h2>
        {all.loading && <Loading what="las acciones" />}
        {all.error && <Problem error={all.error} onRetry={all.reload} />}
        {all.data && <Resolved rows={all.data.filter((a) => a.estado !== "pendiente_aprobacion")} />}
      </section>

      <section className="block">
        <h2>Registro del agente</h2>
        <p className="muted">
          Cada solicitud deja una traza con la ruta elegida, las herramientas ejecutadas, sus resultados
          y los errores: sirve para reproducir una demostración.
        </p>
        <Traces traces={traces} />
      </section>
    </div>
  );
}
