import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { AreaFrame } from "../config/AreaFrame";
import { DraftActions } from "../config/DraftActions";
import { DraftToolbar } from "../config/DraftToolbar";
import type { Holiday, HoursContent } from "../config/types";
import { useAreaActions } from "../config/useAreaActions";
import { useVersionedArea } from "../config/useVersionedArea";
import { VersionHistory } from "../config/VersionHistory";
import { HoursEditor, WEEKDAYS } from "./HoursEditor";

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeZone: "UTC" });
const formatDate = (iso: string) => dateFormat.format(new Date(`${iso}T00:00:00Z`));

function normalize(content: HoursContent): HoursContent {
  return {
    weekly: [...content.weekly].sort((a, b) => a.weekday - b.weekday),
    exceptions: content.exceptions.map((e) => ({ ...e, periods: e.closed ? [] : e.periods })),
  };
}

/**
 * Holidays of the current and the next year. Without `?year` the server answers for the
 * restaurant's local current year, so the next year is derived from that answer.
 */
function useHolidays() {
  const [holidays, setHolidays] = useState<Holiday[]>([]);
  useEffect(() => {
    let active = true;
    async function load() {
      const current = await api<Holiday[]>("/api/config/hours/holidays/");
      const year = current.length ? Number(current[0].date.slice(0, 4)) : new Date().getFullYear();
      const next = await api<Holiday[]>(`/api/config/hours/holidays/?year=${year + 1}`);
      if (active) setHolidays([...current, ...next]);
    }
    load().catch(() => active && setHolidays([]));
    return () => {
      active = false;
    };
  }, []);
  return holidays;
}

export function HoursPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const area = useVersionedArea<HoursContent>("hours");
  const { draft } = area;
  const [values, setValues] = useState<HoursContent | null>(null);
  const { busy, errors, notice, run } = useAreaActions();
  const holidays = useHolidays();

  useEffect(() => {
    setValues(draft ? normalize(draft.content) : null);
  }, [draft]);

  const dirty = !!draft && !!values
    && JSON.stringify(values) !== JSON.stringify(normalize(draft.content));

  function save(event: FormEvent) {
    event.preventDefault();
    if (!values) return;
    void run(() => area.saveDraft(normalize(values)), "Não foi possível salvar o rascunho.", "Rascunho salvo.");
  }

  return (
    <AreaFrame title="Horários de funcionamento" area={area} notice={notice}>
      {draft && values ? (
        <>
          {draft.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
          <form onSubmit={save}>
            <HoursEditor value={values} onChange={setValues} />
            <div><button type="submit" disabled={busy}>Salvar rascunho</button></div>
          </form>
          <DraftToolbar changes={draft.changes} busy={busy} errors={errors} dirty={dirty}
            onPublish={() => void run(area.publish, "Não foi possível publicar.", "Horários publicados.")}
            onDiscard={() => void run(area.discardDraft, "Não foi possível descartar o rascunho.")} />
        </>
      ) : (
        <>
          {area.published ? <PublishedHours content={area.published} /> : (
            <p className="muted">Nenhum horário publicado ainda.</p>
          )}
          <DraftActions isAdmin={isAdmin} busy={busy} errors={errors}
            onEdit={() => void run(area.startDraft, "Não foi possível iniciar o rascunho.")} />
        </>
      )}
      <h3 id="holidays-heading">Feriados e pontos facultativos nacionais</h3>
      <p className="muted">Só marcam a data: o horário não muda. Para fechar ou mudar o horário, cadastre uma exceção.</p>
      <ul aria-labelledby="holidays-heading">
        {holidays.map((h) => <li key={h.date}>{formatDate(h.date)} — {h.name} ({h.kind})</li>)}
      </ul>
      {isAdmin && <VersionHistory area="hours" />}
    </AreaFrame>
  );
}

function PublishedHours({ content }: { content: HoursContent }) {
  return (
    <>
      <dl>
        {WEEKDAYS.map((label, weekday) => {
          const periods = content.weekly.filter((w) => w.weekday === weekday);
          return (
            <div key={weekday}>
              <dt>{label}</dt>
              <dd>{periods.length ? periods.map((p) => `${p.opens_at} às ${p.closes_at}`).join(" e ") : "Fechado"}</dd>
            </div>
          );
        })}
      </dl>
      {content.exceptions.length > 0 && (
        <>
          <h3>Exceções</h3>
          <ul>
            {content.exceptions.map((e) => (
              <li key={e.date}>
                {formatDate(e.date)}: {e.closed ? "Fechado o dia todo" : e.periods.map((p) => `${p.opens_at} às ${p.closes_at}`).join(" e ")}
                {e.note && ` (${e.note})`}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
