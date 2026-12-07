import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../lib/api";
import { findQuote } from "../../lib/highlight";
import { CATEGORY_LABELS, type DocumentRecord, type EvidenceTarget, type Page } from "../../lib/types";
import { ErrorBanner } from "../../components/ErrorBanner";

export function DocumentViewer({ target, compact = false }: { target: EvidenceTarget; compact?: boolean }) {
  const [doc, setDoc] = useState<DocumentRecord | null>(null);
  const [page, setPage] = useState<Page | null>(null);
  const [pageNo, setPageNo] = useState(target.page);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const markRef = useRef<HTMLElement | null>(null);

  useEffect(() => setPageNo(target.page), [target.documentId, target.page, target.quote]);

  useEffect(() => {
    api.document(target.documentId).then(setDoc).catch(setError);
  }, [target.documentId]);

  useEffect(() => {
    setLoading(true);
    setError(null);
    api.pages(target.documentId, pageNo, 1, target.versionId)
      .then((p) => setPage(p[0] ?? null))
      .catch(setError)
      .finally(() => setLoading(false));
  }, [target.documentId, target.versionId, pageNo]);

  const version = doc?.versions.find((v) => v.id === target.versionId) ?? doc?.versions.filter((v) => v.status === "ready").at(-1);
  const pageCount = version?.page_count ?? 1;
  const quote = pageNo === target.page ? target.quote : undefined;
  const span = useMemo(() => (page && quote ? findQuote(page.text, quote) : null), [page, quote]);

  useEffect(() => {
    markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [span]);

  async function openOriginal() {
    try {
      const blob = await api.file(target.documentId, version?.id);
      const url = URL.createObjectURL(blob);
      window.open(`${url}#page=${pageNo}`, "_blank", "noopener");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      setError(e);
    }
  }

  return (
    <section className={`viewer ${compact ? "viewer-compact" : ""}`} aria-label="Document viewer">
      <header className="viewer-head">
        <div className="viewer-meta">
          <div className="label">{doc ? CATEGORY_LABELS[doc.category] : "Document"}</div>
          <h2 className="display viewer-title">{doc?.title ?? "Loading"}</h2>
          <div className="mono faint">
            {doc?.identifier && <span>{doc.identifier} · </span>}
            {version && <span>v{version.version_number} · {version.page_count} pp · sha {version.sha256.slice(0, 10)}</span>}
          </div>
        </div>
        <div className="viewer-nav">
          <button className="btn btn-icon" aria-label="Previous page" disabled={pageNo <= 1} onClick={() => setPageNo((p) => p - 1)}>‹</button>
          <label className="mono pageno">
            <span className="visually-hidden">Page</span>
            <input
              className="input"
              type="number"
              min={1}
              max={pageCount}
              value={pageNo}
              onChange={(e) => setPageNo(Math.min(pageCount, Math.max(1, Number(e.target.value) || 1)))}
            />
            <span className="faint">/ {pageCount}</span>
          </label>
          <button className="btn btn-icon" aria-label="Next page" disabled={pageNo >= pageCount} onClick={() => setPageNo((p) => p + 1)}>›</button>
          <button className="btn btn-ghost" onClick={openOriginal}>Original PDF</button>
        </div>
      </header>
      {loading && <div className="progress-line" aria-label="Loading page" />}
      <ErrorBanner error={error} />
      {quote && page && !span && (
        <div className="banner banner-info">The quoted passage could not be located in this page's text layout.</div>
      )}
      <article className="page" tabIndex={0} aria-label={`Page ${pageNo} text`}>
        {page && (span ? (
          <>
            {page.text.slice(0, span[0])}
            <mark ref={markRef}>{page.text.slice(span[0], span[1])}</mark>
            {page.text.slice(span[1])}
          </>
        ) : page.text || <span className="faint">This page has no extractable text.</span>)}
      </article>
    </section>
  );
}
