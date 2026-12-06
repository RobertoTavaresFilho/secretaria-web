import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const counts = { waiting_human: 1, human: 0, mine_alerts: 0, all_alerts: 0 };
const listRoute = { "GET /api/whatsapp/conversations/": { body: { results: [], next_page: null, counts } } };

function message(id: number, extra: Record<string, unknown> = {}) {
  return {
    id, direction: "inbound", kind: "text", text: `Mensagem ${id}`, is_welcome: false,
    contact: "5511900000001", created_at: "2026-12-05T15:30:00Z", status: "received",
    failure_reason: "", sent_by_name: "", transcript: "", ...extra,
  };
}

function detail(extra: Record<string, unknown> = {}) {
  return {
    id: 1, status: "waiting_human", contact: "5511900000001", handoff_reason: "Cliente pediu atendente",
    waiting_since: "2026-12-05T15:00:00Z", assigned_to: null, last_message: null,
    alert_level: 0, alert_visible: false,
    messages: [message(1)], older_page: null, window_open: true, timezone: "America/Sao_Paulo",
    can: { assume: true, transfer: false, close: false, return: false, reply: false },
    ...extra,
  };
}

const humanMine = {
  status: "human", assigned_to: { id: 3, name: "Téo Atendente" },
  can: { assume: false, transfer: false, close: true, return: true, reply: true },
};

describe("Conversa aberta", () => {
  it("attendant assumes then reply box appears", async () => {
    const user = userEvent.setup();
    let assumed = false;
    const calls = mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/1/": () => ({ body: assumed ? detail(humanMine) : detail() }),
      "POST /api/whatsapp/conversations/1/assume/": () => {
        assumed = true;
        return { body: detail(humanMine) };
      },
    });
    renderApp("/conversas/1");

    expect(await screen.findByText("Aguardando atendimento")).toBeInTheDocument();
    expect(screen.getByText("Cliente pediu atendente")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Resposta" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Assumir" }));

    expect(await screen.findByRole("textbox", { name: "Resposta" })).toBeInTheDocument();
    expect(screen.getByText("Em atendimento")).toBeInTheDocument();
    expect(screen.getByText(/Téo Atendente/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Concluir" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Devolver à automação" })).toBeInTheDocument();
    expect(screen.getByText("Enquanto não houver resposta automática, a conversa só volta para a fila quando o cliente escrever de novo.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/assume/"))).toBe(true);
  });

  it("conflict on assume shows alert", async () => {
    const user = userEvent.setup();
    let reloads = 0;
    mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/1/": () => {
        reloads += 1;
        return { body: reloads > 1 ? detail({ status: "human", assigned_to: { id: 9, name: "Outro" },
          can: { assume: false, transfer: false, close: false, return: false, reply: false } }) : detail() };
      },
      "POST /api/whatsapp/conversations/1/assume/": {
        status: 409, body: { detail: "Esta conversa já foi assumida por outra pessoa." },
      },
    });
    renderApp("/conversas/1");
    await user.click(await screen.findByRole("button", { name: "Assumir" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Esta conversa já foi assumida por outra pessoa.");
    await waitFor(() => expect(reloads).toBeGreaterThan(1));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Assumir" })).not.toBeInTheDocument());
  });

  it("reply posts text and clears box", async () => {
    const user = userEvent.setup();
    let sent = false;
    const calls = mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/1/": () => ({
        body: detail({ ...humanMine, messages: sent
          ? [message(1), message(2, { direction: "outbound", text: "Olá, posso ajudar", status: "sent", sent_by_name: "Téo Atendente" })]
          : [message(1)] }),
      }),
      "POST /api/whatsapp/conversations/1/reply/": () => {
        sent = true;
        return { status: 201, body: message(2) };
      },
    });
    renderApp("/conversas/1");
    const box = await screen.findByRole("textbox", { name: "Resposta" });
    await user.type(box, "Olá, posso ajudar");
    expect(screen.getByText("17 / 4096")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    await waitFor(() => expect(screen.getByRole("textbox", { name: "Resposta" })).toHaveValue(""));
    expect(calls.find((c) => c.path.endsWith("/reply/"))?.body).toEqual({ text: "Olá, posso ajudar" });
    expect(await screen.findByText("Olá, posso ajudar")).toBeInTheDocument();
  });

  it("window closed disables reply with explanation", async () => {
    mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/1/": { body: detail({ ...humanMine, window_open: false }) },
    });
    renderApp("/conversas/1");
    const box = await screen.findByRole("textbox", { name: "Resposta" });
    expect(box).toBeDisabled();
    expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();
    expect(screen.getByText(
      "Fora da janela de 24h do WhatsApp: só é possível responder depois que o cliente mandar uma nova mensagem.",
    )).toBeInTheDocument();
  });

  it("manager sees transfer for someone else's conversation", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/whatsapp/conversations/1/": {
        body: detail({
          status: "human", assigned_to: { id: 3, name: "Téo Atendente" },
          can: { assume: false, transfer: true, close: true, return: true, reply: false },
        }),
      },
      "POST /api/whatsapp/conversations/1/transfer/": { body: detail() },
    });
    renderApp("/conversas/1");
    await user.click(await screen.findByRole("button", { name: "Transferir para mim" }));
    expect(screen.queryByRole("textbox", { name: "Resposta" })).not.toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/transfer/"))).toBe(true));
  });

  it("history shows author, automatic label, statuses and timezone", async () => {
    mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/1/": {
        body: detail({
          timezone: "America/Sao_Paulo",
          messages: [
            message(1, { text: "Oi" }),
            message(2, { direction: "outbound", text: "Resposta humana", status: "delivered", sent_by_name: "Téo Atendente" }),
            message(3, { direction: "outbound", text: "Resposta bot", status: "sent", sent_by_name: "" }),
            message(4, { direction: "outbound", text: "Cancelada bot", status: "cancelled", sent_by_name: "" }),
          ],
        }),
      },
    });
    renderApp("/conversas/1");
    await screen.findByText("Resposta humana");
    const list = screen.getByRole("list", { name: "Mensagens" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items[0]).toHaveTextContent("12:30");
    expect(items[0]).toHaveTextContent("←");
    expect(items[1]).toHaveTextContent("→");
    expect(items[1]).toHaveTextContent("por Téo Atendente");
    expect(items[1]).toHaveTextContent("Entregue");
    expect(items[2]).toHaveTextContent("Automática");
    expect(items[2]).toHaveTextContent("Enviada");
    expect(items[3]).toHaveTextContent("Cancelada: atendimento humano");
  });

  it("loads older messages", async () => {
    const user = userEvent.setup();
    const pages: string[] = [];
    mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/conversations/1/": { body: detail({ messages: [message(11), message(12)], older_page: 2 }) },
      "GET /api/whatsapp/conversations/1/messages/": (_i, url) => {
        pages.push(url.searchParams.get("page") ?? "");
        return { body: { results: [message(9), message(10), message(11)], next_page: null } };
      },
    });
    renderApp("/conversas/1");
    await user.click(await screen.findByRole("button", { name: "Mensagens anteriores" }));

    await screen.findByText("Mensagem 9");
    expect(pages).toEqual(["2"]);
    const texts = within(screen.getByRole("list", { name: "Mensagens" })).getAllByRole("listitem")
      .map((li) => /Mensagem \d+/.exec(li.textContent ?? "")?.[0]);
    expect(texts).toEqual(["Mensagem 9", "Mensagem 10", "Mensagem 11", "Mensagem 12"]);
    expect(screen.queryByRole("button", { name: "Mensagens anteriores" })).not.toBeInTheDocument();
  });

  it("polls every 10 seconds but not while a reply is being typed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let gets = 0;
    mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/1/": () => {
        gets += 1;
        return { body: detail(humanMine) };
      },
    });
    renderApp("/conversas/1");
    const box = await screen.findByRole("textbox", { name: "Resposta" });
    const before = gets;
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    await waitFor(() => expect(gets).toBeGreaterThan(before));

    await user.type(box, "rascunho");
    const typing = gets;
    await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
    expect(gets).toBe(typing);
    expect(screen.getByRole("textbox", { name: "Resposta" })).toHaveValue("rascunho");
  });

  it("shows the audio transcript under the label", async () => {
    mockApi({
      ...csrfRoute, ...listRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/whatsapp/conversations/1/": { body: detail({
        messages: [message(1, { kind: "audio", text: "", transcript: "quero uma mesa" })],
      }) },
    });
    renderApp("/conversas/1");
    expect(await screen.findByText("Áudio recebido")).toBeInTheDocument();
    expect(screen.getByText("Transcrição: quero uma mesa")).toBeInTheDocument();
  });
});
