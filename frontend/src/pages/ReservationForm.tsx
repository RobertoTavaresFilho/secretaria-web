import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { conflictOf, createReservation, getReservation, getTimes, updateReservation } from "../reservations/api";
import { canGoPending, ConflictPanel } from "../reservations/ConflictPanel";
import type { Conflict, ReservationBody, TimeOption } from "../reservations/types";

function timeLabel(option: TimeOption) {
  return option.limit === null ? option.time : `${option.time} (${option.reservations} de ${option.limit} reservas)`;
}

export function ReservationForm() {
  const { id } = useParams();
  const editing = id !== undefined;
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [party, setParty] = useState("2");
  const [notes, setNotes] = useState("");
  const [times, setTimes] = useState<TimeOption[]>([]);
  const [timesLoaded, setTimesLoaded] = useState(false);
  const [loaded, setLoaded] = useState(!editing);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);

  useEffect(() => {
    if (!editing) return undefined;
    let active = true;
    getReservation(id)
      .then((r) => {
        if (!active) return;
        setName(r.customer_name); setPhone(r.contact_phone); setDate(r.date);
        setTime(r.time); setParty(String(r.party_size)); setNotes(r.notes);
        setLoaded(true);
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof ApiError ? e.message : "Não foi possível carregar a reserva.");
      });
    return () => { active = false; };
  }, [editing, id]);

  useEffect(() => {
    setTimesLoaded(false);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) { setTimes([]); return undefined; }
    let active = true;
    getTimes(date)
      .then((d) => { if (active) { setTimes(d.times); setTimesLoaded(true); } })
      .catch(() => { if (active) setTimes([]); });
    return () => { active = false; };
  }, [date]);

  async function save(extra: { force?: boolean; to_pending?: boolean } = {}) {
    setBusy(true); setError(null); setConflict(null);
    const body: ReservationBody = {
      customer_name: name.trim(), contact_phone: phone, date, time,
      party_size: Number(party), notes, ...extra,
    };
    try {
      const saved = editing ? await updateReservation(id, body) : await createReservation(body);
      navigate(`/reservas/${saved.id}`, { state: { warning: saved.warning ?? null } });
    } catch (e) {
      const c = conflictOf(e);
      if (c) setConflict(c);
      else setError(e instanceof ApiError ? e.message : "Não foi possível salvar a reserva.");
      setBusy(false);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save();
  }

  if (!loaded) {
    if (error) return <p role="alert" className="error">{error}</p>;
    return <p className="muted" aria-busy="true">Carregando reserva…</p>;
  }

  const options = time && !times.some((t) => t.time === time)
    ? [{ time, reservations: 0, limit: null, shift_people: 0, capacity: null }, ...times]
    : times;

  return (
    <section className="card">
      <h2>{editing ? "Alterar reserva" : "Nova reserva"}</h2>
      <form onSubmit={onSubmit}>
        <label htmlFor="res-name">Nome</label>
        <input id="res-name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <label htmlFor="res-phone">Telefone de contato</label>
        <input id="res-phone" type="tel" required value={phone} onChange={(e) => setPhone(e.target.value)} />
        <label htmlFor="res-date">Data</label>
        <input id="res-date" type="date" required value={date}
          onChange={(e) => { setDate(e.target.value); setTime(""); }} />
        <label htmlFor="res-time">Horário</label>
        <select id="res-time" required value={time} onChange={(e) => setTime(e.target.value)}>
          <option value="">Selecione</option>
          {options.map((t) => <option key={t.time} value={t.time}>{timeLabel(t)}</option>)}
        </select>
        {timesLoaded && times.length === 0 && <p className="muted">Não há horários de reserva nesta data.</p>}
        <label htmlFor="res-party">Pessoas</label>
        <input id="res-party" type="number" min={1} max={100} required value={party}
          onChange={(e) => setParty(e.target.value)} />
        <label htmlFor="res-notes">Observação</label>
        <textarea id="res-notes" maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} />
        {error && <p role="alert" className="error">{error}</p>}
        {conflict && (
          <ConflictPanel conflict={conflict} busy={busy}
            onForce={() => void save({ force: true })}
            onPending={canGoPending(conflict) ? () => void save({ to_pending: true }) : undefined}
            pendingLabel={editing ? "Transformar em pedido pendente" : "Registrar como pedido pendente"}
            pendingHint={editing ? "A reserva deixa de ocupar vaga até alguém aprovar." : undefined} />
        )}
        <p>
          <button type="submit" disabled={busy}>Salvar</button>
        </p>
      </form>
    </section>
  );
}
