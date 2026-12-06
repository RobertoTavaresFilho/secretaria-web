import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => vi.unstubAllGlobals());

const connection = {
  status: "active",
  display_phone: "+55 11 99999-0000",
  failure_reason: "",
  assistant_name: "Bia",
  welcome_message: "Olá!",
  welcome_configured: true,
  timezone: "America/Sao_Paulo",
  assistant_enabled: false,
  assistant_available: true,
};

const noMessages = { body: { results: [], next_page: null } };

describe("Tela WhatsApp", () => {
  it("admin edits welcome and PATCH sends only changed fields", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
      "PATCH /api/whatsapp/settings/": { body: { ...connection, welcome_message: "Bem-vindo!" } },
    });
    renderApp("/whatsapp");

    const welcome = await screen.findByLabelText("Mensagem de boas-vindas");
    expect(screen.getByText("Ativo")).toBeInTheDocument();
    expect(screen.getByText("4 / 1000")).toBeInTheDocument();
    await user.clear(welcome);
    await user.type(welcome, "Bem-vindo!");
    await user.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ welcome_message: "Bem-vindo!" });
    expect(await screen.findByText("Configurações salvas.")).toBeInTheDocument();
  });

  it("warns when the welcome message is not configured", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, welcome_message: "", welcome_configured: false } },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    expect(await screen.findByText("Configure a mensagem de boas-vindas para que novos clientes a recebam.")).toBeInTheDocument();
  });

  it("manager sees disabled fields and no Desconectar", async () => {
    mockApi({
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");

    expect(await screen.findByLabelText("Nome da atendente")).toBeDisabled();
    expect(screen.getByLabelText("Mensagem de boas-vindas")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Desconectar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Salvar" })).not.toBeInTheDocument();
  });

  it("failed status shows alert with reason", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, status: "failed", failure_reason: "Token expirado" } },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Token expirado");
    expect(alert).toHaveTextContent("Peça à equipe da plataforma para reconectar o número.");
    expect(screen.getByText("Com falha")).toBeInTheDocument();
  });

  it("not connected shows guidance and no save or disconnect", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": {
        body: { ...connection, status: "not_connected", display_phone: null, assistant_name: "", welcome_message: "", welcome_configured: false },
      },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");

    expect(await screen.findByText("Não conectado")).toBeInTheDocument();
    expect(screen.getByText(/apoio da equipe da plataforma/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Salvar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Desconectar" })).not.toBeInTheDocument();
  });

  it("disconnect requires confirmation then POSTs", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
      "POST /api/whatsapp/disconnect/": { body: { ...connection, status: "disconnected" } },
    });
    renderApp("/whatsapp");

    await user.click(await screen.findByRole("button", { name: "Desconectar" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    expect(screen.getByText("Desconectar o WhatsApp? As mensagens continuam chegando, mas nada será enviado.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirmar desconexão" }));

    expect(await screen.findByText("Desconectado")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Desconectar" })).not.toBeInTheDocument();
  });

  it("messages list shows kinds, statuses, welcome badge and loads more", async () => {
    const user = userEvent.setup();
    const base = { contact: "5511988887777", failure_reason: "", is_welcome: false, text: "", created_at: "2026-12-05T15:30:00Z" };
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": (_init, url) =>
        url.searchParams.get("page") === "2"
          ? { body: { results: [{ ...base, id: 4, direction: "inbound", kind: "document", status: "received" }], next_page: null } }
          : {
            body: {
              results: [
                { ...base, id: 1, direction: "inbound", kind: "text", text: "Quero reservar", status: "received" },
                { ...base, id: 2, direction: "outbound", kind: "text", text: "Olá, bem-vindo!", is_welcome: true, status: "delivered" },
                { ...base, id: 3, direction: "outbound", kind: "text", text: "Falha aqui", status: "failed", failure_reason: "Número inválido" },
                { ...base, id: 5, direction: "inbound", kind: "audio", status: "received" },
                { ...base, id: 6, direction: "outbound", kind: "text", text: "Tarde", status: "not_sent_window" },
                { ...base, id: 7, direction: "outbound", kind: "text", text: "Indo", status: "pending" },
                { ...base, id: 8, direction: "outbound", kind: "text", text: "Foi", status: "sent" },
                { ...base, id: 9, direction: "outbound", kind: "text", text: "Visto", status: "read" },
                { ...base, id: 10, direction: "inbound", kind: "other", status: "received" },
              ],
              next_page: 2,
            },
          },
    });
    renderApp("/whatsapp");

    const list = await screen.findByRole("list", { name: "Últimas mensagens" });
    expect(within(list).getByText("Quero reservar")).toBeInTheDocument();
    expect(within(list).getByText("Boas-vindas")).toBeInTheDocument();
    expect(within(list).getByText("Entregue")).toBeInTheDocument();
    expect(within(list).getByText("Falhou: Número inválido")).toBeInTheDocument();
    expect(within(list).getByText("Áudio recebido")).toBeInTheDocument();
    expect(within(list).getByText("Mensagem não suportada")).toBeInTheDocument();
    expect(within(list).getByText("Não enviada (fora da janela de 24h)")).toBeInTheDocument();
    expect(within(list).getByText("Enviando")).toBeInTheDocument();
    expect(within(list).getByText("Enviada")).toBeInTheDocument();
    expect(within(list).getByText("Lida")).toBeInTheDocument();
    expect(within(list).getAllByText("5511988887777").length).toBeGreaterThan(0);
    expect(within(list).getAllByText("05/12/2026, 12:30").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Carregar mais" }));
    expect(await within(list).findByText("Documento recebido")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Carregar mais" })).not.toBeInTheDocument();
  });

  it("shows message times in the restaurant time zone, not the browser's", async () => {
    const at = "2026-12-05T15:30:00Z";
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, timezone: "America/Manaus" } },
      "GET /api/whatsapp/messages/": {
        body: {
          results: [{ id: 1, direction: "inbound", kind: "text", text: "Oi", is_welcome: false, contact: "Maria", created_at: at, status: "received", failure_reason: "" }],
          next_page: null,
        },
      },
    });
    renderApp("/whatsapp");

    const list = await screen.findByRole("list", { name: "Últimas mensagens" });
    expect(within(list).getByText("05/12/2026, 11:30")).toBeInTheDocument();
    expect(within(list).queryByText("05/12/2026, 12:30")).not.toBeInTheDocument();
  });

  it("pending outbound shows Aguardando conexão while the connection is not active", async () => {
    const pending = { id: 7, direction: "outbound", kind: "text", text: "Indo", is_welcome: false, contact: "Maria", created_at: "2026-12-05T15:30:00Z", status: "pending", failure_reason: "" };
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, status: "failed", failure_reason: "Token expirado" } },
      "GET /api/whatsapp/messages/": { body: { results: [pending], next_page: null } },
    });
    renderApp("/whatsapp");

    const list = await screen.findByRole("list", { name: "Últimas mensagens" });
    expect(within(list).getByText("Aguardando conexão")).toBeInTheDocument();
    expect(within(list).queryByText("Enviando")).not.toBeInTheDocument();
  });

  it("assistant name input is limited to 60 characters like the API", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    expect(await screen.findByLabelText("Nome da atendente")).toHaveAttribute("maxLength", "60");
  });

  it("attendant is blocked from /whatsapp", async () => {
    const calls = mockApi({ "GET /api/auth/me/": { body: attendantUser } });
    renderApp("/whatsapp");
    expect(await screen.findByRole("heading", { name: "Acesso restrito" })).toBeInTheDocument();
    // The nav counter legitimately polls conversations; the WhatsApp settings screen must not load.
    expect(calls.some((c) => c.path.startsWith("/api/whatsapp") && !c.path.startsWith("/api/whatsapp/conversations"))).toBe(false);
  });

  it("shows a link to the screen in the navigation for manager", async () => {
    mockApi({ "GET /api/auth/me/": { body: managerUser } });
    renderApp("/");
    expect(await screen.findByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", "/whatsapp");
  });

  it("admin turns automatic replies on and off", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
      "PATCH /api/whatsapp/settings/": (init) => ({
        body: { ...connection, assistant_enabled: JSON.parse(String(init.body)).assistant_enabled },
      }),
    });
    renderApp("/whatsapp");

    const box = await screen.findByRole("checkbox", { name: "Respostas automáticas (IA)" });
    expect(box).not.toBeChecked();
    expect(screen.getByText("A IA responde apenas com o que está publicado em Configuração e passa para a equipe o que não souber.")).toBeInTheDocument();
    await user.click(box);
    await waitFor(() => expect(box).toBeChecked());
    await user.click(box);
    await waitFor(() => expect(box).not.toBeChecked());
    const patches = calls.filter((c) => c.method === "PATCH").map((c) => c.body);
    expect(patches).toEqual([{ assistant_enabled: true }, { assistant_enabled: false }]);
  });

  it("disables the toggle when the assistant is unavailable", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, assistant_available: false } },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    expect(await screen.findByRole("checkbox", { name: "Respostas automáticas (IA)" })).toBeDisabled();
    expect(screen.getByText("Respostas automáticas indisponíveis neste servidor.")).toBeInTheDocument();
  });

  it("keeps the toggle usable to turn off when the server lost the assistant", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, assistant_enabled: true, assistant_available: false } },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    expect(await screen.findByRole("checkbox", { name: "Respostas automáticas (IA)" })).toBeEnabled();
  });

  const welcomeNote = "Com as respostas automáticas ligadas, a apresentação da IA substitui esta mensagem.";

  it("explains that the AI introduction replaces the welcome message when on", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: { ...connection, assistant_enabled: true } },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    expect(await screen.findByText(welcomeNote)).toBeInTheDocument();
  });

  it("does not show the replacement note when the assistant is off", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    await screen.findByLabelText("Nome da atendente");
    expect(screen.queryByText(welcomeNote)).not.toBeInTheDocument();
  });

  it("shows the API error when toggling fails", async () => {
    const user = userEvent.setup();
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
      "PATCH /api/whatsapp/settings/": { status: 400, body: { detail: "Respostas automáticas indisponíveis neste servidor." } },
    });
    renderApp("/whatsapp");
    await user.click(await screen.findByRole("checkbox", { name: "Respostas automáticas (IA)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Respostas automáticas indisponíveis neste servidor.");
  });

  it("manager does not see the toggle", async () => {
    mockApi({
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": noMessages,
    });
    renderApp("/whatsapp");
    await screen.findByLabelText("Nome da atendente");
    expect(screen.queryByRole("checkbox", { name: "Respostas automáticas (IA)" })).not.toBeInTheDocument();
  });

  it("shows the audio transcript in the message list", async () => {
    mockApi({
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/whatsapp/": { body: connection },
      "GET /api/whatsapp/messages/": { body: { results: [{
        id: 1, direction: "inbound", kind: "audio", text: "", is_welcome: false, contact: "5511900000001",
        created_at: "2026-12-05T15:30:00Z", status: "received", failure_reason: "", transcript: "quero reservar",
      }], next_page: null } },
    });
    renderApp("/whatsapp");
    expect(await screen.findByText("Transcrição: quero reservar")).toBeInTheDocument();
  });
});
