import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { Repository } from "../features/repository/Repository";
import { api } from "../lib/api";
import type { DocumentRecord, Version } from "../lib/types";

const now = new Date().toISOString();

function doc(id: string, title: string, version: Partial<Version>): DocumentRecord {
  return {
    id, title, category: "other", identifier: null, created_at: now,
    versions: [{
      id: `${id}-v1`, version_number: 1, filename: `${id}.pdf`, sha256: "x", size_bytes: 1, page_count: null,
      status: "ready", stalled: false, error: null, attempts: 0, source_url: null, extracted_metadata: {},
      created_at: now, processed_at: null, ...version,
    }],
  } as DocumentRecord;
}

describe("Repository row actions", () => {
  afterEach(() => vi.restoreAllMocks());

  it("offers Retry on a stalled job and Delete (with confirm) on every row", async () => {
    vi.spyOn(api, "documents").mockResolvedValue([
      doc("a", "Big handbook", { status: "processing", stalled: true, attempts: 3 }),
      doc("b", "Working AD", { status: "processing", stalled: false }),
    ]);
    const retry = vi.spyOn(api, "retry").mockResolvedValue({} as Version);
    const del = vi.spyOn(api, "deleteDocument").mockResolvedValue(undefined);
    render(<MemoryRouter><Repository /></MemoryRouter>);

    expect(await screen.findByText("STALLED")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Retry" })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledWith("a", "a-v1");

    await userEvent.click(screen.getByRole("button", { name: "Delete Working AD" }));
    expect(del).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    expect(del).toHaveBeenCalledWith("b");
  });
});
