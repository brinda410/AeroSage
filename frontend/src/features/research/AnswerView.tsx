import { useState } from "react";
import type { AnswerPayload, Citation, StatementKind } from "../../lib/types";

const KIND: Record<StatementKind, { code: string; label: string }> = {
  documented: { code: "DOC", label: "Documented in source" },
  interpretation: { code: "INT", label: "Reasoned interpretation" },
  not_established: { code: "N/E", label: "Not established by sources" },
};

export function CitationChip({ c, onOpen, active }: { c: Citation; onOpen: (c: Citation) => void; active: boolean }) {
  return (
    <button
      className={`cite ${active ? "active" : ""}`}
      onClick={() => onOpen(c)}
      title={`${c.document_title}, page ${c.page_number}: "${c.quote}"`}
    >
      <span className="mono">{c.source_id}</span>
      <span className="mono">{c.document_identifier ?? c.document_title.slice(0, 24)} · p.{c.page_number}</span>
    </button>
  );
}

export function AnswerView({
  payload, onOpenCitation, activeQuote,
}: { payload: AnswerPayload; onOpenCitation: (c: Citation) => void; activeQuote?: string }) {
  const [showDiag, setShowDiag] = useState(false);
  // Older saved answers may lack newer fields, so read them defensively.
  const r = payload.retrieval;
  const v = payload.verification as AnswerPayload["verification"] | undefined;
  const statements = payload.statements ?? [];
  return (
    <div className="answer">
      {payload.insufficient_evidence && (
        <div className="banner banner-info">The indexed sources do not fully answer this question.</div>
      )}
      {r?.channels && !r.channels.some((c) => c.startsWith("vector")) && (
        <div className="banner banner-info">
          Semantic search was unavailable for this answer (the embedding service is busy or out of quota), so it was
          found with keyword and reference search only.
        </div>
      )}
      {(payload.security?.flagged_sources.length ?? 0) > 0 && (
        <div className="banner banner-warn">
          {payload.security!.flagged_sources.join(", ")} contained instruction-like text. It was treated as document content
          only, and quotes of that text are never accepted as evidence.
        </div>
      )}
      <ol className="statements">
        {statements.map((s, i) => (
          <li key={i} className={`statement kind-${s.kind}`}>
            <span className="kind mono" title={(KIND[s.kind] ?? KIND.not_established).label} aria-label={(KIND[s.kind] ?? KIND.not_established).label}>{(KIND[s.kind] ?? KIND.not_established).code}</span>
            <div>
              <p>{s.text}</p>
              {(s.citations?.length ?? 0) > 0 && (
                <div className="cites">
                  {(s.citations ?? []).map((c, j) => (
                    <CitationChip key={j} c={c} onOpen={onOpenCitation} active={activeQuote === c.quote} />
                  ))}
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
      <div className="answer-foot mono faint">
        {v && <span>{v.citations_verified}/{v.citations_proposed} citations verified</span>}
        {(v?.statements_removed ?? 0) > 0 && (
          <span className="warn-text">{v!.statements_removed} unsupported statement(s) withheld</span>
        )}
        {payload.llm && <span>{payload.latency_ms} ms · {payload.llm.provider}</span>}
        {r && <button className="linkish" onClick={() => setShowDiag((v) => !v)} aria-expanded={showDiag}>
          {showDiag ? "Hide retrieval" : "Retrieval details"}
        </button>}
      </div>
      {showDiag && r && (
        <div className="diag">
          <div className="mono faint">query: {r.standalone_query}</div>
          {r.query_identifiers.length > 0 && <div className="mono faint">identifiers: {r.query_identifiers.join(", ")}</div>}
          <div className="mono faint">
            {Object.entries(r.timings_ms).map(([k, v]) => `${k} ${v}ms`).join(" · ")}
          </div>
          <table className="table">
            <thead><tr><th>Src</th><th>Document</th><th>Pg</th><th>Ranks</th><th>Used</th></tr></thead>
            <tbody>
              {r.sources.map((s) => (
                <tr key={s.source_id}>
                  <td className="mono">{s.source_id}{s.flags?.length ? <span className="warn-text" title={s.flags.join(", ")}> !</span> : null}</td>
                  <td>{s.document_title}</td>
                  <td className="mono">{s.page_number}</td>
                  <td className="mono faint">{Object.entries(s.ranks).map(([k, v]) => `${k[0]}${v ?? "–"}`).join(" ")}</td>
                  <td className="mono">{s.used ? "yes" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {payload.removed_statements.length > 0 && (
            <div className="faint">
              Withheld: {payload.removed_statements.map((s) => `"${s.text}"`).join("; ")}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
