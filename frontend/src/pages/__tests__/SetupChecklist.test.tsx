import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const status = {
  profile_complete: true,
  areas: {
    hours: { published: true, has_draft: false },
    "reservation-rules": { published: false, has_draft: true },
    menu: { published: false, has_draft: false },
    knowledge: { published: true, has_draft: true },
  },
  reservations_enabled: false,
};

describe("Checklist de primeiros passos", () => {
  it("shows done, draft and pending items with links for the admin", async () => {
    mockApi({ "GET /api/auth/me/": { body: adminUser }, "GET /api/config/status/": { body: status } });
    renderApp("/");

    const checklist = await screen.findByRole("region", { name: "Primeiros passos" });
    const item = async (name: string) => within(checklist).getByRole("link", { name }).closest("li")!;
    expect(await item("Dados do restaurante")).toHaveTextContent("Concluído");
    expect(await item("Horários")).toHaveTextContent("Concluído");
    expect(await item("Regras de reserva")).toHaveTextContent("Rascunho não publicado");
    expect(await item("Cardápio")).toHaveTextContent("Pendente");
    expect(await item("Base de conhecimento")).toHaveTextContent("Concluído");
    expect(within(checklist).getByRole("link", { name: "Regras de reserva" })).toHaveAttribute("href", "/regras-de-reserva");
  });

  it("marks the profile as pending when incomplete", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/status/": { body: { ...status, profile_complete: false } },
    });
    renderApp("/");

    const checklist = await screen.findByRole("region", { name: "Primeiros passos" });
    expect(within(checklist).getByRole("link", { name: "Dados do restaurante" }).closest("li")).toHaveTextContent("Pendente");
  });

  it("is not requested for managers or attendants", async () => {
    for (const body of [managerUser, attendantUser]) {
      const calls = mockApi({ "GET /api/auth/me/": { body } });
      const { unmount } = renderApp("/");
      await screen.findByText(/Perfil:/);
      expect(screen.queryByText("Primeiros passos")).not.toBeInTheDocument();
      expect(calls.some((c) => c.path === "/api/config/status/")).toBe(false);
      unmount();
    }
  });
});
