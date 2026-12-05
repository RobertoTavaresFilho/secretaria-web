import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const rules = {
  total_capacity: 40, max_reservations_per_slot: 8, slot_interval_minutes: 30,
  booking_window_minutes: 60, late_tolerance_minutes: 15,
};
const version = { number: 2, published_at: "2026-12-01T12:00:00Z", published_by: "Ana Admin" };
const emptyChanges = { added: 0, changed: 0, removed: 0 };
const published = { published: rules, version, has_draft: false };
const draftBody = { content: rules, changes: { added: 0, changed: 1, removed: 0 }, warnings: [] };

describe("Regras de reserva", () => {
  it("shows published values and an Editar button to the admin", async () => {
    mockApi({ "GET /api/auth/me/": { body: adminUser }, "GET /api/config/reservation-rules/": { body: published } });
    renderApp("/regras-de-reserva");

    expect(await screen.findByText("Capacidade total (pessoas)")).toBeInTheDocument();
    expect(screen.getByText("40")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar" })).toBeInTheDocument();
  });

  it("starts a draft with POST draft/", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: published },
      ...csrfRoute,
      "POST /api/config/reservation-rules/draft/": { status: 201, body: { ...draftBody, changes: emptyChanges } },
    });
    renderApp("/regras-de-reserva");

    await userEvent.setup().click(await screen.findByRole("button", { name: "Editar" }));

    expect(await screen.findByLabelText("Capacidade total (pessoas)")).toHaveValue(40);
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/config/reservation-rules/draft/")).toBe(true);
  });

  it("saves the five fields as numbers with PUT", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: { ...published, has_draft: true } },
      "GET /api/config/reservation-rules/draft/": { body: draftBody },
      ...csrfRoute,
      "PUT /api/config/reservation-rules/draft/": { body: draftBody },
    });
    renderApp("/regras-de-reserva");
    const user = userEvent.setup();

    const capacity = await screen.findByLabelText("Capacidade total (pessoas)");
    await user.clear(capacity);
    await user.type(capacity, "55");
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByText("Rascunho salvo.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.body).toEqual({ ...rules, total_capacity: 55 });
  });

  it("shows publish errors from a 400", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: { ...published, has_draft: true } },
      "GET /api/config/reservation-rules/draft/": { body: draftBody },
      ...csrfRoute,
      "POST /api/config/reservation-rules/publish/": {
        status: 400,
        body: { detail: "Corrija os itens abaixo antes de publicar.", errors: ["Preencha capacidade total."] },
      },
    });
    renderApp("/regras-de-reserva");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Publicar" }));
    await user.click(screen.getByRole("button", { name: "Confirmar publicação" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Preencha capacidade total.");
  });

  it("reloads and confirms after a successful publish", async () => {
    let published_ = false;
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": () => ({ body: { ...published, has_draft: !published_ } }),
      "GET /api/config/reservation-rules/draft/": { body: draftBody },
      ...csrfRoute,
      "POST /api/config/reservation-rules/publish/": () => {
        published_ = true;
        return { body: { number: 3 } };
      },
    });
    renderApp("/regras-de-reserva");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Publicar" }));
    await user.click(screen.getByRole("button", { name: "Confirmar publicação" }));

    expect(await screen.findByText("Regras de reserva publicadas.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar" })).toBeInTheDocument();
  });

  it("keeps the publish success when the reload afterwards fails", async () => {
    let publishedNow = false;
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": () =>
        publishedNow ? { status: 500, body: {} } : { body: { ...published, has_draft: true } },
      "GET /api/config/reservation-rules/draft/": { body: draftBody },
      ...csrfRoute,
      "POST /api/config/reservation-rules/publish/": () => {
        publishedNow = true;
        return { body: { number: 3 } };
      },
    });
    renderApp("/regras-de-reserva");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Publicar" }));
    await user.click(screen.getByRole("button", { name: "Confirmar publicação" }));

    expect(await screen.findByText("Regras de reserva publicadas.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Não foi possível carregar a configuração.");
    expect(screen.getByRole("heading", { name: "Regras de reserva" })).toBeInTheDocument();
  });

  it("blocks Publicar while the form has unsaved edits", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: { ...published, has_draft: true } },
      "GET /api/config/reservation-rules/draft/": { body: draftBody },
    });
    renderApp("/regras-de-reserva");

    const capacity = await screen.findByLabelText("Capacidade total (pessoas)");
    expect(screen.getByRole("button", { name: "Publicar" })).toBeEnabled();
    await userEvent.setup().type(capacity, "1");

    expect(screen.getByRole("button", { name: "Publicar" })).toBeDisabled();
    expect(screen.getByText("Salve o rascunho antes de publicar.")).toBeInTheDocument();
  });

  it("shows draft warnings", async () => {
    const warning = "A janela após a abertura (90 min) é maior que o período de funcionamento mais curto (60 min).";
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: { ...published, has_draft: true } },
      "GET /api/config/reservation-rules/draft/": { body: { ...draftBody, warnings: [warning] } },
    });
    renderApp("/regras-de-reserva");

    expect(await screen.findByText(warning)).toBeInTheDocument();
  });

  it("lets the admin open the version history", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: published },
      "GET /api/config/reservation-rules/versions/": { body: [{ ...version, status: "published" }] },
    });
    renderApp("/regras-de-reserva");

    await userEvent.setup().click(await screen.findByRole("button", { name: "Histórico" }));

    expect(await screen.findByText(/Versão 2 — .* — Ana Admin/)).toBeInTheDocument();
  });

  it("gives the manager the published version only", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/config/reservation-rules/": { body: { ...published, has_draft: true } },
    });
    renderApp("/regras-de-reserva");

    expect(await screen.findByText("Capacidade total (pessoas)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Editar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Histórico" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/draft/"))).toBe(false);
  });

  it("opens an old version read-only from the history", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: published },
      "GET /api/config/reservation-rules/versions/": {
        body: [{ ...version, status: "published" }, { ...version, number: 1, status: "archived" }],
      },
      "GET /api/config/reservation-rules/versions/1/": {
        body: { ...version, number: 1, content: { ...rules, total_capacity: 25 } },
      },
    });
    renderApp("/regras-de-reserva");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Histórico" }));
    await user.click(await screen.findByRole("button", { name: /Versão 1 —/ }));

    const old = await screen.findByRole("region", { name: "Versão 1 (somente leitura)" });
    expect(within(old).getByText("25")).toBeInTheDocument();
    expect(within(old).queryByRole("spinbutton")).not.toBeInTheDocument();
    await user.click(within(old).getByRole("button", { name: "Fechar" }));
    expect(screen.queryByRole("region", { name: "Versão 1 (somente leitura)" })).not.toBeInTheDocument();
  });

  it("shows an error when an old version cannot be loaded", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/reservation-rules/": { body: published },
      "GET /api/config/reservation-rules/versions/": { body: [{ ...version, status: "published" }] },
      "GET /api/config/reservation-rules/versions/2/": { status: 500, body: { detail: "erro" } },
    });
    renderApp("/regras-de-reserva");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Histórico" }));
    await user.click(await screen.findByRole("button", { name: /Versão 2 —/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível carregar a versão.");
  });
});
