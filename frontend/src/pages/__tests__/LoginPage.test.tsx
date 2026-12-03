import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const anonymous = { "GET /api/auth/me/": { status: 403, body: { detail: "x" } } };

describe("Login", () => {
  it("redirects an anonymous visitor from a protected page to the login form", async () => {
    mockApi(anonymous);
    renderApp("/");

    expect(await screen.findByRole("heading", { name: "Entrar" })).toBeInTheDocument();
    expect(screen.getByLabelText("E-mail")).toBeInTheDocument();
    expect(screen.getByLabelText("Senha")).toBeInTheDocument();
  });

  it("logs in with CSRF and same-origin credentials, then shows the signed-in area", async () => {
    const calls = mockApi({
      ...anonymous,
      ...csrfRoute,
      "POST /api/auth/login/": { body: adminUser },
    });
    renderApp("/login");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("E-mail"), "admin@example.com");
    await user.type(screen.getByLabelText("Senha"), "Initial-password-123");
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByText(/Ana Admin/)).toBeInTheDocument();
    const login = calls.find((c) => c.path === "/api/auth/login/")!;
    expect(login.body).toEqual({ email: "admin@example.com", password: "Initial-password-123" });
    expect(login.init.credentials).toBe("same-origin");
    expect(new Headers(login.init.headers).get("X-CSRFToken")).toBe("csrf-123");
  });

  it("shows a generic error when credentials are rejected", async () => {
    mockApi({
      ...anonymous,
      ...csrfRoute,
      "POST /api/auth/login/": { status: 400, body: { detail: "E-mail ou senha inválidos." } },
    });
    renderApp("/login");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("E-mail"), "x@example.com");
    await user.type(screen.getByLabelText("Senha"), "wrong-password");
    await user.click(screen.getByRole("button", { name: "Entrar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("E-mail ou senha inválidos.");
    expect(screen.getByRole("heading", { name: "Entrar" })).toBeInTheDocument();
  });

  it("logs out and returns to the login form", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      ...csrfRoute,
      "POST /api/auth/logout/": { body: { status: "logged_out" } },
    });
    renderApp("/");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Sair" }));

    expect(await screen.findByRole("heading", { name: "Entrar" })).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.path === "/api/auth/logout/")).toBe(true));
  });
});
