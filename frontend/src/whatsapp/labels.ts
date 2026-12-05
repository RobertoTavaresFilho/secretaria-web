import type { MessageKind, WhatsAppMessage } from "./types";

/** Date/time formatter in the restaurant's zone; falls back to the browser's zone if unknown. */
export function dateFormatter(timeZone: string): Intl.DateTimeFormat {
  try {
    return new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone });
  } catch {
    // Unknown zone in this browser: fall back to the browser's zone rather than break the page.
    return new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
  }
}

export const KIND_LABELS: Record<Exclude<MessageKind, "text">, string> = {
  audio: "Áudio recebido",
  image: "Imagem recebida",
  document: "Documento recebido",
  location: "Localização recebida",
  sticker: "Figurinha recebida",
  other: "Mensagem não suportada",
};

export function statusLabel(
  message: Pick<WhatsAppMessage, "status" | "failure_reason">,
  connectionActive: boolean,
): string | null {
  switch (message.status) {
    case "pending": return connectionActive ? "Enviando" : "Aguardando conexão";
    case "sent": return "Enviada";
    case "delivered": return "Entregue";
    case "read": return "Lida";
    case "failed": return `Falhou: ${message.failure_reason}`;
    case "not_sent_window": return "Não enviada (fora da janela de 24h)";
    case "cancelled": return "Cancelada: atendimento humano";
    default: return null;
  }
}
