/**
 * Same-origin JSON client for the Django API.
 *
 * Session auth uses an HttpOnly cookie the browser sends automatically; unsafe
 * methods also need Django's CSRF token. Django rotates that token on login,
 * so the cookie (when readable) wins over the cached value.
 */

let cachedCsrfToken: string | null = null;

export function resetCsrfToken() {
  cachedCsrfToken = null;
}

export class ApiError extends Error {
  readonly status: number;
  /**
   * Per-item messages: the `errors` list some endpoints return next to `detail` (e.g. publish
   * rejections), or every message of a DRF field-error body, however deeply nested.
   */
  readonly errors: string[];
  /** Parsed response body, for callers that need extra fields (e.g. 409 violations). */
  readonly data: unknown;

  constructor(status: number, message: string, errors: string[] = [], data: unknown = null) {
    super(message);
    this.status = status;
    this.errors = errors;
    this.data = data;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

async function csrfToken(): Promise<string> {
  const fromCookie = readCookie("csrftoken");
  if (fromCookie) return fromCookie;
  if (!cachedCsrfToken) {
    const response = await fetch("/api/auth/csrf/", { credentials: "same-origin" });
    const data = (await response.json()) as { csrfToken: string };
    cachedCsrfToken = data.csrfToken;
  }
  return cachedCsrfToken;
}

/** Every string inside a DRF error body, in order: {"weekly": ["..."]}, {"items": {"0": {"name": ["..."]}}}. */
function collectMessages(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(collectMessages);
  if (value && typeof value === "object") return Object.values(value).flatMap(collectMessages);
  return [];
}

/** Message and per-item list of an error body: `detail` + `errors`, or a DRF field-error body. */
function errorDetail(data: unknown): { message: string | null; errors: string[] } {
  if (!data || typeof data !== "object") return { message: null, errors: [] };
  if ("detail" in data && typeof data.detail === "string") {
    const errors = "errors" in data && Array.isArray(data.errors)
      ? data.errors.filter((e): e is string => typeof e === "string")
      : [];
    return { message: data.detail, errors };
  }
  const errors = collectMessages(data);
  return { message: errors[0] ?? null, errors };
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export async function api<T>(path: string, options: { method?: Method; body?: unknown } = {}) {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRFToken"] = await csrfToken();
  }
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (response.status === 204) return null as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const { message, errors } = errorDetail(data);
    throw new ApiError(response.status, message ?? "Não foi possível concluir a operação.", errors, data);
  }
  return data as T;
}
