from tests.pdfs import AD_PAGES, NTSB_PAGES, make_pdf
from tests.test_ingestion import upload


def test_identifier_channel_ranks_exact_reference_first(client, auth, drain_worker):
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    upload(client, auth, make_pdf(NTSB_PAGES), "ntsb.pdf")
    drain_worker()
    res = client.get("/api/documents/search", headers=auth, params={"q": "What does ERA99LA001 say?"}).json()
    assert res["query_identifiers"] == ["NTSB:ERA99LA001"]
    assert "identifier" in res["channels"]
    top = res["passages"][0]
    assert top["category"] == "ntsb_report" and top["ranks"]["identifier"] == 1


def test_hybrid_returns_page_and_offsets(client, auth, drain_worker):
    upload(client, auth, make_pdf(NTSB_PAGES), "ntsb.pdf")
    drain_worker()
    res = client.get("/api/documents/search", headers=auth, params={"q": "fuel tanks empty"}).json()
    p = res["passages"][0]
    page = client.get(f"/api/documents/{p['document_id']}/pages", headers=auth, params={"start": p["page_number"], "limit": 1}).json()[0]
    assert page["text"][p["start_char"]:p["end_char"]] == p["text"]
    assert {"fulltext", "vector"} <= set(res["channels"])


def test_category_filter(client, auth, drain_worker):
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    upload(client, auth, make_pdf(NTSB_PAGES), "ntsb.pdf")
    drain_worker()
    res = client.get("/api/documents/search", headers=auth, params={"q": "inspection fuel", "category": "ntsb_report"}).json()
    assert res["passages"] and all(p["category"] == "ntsb_report" for p in res["passages"])


def test_channel_selection_for_ablation(client, auth, drain_worker):
    upload(client, auth, make_pdf(NTSB_PAGES), "ntsb.pdf")
    drain_worker()
    res = client.get("/api/documents/search", headers=auth, params={"q": "fuel tanks empty", "channel": "fulltext"}).json()
    assert res["channels"] == ["fulltext"]
    assert all(set(p["ranks"]) == {"fulltext"} for p in res["passages"])
    bad = client.get("/api/documents/search", headers=auth, params={"q": "fuel", "channel": "bogus"})
    assert bad.status_code == 422


def test_weighted_rrf():
    from app.retrieval.search import _rrf

    rankings = {"fulltext": [1, 2], "identifier": [2]}
    assert _rrf(rankings)[0][0] == 2
    assert _rrf({"fulltext": [1, 2], "identifier": [3]}, weights={"identifier": 0.0})[-1] == (3, 0.0)
    assert _rrf({"fulltext": [1], "vector": [2]}, k=1, weights={"vector": 2.0})[0][0] == 2


def test_search_continues_without_vectors_when_embeddings_fail(client, auth, drain_worker, monkeypatch):
    from app.retrieval import search as search_mod

    client.post("/api/documents", headers=auth,
                files={"file": ("q.pdf", make_pdf(["Trunnion fitting inspection every 500 hours."]), "application/pdf")})
    drain_worker()

    class Broken:
        def embed_query(self, text):
            raise RuntimeError("quota exhausted")

    monkeypatch.setattr(search_mod, "get_embedder", lambda: Broken())
    r = client.get("/api/documents/search", params={"q": "trunnion inspection"}, headers=auth).json()
    assert "vector" not in r["channels"] and "fulltext" in r["channels"]
    assert r["passages"] and "Trunnion" in r["passages"][0]["text"]


def test_a_failing_embedding_provider_is_not_called_on_every_search(client, auth, drain_worker, monkeypatch):
    from app.retrieval import search as search_mod

    client.post("/api/documents", headers=auth,
                files={"file": ("q.pdf", make_pdf(["Trunnion fitting inspection every 500 hours."]), "application/pdf")})
    drain_worker()
    calls = []

    class Broken:
        def embed_query(self, text):
            calls.append(text)
            raise RuntimeError("invalid key")

    monkeypatch.setattr(search_mod, "get_embedder", lambda: Broken())
    for _ in range(3):
        r = client.get("/api/documents/search", params={"q": "trunnion inspection"}, headers=auth).json()
        assert r["passages"]
    assert len(calls) == 1 and "vector_skipped" in r["timings_ms"]


def _search(client, auth, q):
    r = client.get("/api/documents/search", headers=auth, params={"q": q, "k": 5})
    assert r.status_code == 200, r.text
    return r.json()


def test_hosted_reranker_reorders_and_falls_back(client, auth, drain_worker, monkeypatch):
    from app.core.config import get_settings
    from app.retrieval import search as search_mod

    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    upload(client, auth, make_pdf(NTSB_PAGES), "ntsb.pdf")
    drain_worker()
    base = _search(client, auth, "trunnion fitting inspection")
    s = get_settings()
    monkeypatch.setattr(s, "rerank_model", "rerank-v3.5")
    monkeypatch.setattr(s, "rerank_provider", "cohere")
    calls = []

    def reverse(query, texts):
        calls.append(len(texts))
        return [float(i) for i in range(len(texts))]  # last candidate becomes most relevant

    monkeypatch.setattr(search_mod, "_cohere_rerank", reverse)
    reranked = _search(client, auth, "trunnion fitting inspection")
    assert calls and len(base["passages"]) > 1
    assert reranked["passages"][0]["chunk_id"] != base["passages"][0]["chunk_id"]
    assert "rerank" in reranked["timings_ms"]

    def refuse(query, texts):
        raise RuntimeError("429 too many requests")

    monkeypatch.setattr(search_mod, "_cohere_rerank", refuse)
    fallback = _search(client, auth, "trunnion fitting inspection")
    assert [p["chunk_id"] for p in fallback["passages"]] == [p["chunk_id"] for p in base["passages"]]
