import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, csrfRoute, mockApi, renderApp } from "../../test-utils";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const counts = { waiting_human: 2, human: 1, mine_alerts: 0, all_alerts: 0 };

function item(id: number, extra: Record<string, unknown> = {}) {
  return {
    id, status: "waiting_human", contact: `55119000000${id}`, handoff_reason: "Cliente pediu atendente",
    waiting_since: new Date(Date.now() - 5 * 60_000).toISOString(), assigned_to: null,
    last_message: { preview: `Prévia ${id}`, direction: "inbound", created_at: new Date().toISOString() },
    alert_level: 0, alert_visible: false, ...extra,
  };
}

describe("Caixa de entrada", () => {
  it("lists waiting conversations by default with reason and wait time", async () => {
    const calls = mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/": { body: { results: [item(1)], next_page: null, counts } },
    });
    renderApp("/conversas");

    expect(await screen.findByText("Cliente pediu atendente")).toBeInTheDocument();
    expect(screen.getByText("Esperando há 5 min")).toBeInTheDocument();
    expect(screen.getByText("Prévia 1")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Aguardando atendimento" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("link", { name: /551190000001/ })).toHaveAttribute("href", "/conversas/1");
    expect(calls.some((c) => c.path === "/api/whatsapp/conversations/")).toBe(true);
  });

  it("tabs switch status filter", async () => {
    const user = userEvent.setup();
    const urls: string[] = [];
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/": (_init, url) => {
        urls.push(url.searchParams.get("status") ?? "");
        const status = url.searchParams.get("status");
        const results = status === "human"
          ? [item(9, { status: "human", assigned_to: { id: 3, name: "Téo" }, waiting_since: null })]
          : [];
        return { body: { results, next_page: null, counts } };
      },
    });
    renderApp("/conversas");
    await screen.findByRole("tab", { name: "Em atendimento" });

    await user.click(screen.getByRole("tab", { name: "Em atendimento" }));
    expect(await screen.findByText("Com Téo")).toBeInTheDocument();
    expect(screen.queryByText("Cliente pediu atendente")).not.toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Automáticas" }));
    await user.click(screen.getByRole("tab", { name: "Concluídas" }));
    await waitFor(() => expect(urls).toContain("closed"));
    expect(urls).toContain("automation");
    expect(urls[0]).toBe("waiting_human");
  });

  it("shows alert badge only when alert_visible", async () => {
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/": {
        body: {
          results: [
            item(1, { alert_level: 1, alert_visible: true }),
            item(2, { alert_level: 2, alert_visible: true }),
            item(3, { alert_level: 2, alert_visible: false }),
          ],
          next_page: null, counts,
        },
      },
    });
    renderApp("/conversas");
    await screen.findByText("Prévia 1");
    expect(screen.getAllByText("Sem atividade há 30 min")).toHaveLength(1);
    expect(screen.getAllByText("Sem atividade há 60 min")).toHaveLength(1);
  });

  it("loads more with next_page and dedups by id", async () => {
    const user = userEvent.setup();
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/": (_init, url) => url.searchParams.get("page") === "2"
        ? { body: { results: [item(2), item(3)], next_page: null, counts } }
        : { body: { results: [item(1), item(2)], next_page: 2, counts } },
    });
    renderApp("/conversas");
    await screen.findByText("Prévia 1");
    await user.click(screen.getByRole("button", { name: "Carregar mais" }));
    await screen.findByText("Prévia 3");
    expect(screen.getAllByText(/^Prévia \d$/)).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();
  });

  it("polls every 10 seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const statuses: string[] = [];
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/": (_i, url) => {
        statuses.push(url.searchParams.get("status") ?? "");
        return { body: { results: [item(1)], next_page: null, counts } };
      },
    });
    renderApp("/conversas");
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(await screen.findByRole("tab", { name: "Concluídas" }));
    await screen.findByText("Prévia 1");
    const closed = () => statuses.filter((s) => s === "closed").length;
    const before = closed();
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    await waitFor(() => expect(closed()).toBeGreaterThan(before));
  });

  it("nav shows waiting count for attendant too", async () => {
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/": {
        body: { results: [], next_page: null, counts: { ...counts, waiting_human: 4, mine_alerts: 1 } },
      },
    });
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Principal" });
    const link = await within(nav).findByRole("link", { name: /Conversas \(4\)/ });
    expect(link).toHaveTextContent("!");
    expect(link).toHaveAttribute("href", "/conversas");
  });

  it("poll refetches loaded pages, keeps Carregar mais hidden after the last page and drops moved rows", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let moved = false;
    const pages: number[] = [];
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/": (_i, url) => {
        const page = Number(url.searchParams.get("page"));
        pages.push(page);
        if (page === 2) return { body: { results: moved ? [] : [item(2)], next_page: null, counts } };
        return { body: { results: [item(1)], next_page: moved ? null : 2, counts } };
      },
    });
    renderApp("/conversas");
    await screen.findByText("Prévia 1");
    await user.click(screen.getByRole("button", { name: "Carregar mais" }));
    await screen.findByText("Prévia 2");
    expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();

    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    await waitFor(() => expect(pages.filter((p) => p === 2).length).toBeGreaterThan(1));
    expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();

    moved = true;
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    await waitFor(() => expect(screen.queryByText("Prévia 2")).not.toBeInTheDocument());
    expect(screen.getByText("Prévia 1")).toBeInTheDocument();
  });

  it("clears the error and the list on tab switch", async () => {
    const user = userEvent.setup();
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/": (_i, url) => {
        const status = url.searchParams.get("status");
        if (status === "human") return { body: { results: [item(7, { status: "human", assigned_to: { id: 3, name: "Téo" } })], next_page: null, counts } };
        if (url.searchParams.get("page") === "2") return { status: 500, body: { detail: "Falha" } };
        return { body: { results: [item(1)], next_page: 2, counts } };
      },
    });
    renderApp("/conversas");
    await screen.findByText("Prévia 1");
    await user.click(screen.getByRole("button", { name: "Carregar mais" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Falha");
    await user.click(screen.getByRole("tab", { name: "Em atendimento" }));
    expect(await screen.findByText("Com Téo")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("Prévia 1")).not.toBeInTheDocument();
  });
});
