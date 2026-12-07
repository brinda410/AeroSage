import { useEffect, useState, type CSSProperties, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../../lib/api";
import { CATEGORY_LABELS, type DocumentRecord, type EvidenceTarget, type SearchResponse } from "../../lib/types";
import { EmptyState } from "../../components/EmptyState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { StatusTag } from "../../components/StatusTag";
import { Splitter } from "../../components/Splitter";
import { usePersistedNumber } from "../../lib/usePersistedNumber";
import { DocumentViewer } from "./DocumentViewer";

/** Only http(s) links are rendered as links, so a stored javascript: URL can never run. */
export function safeHref(url: string): boolean {
  try {
    return ["http:", "https:"].includes(new URL(url).protocol);
  } catch {
    return false;
  }
}

export function DocumentExplorer() {
  const [listWidth, setListWidth] = usePersistedNumber("aerosage.split.documents", 300, 220, 560);
  const { id } = useParams();
  const navigate = useNavigate();
  const [docs, setDocs] = useState<DocumentRecord[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const [searching, setSearching] = useState(false);

  useEffect(() => { api.documents().then(setDocs).catch(setError); }, []);
  useEffect(() => {
    setResults(null);
    setTarget(id ? { documentId: id, page: 1 } : null);
  }, [id]);

  const doc = docs?.find((d) => d.id === id);
  const version = doc?.versions.at(-1);

  async function search(e: FormEvent) {
    e.preventDefault();
    if (!q.trim()) return;
    setSearching(true);
    try {
      setResults(await api.search(q, { documentIds: id ? [id] : undefined, k: 20 }));
    } catch (err) {
      setError(err);
    } finally {
      setSearching(false);
    }
  }

  return (
    <div className="explorer" style={{ "--list-width": `${listWidth}px` } as CSSProperties}>
      <aside className="explorer-list" aria-label="Documents">
        <header className="col-head"><div><div className="label">Document explorer</div><h1 className="display h1">Documents</h1></div></header>
        <ErrorBanner error={error} />
        {docs?.length === 0 && <EmptyState title="No documents" />}
        <ul className="doc-list">
          {docs?.map((d) => (
            <li key={d.id}>
              <button className={`doc-item ${d.id === id ? "active" : ""}`} onClick={() => navigate(`/documents/${d.id}`)}>
                <span className="mono faint">{d.identifier ?? CATEGORY_LABELS[d.category]}</span>
                <span>{d.title}</span>
                <StatusTag status={d.versions.at(-1)!.status} />
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <Splitter
        label="Resize document list"
        value={listWidth}
        min={220}
        max={560}
        step={16}
        fromPointer={(x) => x}
        onChange={setListWidth}
        onReset={() => setListWidth(300)}
      />

      <section className="explorer-main">
        {!doc && <EmptyState title="Select a document"><p className="muted">Browse metadata, search within the text and read pages.</p></EmptyState>}
        {doc && version && (
          <>
            <dl className="meta-grid mono">
              <div><dt>Category</dt><dd>{CATEGORY_LABELS[doc.category]}</dd></div>
              <div><dt>Identifier</dt><dd>{doc.identifier ?? "–"}</dd></div>
              <div><dt>Version</dt><dd>v{version.version_number} of {doc.versions.length}</dd></div>
              <div><dt>Revision</dt><dd>{version.extracted_metadata.revision ?? "–"}</dd></div>
              <div><dt>Effective</dt><dd>{version.extracted_metadata.effective_date ?? "–"}</dd></div>
              <div><dt>Chunks</dt><dd>{version.extracted_metadata.chunk_count ?? "–"}</dd></div>
              <div className="wide"><dt>References found</dt><dd>{version.extracted_metadata.identifiers?.slice(0, 14).join("  ") || "–"}</dd></div>
              {version.source_url && <div className="wide"><dt>Source</dt><dd>{safeHref(version.source_url)
                ? <a href={version.source_url} target="_blank" rel="noreferrer noopener">{version.source_url}</a>
                : version.source_url}</dd></div>}
            </dl>
            <form className="inline-search" onSubmit={search} role="search">
              <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search within this document" aria-label="Search within document" />
              <button className="btn" disabled={searching}>Search</button>
            </form>
            {results && (
              <ol className="hits">
                {results.passages.length === 0 && <li className="faint">No matching passages.</li>}
                {results.passages.map((p) => (
                  <li key={p.chunk_id}>
                    <button className="hit" onClick={() => setTarget({ documentId: p.document_id, versionId: p.version_id, page: p.page_number, quote: p.text.slice(0, 160) })}>
                      <span className="mono faint">p.{p.page_number}{p.heading ? ` · ${p.heading}` : ""}</span>
                      <span>{p.text.slice(0, 220)}{p.text.length > 220 ? "…" : ""}</span>
                    </button>
                  </li>
                ))}
              </ol>
            )}
            {version.status === "ready" && target ? <DocumentViewer target={target} compact /> : (
              <div className="banner banner-info">This version is {version.status}. Pages are available once processing completes.</div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
