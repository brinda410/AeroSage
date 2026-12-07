import { safeHref } from "../features/documents/DocumentExplorer";
import { api } from "../lib/api";

describe("security", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.cookie = "aerosage_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  });

  it("only links http(s) source URLs", () => {
    expect(safeHref("https://www.faa.gov/ad.pdf")).toBe(true);
    expect(safeHref("javascript:alert(1)")).toBe(false);
    expect(safeHref("data:text/html,<script>alert(1)</script>")).toBe(false);
    expect(safeHref("not a url")).toBe(false);
  });

  it("sends the CSRF token on changes but never a stored bearer token", async () => {
    document.cookie = "aerosage_csrf=tok123; path=/";
    sessionStorage.setItem("aerosage.token", "old");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(null, { status: 204 }));
    await api.deleteConversation("c1");
    await api.conversations().catch(() => undefined);
    const [, del] = fetchMock.mock.calls[0];
    const [, get] = fetchMock.mock.calls[1];
    expect(new Headers(del!.headers).get("X-CSRF-Token")).toBe("tok123");
    expect(new Headers(get!.headers).get("X-CSRF-Token")).toBeNull();
    expect(new Headers(del!.headers).get("Authorization")).toBeNull();
    expect(del!.credentials).toBe("same-origin");
  });
});
