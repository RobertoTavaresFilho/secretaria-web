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
      {item.status === "waiting_human" && item.handoff_reason && <> <span>{item.handoff_reason}</span></>}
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
  const seq = useRef(0);
  const loadedPages = useRef(1);

  const message = (e: unknown) => (e instanceof ApiError ? e.message : "Não foi possível carregar as conversas.");

  function dedup(rows: ConversationItem[]): ConversationItem[] {
    const seen = new Set<number>();
    return rows.filter((r) => (seen.has(r.id) ? false : (seen.add(r.id), true)));
  }

  // Re-fetches pages 1..loadedPages and replaces the list. A response is dropped when a newer
  // request (poll, load-more or tab switch) was issued after it.
  const refresh = useCallback(async (forStatus: ConversationStatus) => {
    const id = ++seq.current;
    try {
      let rows: ConversationItem[] = [];
      let last: number | null = null;
      for (let page = 1; page <= loadedPages.current; page += 1) {
        const data = await fetchConversations(forStatus, page);
        rows = rows.concat(data.results);
        last = data.next_page;
      }
      if (id !== seq.current) return;
      setItems(dedup(rows));
      setNext(last);
      setLoaded(true);
      setError(null);
    } catch (e) {
      if (id === seq.current) setError(message(e));
    }
  }, []);

  useEffect(() => {
    loadedPages.current = 1;
    setItems([]);
    setNext(null);
    setLoaded(false);
    setError(null);
    void refresh(status);
    const timer = setInterval(() => void refresh(status), POLL_INTERVAL_MS);
    return () => {
      clearInterval(timer);
      seq.current += 1;
    };
  }, [status, refresh]);

  async function loadMore() {
    if (next === null) return;
    const id = ++seq.current;
    const page = loadedPages.current + 1;
    setLoadingMore(true);
    try {
      const data = await fetchConversations(status, page);
      if (id !== seq.current) return;
      loadedPages.current = page;
      setItems((current) => dedup([...current, ...data.results]));
      setNext(data.next_page);
    } catch (e) {
      if (id === seq.current) setError(message(e));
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
