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
  /** Per-item messages some endpoints return next to `detail` (e.g. publish rejections). */
  readonly errors: string[];

  constructor(status: number, message: string, errors: string[] = []) {
    super(message);
    this.status = status;
    this.errors = errors;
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

/** `detail`, or else the first message of a DRF field-error body ({"cnpj": ["..."]}). */
function errorDetail(data: unknown): string | null {
  if (!data || typeof data !== "object") return null;
  if ("detail" in data && typeof data.detail === "string") return data.detail;
  for (const value of Object.values(data)) {
    if (Array.isArray(value) && typeof value[0] === "string") return value[0];
  }
  return null;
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
    const detail = errorDetail(data) ?? "Não foi possível concluir a operação.";
    const errors =
      data && typeof data === "object" && "errors" in data && Array.isArray(data.errors)
        ? data.errors.filter((e): e is string => typeof e === "string")
        : [];
    throw new ApiError(response.status, detail, errors);
  }
  return data as T;
}
