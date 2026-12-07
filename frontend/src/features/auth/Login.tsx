import { useState, type FormEvent } from "react";
import { useAuth } from "../../lib/auth";
import { ErrorBanner } from "../../components/ErrorBanner";

export function Login() {
  const { signIn } = useAuth();
  const [mode, setMode] = useState<"in" | "up">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password, mode === "up");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-copy">
        <div className="brand"><img src="/mark.svg" alt="" width={40} height={40} /><span className="display wordmark">AERO<b>SAGE</b></span></div>
        <h1 className="display login-title">Aviation document research with page-level evidence.</h1>
        <p className="muted">Index airworthiness directives, regulations, accident reports and maintenance references. Ask in text or by voice; every documented statement links to the page it came from.</p>
        <dl className="login-specs mono">
          <div><dt>Retrieval</dt><dd>full-text · vectors · identifier match</dd></div>
          <div><dt>Citations</dt><dd>quotes verified against source pages</dd></div>
          <div><dt>Scope</dt><dd>research support, not maintenance approval</dd></div>
        </dl>
      </section>
      <form className="panel login-form" onSubmit={submit}>
        <h2 className="label">{mode === "in" ? "Sign in" : "Create account"}</h2>
        <label className="field"><span className="label">Email</span>
          <input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="field"><span className="label">Password</span>
          <input className="input" type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} minLength={10} required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {mode === "up" && <p className="faint">At least 10 characters.</p>}
        <ErrorBanner error={error} />
        <button className="btn btn-primary" disabled={busy}>{busy ? "Working" : mode === "in" ? "Sign in" : "Create account"}</button>
        <button type="button" className="linkish" onClick={() => setMode(mode === "in" ? "up" : "in")}>
          {mode === "in" ? "No account? Create one" : "Have an account? Sign in"}
        </button>
      </form>
    </div>
  );
}
