import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { AuthProvider, useAuth } from "./lib/auth";
import { Shell } from "./components/Shell";
import { Login } from "./features/auth/Login";
import { ResearchWorkspace } from "./features/research/ResearchWorkspace";
import { Repository } from "./features/repository/Repository";
import { DocumentExplorer } from "./features/documents/DocumentExplorer";
import { History } from "./features/history/History";
import { Compare } from "./features/compare/Compare";
import { Settings } from "./features/settings/Settings";

const SHORTCUTS: Record<string, string> = { r: "/", c: "/compare", k: "/repository", d: "/documents", h: "/history", s: "/settings" };

function KeyboardNav() {
  const navigate = useNavigate();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (!e.altKey || el.closest("input, textarea, select")) return;
      const to = SHORTCUTS[e.key.toLowerCase()];
      if (to) { e.preventDefault(); navigate(to); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);
  return null;
}

function Routed() {
  const { email, ready } = useAuth();
  if (!ready) return <div className="progress-line" aria-label="Loading" />;
  if (!email) return <Login />;
  return (
    <Shell>
      <KeyboardNav />
      <Routes>
        <Route path="/" element={<ResearchWorkspace />} />
        <Route path="/compare" element={<Compare />} />
        <Route path="/repository" element={<Repository />} />
        <Route path="/documents" element={<DocumentExplorer />} />
        <Route path="/documents/:id" element={<DocumentExplorer />} />
        <Route path="/history" element={<History />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Shell>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routed />
      </AuthProvider>
    </BrowserRouter>
  );
}
