import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { csrfRoute, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const anonymous = { "GET /api/auth/me/": { status: 403, body: {} } };

async function fillPasswords(first: string, second: string) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Nova senha"), first);
  await user.type(screen.getByLabelText("Confirme a senha"), second);
  return user;
}

describe("Aceitar convite e redefinir senha", () => {
  it("creates the password using the invitation token from the link", async () => {
    const calls = mockApi({
      ...anonymous, ...csrfRoute,
      "POST /api/auth/invitations/accept/": { body: { status: "accepted" } },
    });
    renderApp("/aceitar-convite?token=tok-abc");

    const user = await fillPasswords("A-safe-password-123", "A-safe-password-123");
    await user.click(screen.getByRole("button", { name: "Criar senha" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Senha criada");
    expect(calls.find((c) => c.path === "/api/auth/invitations/accept/")!.body)
      .toEqual({ token: "tok-abc", password: "A-safe-password-123" });
  });

  it("rejects mismatched passwords without calling the API", async () => {
    const calls = mockApi(anonymous);
    renderApp("/aceitar-convite?token=tok-abc");

    const user = await fillPasswords("A-safe-password-123", "Another-password-123");
    await user.click(screen.getByRole("button", { name: "Criar senha" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("As senhas não conferem.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("shows an error for an invalid or expired invitation", async () => {
    mockApi({
      ...anonymous, ...csrfRoute,
      "POST /api/auth/invitations/accept/": {
        status: 400, body: { detail: "Convite inválido ou expirado." },
      },
    });
    renderApp("/aceitar-convite?token=old");

    const user = await fillPasswords("A-safe-password-123", "A-safe-password-123");
    await user.click(screen.getByRole("button", { name: "Criar senha" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Convite inválido ou expirado.");
  });

  it("requests a password reset with a neutral confirmation", async () => {
    mockApi({
      ...anonymous, ...csrfRoute,
      "POST /api/auth/password-reset/": {
        body: { detail: "Se a conta existir, enviaremos as instruções por e-mail." },
      },
    });
    renderApp("/redefinir-senha");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("E-mail"), "someone@example.com");
    await user.click(screen.getByRole("button", { name: "Enviar instruções" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Se a conta existir");
  });

  it("confirms a password reset using uid and token from the link", async () => {
    const calls = mockApi({
      ...anonymous, ...csrfRoute,
      "POST /api/auth/password-reset/confirm/": { body: { status: "password_updated" } },
    });
    renderApp("/redefinir-senha/confirmar/MQ/tok-1");

    const user = await fillPasswords("A-safe-password-123", "A-safe-password-123");
    await user.click(screen.getByRole("button", { name: "Redefinir senha" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Senha redefinida");
    expect(calls.find((c) => c.path === "/api/auth/password-reset/confirm/")!.body)
      .toEqual({ uid: "MQ", token: "tok-1", password: "A-safe-password-123" });
  });
});
