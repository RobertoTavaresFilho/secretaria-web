import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { useAreaActions } from "../config/useAreaActions";
import { STATUS_LABELS } from "../whatsapp/types";
import { dateFormatter, KIND_LABELS, statusLabel } from "../whatsapp/labels";
import type { MessagesPage, WhatsAppConnection, WhatsAppMessage } from "../whatsapp/types";

const MAX_WELCOME = 1000;
const MAX_ASSISTANT_NAME = 60;

interface MessageItemProps {
  message: WhatsAppMessage;
  formatter: Intl.DateTimeFormat;
  connectionActive: boolean;
}

function MessageItem({ message, formatter, connectionActive }: MessageItemProps) {
  const inbound = message.direction === "inbound";
  const body = message.kind === "text" ? message.text : KIND_LABELS[message.kind];
  const delivery = inbound ? null : statusLabel(message, connectionActive);
  return (
    <li>
      <span className="muted">{formatter.format(new Date(message.created_at))}</span>{" "}
      <span>{message.contact}</span>{" "}
      <span aria-label={inbound ? "Recebida" : "Enviada"}>{inbound ? "←" : "→"}</span>{" "}
      <span>{body}</span>
      {message.transcript && <div className="muted">{`Transcrição: ${message.transcript}`}</div>}
      {message.is_welcome && <> <span className="badge">Boas-vindas</span></>}
      {delivery && <> <span className="muted">{delivery}</span></>}
    </li>
  );
}

function Messages({ timeZone, connectionActive }: { timeZone: string; connectionActive: boolean }) {
  const [items, setItems] = useState<WhatsAppMessage[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const { busy, errors, run } = useAreaActions();
  const formatter = useMemo(() => dateFormatter(timeZone), [timeZone]);

  const load = useCallback(async (page: number) => {
    const data = await api<MessagesPage>(`/api/whatsapp/messages/?page=${page}`);
    setItems((current) => (page === 1 ? data.results : [...current, ...data.results]));
    setNext(data.next_page);
    setLoaded(true);
  }, []);

  useEffect(() => {
    let active = true;
    api<MessagesPage>("/api/whatsapp/messages/?page=1")
      .then((data) => {
        if (!active) return;
        setItems(data.results);
        setNext(data.next_page);
        setLoaded(true);
      })
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, []);

  return (
    <section aria-labelledby="wa-messages-title">
      <h3 id="wa-messages-title">Últimas mensagens</h3>
      {failed && <p role="alert" className="error">Não foi possível carregar as mensagens.</p>}
      {loaded && items.length === 0 && <p className="muted">Nenhuma mensagem ainda.</p>}
      {items.length > 0 && (
        <ul aria-label="Últimas mensagens" className="wa-messages">
          {items.map((message) => (
            <MessageItem key={message.id} message={message} formatter={formatter}
              connectionActive={connectionActive} />
          ))}
        </ul>
      )}
      {errors.map((error) => <p key={error} role="alert" className="error">{error}</p>)}
      {next !== null && (
        <button type="button" className="secondary" disabled={busy}
          onClick={() => void run(() => load(next), "Não foi possível carregar mais mensagens.")}>
          Carregar mais
        </button>
      )}
    </section>
  );
}

export function WhatsAppPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [connection, setConnection] = useState<WhatsAppConnection | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [name, setName] = useState("");
  const [welcome, setWelcome] = useState("");
  const [confirming, setConfirming] = useState(false);
  const { busy, errors, notice, run } = useAreaActions();

  function adopt(data: WhatsAppConnection) {
    setConnection(data);
    setName(data.assistant_name);
    setWelcome(data.welcome_message);
  }

  useEffect(() => {
    let active = true;
    api<WhatsAppConnection>("/api/whatsapp/")
      .then((data) => {
        if (!active) return;
        setConnection(data);
        setName(data.assistant_name);
        setWelcome(data.welcome_message);
      })
      .catch(() => active && setLoadFailed(true));
    return () => {
      active = false;
    };
  }, []);

  if (loadFailed) return <p role="alert" className="error">Não foi possível carregar o WhatsApp.</p>;
  if (!connection) return <p className="muted" aria-busy="true">Carregando WhatsApp…</p>;

  const connected = connection.status !== "not_connected";
  const canDisconnect = isAdmin && ["active", "connecting", "failed"].includes(connection.status);
  const changes: Record<string, string> = {};
  if (name !== connection.assistant_name) changes.assistant_name = name;
  if (welcome !== connection.welcome_message) changes.welcome_message = welcome;
  const dirty = Object.keys(changes).length > 0;

  function save(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      adopt(await api<WhatsAppConnection>("/api/whatsapp/settings/", { method: "PATCH", body: changes }));
    }, "Não foi possível salvar as configurações.", "Configurações salvas.");
  }

  function toggleAssistant(enabled: boolean) {
    void run(async () => {
      adopt(await api<WhatsAppConnection>("/api/whatsapp/settings/", {
        method: "PATCH", body: { assistant_enabled: enabled },
      }));
    }, "Não foi possível alterar as respostas automáticas.");
  }

  function disconnect() {
    setConfirming(false);
    void run(async () => {
      adopt(await api<WhatsAppConnection>("/api/whatsapp/disconnect/", { method: "POST" }));
    }, "Não foi possível desconectar.", "WhatsApp desconectado.");
  }

  return (
    <section className="card">
      <h2>WhatsApp</h2>
      <p>
        Situação: <strong>{STATUS_LABELS[connection.status]}</strong>
        {connection.display_phone && <> ({connection.display_phone})</>}
      </p>
      {connection.status === "failed" && (
        <p role="alert" className="error">
          {connection.failure_reason} Peça à equipe da plataforma para reconectar o número.
        </p>
      )}
      {(connection.status === "not_connected" || connection.status === "connecting"
        || connection.status === "disconnected") && (
        <p className="muted">
          Para conectar ou reconectar o número do restaurante, peça apoio da equipe da plataforma.
        </p>
      )}

      <form onSubmit={save} aria-labelledby="wa-assistant-title">
        <h3 id="wa-assistant-title">Atendente virtual</h3>
        {!connection.welcome_configured && (
          <p className="warning">Configure a mensagem de boas-vindas para que novos clientes a recebam.</p>
        )}
        <div>
          <label htmlFor="wa-name">Nome da atendente</label>
          <input id="wa-name" value={name} maxLength={MAX_ASSISTANT_NAME} disabled={!isAdmin || !connected}
            onChange={(e) => setName(e.target.value)} />
        </div>
        <div>
          <label htmlFor="wa-welcome">Mensagem de boas-vindas</label>
          <textarea id="wa-welcome" rows={4} value={welcome} maxLength={MAX_WELCOME}
            disabled={!isAdmin || !connected} onChange={(e) => setWelcome(e.target.value)} />
          <span className="muted">{`${welcome.length} / ${MAX_WELCOME}`}</span>
          {connection.assistant_enabled && (
            <p className="muted">
              Com as respostas automáticas ligadas, a apresentação da IA substitui esta mensagem.
            </p>
          )}
        </div>
        {isAdmin && connected && (
          <button type="submit" disabled={busy || !dirty}>Salvar</button>
        )}
      </form>

      {isAdmin && (
        <div>
          <label htmlFor="wa-assistant-enabled">
            <input id="wa-assistant-enabled" type="checkbox" checked={connection.assistant_enabled}
              disabled={busy || (!connection.assistant_enabled && !connection.assistant_available)}
              onChange={(e) => toggleAssistant(e.target.checked)} />{" "}
            Respostas automáticas (IA)
          </label>
          <p className="muted">
            A IA responde apenas com o que está publicado em Configuração e passa para a equipe o que não souber.
          </p>
          {!connection.assistant_available && (
            <p className="muted">Respostas automáticas indisponíveis neste servidor.</p>
          )}
        </div>
      )}

      {canDisconnect && (
        confirming ? (
          <div>
            <p>Desconectar o WhatsApp? As mensagens continuam chegando, mas nada será enviado.</p>
            <button type="button" className="danger" disabled={busy} onClick={disconnect}>Confirmar desconexão</button>{" "}
            <button type="button" className="secondary" onClick={() => setConfirming(false)}>Cancelar</button>
          </div>
        ) : (
          <button type="button" className="secondary" disabled={busy} onClick={() => setConfirming(true)}>Desconectar</button>
        )
      )}

      {notice && <p role="status" className="notice">{notice}</p>}
      {errors.map((error) => <p key={error} role="alert" className="error">{error}</p>)}

      <Messages timeZone={connection.timezone} connectionActive={connection.status === "active"} />
    </section>
  );
}
