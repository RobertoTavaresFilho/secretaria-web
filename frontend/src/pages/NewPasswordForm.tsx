import { useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../api/client";

const MIN_LENGTH = 12;

/** Password + confirmation form shared by invitation acceptance and password reset. */
export function NewPasswordForm({
  submitLabel,
  onSubmit,
}: {
  submitLabel: string;
  onSubmit: (password: string) => Promise<void>;
}) {
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (password !== confirmation) {
      setError("As senhas não conferem.");
      return;
    }
    if (password.length < MIN_LENGTH) {
      setError(`A senha precisa ter pelo menos ${MIN_LENGTH} caracteres.`);
      return;
    }
    setSubmitting(true);
    try {
      await onSubmit(password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível salvar a senha.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <label htmlFor="new-password">Nova senha</label>
      <input id="new-password" type="password" autoComplete="new-password" minLength={MIN_LENGTH}
        required value={password} onChange={(e) => setPassword(e.target.value)} />
      <label htmlFor="confirm-password">Confirme a senha</label>
      <input id="confirm-password" type="password" autoComplete="new-password" required
        value={confirmation} onChange={(e) => setConfirmation(e.target.value)} />
      <p className="muted">Use pelo menos {MIN_LENGTH} caracteres.</p>
      {error && <p role="alert" className="error">{error}</p>}
      <button type="submit" disabled={submitting}>{submitting ? "Salvando…" : submitLabel}</button>
    </form>
  );
}
