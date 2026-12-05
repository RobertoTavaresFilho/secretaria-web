import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const catKey = "11111111-1111-4111-8111-111111111111";
const itemKey = "22222222-2222-4222-8222-222222222222";
const version = { number: 1, published_at: "2026-12-01T12:00:00Z", published_by: "Ana Admin" };
const emptyChanges = { added: 0, changed: 0, removed: 0 };

function menu(price: number | null) {
  return {
    categories: [{
      key: catKey, name: "Pratos", position: 0,
      items: [{ key: itemKey, name: "Picanha", description: "Corte nobre", price_cents: price, position: 0 }],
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

  it.each(["0", "0,00"])("rejects the price %s as invalid without saving", async (price) => {
    const draft = { content: menu(null), changes: emptyChanges, warnings: [] };
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: true } },
      "GET /api/config/menu/draft/": { body: draft },
    });
    renderApp("/cardapio");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Preço (R$)"), price);
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Preço inválido");
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("blocks saving blank item and category names with a message", async () => {
    const draft = { content: menu(null), changes: emptyChanges, warnings: [] };
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: true } },
      "GET /api/config/menu/draft/": { body: draft },
    });
    renderApp("/cardapio");
    const user = userEvent.setup();

    await user.clear(await screen.findByLabelText("Nome do item"));
    await user.clear(screen.getByLabelText("Nome da categoria"));
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Informe o nome de todas as categorias.");
    expect(alert).toHaveTextContent("Informe o nome de todos os itens.");
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("shows a nested item error returned by the server (real DRF shape)", async () => {
    const draft = { content: menu(null), changes: emptyChanges, warnings: [] };
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: true } },
      "GET /api/config/menu/draft/": { body: draft },
      "PUT /api/config/menu/draft/": {
        status: 400,
        body: { categories: { "0": { items: { "0": { name: ["Certifique-se de que este campo não tenha mais de 160 caracteres."] } } } } },
      },
      ...csrfRoute,
    });
    renderApp("/cardapio");
    const user = userEvent.setup();

    await screen.findByLabelText("Nome do item");
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("não tenha mais de 160 caracteres");
  });

  it("shows Incluído no rodízio for an item without price", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version, has_draft: false } },
    });
    renderApp("/cardapio");

    expect(await screen.findByText("Incluído no rodízio")).toBeInTheDocument();
    expect(screen.queryByText(/Acabou hoje/)).not.toBeInTheDocument();
  });

  it("gives the manager a read-only menu", async () => {
    mockApi({
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/config/menu/": { body: { published: menu(1500), version, has_draft: true } },
    });
    renderApp("/cardapio");

    expect(await screen.findByText("Picanha")).toBeInTheDocument();
    expect(screen.getByText("R$ 15,00")).toBeInTheDocument();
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

  it("opens an old menu version read-only from the history", async () => {
    const old = { categories: [{ key: catKey, name: "Pratos", position: 0, items: [
      { key: itemKey, name: "Feijoada", description: "", price_cents: 4500, position: 0 }] }] };
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/menu/": { body: { published: menu(null), version: { ...version, number: 2 }, has_draft: false } },
      "GET /api/config/menu/versions/": { body: [{ ...version, status: "archived" }] },
      "GET /api/config/menu/versions/1/": { body: { ...version, content: old } },
    });
    renderApp("/cardapio");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Histórico" }));
    await user.click(await screen.findByRole("button", { name: /Versão 1 —/ }));

    const region = await screen.findByRole("region", { name: "Versão 1 (somente leitura)" });
    expect(within(region).getByText("Feijoada")).toBeInTheDocument();
    expect(within(region).getByText("R$ 45,00")).toBeInTheDocument();
    expect(within(region).queryByRole("textbox")).not.toBeInTheDocument();
  });
});
