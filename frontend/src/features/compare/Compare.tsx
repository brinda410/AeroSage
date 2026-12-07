import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import type { DocumentRecord, EvidenceTarget, Passage } from "../../lib/types";
import { DocumentViewer } from "../documents/DocumentViewer";
import { EmptyState } from "../../components/EmptyState";
import { ErrorBanner } from "../../components/ErrorBanner";

const MAX_DOCS = 4;
const PER_DOC = 3;

interface Column {
  doc: DocumentRecord;
  passages: Passage[];
}

export function Compare() {
  const [docs, setDocs] = useState<DocumentRecord[] | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [question, setQuestion] = useState("");
  const [columns, setColumns] = useState<Column[] | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [target, setTarget] = useState<EvidenceTarget | null>(null);

  useEffect(() => {
    api.documents().then((all) => setDocs(all.filter((d) => d.versions.some((v) => v.status === "ready")))).catch(setError);
  }, []);

  const toggle = (id: string, on: boolean) =>
    setSelected((s) => (on ? (s.length < MAX_DOCS ? [...s, id] : s) : s.filter((x) => x !== id)));

  const run = async (e: FormEvent) => {
    e.preventDefault();
    if (selected.length < 2 || question.trim().length < 2 || !docs) return;
    setRunning(true);
    setError(null);
    setTarget(null);
    try {
      const chosen = selected.map((id) => docs.find((d) => d.id === id)!);
      const results = await Promise.all(chosen.map((d) => api.search(question.trim(), { documentIds: [d.id], k: PER_DOC })));
      setColumns(chosen.map((doc, i) => ({ doc, passages: results[i].passages })));
    } catch (err) {
      setError(err);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="compare">
      <header className="col-head">
        <div><div className="label">Side-by-side evidence</div><h1 className="display h1">Compare</h1></div>
        {selected.length >= 2 && (
          <Link className="btn btn-ghost" to={`/?docs=${selected.join(",")}`}>Ask across these in Research</Link>
        )}
      </header>
      <ErrorBanner error={error} />
      {docs?.length === 0 && <EmptyState title="No ready documents" action={<Link className="btn" to="/repository">Upload documents</Link>} />}
      {docs && docs.length > 0 && (
        <form className="compare-form panel" onSubmit={run}>
          <fieldset>
            <legend className="label">Documents ({selected.length}/{MAX_DOCS}, pick at least 2)</legend>
            <div className="compare-picks">
              {docs.map((d) => (
                <label key={d.id} className={selected.includes(d.id) ? "on" : undefined}>
                  <input type="checkbox" checked={selected.includes(d.id)}
                         disabled={!selected.includes(d.id) && selected.length >= MAX_DOCS}
                         onChange={(e) => toggle(d.id, e.target.checked)} />
                  <span>{d.title}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div className="compare-ask">
            <input className="input" aria-label="Topic to compare" placeholder="Topic to compare, e.g. inspection interval for fan blades"
                   value={question} onChange={(e) => setQuestion(e.target.value)} />
            <button className="btn btn-primary" disabled={running || selected.length < 2 || question.trim().length < 2}>
              {running ? "Searching" : "Compare"}
            </button>
          </div>
        </form>
      )}
      {running && <div className="progress-line" aria-label="Searching" />}
      {columns && (
        <div className="compare-grid" style={{ gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))` }}>
          {columns.map(({ doc, passages }) => (
            <section key={doc.id} className="compare-col" aria-label={doc.title}>
              <h2 className="display">{doc.title}</h2>
              {doc.identifier && <div className="mono faint">{doc.identifier}</div>}
              {passages.length === 0 && <p className="faint">Nothing in this document matches the topic.</p>}
              {passages.map((p) => (
                <button key={p.chunk_id} className="hit"
                        onClick={() => setTarget({ documentId: p.document_id, versionId: p.version_id, page: p.page_number, quote: p.text.slice(0, 160) })}>
                  <span className="mono faint">p.{p.page_number}{p.heading ? ` · ${p.heading}` : ""}</span>
                  <span>{p.text.length > 320 ? `${p.text.slice(0, 320)}…` : p.text}</span>
                </button>
              ))}
            </section>
          ))}
        </div>
      )}
      {target && <div className="compare-viewer"><DocumentViewer key={`${target.documentId}-${target.page}`} target={target} compact /></div>}
    </div>
  );
}
