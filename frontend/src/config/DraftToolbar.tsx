import { useState } from "react";
import type { Changes } from "./types";

interface Props {
  changes: Changes;
  onPublish: () => void;
  onDiscard: () => void;
  busy: boolean;
  errors: string[];
  /** The form has edits that are not saved in the draft yet; publishing would skip them. */
  dirty?: boolean;
}

export function DraftToolbar({ changes, onPublish, onDiscard, busy, errors, dirty = false }: Props) {
  const [confirming, setConfirming] = useState<"publish" | "discard" | null>(null);
  const hasChanges = changes.added + changes.changed + changes.removed > 0;

  function confirm(action: () => void) {
    setConfirming(null);
    action();
  }

  return (
    <div className="draft-toolbar">
      {hasChanges && (
        <p role="status">
          Alterações não publicadas: {changes.added} adicionadas, {changes.changed} alteradas,{" "}
          {changes.removed} removidas
        </p>
      )}
      {errors.length > 0 && (
        <div role="alert" className="error">
          <ul>
            {errors.map((message, index) => <li key={index}>{message}</li>)}
          </ul>
        </div>
      )}
      {dirty && <p className="warning">Salve o rascunho antes de publicar.</p>}
      {confirming === null ? (
        <div className="actions">
          <button type="button" disabled={busy || dirty} onClick={() => setConfirming("publish")}>Publicar</button>
          <button type="button" className="secondary" disabled={busy}
            onClick={() => setConfirming("discard")}>Descartar rascunho</button>
        </div>
      ) : (
        <div className="actions">
          <p>{confirming === "publish" ? "Publicar estas alterações?" : "Descartar o rascunho?"}</p>
          <button type="button" disabled={busy || (dirty && confirming === "publish")}
            onClick={() => confirm(confirming === "publish" ? onPublish : onDiscard)}>
            {confirming === "publish" ? "Confirmar publicação" : "Confirmar descarte"}
          </button>
          <button type="button" className="secondary" onClick={() => setConfirming(null)}>Cancelar</button>
        </div>
      )}
    </div>
  );
}
