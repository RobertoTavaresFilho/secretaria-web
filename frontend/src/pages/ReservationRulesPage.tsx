import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useAuth } from "../auth/AuthProvider";
import { useAreaActions } from "../config/useAreaActions";
import { DraftToolbar } from "../config/DraftToolbar";
import type { RulesContent } from "../config/types";
import { useVersionedArea } from "../config/useVersionedArea";
import { VersionHistory } from "../config/VersionHistory";

const FIELDS: { key: keyof RulesContent; label: string }[] = [
  { key: "total_capacity", label: "Capacidade total (pessoas)" },
  { key: "max_reservations_per_slot", label: "Limite de reservas por horário" },
  { key: "slot_interval_minutes", label: "Intervalo entre horários (min)" },
  { key: "booking_window_minutes", label: "Janela após a abertura (min)" },
  { key: "late_tolerance_minutes", label: "Tolerância de atraso (min)" },
];

type FormValues = Record<keyof RulesContent, string>;

function toForm(content: RulesContent): FormValues {
  return Object.fromEntries(FIELDS.map(({ key }) => [key, content[key]?.toString() ?? ""])) as FormValues;
}

function toContent(values: FormValues): RulesContent {
  return Object.fromEntries(
    FIELDS.map(({ key }) => [key, values[key].trim() === "" ? null : Number(values[key])]),
  ) as unknown as RulesContent;
}

export function ReservationRulesPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const area = useVersionedArea<RulesContent>("reservation-rules");
  const { draft } = area;
  const [values, setValues] = useState<FormValues | null>(null);
  const { busy, errors, notice, run } = useAreaActions();

  useEffect(() => {
    setValues(draft ? toForm(draft.content) : null);
  }, [draft]);

  const dirty = !!draft && !!values && FIELDS.some(({ key }) => values[key] !== toForm(draft.content)[key]);

  function save(event: FormEvent) {
    event.preventDefault();
    if (!values) return;
    void run(() => area.saveDraft(toContent(values)), "Não foi possível salvar o rascunho.", "Rascunho salvo.");
  }

  function publish() {
    void run(area.publish, "Não foi possível publicar.", "Regras de reserva publicadas.");
  }

  if (area.loading) return <p className="muted" aria-busy="true">Carregando…</p>;
  if (area.error) {
    return (
      <p role="alert" className="error">
        {area.error}{" "}
        <button type="button" className="link" onClick={() => void area.reload()}>Tentar novamente</button>
      </p>
    );
  }

  return (
    <section className="card">
      <h2>Regras de reserva</h2>
      {area.version && <p className="muted">Versão publicada: {area.version.number}</p>}
      {notice && <p role="status" className="success">{notice}</p>}
      {area.refreshError && (
        <p role="alert" className="error">
          {area.refreshError}{" "}
          <button type="button" className="link" onClick={() => void area.reload()}>Tentar novamente</button>
        </p>
      )}

      {draft && values ? (
        <>
          {draft.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
          <form onSubmit={save}>
            {FIELDS.map(({ key, label }) => (
              <div key={key}>
                <label htmlFor={`rules-${key}`}>{label}</label>
                <input id={`rules-${key}`} type="number" min={1} inputMode="numeric" value={values[key]}
                  onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
              </div>
            ))}
            <button type="submit" disabled={busy}>Salvar rascunho</button>
          </form>
          <DraftToolbar changes={draft.changes} busy={busy} errors={errors} dirty={dirty} onPublish={publish}
            onDiscard={() => void run(area.discardDraft, "Não foi possível descartar o rascunho.")} />
        </>
      ) : (
        <>
          {area.published ? (
            <dl>
              {FIELDS.map(({ key, label }) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>{area.published?.[key] ?? "Não definido"}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="muted">Nenhuma regra publicada ainda.</p>
          )}
          {errors.length > 0 && (
            <div role="alert" className="error">{errors.map((e) => <p key={e}>{e}</p>)}</div>
          )}
          {isAdmin && (
            <button type="button" disabled={busy}
              onClick={() => void run(area.startDraft, "Não foi possível iniciar o rascunho.")}>Editar</button>
          )}
        </>
      )}
      {isAdmin && <VersionHistory area="reservation-rules" />}
    </section>
  );
}
