import type { ReactNode } from "react";
import type { VersionInfo } from "./types";

interface Props {
  title: string;
  area: {
    loading: boolean;
    error: string | null;
    refreshError: string | null;
    version: VersionInfo | null;
    reload: () => Promise<void>;
  };
  notice: string | null;
  children: ReactNode;
}

/** Loading, load-error, version line, success notice and refresh-error chrome shared by area pages. */
export function AreaFrame({ title, area, notice, children }: Props) {
  const retry = (
    <button type="button" className="link" onClick={() => void area.reload()}>Tentar novamente</button>
  );
  if (area.loading) return <p className="muted" aria-busy="true">Carregando…</p>;
  if (area.error) return <p role="alert" className="error">{area.error} {retry}</p>;
  return (
    <section className="card">
      <h2>{title}</h2>
      {area.version && <p className="muted">Versão publicada: {area.version.number}</p>}
      {notice && <p role="status" className="success">{notice}</p>}
      {area.refreshError && <p role="alert" className="error">{area.refreshError} {retry}</p>}
      {children}
    </section>
  );
}
