import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { POLL_INTERVAL_MS } from "../conversations/api";
import { getDay, getMonth, getPending } from "../reservations/api";
import {
  BADGE_FORCED, BADGE_LARGE_GROUP, BADGE_OUT_OF_RULES, BADGE_PAST, BADGE_PENDING_OVERDUE,
  formatDate, pendingLabel, peopleLabel, sourceLabel,
} from "../reservations/labels";
import type { DayView, MonthDay, ReservationItem, Shift } from "../reservations/types";

type Tab = "day" | "pending" | "calendar";

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "day", label: "Dia" },
  { id: "pending", label: "Pendentes" },
  { id: "calendar", label: "Calendário" },
];

const WEEKDAYS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];
const MONTH_NAMES = [
  "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
  "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
];

const errorMessage = (e: unknown) =>
  (e instanceof ApiError ? e.message : "Não foi possível carregar as reservas.");

function Row({ item, showDate }: { item: ReservationItem; showDate?: boolean }) {
  const source = sourceLabel(item.source);
  return (
    <li>
      {showDate && <>{formatDate(item.date)} </>}
      <strong>{item.time}</strong>{" "}
      <Link to={`/reservas/${item.id}`}>{item.customer_name}</Link>{" "}
      <span>{peopleLabel(item.party_size)}</span>{" "}
      <span className="muted">{item.contact_phone_masked}</span>{" "}
      <span>{item.status_label}</span>
      {source && <> <span className="badge">{source}</span></>}
      {item.forced && <> <span className="badge">{BADGE_FORCED}</span></>}
      {item.large_group_alert && <> <span className="badge">{BADGE_LARGE_GROUP}</span></>}
      {item.pending_overdue && <> <span className="badge">{BADGE_PENDING_OVERDUE}</span></>}
      {item.past_pending && <> <span className="badge">{BADGE_PAST}</span></>}
      {item.out_of_rules && <> <span className="badge">{BADGE_OUT_OF_RULES}</span></>}
    </li>
  );
}

function occupancy(shift: Shift): string {
  return shift.capacity === null
    ? peopleLabel(shift.people)
    : `${shift.people} / ${shift.capacity} pessoas`;
}

function DayTab({ date, onDate, onLoaded }: {
  date: string | undefined; onDate: (d: string) => void; onLoaded: (d: string) => void;
}) {
  const [data, setData] = useState<DayView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);
  const busy = useRef(false);

  // A poll tick is skipped while a request is still in flight; a date change always loads.
  const load = useCallback(async (poll = false) => {
    if (poll && busy.current) return;
    const id = ++seq.current;
    busy.current = true;
    try {
      const result = await getDay(date);
      if (id !== seq.current) return;
      setData(result);
      onLoaded(result.date);
      setError(null);
    } catch (e) {
      if (id === seq.current) setError(errorMessage(e));
    } finally {
      if (id === seq.current) busy.current = false;
    }
  }, [date, onLoaded]);

  useEffect(() => {
    busy.current = false;
    void load();
    const timer = setInterval(() => void load(true), POLL_INTERVAL_MS);
    return () => {
      clearInterval(timer);
      seq.current += 1;
    };
  }, [load]);

  const inShift = (r: ReservationItem, s: Shift) => r.time >= s.opens_at && r.time < s.closes_at;
  const shifts = data?.shifts ?? [];
  const outside = data ? data.reservations.filter((r) => !shifts.some((s) => inShift(r, s))) : [];

  return (
    <div>
      <label>
        Data
        <input
          type="date"
          value={date ?? data?.date ?? ""}
          onChange={(e) => { if (e.target.value) onDate(e.target.value); }}
        />
      </label>
      {data && <p><strong>{formatDate(data.date)}</strong></p>}
      {error && <p role="alert" className="error">{error}</p>}
      {data && data.reservations.length === 0 && <p className="muted">Nenhuma reserva neste dia.</p>}
      {data && shifts.map((shift) => (
        <section key={`${shift.opens_at}-${shift.closes_at}`}>
          <h3>
            Turno {shift.opens_at} às {shift.closes_at}{" "}
            <span className={shift.over_capacity ? "badge" : "muted"}>{occupancy(shift)}</span>
          </h3>
          <ul>
            {data.reservations.filter((r) => inShift(r, shift)).map((r) => <Row key={r.id} item={r} />)}
          </ul>
        </section>
      ))}
      {outside.length > 0 && (
        <section>
          {shifts.length > 0 && <h3>Fora dos turnos</h3>}
          <ul>{outside.map((r) => <Row key={r.id} item={r} />)}</ul>
        </section>
      )}
    </div>
  );
}

function PendingTab() {
  const [items, setItems] = useState<ReservationItem[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const seq = useRef(0);
  const pages = useRef(1);
  const busy = useRef(false);

  const dedup = (rows: ReservationItem[]) => {
    const seen = new Set<number>();
    return rows.filter((r) => (seen.has(r.id) ? false : (seen.add(r.id), true)));
  };

  const refresh = useCallback(async (poll = false) => {
    if (poll && busy.current) return;
    const id = ++seq.current;
    busy.current = true;
    try {
      let rows: ReservationItem[] = [];
      let last: number | null = null;
      for (let page = 1; page <= pages.current; page += 1) {
        const data = await getPending(page);
        rows = rows.concat(data.results);
        last = data.next_page;
      }
      if (id !== seq.current) return;
      setItems(dedup(rows));
      setNext(last);
      setLoaded(true);
      setError(null);
    } catch (e) {
      if (id === seq.current) setError(errorMessage(e));
    } finally {
      if (id === seq.current) busy.current = false;
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(true), POLL_INTERVAL_MS);
    return () => {
      clearInterval(timer);
      seq.current += 1;
    };
  }, [refresh]);

  async function loadMore() {
    if (next === null) return;
    const id = ++seq.current;
    busy.current = true;
    const page = pages.current + 1;
    setLoadingMore(true);
    try {
      const data = await getPending(page);
      if (id !== seq.current) return;
      pages.current = page;
      setItems((current) => dedup([...current, ...data.results]));
      setNext(data.next_page);
    } catch (e) {
      if (id === seq.current) setError(errorMessage(e));
    } finally {
      if (id === seq.current) busy.current = false;
      setLoadingMore(false);
    }
  }

  return (
    <div>
      {error && <p role="alert" className="error">{error}</p>}
      {loaded && items.length === 0 && !error && <p className="muted">Nenhuma reserva pendente.</p>}
      {items.length > 0 && <ul>{items.map((r) => <Row key={r.id} item={r} showDate />)}</ul>}
      {next !== null && (
        <button type="button" className="secondary" disabled={loadingMore} onClick={() => void loadMore()}>
          Carregar mais
        </button>
      )}
    </div>
  );
}

function monthKey(year: number, month: number) {
  return `${year}-${String(month).padStart(2, "0")}`;
}

function CalendarTab({ initialDate, onPick }: { initialDate: string; onPick: (d: string) => void }) {
  const [year, setYear] = useState(Number(initialDate.slice(0, 4)));
  const [month, setMonth] = useState(Number(initialDate.slice(5, 7)));
  const [days, setDays] = useState<MonthDay[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);

  useEffect(() => {
    const key = monthKey(year, month);
    let busy = false;
    const load = (poll: boolean) => {
      if (poll && busy) return;
      const id = ++seq.current;
      busy = true;
      getMonth(key)
        .then((data) => { if (id === seq.current) { setDays(data.days); setError(null); } })
        .catch((e) => { if (id === seq.current) setError(errorMessage(e)); })
        .finally(() => { if (id === seq.current) busy = false; });
    };
    setDays(null);
    load(false);
    const timer = setInterval(() => load(true), POLL_INTERVAL_MS);
    return () => {
      clearInterval(timer);
      seq.current += 1;
    };
  }, [year, month]);

  function shift(delta: number) {
    const d = new Date(Date.UTC(year, month - 1 + delta, 1));
    setYear(d.getUTCFullYear());
    setMonth(d.getUTCMonth() + 1);
  }

  const leading = new Date(Date.UTC(year, month - 1, 1)).getUTCDay();

  return (
    <div>
      <div>
        <button type="button" className="secondary" onClick={() => shift(-1)}>Mês anterior</button>{" "}
        <strong>{MONTH_NAMES[month - 1]} de {year}</strong>{" "}
        <button type="button" className="secondary" onClick={() => shift(1)}>Próximo mês</button>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {days && (
        <div className="calendar-grid" style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: 4 }}>
          {WEEKDAYS.map((w) => <div key={w} className="muted">{w}</div>)}
          {Array.from({ length: leading }, (_, i) => <div key={`blank-${i}`} data-testid="calendar-blank" />)}
          {days.map((d) => (
            <button
              key={d.date}
              type="button"
              className={d.closed ? "secondary muted" : "secondary"}
              disabled={d.closed}
              aria-label={d.closed
                ? `Dia ${formatDate(d.date)}: fechado`
                : `Dia ${formatDate(d.date)}: ${peopleLabel(d.people)}, ${pendingLabel(d.pending)}`}
              onClick={() => onPick(d.date)}
            >
              <span>{Number(d.date.slice(8, 10))}</span>
              {!d.closed && (
                <>
                  <br /><small>{peopleLabel(d.people)}</small>
                  {d.pending > 0 && <><br /><small>{pendingLabel(d.pending)}</small></>}
                </>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function ReservationsPage() {
  const [tab, setTab] = useState<Tab>("day");
  // undefined = let the server pick "today" in the restaurant time zone
  const [date, setDate] = useState<string | undefined>(undefined);
  const [serverToday, setServerToday] = useState<string | null>(null);

  const calendarStart = date ?? serverToday;

  return (
    <section className="card">
      <h2>Reservas</h2>
      <p><Link to="/reservas/nova" className="button">Nova reserva</Link></p>
      <div role="tablist" aria-label="Visões de reservas">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={t.id === tab}
            className={t.id === tab ? undefined : "secondary"}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "day" && <DayTab date={date} onDate={setDate} onLoaded={setServerToday} />}
      {tab === "pending" && <PendingTab />}
      {tab === "calendar" && calendarStart && (
        <CalendarTab
          key={calendarStart.slice(0, 7)}
          initialDate={calendarStart}
          onPick={(d) => { setDate(d); setTab("day"); }}
        />
      )}
    </section>
  );
}
