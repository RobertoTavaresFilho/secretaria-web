import { useState } from "react";
import { api } from "../api/client";
import type { AreaSlug, VersionInfo } from "./types";

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

export function VersionHistory({ area }: { area: AreaSlug }) {
  const [versions, setVersions] = useState<VersionInfo[] | null>(null);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  async function load() {
    setBusy(true);
    setError(false);
    try {
      setVersions(await api<VersionInfo[]>(`/api/config/${area}/versions/`));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="version-history">
      <button type="button" className="secondary" disabled={busy} onClick={() => void load()}>Histórico</button>
      {error && <p role="alert" className="error">Não foi possível carregar o histórico.</p>}
      {versions && (versions.length === 0 ? (
        <p className="muted">Nenhuma versão publicada ainda.</p>
      ) : (
        <ul aria-label="Histórico de versões">
          {versions.map((v) => (
            <li key={v.number}>
              Versão {v.number} — {dateFormat.format(new Date(v.published_at))} — {v.published_by ?? "autor desconhecido"}
            </li>
          ))}
        </ul>
      ))}
    </div>
  );
}
