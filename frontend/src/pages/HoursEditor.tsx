import type { HoursContent, Period } from "../config/types";

export const WEEKDAYS = [
  "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo",
];

interface PeriodRowsProps {
  periods: Period[];
  onChange: (periods: Period[]) => void;
}

export function PeriodRows({ periods, onChange }: PeriodRowsProps) {
  const update = (index: number, patch: Partial<Period>) =>
    onChange(periods.map((p, i) => (i === index ? { ...p, ...patch } : p)));
  return (
    <>
      {periods.map((period, index) => (
        <div key={index} className="actions">
          <label>Abre
            <input type="time" value={period.opens_at}
              onChange={(e) => update(index, { opens_at: e.target.value })} />
          </label>
          <label>Fecha
            <input type="time" value={period.closes_at}
              onChange={(e) => update(index, { closes_at: e.target.value })} />
          </label>
          <button type="button" className="secondary"
            onClick={() => onChange(periods.filter((_, i) => i !== index))}>Remover período</button>
        </div>
      ))}
      <p className="muted">Períodos que passam da meia-noite não são aceitos; use 23:59 como fechamento.</p>
      <button type="button" className="secondary"
        onClick={() => onChange([...periods, { opens_at: "", closes_at: "" }])}>Adicionar período</button>
    </>
  );
}

interface Props {
  value: HoursContent;
  onChange: (value: HoursContent) => void;
}

export function HoursEditor({ value, onChange }: Props) {
  function setDay(weekday: number, periods: Period[]) {
    const others = value.weekly.filter((w) => w.weekday !== weekday);
    const weekly = [...others, ...periods.map((p) => ({ weekday, ...p }))].sort((a, b) => a.weekday - b.weekday);
    onChange({ ...value, weekly });
  }

  function setException(index: number, patch: Partial<HoursContent["exceptions"][number]>) {
    onChange({ ...value, exceptions: value.exceptions.map((e, i) => (i === index ? { ...e, ...patch } : e)) });
  }

  return (
    <>
      {WEEKDAYS.map((label, weekday) => (
        <fieldset key={weekday}>
          <legend>{label}</legend>
          <PeriodRows
            periods={value.weekly.filter((w) => w.weekday === weekday)}
            onChange={(periods) => setDay(weekday, periods)} />
        </fieldset>
      ))}
      <h3>Exceções</h3>
      {value.exceptions.map((exception, index) => (
        <fieldset key={index}>
          <legend>Exceção {index + 1}</legend>
          <label>Data
            <input type="date" value={exception.date} onChange={(e) => setException(index, { date: e.target.value })} />
          </label>
          <label>
            <input type="checkbox" checked={exception.closed}
              onChange={(e) => setException(index, {
                closed: e.target.checked,
                periods: e.target.checked ? [] : exception.periods,
              })} />
            Fechado o dia todo
          </label>
          {!exception.closed && (
            <PeriodRows periods={exception.periods} onChange={(periods) => setException(index, { periods })} />
          )}
          <label>Observação
            <input type="text" value={exception.note} onChange={(e) => setException(index, { note: e.target.value })} />
          </label>
          <button type="button" className="secondary"
            onClick={() => onChange({ ...value, exceptions: value.exceptions.filter((_, i) => i !== index) })}>
            Remover exceção
          </button>
        </fieldset>
      ))}
      <button type="button" className="secondary"
        onClick={() => onChange({
          ...value,
          exceptions: [...value.exceptions, { date: "", closed: false, periods: [], note: "" }],
        })}>Adicionar exceção</button>
    </>
  );
}
