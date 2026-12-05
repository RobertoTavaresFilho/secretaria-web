import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DraftToolbar } from "../DraftToolbar";

const changes = { added: 1, changed: 2, removed: 3 };

describe("DraftToolbar", () => {
  it("summarizes unpublished changes", () => {
    render(<DraftToolbar changes={changes} busy={false} errors={[]} onPublish={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "Alterações não publicadas: 1 adicionadas, 2 alteradas, 3 removidas");
  });

  it("only publishes after the inline confirmation", async () => {
    const onPublish = vi.fn();
    render(<DraftToolbar changes={changes} busy={false} errors={[]} onPublish={onPublish} onDiscard={vi.fn()} />);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Publicar" }));
    expect(screen.getByText("Publicar estas alterações?")).toBeInTheDocument();
    expect(onPublish).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Confirmar publicação" }));
    expect(onPublish).toHaveBeenCalledTimes(1);
  });

  it("cancels the confirmation without publishing", async () => {
    const onPublish = vi.fn();
    render(<DraftToolbar changes={changes} busy={false} errors={[]} onPublish={onPublish} onDiscard={vi.fn()} />);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Publicar" }));
    await user.click(screen.getByRole("button", { name: "Cancelar" }));

    expect(onPublish).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Publicar" })).toBeInTheDocument();
  });

  it("only discards after confirmation", async () => {
    const onDiscard = vi.fn();
    render(<DraftToolbar changes={changes} busy={false} errors={[]} onPublish={vi.fn()} onDiscard={onDiscard} />);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Descartar rascunho" }));
    expect(onDiscard).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirmar descarte" }));
    expect(onDiscard).toHaveBeenCalledTimes(1);
  });

  it("shows errors in an alert", () => {
    render(<DraftToolbar changes={changes} busy={false} errors={["Preencha capacidade total."]}
      onPublish={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Preencha capacidade total.");
  });

  it("blocks publishing while there are unsaved edits", () => {
    render(<DraftToolbar changes={changes} busy={false} errors={[]} dirty onPublish={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Publicar" })).toBeDisabled();
    expect(screen.getByText("Salve o rascunho antes de publicar.")).toBeInTheDocument();
  });

  it("lists repeated error messages separately", () => {
    render(<DraftToolbar changes={changes} busy={false} errors={["Erro.", "Erro."]} onPublish={vi.fn()} onDiscard={vi.fn()} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });
});
