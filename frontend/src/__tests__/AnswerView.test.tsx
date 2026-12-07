import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AnswerView } from "../features/research/AnswerView";
import type { AnswerPayload } from "../lib/types";

const payload: AnswerPayload = {
  insufficient_evidence: false,
  statements: [
    {
      kind: "documented",
      text: "The trunnion fitting must be inspected within 100 hours.",
      citations: [{ source_id: "S1", quote: "Within 100 hours time-in-service", document_id: "d1", version_id: "v1",
        document_title: "Example AD", document_identifier: "AD 2099-01-01", page_number: 2 }],
    },
    { kind: "not_established", text: "The sources do not state the cost of compliance.", citations: [] },
  ],
  removed_statements: [{ text: "Inspect every 10 hours.", reason: "no citation quote matched its source" }],
  verification: { citations_proposed: 2, citations_verified: 1, statements_removed: 1 },
  retrieval: { standalone_query: "trunnion", query_identifiers: [], channels: ["fulltext"], timings_ms: { fulltext: 2 },
    sources: [{ source_id: "S1", document_id: "d1", document_title: "Example AD", page_number: 2, score: 0.03, ranks: { fulltext: 1 }, used: true }] },
  llm: { provider: "ollama", model: "llama3.1:8b" },
  latency_ms: 812,
};

describe("AnswerView", () => {
  it("labels statement kinds and verification results", () => {
    render(<AnswerView payload={payload} onOpenCitation={() => {}} />);
    expect(screen.getByLabelText("Documented in source")).toHaveTextContent("DOC");
    expect(screen.getByLabelText("Not established by sources")).toHaveTextContent("N/E");
    expect(screen.getByText("1/2 citations verified")).toBeInTheDocument();
    expect(screen.getByText(/1 unsupported statement/)).toBeInTheDocument();
  });

  it("opens the cited page", async () => {
    const onOpen = vi.fn();
    render(<AnswerView payload={payload} onOpenCitation={onOpen} />);
    await userEvent.click(screen.getByRole("button", { name: /AD 2099-01-01 · p\.2/ }));
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ page_number: 2, document_id: "d1" }));
  });

  it("shows retrieval transparency on demand", async () => {
    render(<AnswerView payload={payload} onOpenCitation={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "Retrieval details" }));
    expect(screen.getByText("query: trunnion")).toBeInTheDocument();
    expect(screen.getByText(/Withheld/)).toBeInTheDocument();
  });
});

describe("AnswerView security notice", () => {
  it("warns when a source contained instruction-like text", () => {
    const flagged: AnswerPayload = {
      ...payload,
      security: { flagged_sources: ["S1"] },
      retrieval: { ...payload.retrieval, sources: [{ ...payload.retrieval.sources[0], flags: ["override"] }] },
    };
    render(<AnswerView payload={flagged} onOpenCitation={() => {}} />);
    expect(screen.getByText(/S1 contained instruction-like text/)).toBeInTheDocument();
  });

  it("renders an older saved answer that lacks verification and retrieval fields", () => {
    const legacy = { statements: [{ kind: "documented", text: "Inspect the fitting.", citations: [] }] } as unknown as AnswerPayload;
    render(<AnswerView payload={legacy} onOpenCitation={() => {}} />);
    expect(screen.getByText("Inspect the fitting.")).toBeInTheDocument();
    expect(screen.queryByText(/citations verified/)).toBeNull();
  });

  it("says when an answer was found without semantic search", () => {
    const keywordOnly = { ...payload, retrieval: { ...payload.retrieval!, channels: ["fulltext", "identifier"] } } as AnswerPayload;
    render(<AnswerView payload={keywordOnly} onOpenCitation={() => {}} />);
    expect(screen.getByText(/Semantic search was unavailable/)).toBeInTheDocument();
  });
});
