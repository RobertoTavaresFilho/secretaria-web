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

export interface Period {
  opens_at: string;
  closes_at: string;
}

export interface WeeklyPeriod extends Period {
  weekday: number;
}

export interface HoursException {
  date: string;
  closed: boolean;
  periods: Period[];
  note: string;
}

export interface HoursContent {
  weekly: WeeklyPeriod[];
  exceptions: HoursException[];
}

export interface Holiday {
  date: string;
  name: string;
}

export interface MenuItemContent {
  key: string | null;
  name: string;
  description: string;
  price_cents: number | null;
  position: number;
  /** Only on the published GET. */
  available?: boolean;
}

export interface MenuCategoryContent {
  key: string | null;
  name: string;
  position: number;
  items: MenuItemContent[];
}

export interface MenuContent {
  categories: MenuCategoryContent[];
}

export const KNOWLEDGE_SECTIONS = [
  { key: "location", label: "Localização" },
  { key: "contact", label: "Contato" },
  { key: "parking", label: "Estacionamento" },
  { key: "payment_methods", label: "Formas de pagamento" },
  { key: "rodizio", label: "Rodízio" },
  { key: "additional_info", label: "Informações adicionais" },
] as const;

export type KnowledgeSectionKey = (typeof KNOWLEDGE_SECTIONS)[number]["key"];

export interface Faq {
  key: string | null;
  question: string;
  answer: string;
  position: number;
}

export interface KnowledgeContent {
  sections: Record<KnowledgeSectionKey, string>;
  faqs: Faq[];
}
