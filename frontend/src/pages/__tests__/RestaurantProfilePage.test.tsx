import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const profile = {
  name: "Cantina Bella", phone: "11999990000", address: "Rua A, 1", cnpj: "", timezone: "America/Sao_Paulo",
  profile_complete: false,
};

describe("Restaurante", () => {
  it("sends a PATCH with only the changed fields", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/restaurant/": { body: profile },
      ...csrfRoute,
      "PATCH /api/restaurant/": { body: { ...profile, phone: "11888887777" } },
    });
    renderApp("/restaurante");
    const user = userEvent.setup();

    const phone = await screen.findByLabelText("Telefone");
    await user.clear(phone);
    await user.type(phone, "11888887777");
    await user.click(screen.getByRole("button", { name: "Salvar" }));

    expect(await screen.findByText("Dados do restaurante salvos.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ phone: "11888887777" });
  });

  it("shows the API message when the CNPJ is rejected", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/restaurant/": { body: profile },
      ...csrfRoute,
      "PATCH /api/restaurant/": { status: 400, body: { cnpj: ["CNPJ inválido."] } },
    });
    renderApp("/restaurante");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("CNPJ"), "123");
    await user.click(screen.getByRole("button", { name: "Salvar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("CNPJ inválido.");
  });

  it("shows disabled fields and no save button to the manager", async () => {
    mockApi({ "GET /api/auth/me/": { body: managerUser }, "GET /api/restaurant/": { body: profile } });
    renderApp("/restaurante");

    expect(await screen.findByLabelText("Nome do restaurante")).toBeDisabled();
    expect(screen.getByLabelText("CNPJ")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Salvar" })).not.toBeInTheDocument();
  });
});
