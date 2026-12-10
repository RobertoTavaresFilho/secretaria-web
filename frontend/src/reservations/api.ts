import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import { POLL_INTERVAL_MS } from "../conversations/api";
import type {
  Conflict, Counts, DayView, MonthDay, PendingPage, ReservationAction, ReservationBody, ReservationDetail,
  TimeOption, Violation,
} from "./types";

const BASE = "/api/reservations/";

/** Without `date` the server answers for "today" in the restaurant time zone. */
export function getDay(date?: string) {
  return api<DayView>(date ? `${BASE}?date=${date}` : BASE);
}

export function getPending(page = 1) {
  return api<PendingPage>(`${BASE}?status=pending&page=${page}`);
}

export function getMonth(month: string) {
  return api<{ days: MonthDay[] }>(`${BASE}month/?month=${month}`);
}

export function getTimes(date: string) {
  return api<{ times: TimeOption[] }>(`${BASE}times/?date=${date}`);
}

export function getReservation(id: number | string) {
  return api<ReservationDetail>(`${BASE}${id}/`);
}

export function createReservation(body: ReservationBody) {
  return api<ReservationDetail>(BASE, { method: "POST", body });
}

export function updateReservation(id: number | string, body: Partial<ReservationBody>) {
  return api<ReservationDetail>(`${BASE}${id}/`, { method: "PATCH", body });
}

export function action(id: number | string, name: ReservationAction, body?: { force?: boolean }) {
  return api<ReservationDetail>(`${BASE}${id}/${name}/`, { method: "POST", body });
}

/** Menu counter for admin/manager: polls the day view every 10 s; errors keep the last counts. */
export function useReservationCounts(enabled: boolean): Counts | null {
  const [counts, setCounts] = useState<Counts | null>(null);

  useEffect(() => {
    if (!enabled) return undefined;
    let active = true;
    let busy = false;
    const load = () => {
      if (busy) return;
      busy = true;
      getDay()
        .then((data) => { if (active) setCounts(data.counts); })
        .catch(() => undefined)
        .finally(() => { busy = false; });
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

/** The 409 body of a rule conflict ({detail, violations, forceable}), or null for any other error. */
export function conflictOf(err: unknown): Conflict | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const data = err.data as { violations?: unknown; forceable?: unknown } | null;
  if (!data || !Array.isArray(data.violations) || data.violations.length === 0) return null;
  return {
    detail: err.message,
    violations: data.violations as Violation[],
    forceable: data.forceable === true,
  };
}
