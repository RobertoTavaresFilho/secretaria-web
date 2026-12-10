import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { adminUser, attendantUser, csrfRoute, managerUser, mockApi, renderApp } from "../../test-utils";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const counts = { pending: 2, pending_overdue: 1, large_group_unseen: 1 };

function res(id: number, extra: Record<string, unknown> = {}) {
  return {
    id, date: "2026-12-05", time: "19:00", customer_name: `Cliente ${id}`,
    contact_phone_masked: "(11) *****-0000", party_size: 4, status: "confirmed",
    status_label: "Confirmada", source: "panel", forced: false, forced_reasons: [],
    large_group_alert: false, large_group_seen: false, pending_overdue: false,
    past_pending: false, out_of_rules: false, ...extra,
  };
}

const day = {
  date: "2026-12-05", timezone: "America/Sao_Paulo",
  shifts: [
    { opens_at: "12:00", closes_at: "15:00", window_end: "14:00", people: 4, capacity: 20, over_capacity: false },
    { opens_at: "19:00", closes_at: "23:00", window_end: "22:00", people: 6, capacity: null, over_capacity: false },
  ],
  reservations: [
    res(1, { time: "12:30", customer_name: "Maria" }),
    res(2, { time: "19:00", customer_name: "João", party_size: 6 }),
  ],
  counts,
};

describe("Reservas", () => {
  it("renders day grouped by shift with occupancy", async () => {
    const searches: string[] = [];
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/": (_init, url) => { searches.push(url.search); return { body: day }; },
    });
    renderApp("/reservas");

    expect(await screen.findByText("4 / 20 pessoas")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Turno 19:00 às 23:00 6 pessoas/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Dia" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Data")).toHaveValue("2026-12-05");
    expect(screen.getByText("05/12/2026")).toBeInTheDocument();
    const maria = screen.getByRole("link", { name: /Maria/ });
    expect(maria).toHaveAttribute("href", "/reservas/1");
    expect(within(maria.closest("li")!).getByText("(11) *****-0000")).toBeInTheDocument();
    expect(within(maria.closest("li")!).getByText("Confirmada")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Nova reserva" })).toHaveAttribute("href", "/reservas/nova");
    // first request carries no date: the server decides "today"
    expect(searches.length).toBeGreaterThan(0);
    expect(searches[0]).toBe("");
    expect(searches.every((q) => !q.includes("date="))).toBe(true);
  });

  it("shows badges for forced, large group, overdue and out of rules", async () => {
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/reservations/": {
        body: {
          ...day,
          reservations: [
            res(1, { forced: true, forced_reasons: ["off_grid"], source: "whatsapp" }),
            res(2, { status: "pending", status_label: "Pendente de aprovação", large_group_alert: true,
              pending_overdue: true, past_pending: true, out_of_rules: true }),
          ],
        },
      },
    });
    renderApp("/reservas");

    expect(await screen.findByText("Forçada")).toBeInTheDocument();
    expect(within(screen.getByRole("main")).getByText("WhatsApp")).toBeInTheDocument();
    expect(screen.getByText("Grupo grande")).toBeInTheDocument();
    expect(screen.getByText("Pendente há mais de 30 min")).toBeInTheDocument();
    expect(screen.getByText("Data já passou")).toBeInTheDocument();
    expect(screen.getByText("Fora das regras atuais")).toBeInTheDocument();
    expect(screen.getByText("Pendente de aprovação")).toBeInTheDocument();
  });

  it("pending tab lists all dates", async () => {
    const user = userEvent.setup();
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/": (_init, url) => {
        if (url.searchParams.get("status") === "pending") {
          return {
            body: {
              results: [
                res(7, { date: "2026-12-10", customer_name: "Pedro", status: "pending", status_label: "Pendente de aprovação" }),
                res(8, { date: "2026-12-12", customer_name: "Lia", status: "pending", status_label: "Pendente de aprovação" }),
              ],
              next_page: null, counts,
            },
          };
        }
        return { body: day };
      },
    });
    renderApp("/reservas");
    await screen.findByText("4 / 20 pessoas");

    await user.click(screen.getByRole("tab", { name: "Pendentes" }));
    expect(await screen.findByRole("link", { name: /Pedro/ })).toHaveAttribute("href", "/reservas/7");
    expect(screen.getByText(/10\/12\/2026/)).toBeInTheDocument();
    expect(screen.getByText(/12\/12\/2026/)).toBeInTheDocument();
  });

  it("calendar click opens day", async () => {
    const user = userEvent.setup();
    const requested: Array<string | null> = [];
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/month/": {
        body: {
          days: [
            { date: "2026-12-01", people: 0, pending: 0, closed: true },
            { date: "2026-12-02", people: 12, pending: 3, closed: false },
          ],
        },
      },
      "GET /api/reservations/": (_init, url) => {
        const date = url.searchParams.get("date");
        requested.push(date);
        return { body: date === "2026-12-02" ? { ...day, date: "2026-12-02", reservations: [res(5, { customer_name: "Zeca" })] } : day };
      },
    });
    renderApp("/reservas");
    await screen.findByText("4 / 20 pessoas");

    await user.click(screen.getByRole("tab", { name: "Calendário" }));
    const open = await screen.findByRole("button", { name: /02\/12\/2026/ });
    expect(open).toHaveTextContent("12 pessoas");
    expect(open).toHaveTextContent("3 pendentes");
    expect(screen.getByRole("button", { name: /01\/12\/2026/ })).toBeDisabled();

    await user.click(open);
    expect(await screen.findByRole("link", { name: /Zeca/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Dia" })).toHaveAttribute("aria-selected", "true");
    expect(requested).toContain("2026-12-02");
  });

  it("menu counter only for admin and manager", async () => {
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: managerUser },
      "GET /api/reservations/": { body: day },
      "GET /api/whatsapp/conversations/": { body: { results: [], next_page: null, counts: { waiting_human: 0, human: 0, mine_alerts: 0, all_alerts: 0 } } },
    });
    const view = renderApp("/");
    expect(await screen.findByRole("link", { name: "Reservas (3)" })).toHaveAttribute("href", "/reservas");
    view.unmount();
    vi.unstubAllGlobals();

    const calls = mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/reservations/": { body: day },
      "GET /api/whatsapp/conversations/": { body: { results: [], next_page: null, counts: { waiting_human: 0, human: 0, mine_alerts: 0, all_alerts: 0 } } },
    });
    renderApp("/");
    await screen.findByRole("link", { name: /Conversas/ });
    const link = screen.getByRole("link", { name: "Reservas" });
    expect(link).toHaveAttribute("href", "/reservas");
    expect(calls.some((c) => c.path === "/api/reservations/")).toBe(false);
  });

  it("attendant can open the reservations page", async () => {
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/reservations/": { body: day },
    });
    renderApp("/reservas");
    expect(await screen.findByText("4 / 20 pessoas")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Nova reserva" })).toBeInTheDocument();
  });

  it("polls once per 10 s tick and stops after unmount", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let hits = 0;
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/reservations/": () => { hits += 1; return { body: day }; },
    });
    const view = renderApp("/reservas");
    await screen.findByText("4 / 20 pessoas");
    expect(hits).toBe(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(hits).toBe(2);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(hits).toBe(3);
    view.unmount();
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
    expect(hits).toBe(3);
  });

  it("calendar navigates across a year boundary and offsets the first weekday", async () => {
    const user = userEvent.setup();
    const months: string[] = [];
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: attendantUser },
      "GET /api/reservations/month/": (_init, url) => {
        const month = url.searchParams.get("month") ?? "";
        months.push(month);
        return { body: { days: [{ date: `${month}-01`, people: 1, pending: 1, closed: false }] } };
      },
      "GET /api/reservations/": { body: day },
    });
    renderApp("/reservas");
    await screen.findByText("4 / 20 pessoas");

    await user.click(screen.getByRole("tab", { name: "Calendário" }));
    const first = await screen.findByRole("button", { name: "Dia 01/12/2026: 1 pessoa, 1 pendente" });
    expect(first).toBeInTheDocument();
    // 1 Dec 2026 is a Tuesday: two blank cells after the Sun/Mon headers
    expect(screen.getAllByTestId("calendar-blank")).toHaveLength(2);

    await user.click(screen.getByRole("button", { name: "Próximo mês" }));
    expect(await screen.findByRole("button", { name: /01\/01\/2027/ })).toBeInTheDocument();
    expect(months).toEqual(["2026-12", "2027-01"]);
    // 1 Jan 2027 is a Friday
    expect(screen.getAllByTestId("calendar-blank")).toHaveLength(5);
    expect(screen.getByText("Janeiro de 2027")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Mês anterior" }));
    await screen.findByRole("button", { name: /01\/12\/2026/ });
    expect(months).toEqual(["2026-12", "2027-01", "2026-12"]);
  });

  it("skips a poll tick while a request is in flight", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let hits = 0;
    let release: (() => void) | null = null;
    const original = day;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
      if (url.pathname === "/api/auth/csrf/") return json({ csrfToken: "c" });
      if (url.pathname === "/api/auth/me/") return json(attendantUser);
      if (url.pathname === "/api/reservations/") {
        hits += 1;
        if (hits === 2) await new Promise<void>((resolve) => { release = resolve; });
        return json(original);
      }
      return new Response("{}", { status: 599 });
    }));
    renderApp("/reservas");
    await screen.findByText("4 / 20 pessoas");
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(hits).toBe(2);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(hits).toBe(2);
    await act(async () => { release?.(); await vi.advanceTimersByTimeAsync(0); });
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(hits).toBe(3);
  });

  it("no act() warnings", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    mockApi({
      ...csrfRoute,
      "GET /api/auth/me/": { body: adminUser },
      "GET /api/reservations/": { body: day },
    });
    renderApp("/reservas");
    await screen.findByText("4 / 20 pessoas");
    await waitFor(() => expect(screen.getByText("Reservas (3)")).toBeInTheDocument());
    const actWarnings = errors.mock.calls.filter((args) => String(args[0]).includes("act("));
    expect(actWarnings).toEqual([]);
  });
});
