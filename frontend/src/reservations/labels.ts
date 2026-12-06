import type { ReservationStatus } from "./types";

export const STATUS_LABELS: Record<ReservationStatus, string> = {
  pending: "Pendente de aprovação",
  confirmed: "Confirmada",
  presence_confirmed: "Presença confirmada",
  presence_unconfirmed: "Presença não confirmada",
  cancelled: "Cancelada",
  declined: "Recusada",
  completed: "Concluída",
  expired: "Encerrada sem comparecimento",
};

export const BADGE_FORCED = "Forçada";
export const BADGE_LARGE_GROUP = "Grupo grande";
export const BADGE_PENDING_OVERDUE = "Pendente há mais de 30 min";
export const BADGE_PAST = "Data já passou";
export const BADGE_OUT_OF_RULES = "Fora das regras atuais";
export const SOURCE_WHATSAPP = "WhatsApp";

export function sourceLabel(source: string): string | null {
  return source === "whatsapp" ? SOURCE_WHATSAPP : null;
}

/** "2026-12-05" -> "05/12/2026" */
export function formatDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

export function peopleLabel(n: number): string {
  return `${n} ${n === 1 ? "pessoa" : "pessoas"}`;
}

export function pendingLabel(n: number): string {
  return `${n} ${n === 1 ? "pendente" : "pendentes"}`;
}
