import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useAuth } from "../auth/AuthProvider";
import { AreaFrame } from "../config/AreaFrame";
import { DraftActions } from "../config/DraftActions";
import { DraftToolbar } from "../config/DraftToolbar";
import { KNOWLEDGE_SECTIONS } from "../config/types";
import type { Faq, KnowledgeContent } from "../config/types";
import { useAreaActions } from "../config/useAreaActions";
import { useVersionedArea } from "../config/useVersionedArea";
import { VersionHistory } from "../config/VersionHistory";

const withPositions = (content: KnowledgeContent): KnowledgeContent => ({
  sections: content.sections,
  faqs: content.faqs.map((f, position) => ({ ...f, position })),
});

export function KnowledgePage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const area = useVersionedArea<KnowledgeContent>("knowledge");
  const { draft } = area;
  const [values, setValues] = useState<KnowledgeContent | null>(null);
  const { busy, errors, notice, run } = useAreaActions();

  useEffect(() => {
    setValues(draft ? withPositions(draft.content) : null);
  }, [draft]);

  const dirty = !!draft && !!values
    && JSON.stringify(withPositions(values)) !== JSON.stringify(withPositions(draft.content));

  function save(event: FormEvent) {
    event.preventDefault();
    if (!values) return;
    void run(() => area.saveDraft(withPositions(values)), "Não foi possível salvar o rascunho.", "Rascunho salvo.");
  }

  const setFaq = (index: number, patch: Partial<Faq>) =>
    setValues((v) => v && { ...v, faqs: v.faqs.map((f, i) => (i === index ? { ...f, ...patch } : f)) });

  return (
    <AreaFrame title="Base de conhecimento" area={area} notice={notice}>
      {draft && values ? (
        <>
          {draft.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
          <form onSubmit={save}>
            {KNOWLEDGE_SECTIONS.map(({ key, label }) => (
              <div key={key}>
                <label htmlFor={`kb-${key}`}>{label}</label>
                <textarea id={`kb-${key}`} value={values.sections[key]}
                  onChange={(e) => setValues({ ...values, sections: { ...values.sections, [key]: e.target.value } })} />
              </div>
            ))}
            <h3>Perguntas frequentes</h3>
            {values.faqs.map((faq, index) => (
              <fieldset key={index}>
                <legend>Pergunta {index + 1}</legend>
                <label>Pergunta
                  <input type="text" value={faq.question} onChange={(e) => setFaq(index, { question: e.target.value })} />
                </label>
                <label>Resposta
                  <textarea value={faq.answer} onChange={(e) => setFaq(index, { answer: e.target.value })} />
                </label>
                <button type="button" className="secondary"
                  onClick={() => setValues({ ...values, faqs: values.faqs.filter((_, i) => i !== index) })}>
                  Remover pergunta
                </button>
              </fieldset>
            ))}
            <button type="button" className="secondary"
              onClick={() => setValues({
                ...values,
                faqs: [...values.faqs, { key: null, question: "", answer: "", position: values.faqs.length }],
              })}>Adicionar pergunta</button>
            <div><button type="submit" disabled={busy}>Salvar rascunho</button></div>
          </form>
          <DraftToolbar changes={draft.changes} busy={busy} errors={errors} dirty={dirty}
            onPublish={() => void run(area.publish, "Não foi possível publicar.", "Base de conhecimento publicada.")}
            onDiscard={() => void run(area.discardDraft, "Não foi possível descartar o rascunho.")} />
        </>
      ) : (
        <>
          {area.published ? (
            <>
              <dl>
                {KNOWLEDGE_SECTIONS.map(({ key, label }) => (
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>{area.published?.sections[key] || "Não informado"}</dd>
                  </div>
                ))}
              </dl>
              <h3>Perguntas frequentes</h3>
              {area.published.faqs.length === 0 ? <p className="muted">Nenhuma pergunta cadastrada.</p> : (
                <dl>
                  {area.published.faqs.map((faq) => (
                    <div key={faq.key ?? faq.question}><dt>{faq.question}</dt><dd>{faq.answer}</dd></div>
                  ))}
                </dl>
              )}
            </>
          ) : <p className="muted">Nada publicado ainda.</p>}
          <DraftActions isAdmin={isAdmin} busy={busy} errors={errors}
            onEdit={() => void run(area.startDraft, "Não foi possível iniciar o rascunho.")} />
        </>
      )}
      {isAdmin && <VersionHistory area="knowledge" />}
    </AreaFrame>
  );
}
