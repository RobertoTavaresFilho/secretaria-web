import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { Role } from "../auth/AuthProvider";
import { ROLE_LABELS, useAuth } from "../auth/AuthProvider";

interface Employee {
  id: number;
  email: string;
  name: string;
  role: Role;
  is_active: boolean;
}

type Notice = { kind: "status" | "alert"; text: string } | null;

export function EmployeesPage() {
  const { user } = useAuth();
  const [employees, setEmployees] = useState<Employee[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoadError(false);
    try {
      setEmployees(await api<Employee[]>("/api/employees/"));
    } catch {
      setLoadError(true);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggleActive(employee: Employee) {
    setBusyId(employee.id);
    setNotice(null);
    try {
      const updated = await api<Employee>(`/api/employees/${employee.id}/`, {
        method: "PATCH",
        body: { is_active: !employee.is_active },
      });
      setEmployees((list) => list?.map((e) => (e.id === updated.id ? updated : e)) ?? null);
    } catch (err) {
      setNotice({ kind: "alert", text: err instanceof ApiError ? err.message : `Não foi possível atualizar ${employee.email}.` });
    } finally {
      setBusyId(null);
    }
  }

  async function revokeSessions(employee: Employee) {
    setBusyId(employee.id);
    setNotice(null);
    try {
      await api(`/api/employees/${employee.id}/revoke-sessions/`, { method: "POST" });
      setNotice({ kind: "status", text: `Sessões de ${employee.email} encerradas.` });
    } catch {
      setNotice({ kind: "alert", text: `Não foi possível encerrar as sessões de ${employee.email}.` });
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="card">
      <h2>Funcionários</h2>
      <InviteForm onNotice={setNotice} />
      {notice && (
        <p role={notice.kind} className={notice.kind === "alert" ? "error" : "success"}>{notice.text}</p>
      )}
      {loadError ? (
        <p role="alert" className="error">
          Não foi possível carregar os funcionários.{" "}
          <button type="button" className="link" onClick={() => void load()}>Tentar novamente</button>
        </p>
      ) : employees === null ? (
        <p className="muted" aria-busy="true">Carregando funcionários…</p>
      ) : employees.length === 0 ? (
        <p className="muted">Nenhum funcionário encontrado.</p>
      ) : (
        <div className="table-wrap">
          <table aria-label="Funcionários">
            <thead>
              <tr><th>E-mail</th><th>Nome</th><th>Perfil</th><th>Situação</th><th>Ações</th></tr>
            </thead>
            <tbody>
              {employees.map((employee) => {
                const self = employee.id === user?.id;
                const busy = busyId === employee.id;
                return (
                  <tr key={employee.id}>
                    <td data-label="E-mail">{employee.email}</td>
                    <td data-label="Nome">{employee.name || "—"}</td>
                    <td data-label="Perfil">{ROLE_LABELS[employee.role]}</td>
                    <td data-label="Situação">{employee.is_active ? "Ativo" : "Inativo"}</td>
                    <td data-label="Ações" className="actions">
                      {self ? (
                        <span className="muted">Você</span>
                      ) : (
                        <>
                          <button type="button" disabled={busy}
                            aria-label={`${employee.is_active ? "Desativar" : "Reativar"} ${employee.email}`}
                            onClick={() => void toggleActive(employee)}>
                            {employee.is_active ? "Desativar" : "Reativar"}
                          </button>
                          <button type="button" className="secondary" disabled={busy}
                            aria-label={`Encerrar sessões de ${employee.email}`}
                            onClick={() => void revokeSessions(employee)}>
                            Encerrar sessões
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function InviteForm({ onNotice }: { onNotice: (notice: Notice) => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("attendant");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    onNotice(null);
    setSubmitting(true);
    try {
      await api("/api/auth/invitations/", { method: "POST", body: { email, role } });
      onNotice({ kind: "status", text: `Convite enviado para ${email}.` });
      setEmail("");
    } catch {
      onNotice({ kind: "alert", text: "Não foi possível enviar o convite. Verifique o e-mail informado." });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="inline-form" onSubmit={handleSubmit} noValidate>
      <div>
        <label htmlFor="invite-email">E-mail do funcionário</label>
        <input id="invite-email" type="email" required value={email}
          onChange={(e) => setEmail(e.target.value)} />
      </div>
      <div>
        <label htmlFor="invite-role">Perfil</label>
        <select id="invite-role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          <option value="attendant">{ROLE_LABELS.attendant}</option>
          <option value="manager">{ROLE_LABELS.manager}</option>
        </select>
      </div>
      <button type="submit" disabled={submitting}>{submitting ? "Enviando…" : "Enviar convite"}</button>
    </form>
  );
}
