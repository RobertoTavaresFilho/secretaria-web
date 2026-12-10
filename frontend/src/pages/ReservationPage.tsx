import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { action, conflictOf, getReservation } from "../reservations/api";
import { ConflictPanel } from "../reservations/ConflictPanel";
import {
  BADGE_FORCED, BADGE_LARGE_GROUP, BADGE_PENDING_OVERDUE, BADGE_PAST, formatDate, peopleLabel,
  sourceLabel, STATUS_LABELS,
} from "../reservations/labels";
import type { Conflict, ReservationAction, ReservationDetail, ReservationEventItem } from "../reservations/types";

const EVENT_LABELS: Record<string, string> = {
  created: "Reserva criada", updated: "Reserva alterada", approved: "Aprovada", declined: "Recusada",
  cancelled: "Cancelada", completed: "Concluída", expired: "Encerrada sem comparecimento",
  forced: "Confirmada fora das regras", alert_seen: "Alerta de grupo grande visto",
};

const shortDate = (iso: string) => { const [, m, d] = iso.split("-"); return `${d}/${m}`; };

function changeLines(changes: Record<string, unknown>): string[] {
  const lines: string[] = [];
  const pair = (key: string) => {
    const v = changes[key];
    return Array.isArray(v) && v.length === 2 ? v : null;
  };
  const date = pair("date");
  if (date) lines.push(`Data: ${shortDate(String(date[0]))} → ${shortDate(String(date[1]))}`);
  const time = pair("time");
  if (time) lines.push(`Horário: ${String(time[0])} → ${String(time[1])}`);
  const party = pair("party_size");
  if (party) lines.push(`Pessoas: ${String(party[0])} → ${String(party[1])}`);
  return lines;
}

const dateTime = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

function EventRow({ event }: { event: ReservationEventItem }) {
  const status = event.to_status && event.to_status !== event.from_status
    ? `${event.from_status ? STATUS_LABELS[event.from_status as keyof typeof STATUS_LABELS] ?? event.from_status : "—"} → ${STATUS_LABELS[event.to_status as keyof typeof STATUS_LABELS] ?? event.to_status}`
    : null;
  return (
    <li>
      <strong>{EVENT_LABELS[event.kind] ?? event.kind}</strong>{" "}
      <span className="muted">{`${event.actor_name ?? "Sistema"} · ${dateTime.format(new Date(event.created_at))}`}</span>
      {status && <div className="muted">{status}</div>}
      {changeLines(event.changes).map((line) => <div key={line}>{line}</div>)}
    </li>
  );
}

export function ReservationPage() {
  const { id = "" } = useParams();
  const location = useLocation();
  const warning = (location.state as { warning?: string | null } | null)?.warning ?? null;
  const [detail, setDetail] = useState<ReservationDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<(Conflict & { action: ReservationAction }) | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    getReservation(id)
      .then((d) => { if (active) setDetail(d); })
      .catch((e: unknown) => {
        if (active) setError(e instanceof ApiError ? e.message : "Não foi possível carregar a reserva.");
      });
    return () => { active = false; };
  }, [id]);

  const run = useCallback(async (name: ReservationAction, force = false) => {
    setBusy(true); setError(null); setConflict(null);
    try {
      setDetail(await action(id, name, force ? { force: true } : undefined));
    } catch (e) {
      const c = conflictOf(e);
      if (c) setConflict({ ...c, action: name });
      else setError(e instanceof ApiError ? e.message : "Não foi possível concluir a operação.");
    } finally {
      setBusy(false);
    }
  }, [id]);

  if (!detail) {
    if (error) return <p role="alert" className="error">{error}</p>;
    return <p className="muted" aria-busy="true">Carregando reserva…</p>;
  }

  const { can } = detail;
  const src = sourceLabel(detail.source);
  const confirmThen = (message: string, name: ReservationAction) => {
    if (window.confirm(message)) void run(name);
  };

  return (
    <section className="card">
      <p><Link to="/reservas">Voltar para reservas</Link></p>
      <h2>{`${detail.customer_name} · ${formatDate(detail.date)} às ${detail.time}`}</h2>
      {warning && <p className="warning">{warning}</p>}
      <p>
        <span className="badge">{STATUS_LABELS[detail.status]}</span>
        {detail.forced && <> <span className="badge">{BADGE_FORCED}</span></>}
        {detail.large_group_alert && <> <span className="badge">{BADGE_LARGE_GROUP}</span></>}
        {detail.pending_overdue && <> <span className="badge">{BADGE_PENDING_OVERDUE}</span></>}
        {detail.past_pending && <> <span className="badge">{BADGE_PAST}</span></>}
        {src && <> <span className="badge">{src}</span></>}
      </p>
      <dl>
        <dt>Telefone de contato</dt><dd>{detail.contact_phone}</dd>
        <dt>Pessoas</dt><dd>{peopleLabel(detail.party_size)}</dd>
        {detail.notes && <><dt>Observação</dt><dd>{detail.notes}</dd></>}
      </dl>
      {error && <p role="alert" className="error">{error}</p>}
      {conflict && (
        <ConflictPanel conflict={conflict} busy={busy} onForce={() => void run(conflict.action, true)} />
      )}
      <p>
        {can.edit && <Link to={`/reservas/${id}/alterar`}>Alterar</Link>}{" "}
        {can.approve && <button type="button" disabled={busy} onClick={() => void run("approve")}>Aprovar</button>}{" "}
        {can.decline && (
          <button type="button" className="secondary" disabled={busy}
            onClick={() => confirmThen(`Recusar a reserva de ${detail.customer_name}?`, "decline")}>Recusar</button>
        )}{" "}
        {can.cancel && (
          <button type="button" className="secondary" disabled={busy}
            onClick={() => confirmThen(
              `Cancelar a reserva de ${detail.customer_name} em ${formatDate(detail.date)} às ${detail.time}?`, "cancel")}>
            Cancelar reserva
          </button>
        )}{" "}
        {can.complete && (
          <button type="button" className="secondary" disabled={busy} onClick={() => void run("complete")}>
            Marcar como concluída
          </button>
        )}{" "}
        {can.seen && <button type="button" className="secondary" disabled={busy} onClick={() => void run("seen")}>Visto</button>}
      </p>
      <h3>Histórico</h3>
      <ul aria-label="Histórico">
        {detail.events.map((ev, i) => <EventRow key={i} event={ev} />)}
      </ul>
    </section>
  );
}
