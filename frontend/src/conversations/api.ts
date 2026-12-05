import { useEffect, useState } from "react";
import { api } from "../api/client";
import type {
  ConversationAction, ConversationCounts, ConversationDetail, ConversationMessage, ConversationsPage,
  ConversationStatus,
} from "./types";

export const POLL_INTERVAL_MS = 10_000;

export function fetchConversations(status: ConversationStatus, page = 1) {
  return api<ConversationsPage>(`/api/whatsapp/conversations/?status=${status}&page=${page}`);
}

const base = (id: number | string) => `/api/whatsapp/conversations/${id}/`;

export function fetchConversation(id: number | string) {
  return api<ConversationDetail>(base(id));
}

export function fetchOlderMessages(id: number | string, page: number) {
  return api<{ results: ConversationMessage[]; next_page: number | null }>(`${base(id)}messages/?page=${page}`);
}

export function runConversationAction(id: number | string, action: ConversationAction) {
  return api<ConversationDetail>(`${base(id)}${action}/`, { method: "POST" });
}

export function sendReply(id: number | string, text: string) {
  return api<ConversationMessage>(`${base(id)}reply/`, { method: "POST", body: { text } });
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
