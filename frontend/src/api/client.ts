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

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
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

type Method = "GET" | "POST" | "PATCH";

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
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data && typeof data.detail === "string"
        ? data.detail
        : "Não foi possível concluir a operação.";
    throw new ApiError(response.status, detail);
  }
  return data as T;
}
