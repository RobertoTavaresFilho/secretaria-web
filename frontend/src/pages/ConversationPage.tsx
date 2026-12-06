import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import {
  fetchConversation, fetchOlderMessages, POLL_INTERVAL_MS, runConversationAction, sendReply,
} from "../conversations/api";
import { STATUS_LABELS } from "../conversations/types";
import type { ConversationAction, ConversationDetail, ConversationMessage } from "../conversations/types";
import { dateFormatter, KIND_LABELS, statusLabel } from "../whatsapp/labels";

const MAX_REPLY = 4096;
const WINDOW_CLOSED =
  "Fora da janela de 24h do WhatsApp: só é possível responder depois que o cliente mandar uma nova mensagem.";

const ACTIONS: { action: ConversationAction; label: string }[] = [
  { action: "assume", label: "Assumir" },
  { action: "transfer", label: "Transferir para mim" },
  { action: "close", label: "Concluir" },
  { action: "return", label: "Devolver à automação" },
];

function errorMessage(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.message : fallback;
}

function dedup(messages: ConversationMessage[]): ConversationMessage[] {
  const seen = new Set<number>();
  return messages.filter((m) => (seen.has(m.id) ? false : (seen.add(m.id), true)));
}

function MessageItem({ message, formatter }: { message: ConversationMessage; formatter: Intl.DateTimeFormat }) {
  const inbound = message.direction === "inbound";
  const body = message.kind === "text" ? message.text : KIND_LABELS[message.kind];
  const delivery = inbound ? null : statusLabel(message, true);
  return (
    <li>
      <span className="muted">{formatter.format(new Date(message.created_at))}</span>{" "}
      <span aria-label={inbound ? "Recebida" : "Enviada"}>{inbound ? "←" : "→"}</span>{" "}
      <span>{body}</span>
      {!inbound && (
        <> <span className="muted">{message.sent_by_name ? `por ${message.sent_by_name}` : "Automática"}</span></>
      )}
      {message.transcript && <div className="muted">{`Transcrição: ${message.transcript}`}</div>}
      {message.is_welcome && <> <span className="badge">Boas-vindas</span></>}
      {delivery && <> <span className="muted">{delivery}</span></>}
    </li>
  );
}

export function ConversationPage() {
  const { id = "" } = useParams();
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [older, setOlder] = useState<ConversationMessage[]>([]);
  // undefined: nothing older loaded yet, so the detail's own older_page applies.
  const [olderNext, setOlderNext] = useState<number | null | undefined>(undefined);
  const [text, setTextState] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  const textRef = useRef("");

  function setText(value: string) {
    textRef.current = value;
    setTextState(value);
  }

  // A response is dropped when a newer request (poll, action, reply) was issued after it.
  const refresh = useCallback(async (keepError = false) => {
    const mine = ++seq.current;
    try {
      const data = await fetchConversation(id);
      if (mine !== seq.current) return;
      setDetail(data);
      if (!keepError) setError(null);
    } catch (e) {
      if (mine === seq.current) setError(errorMessage(e, "Não foi possível carregar a conversa."));
    }
  }, [id]);

  useEffect(() => {
    setDetail(null);
    setOlder([]);
    setOlderNext(undefined);
    setText("");
    setError(null);
    void refresh();
    const timer = setInterval(() => {
      if (textRef.current !== "") return; // do not disturb a reply being typed
      void refresh();
    }, POLL_INTERVAL_MS);
    return () => {
      clearInterval(timer);
      seq.current += 1;
    };
  }, [refresh]);

  const formatter = useMemo(() => dateFormatter(detail?.timezone ?? ""), [detail?.timezone]);

  async function act(action: ConversationAction) {
    seq.current += 1;
    setBusy(true);
    try {
      const data = await runConversationAction(id, action);
      seq.current += 1;
      setDetail((current) => ({ ...data, messages: data.messages ?? current?.messages ?? [] }));
      setError(null);
    } catch (e) {
      setError(errorMessage(e, "Não foi possível concluir a ação."));
      await refresh(true);
    } finally {
      setBusy(false);
    }
  }

  async function submitReply(event: FormEvent) {
    event.preventDefault();
    const body = text.trim();
    if (!body) return;
    seq.current += 1;
    setBusy(true);
    let failed = false;
    try {
      await sendReply(id, body);
      setText("");
      setError(null);
    } catch (e) {
      failed = true;
      setError(errorMessage(e, "Não foi possível enviar a resposta."));
    } finally {
      setBusy(false);
    }
    await refresh(failed);
  }

  async function loadOlder(page: number) {
    setBusy(true);
    try {
      const data = await fetchOlderMessages(id, page);
      setOlder((current) => dedup([...data.results, ...current]));
      setOlderNext(data.next_page);
    } catch (e) {
      setError(errorMessage(e, "Não foi possível carregar mensagens anteriores."));
    } finally {
      setBusy(false);
    }
  }

  if (!detail) {
    if (error) return <p role="alert" className="error">{error}</p>;
    return <p className="muted" aria-busy="true">Carregando conversa…</p>;
  }

  const messages = dedup([...older, ...detail.messages]);
  const olderPage = olderNext === undefined ? detail.older_page : olderNext;

  return (
    <section className="card">
      <p><Link to="/conversas">← Conversas</Link></p>
      <h2>{detail.contact}</h2>
      <p>Situação: <strong>{STATUS_LABELS[detail.status]}</strong></p>
      {detail.handoff_reason && <p>Motivo: <span>{detail.handoff_reason}</span></p>}
      {detail.assigned_to && <p>Responsável: {detail.assigned_to.name}</p>}

      <div>
        {ACTIONS.filter(({ action }) => detail.can[action]).map(({ action, label }) => (
          <button key={action} type="button" className={action === "assume" ? undefined : "secondary"}
            disabled={busy} onClick={() => void act(action)}>
            {label}
          </button>
        ))}
        {detail.can.return && (
          <span className="muted"> Enquanto não houver resposta automática, a conversa só volta para a fila quando o cliente escrever de novo.</span>
        )}
      </div>

      {error && <p role="alert" className="error">{error}</p>}

      <section aria-labelledby="conversation-history-title">
        <h3 id="conversation-history-title">Histórico</h3>
        {olderPage !== null && (
          <button type="button" className="secondary" disabled={busy} onClick={() => void loadOlder(olderPage)}>
            Mensagens anteriores
          </button>
        )}
        {messages.length === 0 ? (
          <p className="muted">Nenhuma mensagem ainda.</p>
        ) : (
          <ul aria-label="Mensagens" className="wa-messages">
            {messages.map((message) => <MessageItem key={message.id} message={message} formatter={formatter} />)}
          </ul>
        )}
      </section>

      {detail.can.reply && (
        <form onSubmit={(e) => void submitReply(e)}>
          <label htmlFor="conversation-reply">Resposta</label>
          <textarea id="conversation-reply" rows={4} value={text} maxLength={MAX_REPLY}
            disabled={!detail.window_open} onChange={(e) => setText(e.target.value)} />
          <span className="muted">{`${text.length} / ${MAX_REPLY}`}</span>
          {!detail.window_open && <p className="warning">{WINDOW_CLOSED}</p>}
          <button type="submit" disabled={busy || !detail.window_open || text.trim() === ""}>Enviar</button>
        </form>
      )}
    </section>
  );
}
