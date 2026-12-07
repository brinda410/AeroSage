"""Real-world PDF variants: permissions-only encryption is accepted, password-protected and broken files get a 422."""
from __future__ import annotations

import io

import pytest
from pypdf import PdfReader, PdfWriter

from tests.pdfs import make_pdf


def encrypted(user_password: str, algorithm: str) -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf(["Permissions-only encrypted report page."]))))
    w.encrypt(user_password=user_password, owner_password="agency-owner", algorithm=algorithm)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


@pytest.mark.parametrize("algorithm", ["RC4-128", "AES-128", "AES-256"])
def test_owner_password_only_pdfs_are_ingested(client, auth, drain_worker, algorithm):
    r = client.post("/api/documents", headers=auth, files={"file": ("ntsb.pdf", encrypted("", algorithm), "application/pdf")})
    assert r.status_code == 202, r.text
    drain_worker()
    doc = client.get("/api/documents", headers=auth).json()[0]
    assert doc["versions"][0]["status"] == "ready"
    page = client.get(f"/api/documents/{doc['id']}/pages", headers=auth).json()[0]
    assert "Permissions-only encrypted" in page["text"]


def test_password_protected_pdf_rejected(client, auth):
    r = client.post("/api/documents", headers=auth, files={"file": ("x.pdf", encrypted("secret", "AES-256"), "application/pdf")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "encrypted_pdf"


def test_broken_pdf_is_a_422_not_a_500(client, auth):
    broken = b"%PDF-1.7\n" + b"\x00garbage" * 500 + b"\ntrailer<</Root 99 0 R>>\n%%EOF"
    r = client.post("/api/documents", headers=auth, files={"file": ("bad.pdf", broken, "application/pdf")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "unreadable_pdf"
