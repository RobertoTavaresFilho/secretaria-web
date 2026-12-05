import type { CategoryForm, ItemForm, MenuForm } from "./menuForm";

interface Props {
  value: MenuForm;
  onChange: (value: MenuForm) => void;
}

const newItem = (): ItemForm => ({ key: null, name: "", description: "", price: "" });

export function MenuEditor({ value, onChange }: Props) {
  const setCategory = (ci: number, patch: Partial<CategoryForm>) =>
    onChange({ categories: value.categories.map((c, i) => (i === ci ? { ...c, ...patch } : c)) });
  const setItem = (ci: number, ii: number, patch: Partial<ItemForm>) =>
    setCategory(ci, { items: value.categories[ci].items.map((it, i) => (i === ii ? { ...it, ...patch } : it)) });

  return (
    <>
      {value.categories.map((category, ci) => (
        <fieldset key={ci}>
          <legend>Categoria {ci + 1}</legend>
          <label>Nome da categoria
            <input type="text" value={category.name} onChange={(e) => setCategory(ci, { name: e.target.value })} />
          </label>
          {category.items.map((item, ii) => (
            <fieldset key={ii}>
              <legend>Item {ii + 1}</legend>
              <label>Nome do item
                <input type="text" value={item.name} onChange={(e) => setItem(ci, ii, { name: e.target.value })} />
              </label>
              <label>Descrição
                <input type="text" value={item.description}
                  onChange={(e) => setItem(ci, ii, { description: e.target.value })} />
              </label>
              <label>Preço (R$)
                <input type="text" inputMode="decimal" value={item.price}
                  onChange={(e) => setItem(ci, ii, { price: e.target.value })} />
              </label>
              <p className="muted">Deixe o preço em branco para itens incluídos no rodízio.</p>
              <button type="button" className="secondary"
                onClick={() => setCategory(ci, { items: category.items.filter((_, i) => i !== ii) })}>
                Remover item
              </button>
            </fieldset>
          ))}
          <button type="button" className="secondary"
            onClick={() => setCategory(ci, { items: [...category.items, newItem()] })}>Adicionar item</button>
          <button type="button" className="secondary"
            onClick={() => onChange({ categories: value.categories.filter((_, i) => i !== ci) })}>
            Remover categoria
          </button>
        </fieldset>
      ))}
      <button type="button" className="secondary"
        onClick={() => onChange({ categories: [...value.categories, { key: null, name: "", items: [] }] })}>
        Adicionar categoria
      </button>
    </>
  );
}
