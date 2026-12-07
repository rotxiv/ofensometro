import { useId, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { dateTime, percent } from "../lib/format.js";
import { ACTION_STATES, ACTIONS, APPROVALS } from "../lib/names.js";
import ClassBars from "./ClassBars.jsx";
import Meter from "./Meter.jsx";

// Una acción de moderación propuesta por el agente. Si está pendiente, una persona decide:
// aprobar, editar o rechazar. Si ya se resolvió, muestra cómo terminó.
export default function ApprovalCard({ action, onDecided }) {
  const { labels } = useApp();
  const id = useId();
  const [mode, setMode] = useState("view"); // view | edit
  const [note, setNote] = useState("");
  const [edit, setEdit] = useState({ accion: action.accion, motivo: action.motivo });
  const [status, setStatus] = useState({ busy: false, error: null });

  const pending = action.estado === "pendiente_aprobacion";
  const result = action.evidencia?.resultado;
  const policy = action.evidencia?.politica;
  const tone = { pendiente_aprobacion: "wait", ejecutada: "clean", rechazada: "info" }[action.estado];

  async function decide(decision, extra = {}) {
    setStatus({ busy: true, error: null });
    try {
      const response = await api.agentDecide(action.id, { decision, nota: note.trim() || undefined, ...extra });
      setStatus({ busy: false, error: null });
      onDecided?.(response);
    } catch (error) {
      setStatus({ busy: false, error: error.message });
    }
  }

  return (
    <section className="approval" aria-labelledby={`${id}-title`}>
      <header className="approval-head">
        <h3 id={`${id}-title`}>{ACTIONS[action.accion] ?? action.accion}</h3>
        <span className={`badge is-${tone}`}>{ACTION_STATES[action.estado]}</span>
      </header>

      <blockquote className="sheet-text approval-comment">{action.comentario}</blockquote>
      <p className="muted small">{action.motivo}</p>

      {result && (
        <details className="disclosure" open={pending}>
          <summary>Evidencia del detector</summary>
          <Meter value={result.probabilidad_ofensivo} threshold={result.umbral} />
          <ClassBars values={result.probabilidades} labels={labels} highlight={result.clase} />
          {result.palabras?.length > 0 && (
            <ul className="chips tight">
              {result.palabras.map((w) => <li key={w.palabra} className="chip plain">{w.palabra}</li>)}
            </ul>
          )}
        </details>
      )}

      {policy && pending && (
        <>
          {policy.advertencias?.length > 0 && (
            <ul className="warnings">
              {policy.advertencias.map((text) => <li key={text}>{text}</li>)}
            </ul>
          )}
          <p className="muted small">{policy.razones?.join(" ")}</p>
        </>
      )}

      {!pending && (
        <p className="small">
          {action.estado === "ejecutada"
            ? `Aplicada ${APPROVALS[action.aprobacion] ?? ""}${action.editada ? ", con edición" : ""}`
            : "Rechazada por una persona; no se aplicó ningún cambio"}
          {action.decidido_en && <span className="muted"> el {dateTime(action.decidido_en)}</span>}.
          {action.nota && <span className="muted"> Nota: {action.nota}</span>}
        </p>
      )}

      {pending && mode === "view" && (
        <div className="approval-actions" role="group" aria-label="Decisión sobre la acción">
          <button type="button" className="button primary" disabled={status.busy} onClick={() => decide("aprobar")}>
            Aprobar
          </button>
          <button type="button" className="button secondary" disabled={status.busy} onClick={() => setMode("edit")}>
            Editar
          </button>
          <button type="button" className="button quiet" disabled={status.busy} onClick={() => decide("rechazar")}>
            Rechazar
          </button>
        </div>
      )}

      {pending && mode === "edit" && (
        <form className="approval-edit" onSubmit={(e) => { e.preventDefault(); decide("editar", edit); }}>
          <label htmlFor={`${id}-accion`}>Acción</label>
          <select id={`${id}-accion`} value={edit.accion} onChange={(e) => setEdit({ ...edit, accion: e.target.value })}>
            {Object.entries(ACTIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
          <label htmlFor={`${id}-motivo`}>Motivo</label>
          <input id={`${id}-motivo`} type="text" maxLength={300} value={edit.motivo}
                 onChange={(e) => setEdit({ ...edit, motivo: e.target.value })} />
          <div className="approval-actions">
            <button type="submit" className="button primary" disabled={status.busy}>Aplicar con mi edición</button>
            <button type="button" className="button quiet" onClick={() => setMode("view")}>Cancelar</button>
          </div>
        </form>
      )}

      {pending && (
        <>
          <label htmlFor={`${id}-nota`} className="small muted note-label">Nota (opcional)</label>
          <input id={`${id}-nota`} type="text" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)}
                 placeholder="Por qué apruebas, editas o rechazas" />
        </>
      )}

      {status.error && <p className="problem" role="alert">{status.error}</p>}
      {status.busy && <p className="muted small" role="status">Aplicando tu decisión…</p>}
    </section>
  );
}
