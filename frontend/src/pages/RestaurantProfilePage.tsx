import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthProvider";

interface Profile {
  name: string;
  phone: string;
  address: string;
  cnpj: string;
  timezone: string;
  profile_complete: boolean;
}

type Fields = Pick<Profile, "name" | "phone" | "address" | "cnpj" | "timezone">;

const FIELD_LABELS: Record<keyof Fields, string> = {
  name: "Nome do restaurante",
  phone: "Telefone",
  address: "Endereço",
  cnpj: "CNPJ",
  timezone: "Fuso horário",
};

/** Brazilian IANA zones with pt-BR labels (the backend accepts any valid IANA zone). */
const BRAZIL_TIMEZONES: { value: string; label: string }[] = [
  { value: "America/Sao_Paulo", label: "Brasília (São Paulo)" },
  { value: "America/Noronha", label: "Fernando de Noronha" },
  { value: "America/Belem", label: "Belém" },
  { value: "America/Fortaleza", label: "Fortaleza" },
  { value: "America/Recife", label: "Recife" },
  { value: "America/Manaus", label: "Manaus" },
  { value: "America/Cuiaba", label: "Cuiabá" },
  { value: "America/Campo_Grande", label: "Campo Grande" },
  { value: "America/Porto_Velho", label: "Porto Velho" },
  { value: "America/Boa_Vista", label: "Boa Vista" },
  { value: "America/Rio_Branco", label: "Rio Branco" },
];

/** The Brazilian list, plus the saved value when it is outside it, so it is not lost. */
function timezoneOptions(current: string) {
  return BRAZIL_TIMEZONES.some((tz) => tz.value === current) || !current
    ? BRAZIL_TIMEZONES
    : [...BRAZIL_TIMEZONES, { value: current, label: current }];
}

function toFields(profile: Profile): Fields {
  return {
    name: profile.name, phone: profile.phone, address: profile.address,
    cnpj: profile.cnpj, timezone: profile.timezone,
  };
}

export function RestaurantProfilePage() {
  const { user } = useAuth();
  const canEdit = user?.role === "admin";
  const [saved, setSaved] = useState<Fields | null>(null);
  const [form, setForm] = useState<Fields | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    api<Profile>("/api/restaurant/")
      .then((profile) => {
        if (!active) return;
        setSaved(toFields(profile));
        setForm(toFields(profile));
      })
      .catch(() => active && setLoadError(true));
    return () => {
      active = false;
    };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!form || !saved) return;
    const changed = (Object.keys(form) as (keyof Fields)[]).filter((key) => form[key] !== saved[key]);
    if (changed.length === 0) {
      setNotice({ kind: "status", text: "Nenhuma alteração para salvar." });
      return;
    }
    const body = Object.fromEntries(changed.map((key) => [key, form[key]]));
    setBusy(true);
    setNotice(null);
    try {
      const profile = await api<Profile>("/api/restaurant/", { method: "PATCH", body });
      setSaved(toFields(profile));
      setForm(toFields(profile));
      setNotice({ kind: "status", text: "Dados do restaurante salvos." });
    } catch (err) {
      setNotice({
        kind: "alert",
        text: err instanceof ApiError ? err.message : "Não foi possível salvar os dados do restaurante.",
      });
    } finally {
      setBusy(false);
    }
  }

  if (loadError) return <p role="alert" className="error">Não foi possível carregar os dados do restaurante.</p>;
  if (!form) return <p className="muted" aria-busy="true">Carregando…</p>;

  return (
    <section className="card">
      <h2>Restaurante</h2>
      {!canEdit && <p className="muted">Somente administradores podem alterar estes dados.</p>}
      <form onSubmit={(e) => void submit(e)}>
        {(Object.keys(FIELD_LABELS) as (keyof Fields)[]).map((key) => (
          <div key={key}>
            <label htmlFor={`profile-${key}`}>{FIELD_LABELS[key]}</label>
            {key === "timezone" ? (
              <select id="profile-timezone" value={form.timezone} disabled={!canEdit || busy}
                onChange={(e) => setForm({ ...form, timezone: e.target.value })}>
                {timezoneOptions(saved?.timezone ?? form.timezone).map((tz) => (
                  <option key={tz.value} value={tz.value}>{tz.label}</option>
                ))}
              </select>
            ) : (
              <input id={`profile-${key}`} value={form[key]} disabled={!canEdit || busy}
                onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
            )}
          </div>
        ))}
        {canEdit && <button type="submit" disabled={busy}>Salvar</button>}
      </form>
      {notice && (
        <p role={notice.kind} className={notice.kind === "alert" ? "error" : "success"}>{notice.text}</p>
      )}
    </section>
  );
}
