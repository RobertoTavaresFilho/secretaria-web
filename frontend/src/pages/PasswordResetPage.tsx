import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { NewPasswordForm } from "./NewPasswordForm";

const NEUTRAL_MESSAGE = "Se a conta existir, enviaremos as instruções por e-mail.";

export function PasswordResetPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const data = await api<{ detail?: string }>("/api/auth/password-reset/", {
        method: "POST",
        body: { email },
      });
      setMessage(data?.detail ?? NEUTRAL_MESSAGE);
    } catch {
      setError("Não foi possível enviar agora. Tente novamente em alguns minutos.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="card narrow">
      <h2>Redefinir senha</h2>
      {message ? (
        <p role="status" className="success">{message}</p>
      ) : (
        <form onSubmit={handleSubmit} noValidate>
          <label htmlFor="reset-email">E-mail</label>
          <input id="reset-email" type="email" autoComplete="email" required
            value={email} onChange={(e) => setEmail(e.target.value)} />
          {error && <p role="alert" className="error">{error}</p>}
          <button type="submit" disabled={submitting}>
            {submitting ? "Enviando…" : "Enviar instruções"}
          </button>
        </form>
      )}
      <p><Link to="/login">Voltar para o login</Link></p>
    </section>
  );
}

export function PasswordResetConfirmPage() {
  const { uid, token } = useParams();
  const [done, setDone] = useState(false);

  return (
    <section className="card narrow">
      <h2>Escolha uma nova senha</h2>
      {done ? (
        <p role="status" className="success">
          Senha redefinida. <Link to="/login">Entre com a nova senha.</Link>
        </p>
      ) : (
        <NewPasswordForm
          submitLabel="Redefinir senha"
          onSubmit={async (password) => {
            await api("/api/auth/password-reset/confirm/", {
              method: "POST",
              body: { uid, token, password },
            });
            setDone(true);
          }}
        />
      )}
    </section>
  );
}
