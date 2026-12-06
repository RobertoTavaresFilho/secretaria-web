export type ConnectionStatus = "not_connected" | "connecting" | "active" | "failed" | "disconnected";

export interface WhatsAppConnection {
  status: ConnectionStatus;
  display_phone: string | null;
  failure_reason: string;
  assistant_name: string;
  welcome_message: string;
  welcome_configured: boolean;
  /** IANA zone of the restaurant: instants are shown in it, not in the browser's zone. */
  timezone: string;
  assistant_enabled: boolean;
  assistant_available: boolean;
}

export type MessageKind = "text" | "audio" | "image" | "document" | "location" | "sticker" | "other";
export type MessageStatus = "received" | "pending" | "sent" | "delivered" | "read" | "failed" | "not_sent_window" | "cancelled";

export interface WhatsAppMessage {
  id: number;
  direction: "inbound" | "outbound";
  kind: MessageKind;
  text: string;
  is_welcome: boolean;
  contact: string;
  created_at: string;
  status: MessageStatus;
  failure_reason: string;
  /** Audio transcript; empty when there is none. */
  transcript: string;
}

export interface MessagesPage {
  results: WhatsAppMessage[];
  next_page: number | null;
}

export const STATUS_LABELS: Record<ConnectionStatus, string> = {
  not_connected: "Não conectado",
  connecting: "Conectando",
  active: "Ativo",
  failed: "Com falha",
  disconnected: "Desconectado",
};
