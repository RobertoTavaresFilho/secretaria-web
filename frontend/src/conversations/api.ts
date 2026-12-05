import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ConversationCounts, ConversationsPage, ConversationStatus } from "./types";

export const POLL_INTERVAL_MS = 10_000;

export function fetchConversations(status: ConversationStatus, page = 1) {
  return api<ConversationsPage>(`/api/whatsapp/conversations/?status=${status}&page=${page}`);
}

/** Nav counters: polls the waiting list every 10 s; errors keep the last known counts. */
export function useConversationCounts(enabled: boolean): ConversationCounts | null {
  const [counts, setCounts] = useState<ConversationCounts | null>(null);

  useEffect(() => {
    if (!enabled) return undefined;
    let active = true;
    const load = () => {
      fetchConversations("waiting_human")
        .then((data) => { if (active) setCounts(data.counts); })
        .catch(() => undefined);
    };
    load();
    const timer = setInterval(load, POLL_INTERVAL_MS);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [enabled]);

  return enabled ? counts : null;
}
