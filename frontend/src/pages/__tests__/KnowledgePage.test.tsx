import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const sections = {
  location: "Rua A, 10", contact: "(11) 5555-0000", parking: "", payment_methods: "Pix e cartão",
  rodizio: "", additional_info: "",
};
const content = { sections, faqs: [] as unknown[] };
const version = { number: 1, published_at: "2026-12-01T12:00:00Z", published_by: "Ana Admin" };
const draftBody = { content, changes: { added: 0, changed: 0, removed: 0 }, warnings: [] };

describe("Base de conhecimento", () => {
  it("saves an edited section and a new FAQ together", async () => {
    const calls = mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/knowledge/": { body: { published: content, version, has_draft: true } },
      "GET /api/config/knowledge/draft/": { body: draftBody },
      "PUT /api/config/knowledge/draft/": { body: draftBody },
      ...csrfRoute,
    });
    renderApp("/base-de-conhecimento");
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Estacionamento"), "Valet gratuito");
    await user.click(screen.getByRole("button", { name: "Adicionar pergunta" }));
    await user.type(screen.getByLabelText("Pergunta"), "Aceitam pets?");
    await user.type(screen.getByLabelText("Resposta"), "Na área externa.");
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByText("Rascunho salvo.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({
      sections: { ...sections, parking: "Valet gratuito" },
      faqs: [{ key: null, question: "Aceitam pets?", answer: "Na área externa.", position: 0 }],
    });
  });

  it("lets the manager read without editing", async () => {
    mockApi({
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/config/knowledge/": {
        body: {
          published: { sections, faqs: [{ key: "k1", question: "Tem wifi?", answer: "Sim.", position: 0 }] },
          version, has_draft: true,
        },
      },
    });
    renderApp("/base-de-conhecimento");

    expect(await screen.findByText("Rua A, 10")).toBeInTheDocument();
    expect(screen.getByText("Tem wifi?")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Editar" })).not.toBeInTheDocument();
  });

  it("blocks the attendant with the restricted-access screen (same gate as the other areas)", async () => {
    mockApi({ "GET /api/auth/me/": { body: attendantUser } });
    renderApp("/base-de-conhecimento");

    expect(await screen.findByRole("heading", { name: "Acesso restrito" })).toBeInTheDocument();
  });

  it("blocks Publicar while the form has unsaved edits", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/knowledge/": { body: { published: content, version, has_draft: true } },
      "GET /api/config/knowledge/draft/": { body: draftBody },
    });
    renderApp("/base-de-conhecimento");

    const parking = await screen.findByLabelText("Estacionamento");
    await userEvent.setup().type(parking, "x");

    expect(screen.getByRole("button", { name: "Publicar" })).toBeDisabled();
  });

  it("opens an old knowledge version read-only from the history", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/config/knowledge/": { body: { published: content, version, has_draft: false } },
      "GET /api/config/knowledge/versions/": { body: [{ ...version, status: "published" }] },
      "GET /api/config/knowledge/versions/1/": {
        body: { ...version, content: { sections: { ...sections, parking: "Rua lateral" },
          faqs: [{ key: "k1", question: "Tem wifi?", answer: "Sim.", position: 0 }] } },
      },
    });
    renderApp("/base-de-conhecimento");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Histórico" }));
    await user.click(await screen.findByRole("button", { name: /Versão 1 —/ }));

    const region = await screen.findByRole("region", { name: "Versão 1 (somente leitura)" });
    expect(within(region).getByText("Rua lateral")).toBeInTheDocument();
    expect(within(region).getByText("Tem wifi?")).toBeInTheDocument();
    expect(within(region).queryByRole("textbox")).not.toBeInTheDocument();
  });
});
