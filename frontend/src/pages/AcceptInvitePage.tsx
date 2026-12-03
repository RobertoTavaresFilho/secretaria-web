import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { NewPasswordForm } from "./NewPasswordForm";

export function AcceptInvitePage() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const [done, setDone] = useState(false);

  return (
    <section className="card narrow">
      <h2>Criar senha de acesso</h2>
      {!token ? (
        <p role="alert" className="error">Link de convite inválido. Peça um novo convite ao administrador.</p>
      ) : done ? (
        <p role="status" className="success">
          Senha criada. <Link to="/login">Entre com seu e-mail e a nova senha.</Link>
        </p>
      ) : (
        <NewPasswordForm
          submitLabel="Criar senha"
          onSubmit={async (password) => {
            await api("/api/auth/invitations/accept/", { method: "POST", body: { token, password } });
            setDone(true);
          }}
        />
      )}
    </section>
  );
}
