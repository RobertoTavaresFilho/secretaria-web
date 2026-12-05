/** Read-only renderers of area content, shared by the published view and the version history. */
import { KNOWLEDGE_SECTIONS } from "../config/types";
import type { HoursContent, KnowledgeContent, MenuContent, RulesContent } from "../config/types";
import { WEEKDAYS } from "./HoursEditor";
import { formatPrice } from "./menuForm";

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeZone: "UTC" });
export const formatDate = (iso: string) => dateFormat.format(new Date(`${iso}T00:00:00Z`));

export const RULE_FIELDS: { key: keyof RulesContent; label: string }[] = [
  { key: "total_capacity", label: "Capacidade total (pessoas)" },
  { key: "max_reservations_per_slot", label: "Limite de reservas por horário" },
  { key: "slot_interval_minutes", label: "Intervalo entre horários (min)" },
  { key: "booking_window_minutes", label: "Janela após a abertura (min)" },
  { key: "late_tolerance_minutes", label: "Tolerância de atraso (min)" },
];

export function PublishedRules({ content }: { content: RulesContent }) {
  return (
    <dl>
      {RULE_FIELDS.map(({ key, label }) => (
        <div key={key}>
          <dt>{label}</dt>
          <dd>{content[key] ?? "Não definido"}</dd>
        </div>
      ))}
    </dl>
  );
}

export function PublishedHours({ content }: { content: HoursContent }) {
  return (
    <>
      <dl>
        {WEEKDAYS.map((label, weekday) => {
          const periods = content.weekly.filter((w) => w.weekday === weekday);
          return (
            <div key={weekday}>
              <dt>{label}</dt>
              <dd>{periods.length ? periods.map((p) => `${p.opens_at} às ${p.closes_at}`).join(" e ") : "Fechado"}</dd>
            </div>
          );
        })}
      </dl>
      {content.exceptions.length > 0 && (
        <>
          <h3>Exceções</h3>
          <ul>
            {content.exceptions.map((e) => (
              <li key={e.date}>
                {formatDate(e.date)}: {e.closed ? "Fechado o dia todo" : e.periods.map((p) => `${p.opens_at} às ${p.closes_at}`).join(" e ")}
                {e.note && ` (${e.note})`}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

export function PublishedMenu({ content }: { content: MenuContent }) {
  if (content.categories.length === 0) return <p className="muted">Nenhum item publicado ainda.</p>;
  return (
    <>
      {content.categories.map((category) => (
        <section key={category.key ?? category.name}>
          <h3>{category.name}</h3>
          <ul>
            {category.items.map((item) => (
              <li key={item.key ?? item.name}>
                <strong>{item.name}</strong>
                {item.description && <span> — {item.description}</span>}
                <p>{item.price_cents === null ? "Incluído no rodízio" : `R$ ${formatPrice(item.price_cents)}`}</p>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

export function PublishedKnowledge({ content }: { content: KnowledgeContent }) {
  return (
    <>
      <dl>
        {KNOWLEDGE_SECTIONS.map(({ key, label }) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>{content.sections[key] || "Não informado"}</dd>
          </div>
        ))}
      </dl>
      <h3>Perguntas frequentes</h3>
      {content.faqs.length === 0 ? <p className="muted">Nenhuma pergunta cadastrada.</p> : (
        <dl>
          {content.faqs.map((faq) => (
            <div key={faq.key ?? faq.question}><dt>{faq.question}</dt><dd>{faq.answer}</dd></div>
          ))}
        </dl>
      )}
    </>
  );
}
