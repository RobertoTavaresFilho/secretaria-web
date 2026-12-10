import type { Conflict } from "./types";

export const FORCE_LABEL = "Confirmar mesmo assim";

/** Violations of a 409 plus the follow-up buttons the caller decides to offer. */
export function ConflictPanel({ conflict, busy, onForce, onPending, pendingLabel, pendingHint }: {
  conflict: Conflict;
  busy: boolean;
  onForce?: () => void;
  onPending?: () => void;
  pendingLabel?: string;
  pendingHint?: string;
}) {
  return (
    <div role="alert" className="error">
      <p>{conflict.detail}</p>
      <ul>
        {conflict.violations.map((v) => <li key={v.code}>{v.message}</li>)}
      </ul>
      {conflict.forceable && onForce && (
        <button type="button" disabled={busy} onClick={onForce}>{FORCE_LABEL}</button>
      )}
      {onPending && (
        <>
          {" "}
          <button type="button" className="secondary" disabled={busy} onClick={onPending}>{pendingLabel}</button>
          {pendingHint && <p className="muted">{pendingHint}</p>}
        </>
      )}
    </div>
  );
}

/** "Pending" is only an alternative when every violation is about room or group size. */
const PENDING_CODES = new Set(["slot_full", "over_capacity", "large_group"]);

export function canGoPending(conflict: Conflict): boolean {
  return conflict.violations.every((v) => PENDING_CODES.has(v.code));
}
