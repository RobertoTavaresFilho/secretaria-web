import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { fetchConversations, POLL_INTERVAL_MS } from "../conversations/api";
import { TABS } from "../conversations/types";
import type { ConversationItem, ConversationStatus } from "../conversations/types";

function waitingLabel(since: string | null): string | null {
  if (!since) return null;
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(since).getTime()) / 60_000));
  return `Esperando há ${minutes} min`;
}

function ConversationRow({ item }: { item: ConversationItem }) {
  const waiting = item.status === "waiting_human" ? waitingLabel(item.waiting_since) : null;
  return (
    <li>
      <Link to={`/conversas/${item.id}`}>{item.contact}</Link>
      {item.handoff_reason && <> <span>{item.handoff_reason}</span></>}
      {waiting && <> <span className="muted">{waiting}</span></>}
      {item.status === "human" && item.assigned_to && <> <span className="muted">Com {item.assigned_to.name}</span></>}
      {item.alert_visible && item.alert_level >= 1 && (
        <> <span className="badge">{item.alert_level >= 2 ? "Sem atividade há 60 min" : "Sem atividade há 30 min"}</span></>
      )}
      {item.last_message && <div className="muted">{item.last_message.preview}</div>}
    </li>
  );
}

export function ConversationsPage() {
  const [status, setStatus] = useState<ConversationStatus>("waiting_human");
  const [items, setItems] = useState<ConversationItem[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const statusRef = useRef(status);
  statusRef.current = status;

  const refresh = useCallback(async (forStatus: ConversationStatus) => {
    try {
      const data = await fetchConversations(forStatus, 1);
      if (statusRef.current !== forStatus) return;
      // Keep rows already loaded beyond page 1 so a poll does not collapse "Carregar mais".
      setItems((current) => {
        const fresh = new Set(data.results.map((r) => r.id));
        const extra = current.filter((r) => !fresh.has(r.id) && r.status === forStatus);
        return current.length > data.results.length ? [...data.results, ...extra] : data.results;
      });
      setNext((current) => (current !== null && current > 2 ? current : data.next_page));
      setLoaded(true);
      setError(null);
    } catch (e) {
      if (statusRef.current !== forStatus) return;
      setError(e instanceof ApiError ? e.message : "Não foi possível carregar as conversas.");
    }
  }, []);

  useEffect(() => {
    setItems([]);
    setNext(null);
    setLoaded(false);
    void refresh(status);
    const timer = setInterval(() => void refresh(status), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [status, refresh]);

  async function loadMore() {
    if (next === null) return;
    setLoadingMore(true);
    try {
      const data = await fetchConversations(status, next);
      setItems((current) => {
        const seen = new Set(current.map((r) => r.id));
        return [...current, ...data.results.filter((r) => !seen.has(r.id))];
      });
      setNext(data.next_page);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Não foi possível carregar as conversas.");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <section className="card">
      <h2>Conversas</h2>
      <div role="tablist" aria-label="Filtro de conversas">
        {TABS.map((tab) => (
          <button
            key={tab.status}
            type="button"
            role="tab"
            aria-selected={tab.status === status}
            className={tab.status === status ? undefined : "secondary"}
            onClick={() => setStatus(tab.status)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {loaded && items.length === 0 && !error && <p className="muted">Nenhuma conversa nesta lista.</p>}
      {items.length > 0 && (
        <ul>
          {items.map((item) => <ConversationRow key={item.id} item={item} />)}
        </ul>
      )}
      {next !== null && (
        <button type="button" className="secondary" disabled={loadingMore} onClick={() => void loadMore()}>
          Carregar mais
        </button>
      )}
    </section>
  );
}
