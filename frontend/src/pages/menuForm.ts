import type { MenuContent } from "../config/types";

export interface ItemForm {
  key: string | null;
  name: string;
  description: string;
  price: string;
}

export interface CategoryForm {
  key: string | null;
  name: string;
  items: ItemForm[];
}

export interface MenuForm {
  categories: CategoryForm[];
}

export function formatPrice(cents: number): string {
  return `${Math.floor(cents / 100)},${String(cents % 100).padStart(2, "0")}`;
}

/** Reais typed with comma or dot (or empty) to integer cents; undefined when invalid or zero. */
export function parsePrice(text: string): number | null | undefined {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const match = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(trimmed);
  if (!match) return undefined;
  const cents = Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0") || 0);
  return cents > 0 ? cents : undefined;
}

export function toMenuForm(content: MenuContent): MenuForm {
  return {
    categories: content.categories.map((c) => ({
      key: c.key,
      name: c.name,
      items: c.items.map((i) => ({
        key: i.key,
        name: i.name,
        description: i.description,
        price: i.price_cents === null ? "" : formatPrice(i.price_cents),
      })),
    })),
  };
}

/** Explicit position = list index, since the backend defaults a missing one to 0. */
export function toMenuContent(form: MenuForm): { content?: MenuContent; errors: string[] } {
  const errors: string[] = [];
  if (form.categories.some((c) => c.name.trim() === "")) errors.push("Informe o nome de todas as categorias.");
  if (form.categories.some((c) => c.items.some((i) => i.name.trim() === ""))) {
    errors.push("Informe o nome de todos os itens.");
  }
  const categories = form.categories.map((c, ci) => ({
    key: c.key,
    name: c.name,
    position: ci,
    items: c.items.map((i, ii) => {
      const price = parsePrice(i.price);
      if (price === undefined) errors.push(`Preço inválido em "${i.name || "item sem nome"}". Use um valor maior que zero no formato 9,00.`);
      return {
        key: i.key, name: i.name, description: i.description, price_cents: price ?? null, position: ii,
      };
    }),
  }));
  return errors.length ? { errors } : { content: { categories }, errors };
}
