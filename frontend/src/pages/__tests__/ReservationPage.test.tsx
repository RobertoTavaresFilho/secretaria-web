import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, mockApi, renderApp } from "../../test-utils";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const can = { edit: true, approve: true, decline: true, cancel: true, complete: true, force: true, seen: true };

function detail(extra: Record<string, unknown> = {}) {
  return {
    id: 5, date: "2026-12-10", time: "19:30", customer_name: "Maria", contact_phone: "11999990000",
    contact_phone_masked: "(11) *****-0000", party_size: 9, notes: "Janela", status: "pending",
    status_label: "Pendente de aprovação", source: "panel", forced: false, forced_reasons: [],
    large_group_alert: true, large_group_seen: false, pending_overdue: false, past_pending: false,
    can,
    events: [
      { kind: "created", actor_name: null, from_status: null, to_status: "pending", changes: {}, created_at: "2026-12-05T12:00:00Z" },
      {
        kind: "updated", actor_name: "Ana Admin", from_status: "pending", to_status: "pending",
        changes: { date: ["2026-12-10", "2026-12-11"], time: ["19:00", "19:30"], party_size: [8, 9] },
        created_at: "2026-12-05T13:00:00Z",
      },
    ],
    ...extra,
  };
}

function setup(body: unknown, routes: Record<string, never | object> = {}) {
  return mockApi({
    ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
    "GET /api/reservations/5/": { body },
    ...routes,
  });
}

describe("Reserva aberta", () => {
  it("detail shows history with changes and system author", async () => {
    setup(detail());
    renderApp("/reservas/5");
    expect(await screen.findByRole("heading", { name: /Maria/ })).toBeInTheDocument();
    expect(screen.getByText("11999990000")).toBeInTheDocument();
    expect(screen.getByText("Janela")).toBeInTheDocument();
    expect(screen.getByText("Grupo grande")).toBeInTheDocument();
    const items = screen.getAllByRole("listitem").filter((li) => li.closest("[aria-label='Histórico']"));
    expect(items).toHaveLength(2);
    expect(within(items[0]).getByText(/Reserva criada/)).toBeInTheDocument();
    expect(within(items[0]).getByText(/Sistema/)).toBeInTheDocument();
    expect(within(items[1]).getByText(/Reserva alterada/)).toBeInTheDocument();
    expect(within(items[1]).getByText(/Ana Admin/)).toBeInTheDocument();
    expect(within(items[1]).getByText("Data: 10/12 → 11/12")).toBeInTheDocument();
    expect(within(items[1]).getByText("Horário: 19:00 → 19:30")).toBeInTheDocument();
    expect(within(items[1]).getByText("Pessoas: 8 → 9")).toBeInTheDocument();
  });

  it("buttons follow can flags", async () => {
    setup(detail({ can: { ...can, approve: false, decline: false, complete: false, seen: false } }));
    renderApp("/reservas/5");
    await screen.findByRole("heading", { name: /Maria/ });
    expect(screen.getByRole("link", { name: "Alterar" })).toHaveAttribute("href", "/reservas/5/alterar");
    expect(screen.getByRole("button", { name: "Cancelar reserva" })).toBeInTheDocument();
    for (const name of ["Aprovar", "Recusar", "Marcar como concluída", "Visto"]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
  });

  it("cancel asks confirmation", async () => {
    const calls = setup(detail(), {
      "POST /api/reservations/5/cancel/": { body: detail({ status: "cancelled", status_label: "Cancelada" }) },
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const user = userEvent.setup();
    renderApp("/reservas/5");
    await user.click(await screen.findByRole("button", { name: "Cancelar reserva" }));
    expect(confirm).toHaveBeenCalledWith("Cancelar a reserva de Maria em 10/12/2026 às 19:30?");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Cancelar reserva" }));
    expect(await screen.findAllByText("Cancelada")).not.toHaveLength(0);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("approve conflict shows violations", async () => {
    let n = 0;
    const calls = setup(detail(), {
      "POST /api/reservations/5/approve/": () => {
        n += 1;
        return n === 1
          ? {
            status: 409,
            body: {
              detail: "Não foi possível aprovar.", forceable: true,
              violations: [{ code: "slot_full", message: "O horário 19:30 já tem o máximo de 3 reservas." }],
            },
          }
          : { body: detail({ status: "confirmed", status_label: "Confirmada" }) };
      },
    });
    const user = userEvent.setup();
    renderApp("/reservas/5");
    await user.click(await screen.findByRole("button", { name: "Aprovar" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("O horário 19:30 já tem o máximo de 3 reservas.");
    await user.click(screen.getByRole("button", { name: "Confirmar mesmo assim" }));
    expect(await screen.findAllByText("Confirmada")).not.toHaveLength(0);
    expect(calls.filter((c) => c.method === "POST")[1].body).toEqual({ force: true });
  });

  it("force re-runs the action that produced the conflict", async () => {
    let n = 0;
    const calls = setup(detail(), {
      "POST /api/reservations/5/complete/": () => {
        n += 1;
        return n === 1
          ? {
            status: 409,
            body: {
              detail: "Conflito.", forceable: true,
              violations: [{ code: "slot_full", message: "Horário cheio." }],
            },
          }
          : { body: detail({ status: "completed", status_label: "Concluída" }) };
      },
    });
    const user = userEvent.setup();
    renderApp("/reservas/5");
    await user.click(await screen.findByRole("button", { name: "Marcar como concluída" }));
    await user.click(await screen.findByRole("button", { name: "Confirmar mesmo assim" }));
    await screen.findAllByText("Concluída");
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts.map((c) => c.path)).toEqual([
      "/api/reservations/5/complete/", "/api/reservations/5/complete/"]);
    expect(posts[1].body).toEqual({ force: true });
  });

  it("403 shows detail in alert", async () => {
    setup(detail(), {
      "POST /api/reservations/5/complete/": { status: 403, body: { detail: "Sem permissão." } },
    });
    const user = userEvent.setup();
    renderApp("/reservas/5");
    await user.click(await screen.findByRole("button", { name: "Marcar como concluída" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sem permissão.");
  });
});
