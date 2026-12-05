import { useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import type { AreaSlug, VersionInfo } from "./types";

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

interface VersionDetail<C> extends VersionInfo {
  content: C;
}

interface Props<C> {
  area: AreaSlug;
  /** Read-only renderer of one version's content (the same one used for the published view). */
  render: (content: C) => ReactNode;
}

/** The admin's list of published/archived versions; opening one shows it read-only. */
export function VersionHistory<C>({ area, render }: Props<C>) {
  const [versions, setVersions] = useState<VersionInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState<VersionDetail<C> | null>(null);

  async function load<T>(path: string, message: string, done: (data: T) => void) {
    setBusy(true);
    setError(null);
    try {
      done(await api<T>(path));
    } catch {
      setError(message);
    } finally {
      setBusy(false);
    }
  }

  const loadList = () =>
    load<VersionInfo[]>(`/api/config/${area}/versions/`, "Não foi possível carregar o histórico.", setVersions);
  const open = (number: number) =>
    load<VersionDetail<C>>(`/api/config/${area}/versions/${number}/`, "Não foi possível carregar a versão.", setOpened);

  const headingId = `version-${area}-heading`;
  return (
    <div className="version-history">
      <button type="button" className="secondary" disabled={busy} onClick={() => void loadList()}>Histórico</button>
      {error && <p role="alert" className="error">{error}</p>}
      {versions && (versions.length === 0 ? (
        <p className="muted">Nenhuma versão publicada ainda.</p>
      ) : (
        <ul aria-label="Histórico de versões">
          {versions.map((v) => (
            <li key={v.number}>
              <button type="button" className="link" disabled={busy} onClick={() => void open(v.number)}>
                Versão {v.number} — {dateFormat.format(new Date(v.published_at))} — {v.published_by ?? "autor desconhecido"}
              </button>
            </li>
          ))}
        </ul>
      ))}
      {opened && (
        <section aria-labelledby={headingId} className="card">
          <h3 id={headingId}>Versão {opened.number} (somente leitura)</h3>
          {render(opened.content)}
          <button type="button" className="secondary" onClick={() => setOpened(null)}>Fechar</button>
        </section>
      )}
    </div>
  );
}
