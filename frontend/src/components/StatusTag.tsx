import type { VersionStatus } from "../lib/types";

const TONE: Record<VersionStatus, string> = { queued: "tag-neutral", processing: "tag-warn", ready: "tag-ok", failed: "tag-fail" };
const TEXT: Record<VersionStatus, string> = { queued: "QUEUED", processing: "PROCESSING", ready: "READY", failed: "FAILED" };

export function StatusTag({ status, stalled = false }: { status: VersionStatus; stalled?: boolean }) {
  if (stalled) return <span className="tag tag-fail" role="status">STALLED</span>;
  return <span className={`tag ${TONE[status]}`} role="status">{TEXT[status]}</span>;
}
