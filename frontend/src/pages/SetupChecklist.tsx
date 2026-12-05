import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { AreaSlug } from "../config/types";
import type { ConnectionStatus } from "../whatsapp/types";

interface SetupStatus {
  profile_complete: boolean;
  areas: Record<AreaSlug, { published: boolean; has_draft: boolean }>;
  whatsapp?: ConnectionStatus;
}

type ItemState = "done" | "draft" | "pending" | "failed";

const STATE_LABELS: Record<ItemState, string> = {
  done: "Concluído",
  draft: "Rascunho não publicado",
  pending: "Pendente",
  failed: "Com falha",
};

function areaState(area: { published: boolean; has_draft: boolean } | undefined): ItemState {
  if (area?.published) return "done";
  return area?.has_draft ? "draft" : "pending";
}

export function SetupChecklist() {
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    api<SetupStatus>("/api/config/status/")
      .then((data) => active && setStatus(data))
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, []);

  if (failed) return <p role="alert" className="error">Não foi possível carregar os primeiros passos.</p>;
  if (!status) return <p className="muted" aria-busy="true">Carregando primeiros passos…</p>;

  const items: { label: string; to: string; state: ItemState }[] = [
    { label: "Dados do restaurante", to: "/restaurante", state: status.profile_complete ? "done" : "pending" },
    { label: "Horários", to: "/horarios", state: areaState(status.areas.hours) },
    { label: "Regras de reserva", to: "/regras-de-reserva", state: areaState(status.areas["reservation-rules"]) },
    { label: "Cardápio", to: "/cardapio", state: areaState(status.areas.menu) },
    { label: "Base de conhecimento", to: "/base-de-conhecimento", state: areaState(status.areas.knowledge) },
    {
      label: "WhatsApp",
      to: "/whatsapp",
      state: status.whatsapp === "active" ? "done" : status.whatsapp === "failed" ? "failed" : "pending",
    },
  ];

  return (
    <section aria-labelledby="setup-title">
      <h3 id="setup-title">Primeiros passos</h3>
      <ul className="checklist">
        {items.map((item) => (
          <li key={item.to}>
            <Link to={item.to}>{item.label}</Link>: <span>{STATE_LABELS[item.state]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
