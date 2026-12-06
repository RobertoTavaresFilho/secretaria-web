export type ReservationStatus =
  | "pending" | "confirmed" | "presence_confirmed" | "presence_unconfirmed"
  | "cancelled" | "declined" | "completed" | "expired";

export interface ReservationItem {
  id: number;
  date: string;
  time: string;
  customer_name: string;
  contact_phone_masked: string;
  party_size: number;
  status: ReservationStatus;
  status_label: string;
  source: string;
  forced: boolean;
  forced_reasons: string[];
  large_group_alert: boolean;
  large_group_seen: boolean;
  pending_overdue: boolean;
  past_pending: boolean;
  out_of_rules?: boolean;
}

export interface Violation { code: string; message: string }

export interface Conflict { detail: string; violations: Violation[]; forceable: boolean }

export interface ReservationEventItem {
  kind: string;
  actor_name: string | null;
  from_status: string | null;
  to_status: string | null;
  changes: Record<string, unknown>;
  created_at: string;
}

export interface ReservationCan {
  edit: boolean; approve: boolean; decline: boolean; cancel: boolean;
  complete: boolean; force: boolean; seen: boolean;
}

export interface ReservationDetail extends ReservationItem {
  contact_phone: string;
  notes: string;
  events: ReservationEventItem[];
  can: ReservationCan;
  warning?: string | null;
}

export interface Counts { pending: number; pending_overdue: number; large_group_unseen: number }

export interface Shift {
  opens_at: string;
  closes_at: string;
  window_end: string;
  people: number;
  capacity: number | null;
  over_capacity: boolean;
}

export interface DayView {
  date: string;
  timezone: string;
  shifts: Shift[];
  reservations: ReservationItem[];
  counts: Counts;
}

export interface PendingPage { results: ReservationItem[]; next_page: number | null; counts: Counts }

export interface MonthDay { date: string; people: number; pending: number; closed: boolean }

export interface TimeOption {
  time: string; reservations: number; limit: number | null;
  shift_people: number; capacity: number | null;
}

export interface ReservationBody {
  customer_name: string;
  contact_phone: string;
  date: string;
  time: string;
  party_size: number;
  notes?: string;
  force?: boolean;
  to_pending?: boolean;
}

export type ReservationAction = "approve" | "decline" | "cancel" | "complete" | "seen";
