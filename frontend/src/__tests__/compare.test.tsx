import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { Compare } from "../features/compare/Compare";
import { api } from "../lib/api";
import type { DocumentRecord, SearchResponse } from "../lib/types";

const doc = (id: string, title: string) =>
  ({ id, title, category: "airworthiness_directive", identifier: null, created_at: "", versions: [{ status: "ready" }] }) as unknown as DocumentRecord;

const passage = (docId: string, page: number, text: string) => ({
  chunk_id: page, document_id: docId, version_id: "v", document_title: "", document_identifier: null,
  category: "airworthiness_directive", page_number: page, start_char: 0, end_char: text.length, heading: null, text, score: 1, ranks: {},
});

describe("Compare", () => {
  it("searches each selected document separately and shows the results side by side", async () => {
    vi.spyOn(api, "documents").mockResolvedValue([doc("a", "AD 2018-09-10"), doc("b", "AD 2018-18-01"), doc("c", "AC 39-7D")]);
    const search = vi.spyOn(api, "search").mockImplementation(async (_q, opts) => ({
      query_identifiers: [], channels: ["fulltext"], timings_ms: {},
      passages: opts?.documentIds?.[0] === "a" ? [passage("a", 2, "3,000 cycles since the last inspection")]
        : [passage("b", 4, "1,600 cycles since the last inspection")],
    }) as SearchResponse);
    render(<MemoryRouter><Compare /></MemoryRouter>);

    await userEvent.click(await screen.findByLabelText("AD 2018-09-10"));
    expect(screen.getByRole("button", { name: "Compare" })).toBeDisabled();
    await userEvent.click(screen.getByLabelText("AD 2018-18-01"));
    await userEvent.type(screen.getByLabelText("Topic to compare"), "repetitive interval");
    await userEvent.click(screen.getByRole("button", { name: "Compare" }));

    expect(search).toHaveBeenCalledTimes(2);
    expect(search).toHaveBeenCalledWith("repetitive interval", { documentIds: ["a"], k: 3 });
    expect(await screen.findByText("3,000 cycles since the last inspection")).toBeInTheDocument();
    expect(screen.getByText("1,600 cycles since the last inspection")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ask across these in Research" })).toHaveAttribute("href", "/?docs=a,b");
  });
});
