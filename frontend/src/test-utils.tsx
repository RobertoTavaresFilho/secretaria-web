import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { AppRoutes } from "./App";
import { AuthProvider } from "./auth/AuthProvider";
import { resetCsrfToken } from "./api/client";

export type MockResponse = { status?: number; body?: unknown };
export type Handler = (init: RequestInit, url: URL) => MockResponse;

export interface FetchCall {
  method: string;
  path: string;
  init: RequestInit;
  body: unknown;
}

/** Replaces global fetch with a table of "METHOD /path" handlers and records calls. */
export function mockApi(routes: Record<string, MockResponse | Handler>) {
  const calls: FetchCall[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://localhost");
    const method = (init.method ?? "GET").toUpperCase();
    const key = `${method} ${url.pathname}`;
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path: url.pathname, init, body });
    const route = routes[key];
    if (!route) {
      return new Response(JSON.stringify({ detail: `unmocked ${key}` }), { status: 599 });
    }
    const result = typeof route === "function" ? route(init, url) : route;
    return new Response(result.body === undefined ? null : JSON.stringify(result.body), {
      status: result.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

export const csrfRoute = { "GET /api/auth/csrf/": { body: { csrfToken: "csrf-123" } } };

export const adminUser = {
  id: 1, email: "admin@example.com", name: "Ana Admin", tenantId: 7, role: "admin",
};
export const managerUser = {
  id: 2, email: "manager@example.com", name: "Gabi Gerente", tenantId: 7, role: "manager",
};

export const attendantUser = {
  id: 3, email: "att@example.com", name: "Téo Atendente", tenantId: 7, role: "attendant",
};

export function renderApp(path = "/") {
  resetCsrfToken();
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}
