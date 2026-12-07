import { useEffect, useId, useRef, useState } from "react";
import { api } from "../api.js";
import AgentReply from "../components/AgentReply.jsx";
import { Problem } from "../components/State.jsx";
import { useApp } from "../context.js";
import { useRequest } from "../hooks/useRequest.js";
import { ACTIONS } from "../lib/names.js";

const MAX_CHARS = 4000;
const EXAMPLES = [
  "¿Es ofensivo este comentario? «Eres un inútil, nadie te soporta»",
  "Revisa estos comentarios: «Qué buen video, gracias», «Eres un payaso», «Todos los gamers son unos inútiles»",
  "Oculta este comentario: «Todos los políticos son unos corruptos»",
  "¿Qué tan confiable es el detector de ofensas?",
];

let counter = 0;
const nextId = () => `turno-${++counter}`;

function Capabilities({ status }) {
  const { herramientas, politica, limites } = status;
  return (
    <details className="disclosure">
      <summary>Qué puede hacer y qué límites tiene</summary>
      <h3>Herramientas</h3>
      <ul className="plain-list">
        {herramientas.map((tool) => (
          <li key={tool.nombre}>
            <code>{tool.nombre}</code>: {tool.descripcion}
            {tool.efectos && <span className="tag">con efectos</span>}
          </li>
        ))}
      </ul>
      <h3>Qué acciones exigen tu aprobación</h3>
      <ul className="plain-list">
        {Object.entries(politica).map(([action, rule]) => (
          <li key={action}>
            {ACTIONS[action]}: {rule.requiere_aprobacion
              ? "siempre espera tu aprobación"
              : "se aplica sola (bajo riesgo)"}
          </li>
        ))}
      </ul>
      <p className="muted small">
        Hasta {limites.llamadas_a_herramientas} llamadas a herramientas por solicitud y{" "}
        {limites.comentarios_por_mensaje} comentarios por mensaje.
      </p>
    </details>
  );
}

export default function Assistant() {
  const { chat, setChat } = useApp();
  const status = useRequest(api.agentStatus);
  const fieldId = useId();
  const endRef = useRef(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [chat.length, busy]);

  async function send(value = text) {
    const message = value.trim();
    if (!message || busy) return;
    setChat((turns) => [...turns, { id: nextId(), role: "user", text: message }]);
    setText("");
    setBusy(true);
    try {
      const reply = await api.agentSend(message);
      setChat((turns) => [...turns, { id: nextId(), role: "agent", reply }]);
    } catch (error) {
      setChat((turns) => [...turns, { id: nextId(), role: "agent", error: error.message }]);
    } finally {
      setBusy(false);
    }
  }

  // La persona resolvió una acción: se actualiza la tarjeta y se conserva la traza completa.
  function decided(turnId, response) {
    setChat((turns) => turns.map((turn) => turn.id !== turnId ? turn : {
      ...turn,
      reply: { ...turn.reply, accion: response.accion, pasos: response.pasos, decisionMensaje: response.mensaje },
    }));
  }

  const notReady = status.data && !status.data.listo;
  return (
    <div className="page assistant">
      <h1>Asistente de moderación</h1>
      <p className="lead">
        Pídele en lenguaje natural que evalúe comentarios. Usa el Ofensómetro como herramienta y,
        cuando una acción puede afectar a otra persona, espera tu aprobación antes de aplicarla.
      </p>

      {status.error && <Problem error={status.error} onRetry={status.reload} />}
      {notReady && (
        <p className="notice is-risk" role="alert">
          El asistente necesita un modelo de lenguaje y no hay ninguno configurado. En el backend, define
          las llaves de Cloudflare o de Gemini en el archivo <code>.env</code> (ver <code>.env.example</code>)
          y reinicia la API.
        </p>
      )}
      {status.data && <Capabilities status={status.data} />}

      <div className="chat" role="log" aria-live="polite" aria-relevant="additions" aria-label="Conversación">
        {chat.length === 0 && (
          <div className="chat-empty">
            <p className="muted">Prueba con un ejemplo:</p>
            <div className="examples">
              {EXAMPLES.map((example) => (
                <button key={example} type="button" className="button ghost" disabled={busy || notReady}
                        onClick={() => send(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}

        {chat.map((turn) => turn.role === "user" ? (
          <div key={turn.id} className="turn turn-user">
            <span className="turn-who">Tú</span>
            <p className="turn-text">{turn.text}</p>
          </div>
        ) : (
          <div key={turn.id} className="turn turn-agent">
            <span className="turn-who">Asistente</span>
            {turn.error
              ? <p className="problem" role="alert">{turn.error}</p>
              : <AgentReply reply={turn.reply} onDecided={(response) => decided(turn.id, response)} />}
          </div>
        ))}

        {busy && <p className="muted" role="status">El asistente está pensando…</p>}
        <div ref={endRef} />
      </div>

      <form className="composer" onSubmit={(event) => { event.preventDefault(); send(); }}>
        <label htmlFor={fieldId} className="visually-hidden">Mensaje para el asistente</label>
        <textarea
          id={fieldId}
          value={text}
          maxLength={MAX_CHARS}
          placeholder="Escribe tu pedido. Pon entre comillas «así» los comentarios a revisar."
          disabled={notReady}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) send();
          }}
        />
        <div className="composer-foot">
          <span className="muted small">{text.length} de {MAX_CHARS} caracteres. Ctrl + Enter envía.</span>
          <span className="composer-buttons">
            {chat.length > 0 && (
              <button type="button" className="button quiet" disabled={busy} onClick={() => setChat([])}>
                Nueva conversación
              </button>
            )}
            <button type="submit" className="button primary" disabled={!text.trim() || busy || notReady}>
              {busy ? "Enviando…" : "Enviar"}
            </button>
          </span>
        </div>
      </form>
    </div>
  );
}
