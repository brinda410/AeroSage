import { useCallback, useEffect, useRef, useState, type CSSProperties, type DragEvent, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { CATEGORY_LABELS, type DocumentRecord, type SourceCategory } from "../../lib/types";
import { EmptyState } from "../../components/EmptyState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { StatusTag } from "../../components/StatusTag";
import { Splitter } from "../../components/Splitter";
import { usePersistedNumber } from "../../lib/usePersistedNumber";

const MB = 1024 * 1024;
/* Grid padding (32px) plus half the column gap, so the handle tracks the pointer. */
const GRID_OFFSET = 38;

export function Repository() {
  const [formWidth, setFormWidth] = usePersistedNumber("aerosage.split.repository", 320, 260, 560);
  const [docs, setDocs] = useState<DocumentRecord[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [uploadError, setUploadError] = useState<unknown>(null);
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState<SourceCategory | "">("");
  const [title, setTitle] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [versionOf, setVersionOf] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  const load = useCallback(() => api.documents().then(setDocs).catch(setError), []);
  useEffect(() => { void load(); }, [load]);

  const inFlight = docs?.some((d) => d.versions.some((v) => v.status === "queued" || v.status === "processing"));
  useEffect(() => {
    if (!inFlight) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [inFlight, load]);

  function remove(id: string) {
    setConfirming(null);
    api.deleteDocument(id).then(load).catch(setError);
  }

  function pick(f: File | undefined) {
    setUploadError(null);
    if (!f) return;
    if (f.type && f.type !== "application/pdf") return setUploadError(new Error("Only PDF files are accepted."));
    if (f.size > 40 * MB) return setUploadError(new Error("Files are limited to 40 MB."));
    setFile(f);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setUploadError(null);
    try {
      await api.upload(file, { category: category || undefined, title: title || undefined, documentId: versionOf || undefined, sourceUrl: sourceUrl || undefined });
      setFile(null); setTitle(""); setSourceUrl(""); setVersionOf(""); setCategory("");
      if (inputRef.current) inputRef.current.value = "";
      await load();
    } catch (err) {
      setUploadError(err);
    } finally {
      setBusy(false);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  }

  return (
    <div className="page-layout">
      <header className="col-head">
        <div>
          <div className="label">Knowledge repository</div>
          <h1 className="display h1">Sources</h1>
        </div>
      </header>

      <div className="repo-grid" style={{ "--form-width": `${formWidth}px` } as CSSProperties}>
        <form className="panel upload" onSubmit={submit} aria-label="Add a document">
          <div
            className={`drop ${dragging ? "dragging" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <p className="label">PDF</p>
            {file ? (
              <p className="mono">{file.name} · {(file.size / MB).toFixed(1)} MB</p>
            ) : (
              <p className="muted">Drop a PDF here or choose a file. Scanned PDFs without a text layer are rejected.</p>
            )}
            <input ref={inputRef} id="file" type="file" accept="application/pdf,.pdf" onChange={(e) => pick(e.target.files?.[0])} className="visually-hidden" />
            <button type="button" className="btn" onClick={() => inputRef.current?.click()}>{file ? "Choose another" : "Choose file"}</button>
          </div>
          <div className="field">
            <label className="label" htmlFor="cat">Category</label>
            <select id="cat" className="select" value={category} onChange={(e) => setCategory(e.target.value as SourceCategory | "")}>
              <option value="">Detect automatically</option>
              {Object.entries(CATEGORY_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
          <div className="field">
            <label className="label" htmlFor="title">Title</label>
            <input id="title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Taken from the first page if empty" />
          </div>
          <div className="field">
            <label className="label" htmlFor="src">Source URL</label>
            <input id="src" className="input" type="url" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="Where the PDF was published" />
          </div>
          <div className="field">
            <label className="label" htmlFor="ver">New version of</label>
            <select id="ver" className="select" value={versionOf} onChange={(e) => setVersionOf(e.target.value)}>
              <option value="">A new document</option>
              {docs?.map((d) => <option key={d.id} value={d.id}>{d.identifier ? `${d.identifier} · ` : ""}{d.title}</option>)}
            </select>
          </div>
          <ErrorBanner error={uploadError} />
          <button className="btn btn-primary" type="submit" disabled={!file || busy}>{busy ? "Uploading" : "Add to repository"}</button>
        </form>

        <Splitter
          label="Resize upload form"
          value={formWidth}
          min={260}
          max={560}
          step={16}
          fromPointer={(x) => x - GRID_OFFSET}
          onChange={setFormWidth}
          onReset={() => setFormWidth(320)}
        />

        <section className="panel table-wrap repo-list" aria-label="Documents">
          <ErrorBanner error={error} onRetry={load} />
          {docs === null && !error && <div className="progress-line" />}
          {docs?.length === 0 && <EmptyState title="Repository is empty"><p className="muted">Uploaded documents and their processing status appear here.</p></EmptyState>}
          {docs && docs.length > 0 && (
            <table className="table repo-table">
              <thead>
                <tr><th>Document</th><th className="col-cat">Category</th><th className="col-num">Ver</th><th className="col-num">Pages</th><th className="col-status">Status</th><th className="col-act"><span className="visually-hidden">Actions</span></th></tr>
              </thead>
              <tbody>
                {docs.map((d) => {
                  const v = d.versions[d.versions.length - 1];
                  return (
                    <tr key={d.id} data-clickable={v.status === "ready"} onClick={() => v.status === "ready" && navigate(`/documents/${d.id}`)}>
                      <td className="c-doc">
                        <div>{d.title}</div>
                        <div className="mono faint">{d.identifier ?? v.filename}</div>
                        {v.status === "failed" && v.error && <FailureNote error={v.error} />}
                        {v.stalled && <p className="fail-text">Processing stopped partway (the worker was restarted). Retry it, or delete it.</p>}
                      </td>
                      <td className="c-cat">{CATEGORY_LABELS[d.category]}</td>
                      <td className="mono c-ver">v{v.version_number}</td>
                      <td className="mono c-pages" data-n={v.page_count ?? undefined}>{v.page_count ?? "–"}</td>
                      <td className="c-status"><StatusTag status={v.status} stalled={v.stalled} /></td>
                      <td className="c-act">
                        <div className="row-actions" onClick={(e) => e.stopPropagation()}>
                          {confirming === d.id ? (
                            <>
                              <button className="btn btn-sm btn-danger" onClick={() => remove(d.id)}>Confirm delete</button>
                              <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(null)}>Keep</button>
                            </>
                          ) : (
                            <>
                              {(v.status === "failed" || v.stalled) && (
                                <button className="btn btn-sm" onClick={() => api.retry(d.id, v.id).then(load).catch(setError)}>Retry</button>
                              )}
                              <button className="btn btn-ghost btn-sm btn-danger" aria-label={`Delete ${d.title}`} onClick={() => setConfirming(d.id)}>Delete</button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </div>
  );
}


function summarize(error: string): string {
  if (/\b429\b|rate.?limit|quota/i.test(error)) return "The embedding provider's rate limit was reached. Retry in a minute.";
  if (/no extractable text/i.test(error)) return "No text layer found. Scanned PDFs need OCR, which is not supported yet.";
  const first = error.split(/(?<=[.:])\s/)[0];
  return first.length > 140 ? `${first.slice(0, 140)}…` : first;
}

function FailureNote({ error }: { error: string }) {
  const summary = summarize(error);
  return (
    <div className="failure" onClick={(e) => e.stopPropagation()}>
      <p className="fail-text">{summary}</p>
      {summary !== error && (
        <details>
          <summary>Details</summary>
          <pre className="mono">{error}</pre>
        </details>
      )}
    </div>
  );
}
