import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, csrfRoute, mockApi, renderApp } from "../../test-utils";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const times = {
  times: [
    { time: "12:00", reservations: 1, limit: null, shift_people: 2, capacity: null },
    { time: "12:15", reservations: 2, limit: 3, shift_people: 6, capacity: 20 },
  ],
};

const created = {
  id: 9, date: "2026-12-10", time: "12:15", customer_name: "Maria", contact_phone: "11999990000",
  contact_phone_masked: "(11) *****-0000", party_size: 4, notes: "", status: "confirmed",
  status_label: "Confirmada", source: "panel", forced: false, forced_reasons: [],
  large_group_alert: false, large_group_seen: false, pending_overdue: false, past_pending: false,
  events: [], can: { edit: true, approve: false, decline: false, cancel: true, complete: false, force: false, seen: false },
  warning: "Já existe uma reserva com este telefone nesta data.",
};

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Nome"), "Maria");
  await user.type(screen.getByLabelText("Telefone de contato"), "11999990000");
  await user.type(screen.getByLabelText("Data"), "2026-12-10");
  await screen.findByRole("option", { name: "12:15 (2 de 3 reservas)" });
  await user.selectOptions(screen.getByLabelText("Horário"), "12:15");
  await user.clear(screen.getByLabelText("Pessoas"));
  await user.type(screen.getByLabelText("Pessoas"), "4");
}

function violation409(codes: string[], forceable: boolean) {
  return {
    status: 409,
    body: {
      detail: "A reserva não cabe nas regras.", forceable,
      violations: codes.map((code) => ({ code, message: `Mensagem ${code}` })),
    },
  };
}

describe("Formulário de reserva", () => {
  it("form lists allowed times for date", async () => {
    const paths: string[] = [];
    mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/times/": (_i, url) => { paths.push(url.search); return { body: times }; },
    });
    const user = userEvent.setup();
    renderApp("/reservas/nova");
    await user.type(await screen.findByLabelText("Data"), "2026-12-10");
    expect(await screen.findByRole("option", { name: "12:15 (2 de 3 reservas)" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "12:00" })).toBeInTheDocument();
    expect(paths).toContain("?date=2026-12-10");
    expect(screen.getByLabelText("Observação")).toBeInTheDocument();
  });

  it("pending offered for over_capacity alone", async () => {
    const calls = mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/times/": { body: times },
      "POST /api/reservations/": (() => {
        let n = 0;
        return () => { n += 1; return n === 1 ? violation409(["over_capacity"], false) : { status: 201, body: created }; };
      })(),
      "GET /api/reservations/9/": { body: created },
    });
    const user = userEvent.setup();
    renderApp("/reservas/nova");
    await screen.findByLabelText("Nome");
    await fill(user);
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await user.click(await screen.findByRole("button", { name: "Registrar como pedido pendente" }));
    expect(await screen.findByRole("heading", { name: /Maria/ })).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")[1].body).toMatchObject({ to_pending: true });
  });

  it("shows a message when the date has no times", async () => {
    mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/times/": { body: { times: [] } },
    });
    const user = userEvent.setup();
    renderApp("/reservas/nova");
    await user.type(await screen.findByLabelText("Data"), "2026-12-10");
    expect(await screen.findByText("Não há horários de reserva nesta data.")).toBeInTheDocument();
  });

  it("create success navigates to detail", async () => {
    const calls = mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: attendantUser },
      "GET /api/reservations/times/": { body: times },
      "POST /api/reservations/": { status: 201, body: created },
      "GET /api/reservations/9/": { body: { ...created, warning: undefined } },
    });
    const user = userEvent.setup();
    renderApp("/reservas/nova");
    await fill(await (async () => { await screen.findByLabelText("Nome"); return user; })());
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByRole("heading", { name: /Maria/ })).toBeInTheDocument();
    expect(screen.getByText("Já existe uma reserva com este telefone nesta data.")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/api/reservations/")!;
    expect(post.body).toMatchObject({
      customer_name: "Maria", contact_phone: "11999990000", date: "2026-12-10", time: "12:15", party_size: 4,
    });
  });

  it("violations shown and force button only when forceable", async () => {
    let n = 0;
    const calls = mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/times/": { body: times },
      "POST /api/reservations/": () => {
        n += 1;
        if (n === 1) return violation409(["over_capacity"], true);
        if (n === 2) return violation409(["closed"], false);
        return { status: 201, body: created };
      },
      "GET /api/reservations/9/": { body: created },
    });
    const user = userEvent.setup();
    renderApp("/reservas/nova");
    await screen.findByLabelText("Nome");
    await fill(user);
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Mensagem over_capacity");
    await user.click(screen.getByRole("button", { name: "Confirmar mesmo assim" }));
    expect(await screen.findByText("Mensagem closed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirmar mesmo assim" })).not.toBeInTheDocument();
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts[1].body).toMatchObject({ force: true });
  });

  it("to_pending offered only for slot_full, over_capacity or large_group", async () => {
    let n = 0;
    const calls = mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/times/": { body: times },
      "POST /api/reservations/": () => {
        n += 1;
        if (n === 1) return violation409(["slot_full", "large_group"], false);
        if (n === 2) return violation409(["slot_full", "too_soon"], false);
        return { status: 201, body: created };
      },
      "GET /api/reservations/9/": { body: created },
    });
    const user = userEvent.setup();
    renderApp("/reservas/nova");
    await screen.findByLabelText("Nome");
    await fill(user);
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await user.click(await screen.findByRole("button", { name: "Registrar como pedido pendente" }));
    expect(await screen.findByText("Mensagem too_soon")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar como pedido pendente" })).not.toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")[1].body).toMatchObject({ to_pending: true });
  });

  it("edit prefills, patches and uses pending wording", async () => {
    let n = 0;
    const calls = mockApi({
      ...csrfRoute, "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/times/": { body: times },
      "GET /api/reservations/9/": { body: { ...created, warning: undefined } },
      "PATCH /api/reservations/9/": () => {
        n += 1;
        return n === 1 ? violation409(["slot_full"], false) : { body: created };
      },
    });
    const user = userEvent.setup();
    renderApp("/reservas/9/alterar");
    await waitFor(() => expect(screen.getByLabelText("Nome")).toHaveValue("Maria"));
    expect(screen.getByLabelText("Telefone de contato")).toHaveValue("11999990000");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText("A reserva deixa de ocupar vaga até alguém aprovar.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Transformar em pedido pendente" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(2));
    expect(calls.filter((c) => c.method === "PATCH")[1].body).toMatchObject({ to_pending: true });
  });
});
