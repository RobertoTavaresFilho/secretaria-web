import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { AreaFrame } from "../config/AreaFrame";
import { DraftActions } from "../config/DraftActions";
import { DraftToolbar } from "../config/DraftToolbar";
import type { MenuContent } from "../config/types";
import { useAreaActions } from "../config/useAreaActions";
import { useVersionedArea } from "../config/useVersionedArea";
import { VersionHistory } from "../config/VersionHistory";
import { MenuEditor } from "./MenuEditor";
import { formatPrice, toMenuContent, toMenuForm } from "./menuForm";
import type { MenuForm } from "./menuForm";

export function MenuPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const area = useVersionedArea<MenuContent>("menu");
  const { draft } = area;
  const [values, setValues] = useState<MenuForm | null>(null);
  const [soldOut, setSoldOut] = useState<Record<string, boolean>>({});
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const { busy, errors, notice, run } = useAreaActions();

  useEffect(() => {
    setValues(draft ? toMenuForm(draft.content) : null);
    setFormErrors([]);
  }, [draft]);

  const dirty = !!draft && !!values
    && JSON.stringify(values) !== JSON.stringify(toMenuForm(draft.content));

  function save(event: FormEvent) {
    event.preventDefault();
    if (!values) return;
    const { content, errors: invalid } = toMenuContent(values);
    setFormErrors(invalid);
    if (!content) return;
    void run(() => area.saveDraft(content), "Não foi possível salvar o rascunho.", "Rascunho salvo.");
  }

  function toggle(key: string, unavailable: boolean) {
    void run(async () => {
      await api(`/api/config/menu/items/${key}/availability/`, { method: "POST", body: { available: !unavailable } });
      setSoldOut((current) => ({ ...current, [key]: unavailable }));
    }, "Não foi possível atualizar a disponibilidade.");
  }

  return (
    <AreaFrame title="Cardápio" area={area} notice={notice}>
      {draft && values ? (
        <>
          {draft.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
          {formErrors.length > 0 && (
            <div role="alert" className="error">{formErrors.map((e) => <p key={e}>{e}</p>)}</div>
          )}
          <form onSubmit={save}>
            <MenuEditor value={values} onChange={setValues} />
            <div><button type="submit" disabled={busy}>Salvar rascunho</button></div>
          </form>
          <DraftToolbar changes={draft.changes} busy={busy} errors={errors} dirty={dirty}
            onPublish={() => void run(area.publish, "Não foi possível publicar.", "Cardápio publicado.")}
            onDiscard={() => void run(area.discardDraft, "Não foi possível descartar o rascunho.")} />
        </>
      ) : (
        <>
          {area.published && area.published.categories.length > 0 ? area.published.categories.map((category) => (
            <section key={category.key ?? category.name}>
              <h3>{category.name}</h3>
              <ul>
                {category.items.map((item) => (
                  <li key={item.key ?? item.name}>
                    <strong>{item.name}</strong>
                    {item.description && <span> — {item.description}</span>}
                    <p>{item.price_cents === null ? "Incluído no rodízio" : `R$ ${formatPrice(item.price_cents)}`}</p>
                    {isAdmin && item.key && (
                      <label>
                        <input type="checkbox" disabled={busy}
                          checked={soldOut[item.key] ?? item.available === false}
                          onChange={(e) => toggle(item.key!, e.target.checked)} />
                        Acabou hoje
                      </label>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )) : <p className="muted">Nenhum item publicado ainda.</p>}
          <DraftActions isAdmin={isAdmin} busy={busy} errors={errors}
            onEdit={() => void run(area.startDraft, "Não foi possível iniciar o rascunho.")} />
        </>
      )}
      {isAdmin && <VersionHistory area="menu" />}
    </AreaFrame>
  );
}
