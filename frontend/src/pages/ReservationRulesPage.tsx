import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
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

function message(err: unknown, fallback: string) {
  return err instanceof ApiError ? err.message : fallback;
}

export function ReservationRulesPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const area = useVersionedArea<RulesContent>("reservation-rules");
  const { draft } = area;
  const [values, setValues] = useState<FormValues | null>(null);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setValues(draft ? toForm(draft.content) : null);
  }, [draft]);

  async function run(action: () => Promise<void>, fallback: string) {
    setBusy(true);
    setErrors([]);
    setNotice(null);
    try {
      await action();
    } catch (err) {
      setErrors([message(err, fallback)]);
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!values) return;
    void run(async () => {
      await area.saveDraft(toContent(values));
      setNotice("Rascunho salvo.");
    }, "Não foi possível salvar o rascunho.");
  }

  function publish() {
    void (async () => {
      setBusy(true);
      setErrors([]);
      setNotice(null);
      try {
        const rejected = await area.publish();
        if (rejected.length) setErrors(rejected);
        else setNotice("Regras de reserva publicadas.");
      } catch (err) {
        setErrors([message(err, "Não foi possível publicar.")]);
      } finally {
        setBusy(false);
      }
    })();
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

      {draft && values ? (
        <>
          {draft.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
          <form onSubmit={save}>
            {FIELDS.map(({ key, label }) => (
              <div key={key}>
                <label htmlFor={`rules-${key}`}>{label}</label>
                <input id={`rules-${key}`} type="number" min={0} inputMode="numeric" value={values[key]}
                  onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
              </div>
            ))}
            <button type="submit" disabled={busy}>Salvar rascunho</button>
          </form>
          <DraftToolbar changes={draft.changes} busy={busy} errors={errors} onPublish={publish}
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
