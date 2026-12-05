interface Props {
  isAdmin: boolean;
  busy: boolean;
  errors: string[];
  onEdit: () => void;
}

/** The read-only footer of an area page: error list plus the admin-only Editar button. */
export function DraftActions({ isAdmin, busy, errors, onEdit }: Props) {
  return (
    <>
      {errors.length > 0 && (
        <div role="alert" className="error">{errors.map((e) => <p key={e}>{e}</p>)}</div>
      )}
      {isAdmin && <button type="button" disabled={busy} onClick={onEdit}>Editar</button>}
    </>
  );
}
