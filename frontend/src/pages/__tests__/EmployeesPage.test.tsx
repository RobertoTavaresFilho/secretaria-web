import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const employees = [
  { id: 1, email: "admin@example.com", name: "Ana Admin", role: "admin", is_active: true },
  { id: 3, email: "att@example.com", name: "Téo Atendente", role: "attendant", is_active: true },
];

describe("Funcionários", () => {
  it("lists employees of the tenant for an administrator", async () => {
    mockApi({ "GET /api/auth/me/": { body: adminUser }, "GET /api/employees/": { body: employees } });
    renderApp("/funcionarios");

    const table = await screen.findByRole("table", { name: "Funcionários" });
    expect(within(table).getByText("att@example.com")).toBeInTheDocument();
    expect(within(table).getByText("Atendente")).toBeInTheDocument();
  });

  it("sends an invitation with email and role", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/employees/": { body: employees },
      ...csrfRoute,
      "POST /api/auth/invitations/": { status: 201, body: { status: "sent" } },
    });
    renderApp("/funcionarios");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("E-mail do funcionário"), "novo@example.com");
    await user.selectOptions(screen.getByLabelText("Perfil"), "manager");
    await user.click(screen.getByRole("button", { name: "Enviar convite" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Convite enviado para novo@example.com");
    const invite = calls.find((c) => c.path === "/api/auth/invitations/")!;
    expect(invite.body).toEqual({ email: "novo@example.com", role: "manager" });
  });

  it("deactivates an employee", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/employees/": { body: employees },
      ...csrfRoute,
      "PATCH /api/employees/3/": { body: { ...employees[1], is_active: false } },
    });
    renderApp("/funcionarios");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Desativar att@example.com" }));

    expect(await screen.findByRole("button", { name: "Reativar att@example.com" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ is_active: false });
  });

  it("shows an error when the list cannot be loaded", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/employees/": { status: 500, body: { detail: "falha" } },
    });
    renderApp("/funcionarios");

    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível carregar os funcionários.");
  });

  it("hides and refuses employee administration for a manager", async () => {
    const calls = mockApi({ "GET /api/auth/me/": { body: managerUser } });
    renderApp("/funcionarios");

    expect(await screen.findByRole("heading", { name: "Acesso restrito" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Funcionários" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/employees/")).toBe(false);
  });
});
