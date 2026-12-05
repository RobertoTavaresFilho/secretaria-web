import type { WhatsAppMessage } from "../whatsapp/types";

export type ConversationStatus = "automation" | "waiting_human" | "human" | "closed";

export interface ConversationItem {
  id: number;
  status: ConversationStatus;
  contact: string;
  handoff_reason: string;
  waiting_since: string | null;
  assigned_to: { id: number; name: string } | null;
  last_message: { preview: string; direction: "inbound" | "outbound"; created_at: string } | null;
  alert_level: number;
  alert_visible: boolean;
}

export interface ConversationCounts {
  waiting_human: number;
  human: number;
  mine_alerts: number;
  all_alerts: number;
}

export interface ConversationsPage {
  results: ConversationItem[];
  next_page: number | null;
  counts: ConversationCounts;
}

export const STATUS_LABELS: Record<ConversationStatus, string> = {
  automation: "Automação ativa",
  waiting_human: "Aguardando atendimento",
  human: "Em atendimento",
  closed: "Concluída",
};

export interface ConversationMessage extends WhatsAppMessage {
  sent_by_name: string | null;
}

export interface ConversationDetail extends ConversationItem {
  messages: ConversationMessage[];
  older_page: number | null;
  window_open: boolean;
  timezone: string;
  can: { assume: boolean; transfer: boolean; close: boolean; return: boolean; reply: boolean };
}

export type ConversationAction = "assume" | "transfer" | "close" | "return";

export const TABS: { status: ConversationStatus; label: string }[] = [
  { status: "waiting_human", label: "Aguardando atendimento" },
  { status: "human", label: "Em atendimento" },
  { status: "automation", label: "Automáticas" },
  { status: "closed", label: "Concluídas" },
];
