from tests.conftest import register
from tests.pdfs import AD_PAGES, AD_PAGES_V2, NTSB_PAGES, blank_pdf, make_pdf


def upload(client, headers, data, name="doc.pdf", **form):
    return client.post("/api/documents", headers=headers, files={"file": (name, data, "application/pdf")}, data=form)


def test_upload_process_and_page_provenance(client, auth, drain_worker):
    r = upload(client, auth, make_pdf(AD_PAGES), "ad.pdf")
    assert r.status_code == 202 and r.json()["status"] == "queued"
    drain_worker()

    docs = client.get("/api/documents", headers=auth).json()
    assert len(docs) == 1
    doc, version = docs[0], docs[0]["versions"][0]
    assert version["status"] == "ready" and version["page_count"] == 2
    assert doc["category"] == "airworthiness_directive"
    assert doc["identifier"] == "AD 2099-01-01"
    assert version["extracted_metadata"]["effective_date"] == "January 15, 2099"
    assert "CFR:39.19" in version["extracted_metadata"]["identifiers"]

    pages = client.get(f"/api/documents/{doc['id']}/pages", headers=auth).json()
    assert [p["page_number"] for p in pages] == [1, 2]
    assert "every 500 hours" in " ".join(pages[1]["text"].split())

    pdf = client.get(f"/api/documents/{doc['id']}/file", headers=auth)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_duplicate_upload_rejected(client, auth, drain_worker):
    data = make_pdf(NTSB_PAGES)
    assert upload(client, auth, data).status_code == 202
    r = upload(client, auth, data, "copy.pdf")
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate"


def test_new_version_and_latest_only_search(client, auth, drain_worker):
    upload(client, auth, make_pdf(AD_PAGES))
    drain_worker()
    doc_id = client.get("/api/documents", headers=auth).json()[0]["id"]
    r = upload(client, auth, make_pdf(AD_PAGES_V2), "ad-rev.pdf", document_id=doc_id)
    assert r.status_code == 202 and r.json()["version_number"] == 2
    drain_worker()

    res = client.get("/api/documents/search", headers=auth, params={"q": "repeat the inspection every hours trunnion"}).json()
    texts = " ".join(p["text"] for p in res["passages"])
    assert "every 250 hours" in " ".join(texts.split())
    assert "every 500 hours" not in " ".join(texts.split())


def test_rejects_non_pdf_and_active_content(client, auth):
    r = upload(client, auth, b"MZ\x90\x00 not a pdf", "evil.pdf")
    assert r.status_code == 415
    pdf = make_pdf(["hello"]).replace(b"/Type /Catalog", b"/Type /Catalog /OpenAction << /S /JavaScript /JS (app.alert(1)) >>")
    assert upload(client, auth, pdf).status_code == 422
    assert upload(client, auth, b"").status_code == 400


def test_failed_ingestion_is_recorded_and_retryable(client, auth, drain_worker):
    upload(client, auth, blank_pdf(2), "scan.pdf")
    drain_worker()  # retries up to the attempt limit, then marks failed
    doc = client.get("/api/documents", headers=auth).json()[0]
    v = doc["versions"][0]
    assert v["status"] == "failed" and v["attempts"] == 3 and "no extractable text" in v["error"]

    r = client.post(f"/api/documents/{doc['id']}/versions/{v['id']}/retry", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "queued" and r.json()["attempts"] == 0


def test_documents_are_private_to_owner(client, auth, drain_worker):
    upload(client, auth, make_pdf(NTSB_PAGES))
    drain_worker()
    doc_id = client.get("/api/documents", headers=auth).json()[0]["id"]
    other = register(client, "other@example.com")
    assert client.get(f"/api/documents/{doc_id}", headers=other).status_code == 404
    assert client.get(f"/api/documents/{doc_id}/file", headers=other).status_code == 404
    assert client.get("/api/documents/search", headers=other, params={"q": "fuel exhaustion"}).json()["passages"] == []


def test_upload_rate_limit(client, auth):
    codes = [upload(client, auth, make_pdf([f"page {i}"])).status_code for i in range(12)]
    assert 429 in codes
