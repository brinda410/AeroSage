import pytest

from app.research import service
from tests.conftest import ExtractiveLLM
from tests.pdfs import AD_PAGES, NTSB_PAGES, make_pdf
from tests.test_ingestion import upload


@pytest.fixture
def llm(monkeypatch):
    fake = ExtractiveLLM()
    monkeypatch.setattr(service, "get_llm", lambda: fake)
    return fake


def new_conv(client, auth):
    return client.post("/api/conversations", headers=auth).json()["id"]


def test_answer_has_verified_page_citations(client, auth, drain_worker, llm):
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    drain_worker()
    cid = new_conv(client, auth)
    r = client.post(f"/api/conversations/{cid}/messages", headers=auth,
                    json={"content": "What inspection does AD 2099-01-01 require for the trunnion fitting?"})
    assert r.status_code == 200, r.text
    body = r.json()["payload"]
    assert body["statements"] and not body["insufficient_evidence"]
    for st in body["statements"]:
        for c in st["citations"]:
            page = client.get(f"/api/documents/{c['document_id']}/pages", headers=auth,
                              params={"start": c["page_number"], "limit": 1}).json()[0]
            assert " ".join(c["quote"].split()).lower() in " ".join(page["text"].split()).lower()
    assert body["verification"]["citations_verified"] >= 1
    assert body["retrieval"]["query_identifiers"] == ["AD:2099-01-01"]


def test_fabricated_quote_is_removed(client, auth, drain_worker, monkeypatch):
    fake = ExtractiveLLM(fabricate=True)
    monkeypatch.setattr(service, "get_llm", lambda: fake)
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    drain_worker()
    cid = new_conv(client, auth)
    body = client.post(f"/api/conversations/{cid}/messages", headers=auth,
                       json={"content": "How often is the trunnion fitting inspected?"}).json()["payload"]
    assert body["verification"]["statements_removed"] == 1
    assert all("10 hours" not in st["text"] for st in body["statements"])


def test_no_documents_means_insufficient_evidence(client, auth, llm):
    cid = new_conv(client, auth)
    body = client.post(f"/api/conversations/{cid}/messages", headers=auth,
                       json={"content": "What does AD 2001-01-01 require?"}).json()["payload"]
    assert body["insufficient_evidence"] is True
    assert body["statements"][0]["kind"] == "not_established"


def test_follow_up_is_condensed_with_history(client, auth, drain_worker, llm):
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    upload(client, auth, make_pdf(NTSB_PAGES), "ntsb.pdf")
    drain_worker()
    cid = new_conv(client, auth)
    client.post(f"/api/conversations/{cid}/messages", headers=auth, json={"content": "Summarize AD 2099-01-01."})
    r = client.post(f"/api/conversations/{cid}/messages", headers=auth, json={"content": "And how often must that be repeated?"})
    payload = r.json()["payload"]
    assert payload["retrieval"]["standalone_query"].startswith("trunnion fitting inspection interval")
    assert "USER: Summarize AD 2099-01-01." in llm.prompts[-2]  # history went into the condense step
    conv = client.get(f"/api/conversations/{cid}", headers=auth).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    assert conv["title"] == "Summarize AD 2099-01-01."


def test_conversations_are_private(client, auth, llm):
    from tests.conftest import register

    cid = new_conv(client, auth)
    other = register(client, "other@example.com")
    assert client.get(f"/api/conversations/{cid}", headers=other).status_code == 404
    assert client.post(f"/api/conversations/{cid}/messages", headers=other, json={"content": "hello there"}).status_code == 404


def test_llm_outage_returns_503(client, auth, drain_worker, monkeypatch):
    from app.llm import LLMError

    class Down:
        name, model = "down", "none"

        def complete_json(self, *a):
            raise LLMError("connection refused")

    monkeypatch.setattr(service, "get_llm", lambda: Down())
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    drain_worker()
    cid = new_conv(client, auth)
    r = client.post(f"/api/conversations/{cid}/messages", headers=auth, json={"content": "What is required?"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_unavailable"
    assert client.get(f"/api/conversations/{cid}", headers=auth).json()["messages"] == []


def test_health_ready(client):
    assert client.get("/api/health/ready").json()["database"] == "ok"


def test_history_summary_counts_questions_and_cited_documents(client, auth, drain_worker, llm):
    upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    drain_worker()
    cid = new_conv(client, auth)
    client.post(f"/api/conversations/{cid}/messages", headers=auth,
                json={"content": "What inspection does AD 2099-01-01 require for the trunnion fitting?"})
    [summary] = client.get("/api/conversations", headers=auth).json()
    assert summary["question_count"] == 1
    assert len(summary["cited_documents"]) == 1
