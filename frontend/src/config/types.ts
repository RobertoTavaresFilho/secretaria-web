export type AreaSlug = "hours" | "reservation-rules" | "menu" | "knowledge";

export interface Changes {
  added: number;
  changed: number;
  removed: number;
}

export interface VersionInfo {
  number: number;
  published_at: string;
  published_by: string | null;
}

export interface AreaResponse<C> {
  published: C | null;
  version: VersionInfo | null;
  has_draft: boolean;
}

export interface Draft<C> {
  content: C;
  changes: Changes;
  warnings: string[];
}

export interface RulesContent {
  total_capacity: number | null;
  max_reservations_per_slot: number | null;
  slot_interval_minutes: number | null;
  booking_window_minutes: number | null;
  late_tolerance_minutes: number | null;
}
