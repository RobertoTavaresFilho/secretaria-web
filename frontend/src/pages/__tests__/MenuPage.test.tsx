import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const catKey = "11111111-1111-4111-8111-111111111111";
const itemKey = "22222222-2222-4222-8222-222222222222";
const version = { number: 1, published_at: "2026-12-01T12:00:00Z", published_by: "Ana Admin" };
const emptyChanges = { added: 0, changed: 0, removed: 0 };

function menu(price: number | null, extra: Record<string, unknown> = {}) {
  return {
    categories: [{
      key: catKey, name: "Pratos", position: 0,
      items: [{ key: itemKey, name: "Picanha", description: "Corte nobre", price_cents: price, position: 0, ...extra }],
    }],
  };
}

describe("Cardápio", () => {
  it("sends the typed price 9,00 as 900 cents with explicit positions", async () => {
    const draft = { content: menu(null), changes: emptyChanges, warnings: [] };
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: true } },
      "GET /api/config/menu/draft/": { body: draft },
      "PUT /api/config/menu/draft/": { body: draft },
      ...csrfRoute,
    });
    renderApp("/cardapio");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Preço (R$)"), "9,00");
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByText("Rascunho salvo.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({
      categories: [{
        key: catKey, name: "Pratos", position: 0,
        items: [{ key: itemKey, name: "Picanha", description: "Corte nobre", price_cents: 900, position: 0 }],
      }],
    });
  });

  it("blocks saving an invalid price and shows an error", async () => {
    const draft = { content: menu(null), changes: emptyChanges, warnings: [] };
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: true } },
      "GET /api/config/menu/draft/": { body: draft },
    });
    renderApp("/cardapio");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Preço (R$)"), "abc");
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Preço inválido");
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("shows Incluído no rodízio for an item without price", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null, { available: true }), version, has_draft: false } },
    });
    renderApp("/cardapio");

    expect(await screen.findByText("Incluído no rodízio")).toBeInTheDocument();
  });

  it("marks an item as sold out today without publishing", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(1500, { available: true }), version, has_draft: false } },
      [`POST /api/config/menu/items/${itemKey}/availability/`]: { body: { item_key: itemKey, available: false } },
      ...csrfRoute,
    });
    renderApp("/cardapio");

    const toggle = await screen.findByLabelText("Acabou hoje");
    expect(toggle).not.toBeChecked();
    await userEvent.setup().click(toggle);

    expect(await screen.findByLabelText("Acabou hoje")).toBeChecked();
    const post = calls.find((c) => c.path.endsWith("/availability/"))!;
    expect(post.body).toEqual({ available: false });
    expect(calls.some((c) => c.path.endsWith("/publish/"))).toBe(false);
  });

  it("gives the manager a read-only menu without the switch", async () => {
    mockApi({
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/config/menu/": { body: { published: menu(1500, { available: true }), version, has_draft: true } },
    });
    renderApp("/cardapio");

    expect(await screen.findByText("Picanha")).toBeInTheDocument();
    expect(screen.getByText("R$ 15,00")).toBeInTheDocument();
    expect(screen.queryByLabelText("Acabou hoje")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Editar" })).not.toBeInTheDocument();
  });

  it("blocks Publicar while the form has unsaved edits", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: true } },
      "GET /api/config/menu/draft/": { body: { content: menu(null), changes: emptyChanges, warnings: [] } },
    });
    renderApp("/cardapio");

    const name = await screen.findByLabelText("Nome do item");
    expect(screen.getByRole("button", { name: "Publicar" })).toBeEnabled();
    await userEvent.setup().type(name, "s");

    expect(screen.getByRole("button", { name: "Publicar" })).toBeDisabled();
  });
});
