import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import type { ConversationSummary } from "../../lib/types";
import { EmptyState } from "../../components/EmptyState";
import { ErrorBanner } from "../../components/ErrorBanner";
import { conversationToMarkdown } from "./exportMarkdown";

const time = new Intl.DateTimeFormat(undefined, { timeStyle: "short" });
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

function groupLabel(iso: string): string {
  const d = new Date(iso);
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const diffDays = Math.floor((start.getTime() - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000);
  if (diffDays <= 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays < 7) return "This week";
  return day.format(d);
}

async function download(id: string) {
  const detail = await api.conversation(id);
  const url = URL.createObjectURL(new Blob([conversationToMarkdown(detail)], { type: "text/markdown" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: `${detail.title.slice(0, 60).replace(/[^\w-]+/g, "_")}.md` });
  a.click();
  URL.revokeObjectURL(url);
}

export function History() {
  const [items, setItems] = useState<ConversationSummary[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [filter, setFilter] = useState("");
  const [confirming, setConfirming] = useState<string | null>(null);
  const load = () => api.conversations().then(setItems).catch(setError);
  useEffect(() => { void load(); }, []);

  const groups = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const shown = (items ?? []).filter((c) => !f || c.title.toLowerCase().includes(f)
      || (c.cited_documents ?? []).some((d) => d.toLowerCase().includes(f)));
    const out = new Map<string, ConversationSummary[]>();
    for (const c of shown) out.set(groupLabel(c.updated_at), [...(out.get(groupLabel(c.updated_at)) ?? []), c]);
    return out;
  }, [items, filter]);

  const remove = (id: string) => api.deleteConversation(id).then(() => { setConfirming(null); return load(); }).catch(setError);

  return (
    <div className="page-layout">
      <header className="col-head"><div><div className="label">Investigation history</div><h1 className="display h1">History</h1></div></header>
      <ErrorBanner error={error} onRetry={load} />
      {items?.length === 0 && <EmptyState title="No investigations yet" action={<Link className="btn" to="/">Start one</Link>} />}
      {items && items.length > 0 && (
        <>
          <div className="history-tools">
            <input className="input" aria-label="Filter investigations" placeholder="Filter by question or cited document"
                   value={filter} onChange={(e) => setFilter(e.target.value)} />
          </div>
          {groups.size === 0 && <p className="faint history-group">No investigation matches “{filter}”.</p>}
          {[...groups].map(([label, convs]) => (
            <section key={label} className="history-group" aria-label={label}>
              <h2 className="label">{label}</h2>
              {convs.map((c) => (
                <div key={c.id} className="history-row">
                  <div>
                    <Link to={`/?c=${c.id}`}>{c.title}</Link>
                    <div className="meta mono faint">
                      <span>{time.format(new Date(c.updated_at))}</span>
                      <span>{c.question_count ?? 0} question{c.question_count === 1 ? "" : "s"}</span>
                      {(c.cited_documents ?? []).slice(0, 3).map((d) => <span key={d} className="tag">{d}</span>)}
                      {(c.cited_documents?.length ?? 0) > 3 && <span>+{c.cited_documents.length - 3} more</span>}
                    </div>
                  </div>
                  <div className="actions">
                    <button className="btn btn-ghost btn-sm" onClick={() => download(c.id).catch(setError)}>Export</button>
                    {confirming === c.id ? (
                      <>
                        <button className="btn btn-sm btn-danger" onClick={() => remove(c.id)}>Confirm delete</button>
                        <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(null)}>Keep</button>
                      </>
                    ) : (
                      <button className="btn btn-ghost btn-sm btn-danger" onClick={() => setConfirming(c.id)}>Delete</button>
                    )}
                  </div>
                </div>
              ))}
            </section>
          ))}
        </>
      )}
    </div>
  );
}
