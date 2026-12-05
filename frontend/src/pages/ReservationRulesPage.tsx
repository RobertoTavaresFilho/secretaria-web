import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useAuth } from "../auth/AuthProvider";
import { AreaFrame } from "../config/AreaFrame";
import { DraftActions } from "../config/DraftActions";
import { useAreaActions } from "../config/useAreaActions";
import { DraftToolbar } from "../config/DraftToolbar";
import type { RulesContent } from "../config/types";
import { useVersionedArea } from "../config/useVersionedArea";
import { VersionHistory } from "../config/VersionHistory";
import { PublishedRules, RULE_FIELDS } from "./PublishedViews";

const FIELDS = RULE_FIELDS;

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

  return (
    <AreaFrame title="Regras de reserva" area={area} notice={notice}>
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
          {area.published ? <PublishedRules content={area.published} /> : (
            <p className="muted">Nenhuma regra publicada ainda.</p>
          )}
          <DraftActions isAdmin={isAdmin} busy={busy} errors={errors}
            onEdit={() => void run(area.startDraft, "Não foi possível iniciar o rascunho.")} />
        </>
      )}
      {isAdmin && <VersionHistory<RulesContent> area="reservation-rules" render={(c) => <PublishedRules content={c} />} />}
    </AreaFrame>
  );
}
