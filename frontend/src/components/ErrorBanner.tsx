import { ApiError } from "../lib/api";

export function ErrorBanner({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  const rid = error instanceof ApiError ? error.requestId : undefined;
  return (
    <div className="banner" role="alert">
      <div style={{ flex: 1 }}>
        {message}
        {rid && <div className="faint mono">request {rid}</div>}
      </div>
      {onRetry && <button className="btn btn-ghost" onClick={onRetry}>Retry</button>}
    </div>
  );
}
