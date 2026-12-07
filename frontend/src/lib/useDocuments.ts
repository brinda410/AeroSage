import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { DocumentRecord } from "./types";

const POLL_MS = 4000;

/** The signed-in user's documents. Refreshes while any upload is still processing and when the tab regains
 * focus, so pages opened before ingestion finished pick up newly ready documents without a reload. */
export function useDocuments(onError: (e: unknown) => void) {
  const [docs, setDocs] = useState<DocumentRecord[] | null>(null);
  const load = useCallback(() => api.documents().then(setDocs).catch(onError), [onError]);

  useEffect(() => { void load(); }, [load]);

  const busy = docs?.some((d) => d.versions.some((v) => v.status === "queued" || (v.status === "processing" && !v.stalled)));
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [busy, load]);

  useEffect(() => {
    const onFocus = () => void load();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [load]);

  return { docs, reload: load };
}
