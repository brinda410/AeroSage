import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { History } from "../features/history/History";
import { conversationToMarkdown } from "../features/history/exportMarkdown";
import { api } from "../lib/api";
import type { ConversationDetail, ConversationSummary } from "../lib/types";

const now = new Date().toISOString();
const summaries: ConversationSummary[] = [
  { id: "a", title: "Fan blade inspection interval", created_at: now, updated_at: now, question_count: 2, cited_documents: ["AD 2018-09-10"] },
  { id: "b", title: "Wing spar cracks", created_at: "2025-01-02T10:00:00Z", updated_at: "2025-01-02T10:00:00Z", question_count: 1, cited_documents: ["NTSB ERA18FA120"] },
];

describe("History", () => {
  it("groups by day, filters by cited document and confirms before deleting", async () => {
    vi.spyOn(api, "conversations").mockResolvedValue(summaries);
    const del = vi.spyOn(api, "deleteConversation").mockResolvedValue(undefined);
    render(<MemoryRouter><History /></MemoryRouter>);

    const today = await screen.findByRole("region", { name: "Today" });
    expect(within(today).getByText("Fan blade inspection interval")).toBeInTheDocument();
    expect(within(today).getByText("2 questions")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Filter investigations"), "era18");
    expect(screen.queryByText("Fan blade inspection interval")).not.toBeInTheDocument();
    expect(screen.getByText("Wing spar cracks")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(del).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    expect(del).toHaveBeenCalledWith("b");
  });
});

describe("conversationToMarkdown", () => {
  it("writes questions, labelled statements, quotes and a numbered source list", () => {
    const detail: ConversationDetail = {
      id: "a", title: "Fan blades", created_at: now, updated_at: now,
      messages: [
        { id: 1, role: "user", content: "What is the threshold?", payload: {}, created_at: now },
        { id: 2, role: "assistant", content: "", created_at: now, payload: {
          insufficient_evidence: false,
          statements: [{ kind: "documented", text: "Inspect before 20,000 cycles.", citations: [{ source_id: "S1",
            quote: "before the fan blade accumulates 20,000 cycles since new", document_id: "d", version_id: "v",
            document_title: "AD 2018-09-10", document_identifier: null, page_number: 3 }] }],
          removed_statements: [], verification: { citations_proposed: 1, citations_verified: 1, statements_removed: 0 },
          retrieval: { standalone_query: "", query_identifiers: [], channels: [], timings_ms: {}, sources: [] },
          llm: { provider: "test", model: "x" }, latency_ms: 1,
        } },
      ],
    };
    const md = conversationToMarkdown(detail);
    expect(md).toContain("## Q: What is the threshold?");
    expect(md).toContain("- **Documented:** Inspect before 20,000 cycles. [1]");
    expect(md).toContain('> "before the fan blade accumulates 20,000 cycles since new"');
    expect(md).toContain("1. AD 2018-09-10, p. 3");
  });
});
