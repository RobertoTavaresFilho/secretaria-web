import { useCallback, useState } from "react";
import { ApiError } from "../api/client";

/**
 * Shared busy/errors/notice orchestration for the action buttons of an area page.
 * An action may return a list of errors (e.g. a rejected publish); a non-empty list is
 * shown as errors and the success notice is skipped.
 */
export function useAreaActions() {
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);

  const run = useCallback(async (
    action: () => Promise<string[] | void>,
    fallback: string,
    success?: string,
  ) => {
    setBusy(true);
    setErrors([]);
    setNotice(null);
    try {
      const rejected = await action();
      if (rejected && rejected.length) setErrors(rejected);
      else if (success) setNotice(success);
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.errors.length ? err.errors : [err.message]);
      else setErrors([fallback]);
    } finally {
      setBusy(false);
    }
  }, []);

  return { busy, errors, notice, run };
}
