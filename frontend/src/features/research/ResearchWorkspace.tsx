import { useCallback, useEffect, useRef, useState, type CSSProperties, type FormEvent, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useDocuments } from "../../lib/useDocuments";
import { api } from "../../lib/api";
import type { AnswerPayload, Citation, DocumentRecord, EvidenceTarget, Message } from "../../lib/types";
import { useVoice } from "../../lib/useVoice";
import { EmptyState } from "../../components/EmptyState";
import { Icon } from "../../components/Icon";
import { ErrorBanner } from "../../components/ErrorBanner";
import { Splitter } from "../../components/Splitter";
import { usePersistedNumber } from "../../lib/usePersistedNumber";
import { DocumentViewer } from "../documents/DocumentViewer";
import { AnswerView } from "./AnswerView";
import { getVoicePrefs } from "../settings/voicePrefs";

function spokenSummary(p: AnswerPayload): string {
  const docs = p.statements.filter((s) => s.kind !== "not_established").slice(0, 3).map((s) => s.text);
  if (!docs.length) return p.statements[0]?.text ?? "";
  return docs.join(" ");
}

const SPLIT_DEFAULT = 46;
const SPLIT_MIN = 30;
const SPLIT_MAX = 70;

export function ResearchWorkspace() {
  const [split, setSplit] = usePersistedNumber("aerosage.split.research", SPLIT_DEFAULT, SPLIT_MIN, SPLIT_MAX);
  const [params, setParams] = useSearchParams();
  const conversationId = params.get("c");
  const [messages, setMessages] = useState<Message[]>([]);
  const [scope, setScope] = useState<string[]>(() => params.get("docs")?.split(",").filter(Boolean) ?? []);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [evidence, setEvidence] = useState<EvidenceTarget | null>(null);
  const threadRef = useRef<HTMLDivElement>(null);
  const voicePrefs = getVoicePrefs();
  const autoSendRef = useRef(false);

  const voice = useVoice({
    onTranscript: (text, final) => {
      setDraft(text);
      if (final && text) autoSendRef.current = true;
    },
  });

  const { docs } = useDocuments(setError);

  useEffect(() => {
    if (!conversationId) {
      setMessages([]);
      return;
    }
    api.conversation(conversationId).then((c) => setMessages(c.messages)).catch(setError);
  }, [conversationId]);

  useEffect(() => {
    threadRef.current?.scrollTo({ top: threadRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, pending]);

  const openCitation = useCallback((c: Citation) => {
    setEvidence({ documentId: c.document_id, versionId: c.version_id, page: c.page_number, quote: c.quote });
  }, []);

  const send = useCallback(async (text: string) => {
    const content = text.trim();
    if (!content || pending) return;
    setError(null);
    setPending(content);
    setDraft("");
    try {
      let id = conversationId;
      if (!id) {
        id = (await api.createConversation()).id;
        setParams({ c: id }, { replace: true });
      }
      const reply = await api.ask(id, content, scope);
      const now = new Date().toISOString();
      setMessages((m) => [...m, { id: -Date.now(), role: "user", content, payload: {}, created_at: now }, reply]);
      const payload = reply.payload as AnswerPayload;
      const first = payload.statements.flatMap((s) => s.citations)[0];
      if (first) openCitation(first);
      if (voicePrefs.speakAnswers) voice.speak(spokenSummary(payload), voicePrefs.rate);
    } catch (e) {
      setError(e);
      setDraft(content);
    } finally {
      setPending(null);
    }
  }, [conversationId, pending, scope, setParams, openCitation, voice, voicePrefs.speakAnswers, voicePrefs.rate]);

  useEffect(() => {
    if (autoSendRef.current && voice.state !== "listening") {
      autoSendRef.current = false;
      if (voicePrefs.autoSend) void send(draft);
    }
  }, [voice.state, draft, send, voicePrefs.autoSend]);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(draft);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send(draft);
    }
  }

  const readyDocs = docs?.filter((d) => d.versions.some((v) => v.status === "ready")) ?? [];

  return (
    <div className="workspace" style={{ "--split": `${split}%` } as CSSProperties}>
      <section className="thread-col" aria-label="Research conversation">
        <header className="col-head">
          <div>
            <div className="label">Research workspace</div>
            <h1 className="display h1">{conversationId ? "Investigation" : "New investigation"}</h1>
          </div>
          <button className="btn" onClick={() => { setParams({}); setEvidence(null); }} disabled={!conversationId}>New</button>
        </header>

        <div className="scope">
          <span className="label">Scope</span>
          <details className="scope-picker">
            <summary className="mono">{scope.length ? `${scope.length} of ${readyDocs.length} documents` : `All ready documents (${readyDocs.length})`}</summary>
            <fieldset>
              <legend className="visually-hidden">Limit research to documents</legend>
              {readyDocs.map((d) => (
                <label key={d.id} className="check">
                  <input
                    type="checkbox"
                    checked={scope.includes(d.id)}
                    onChange={(e) => setScope((s) => (e.target.checked ? [...s, d.id] : s.filter((x) => x !== d.id)))}
                  />
                  <span className="mono faint">{d.identifier ?? "—"}</span>
                  <span>{d.title}</span>
                </label>
              ))}
              {scope.length > 0 && <button type="button" className="linkish" onClick={() => setScope([])}>Clear selection</button>}
            </fieldset>
          </details>
        </div>

        <div className="thread" ref={threadRef} aria-live="polite">
          {docs && readyDocs.length === 0 && !messages.length && (
            <EmptyState
              title="No indexed documents yet"
              action={<Link className="btn btn-primary" to="/repository">Open repository</Link>}
            >
              <ol className="onboarding">
                <li>Upload ADs, regulations, NTSB reports or maintenance references as PDF.</li>
                <li>Wait for each version to show <span className="tag tag-ok">READY</span>.</li>
                <li>Ask questions here by typing or with the microphone. Every documented statement links to its page.</li>
              </ol>
            </EmptyState>
          )}
          {readyDocs.length > 0 && !messages.length && !pending && (
            <div className="hero">
              <img src="/mark.svg" alt="" width={52} height={52} />
              <h2 className="display">Ask about your documents</h2>
              <p className="muted">Every documented statement quotes the page it came from. Type below or use the microphone.</p>
              <div className="suggestions">
                {suggestionsFor(readyDocs).map((q) => (
                  <button key={q} className="suggestion" onClick={() => void send(q)} disabled={!!pending}>
                    <Icon name="quote" size={16} />
                    <span>{q}</span>
                    <Icon name="arrow" size={16} />
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) =>
            m.role === "user" ? (
              <div key={m.id} className="turn turn-user"><span className="label">Question</span><p>{m.content}</p></div>
            ) : (
              <div key={m.id} className="turn turn-assistant">
                <span className="label">Findings</span>
                <AnswerView payload={m.payload as AnswerPayload} onOpenCitation={openCitation} activeQuote={evidence?.quote} />
              </div>
            ),
          )}
          {pending && (
            <div className="turn turn-user pending">
              <span className="label">Question</span>
              <p>{pending}</p>
              <div className="progress-line" />
              <span className="faint mono">Retrieving and verifying evidence</span>
            </div>
          )}
        </div>

        <ErrorBanner error={error} />
        {voice.error && <div className="banner" role="alert">{voice.error}</div>}

        <form className="composer" onSubmit={onSubmit}>
          <label htmlFor="q" className="visually-hidden">Question</label>
          <textarea
            id="q"
            className="textarea"
            rows={3}
            placeholder={voice.state === "listening" ? "Listening…" : "Ask about inspections, requirements, findings or references"}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={!!pending}
          />
          <div className="composer-bar">
            <VoiceControl voice={voice} />
            <span className="faint mono hint">Enter to send · Shift+Enter new line</span>
            <button type="submit" className="btn btn-primary" disabled={!draft.trim() || !!pending}>Ask</button>
          </div>
        </form>
      </section>

      <Splitter
        label="Resize conversation and evidence"
        value={split}
        min={SPLIT_MIN}
        max={SPLIT_MAX}
        fromPointer={(x, width) => (x / width) * 100}
        onChange={setSplit}
        onReset={() => setSplit(SPLIT_DEFAULT)}
      />

      <section className="evidence-col" aria-label="Evidence">
        {evidence ? (
          <DocumentViewer target={evidence} />
        ) : (
          <div className="hero hero-quiet">
            <span className="hero-icon"><Icon name="documents" size={26} /></span>
            <h2 className="display">Evidence</h2>
            <p className="muted">Select a citation to open the source page with the quoted passage highlighted.</p>
          </div>
        )}
      </section>
    </div>
  );
}

function VoiceControl({ voice }: { voice: ReturnType<typeof useVoice> }) {
  if (voice.state === "speaking") {
    return <button type="button" className="btn voice speaking" onClick={voice.stopSpeaking}>■ Stop reading</button>;
  }
  if (voice.state === "listening") {
    return (
      <button type="button" className="btn voice listening" onClick={voice.stopListening} aria-pressed="true">
        <span className="meter" aria-hidden="true"><i /><i /><i /></span> Listening, tap to stop
      </button>
    );
  }
  return (
    <button
      type="button"
      className="btn voice"
      onClick={voice.startListening}
      disabled={!voice.sttSupported}
      title={voice.sttSupported ? "Speak your question" : "Voice input needs Chrome, Edge or Safari"}
    >
      ● Voice
    </button>
  );
}


/** Starter questions that name real documents, so they can actually be answered from the repository. */
function suggestionsFor(docs: DocumentRecord[]): string[] {
  const ids = (category: string) =>
    docs.filter((d) => d.category === category && d.identifier).map((d) => d.identifier as string);
  const ads = ids("airworthiness_directive");
  const reports = ids("ntsb_report");
  const out: string[] = [];
  if (ads[0]) out.push(`What inspection does ${ads[0]} require, and at what interval?`);
  if (reports[0]) out.push(`What was the probable cause in ${reports[0]}?`);
  if (ads.length > 1) out.push(`Compare the compliance times in ${ads[0]} and ${ads[1]}.`);
  if (!out.length) out.push("What inspections do these documents require, and at what interval?");
  return out;
}
