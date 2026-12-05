import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, csrfRoute, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const content = {
  weekly: [{ weekday: 0, opens_at: "12:00", closes_at: "15:00" }],
  exceptions: [] as unknown[],
};
const version = { number: 1, published_at: "2026-12-01T12:00:00Z", published_by: "Ana Admin" };
const published = { published: content, version, has_draft: true };
const draftBody = { content, changes: { added: 0, changed: 0, removed: 0 }, warnings: [] };
const holidaysByYear: Record<string, unknown[]> = {
  "": [
    { date: "2026-02-16", name: "Carnaval", kind: "ponto facultativo" },
    { date: "2026-12-25", name: "Natal", kind: "feriado" },
  ],
  "2027": [{ date: "2027-01-01", name: "Confraternização Universal", kind: "feriado" }],
};

function routes(extra: Record<string, unknown> = {}) {
  return {
    "GET /api/auth/me/": { body: adminUser },
    "GET /api/config/hours/": { body: published },
    "GET /api/config/hours/draft/": { body: draftBody },
    // Without ?year the server uses the restaurant's local year (2026 here).
    "GET /api/config/hours/holidays/": (_init: RequestInit, url: URL) => ({
      body: holidaysByYear[url.searchParams.get("year") ?? ""] ?? [],
    }),
    ...csrfRoute,
    ...extra,
  } as Parameters<typeof mockApi>[0];
}

describe("Horários", () => {
  it("sends both periods after adding a second one on Monday", async () => {
    const calls = mockApi(routes({ "PUT /api/config/hours/draft/": { body: draftBody } }));
    renderApp("/horarios");
    const user = userEvent.setup();

    const monday = await screen.findByRole("group", { name: "Segunda-feira" });
    await user.click(within(monday).getByRole("button", { name: "Adicionar período" }));
    const opens = within(monday).getAllByLabelText("Abre");
    const closes = within(monday).getAllByLabelText("Fecha");
    expect(opens).toHaveLength(2);
    fireEvent.change(opens[1], { target: { value: "18:00" } });
    fireEvent.change(closes[1], { target: { value: "23:00" } });
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByText("Rascunho salvo.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.body).toEqual({
      weekly: [
        { weekday: 0, opens_at: "12:00", closes_at: "15:00" },
        { weekday: 0, opens_at: "18:00", closes_at: "23:00" },
      ],
      exceptions: [],
    });
  });

  it("shows the weekly error returned by the server (real DRF shape) in an alert", async () => {
    mockApi(routes({
      "PUT /api/config/hours/draft/": {
        status: 400, body: { weekly: ["Segunda: os períodos não podem se sobrepor."] },
      },
    }));
    renderApp("/horarios");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Segunda: os períodos não podem se sobrepor.");
  });

  it("shows a nested exception error returned by the server", async () => {
    mockApi(routes({
      "PUT /api/config/hours/draft/": {
        status: 400, body: { exceptions: { "0": { periods: ["25/12/2026: os períodos não podem se sobrepor."] } } },
      },
    }));
    renderApp("/horarios");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("25/12/2026: os períodos não podem se sobrepor.");
  });

  it("explains under the time inputs that periods cannot cross midnight", async () => {
    mockApi(routes());
    renderApp("/horarios");

    const monday = await screen.findByRole("group", { name: "Segunda-feira" });
    expect(within(monday).getByText(/use 23:59 como fechamento/)).toBeInTheDocument();
  });

  it("lists the holidays of the current and next year with their kind", async () => {
    const calls = mockApi(routes());
    renderApp("/horarios");

    const list = await screen.findByRole("list", { name: "Feriados e pontos facultativos nacionais" });
    expect(await within(list).findByText(/Natal \(feriado\)/)).toBeInTheDocument();
    expect(within(list).getByText(/Carnaval \(ponto facultativo\)/)).toBeInTheDocument();
    expect(await within(list).findByText(/01\/01\/2027 — Confraternização Universal/)).toBeInTheDocument();
    expect(calls.filter((c) => c.path.endsWith("/holidays/"))).toHaveLength(2);
  });

  it("sends a closed-all-day exception with no periods", async () => {
    const calls = mockApi(routes({ "PUT /api/config/hours/draft/": { body: draftBody } }));
    renderApp("/horarios");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Adicionar exceção" }));
    fireEvent.change(screen.getByLabelText("Data"), { target: { value: "2026-12-25" } });
    await user.click(screen.getByLabelText("Fechado o dia todo"));
    await user.type(screen.getByLabelText("Observação"), "Natal");
    await user.click(screen.getByRole("button", { name: "Salvar rascunho" }));

    expect(await screen.findByText("Rascunho salvo.")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.body).toMatchObject({
      exceptions: [{ date: "2026-12-25", closed: true, periods: [], note: "Natal" }],
    });
  });

  it("blocks Publicar while the form has unsaved edits", async () => {
    mockApi(routes());
    renderApp("/horarios");
    const user = userEvent.setup();

    const monday = await screen.findByRole("group", { name: "Segunda-feira" });
    expect(screen.getByRole("button", { name: "Publicar" })).toBeEnabled();
    await user.click(within(monday).getByRole("button", { name: "Adicionar período" }));

    expect(screen.getByRole("button", { name: "Publicar" })).toBeDisabled();
  });

  it("opens an old hours version read-only from the history", async () => {
    mockApi(routes({
      "GET /api/config/hours/": { body: { ...published, has_draft: false } },
      "GET /api/config/hours/versions/": { body: [{ ...version, status: "published" }] },
      "GET /api/config/hours/versions/1/": {
        body: { ...version, content: { weekly: [{ weekday: 1, opens_at: "18:00", closes_at: "22:00" }], exceptions: [] } },
      },
    }));
    renderApp("/horarios");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Histórico" }));
    await user.click(await screen.findByRole("button", { name: /Versão 1 —/ }));

    const region = await screen.findByRole("region", { name: "Versão 1 (somente leitura)" });
    expect(within(region).getByText("18:00 às 22:00")).toBeInTheDocument();
    expect(within(region).queryByLabelText("Abre")).not.toBeInTheDocument();
  });
});
