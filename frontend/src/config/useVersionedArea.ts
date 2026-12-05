import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import type { AreaResponse, AreaSlug, Draft, VersionInfo } from "./types";

/** Published content plus the (admin-only) draft of one versioned configuration area. */
export function useVersionedArea<C>(area: AreaSlug) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const base = `/api/config/${area}/`;
  const [published, setPublished] = useState<C | null>(null);
  const [version, setVersion] = useState<VersionInfo | null>(null);
  const [draft, setDraft] = useState<Draft<C> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setError(null);
    try {
      const data = await api<AreaResponse<C>>(base);
      setPublished(data.published);
      setVersion(data.version);
      setDraft(data.has_draft && isAdmin ? await api<Draft<C>>(`${base}draft/`) : null);
    } catch {
      setError("Não foi possível carregar a configuração.");
    } finally {
      setLoading(false);
    }
  }, [base, isAdmin]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const startDraft = useCallback(async () => {
    setDraft(await api<Draft<C>>(`${base}draft/`, { method: "POST" }));
  }, [base]);

  const saveDraft = useCallback(async (content: C) => {
    setDraft(await api<Draft<C>>(`${base}draft/`, { method: "PUT", body: content }));
  }, [base]);

  const discardDraft = useCallback(async () => {
    await api(`${base}draft/`, { method: "DELETE" });
    setDraft(null);
  }, [base]);

  /** Returns the publish errors; an empty list means the draft is now published. */
  const publish = useCallback(async (): Promise<string[]> => {
    try {
      await api(`${base}publish/`, { method: "POST" });
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) {
        return err.errors.length ? err.errors : [err.message];
      }
      throw err;
    }
    await reload();
    return [];
  }, [base, reload]);

  return { published, version, draft, loading, error, startDraft, saveDraft, discardDraft, publish, reload };
}
