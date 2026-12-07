from __future__ import annotations

import io
import re
from collections import Counter

from pypdf import PdfReader

from app.db.models import SourceCategory
from app.retrieval.text import extract_identifiers


def extract_pages(data: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(data), strict=False)
    pages = []
    for page in reader.pages:
        text = page.extract_text() or ""
        text = text.replace("\x00", "")
        text = re.sub(r"[ \t]+\n", "\n", text)
        pages.append(text.strip())
    return pages


_CATEGORY_RULES: list[tuple[SourceCategory, re.Pattern[str]]] = [
    (SourceCategory.airworthiness_directive, re.compile(r"airworthiness directive|\bAD\s*(?:19|20)\d{2}-\d{2}-\d{2}", re.I)),
    (SourceCategory.ntsb_report, re.compile(r"national transportation safety board|probable cause|aviation investigation", re.I)),
    (SourceCategory.faa_regulation, re.compile(r"code of federal regulations|14\s*CFR\s*part|§\s*\d+\.\d+", re.I)),
    (SourceCategory.maintenance_reference, re.compile(r"maintenance manual|inspection procedure|advisory circular|AC\s*43", re.I)),
    (SourceCategory.safety_publication, re.compile(r"safety alert|SAFO|InFO|safety bulletin|special airworthiness information", re.I)),
]


def classify(pages: list[str]) -> tuple[SourceCategory, dict[str, int]]:
    head = "\n".join(pages[:3])
    scores = {cat.value: len(p.findall(head)) for cat, p in _CATEGORY_RULES}
    best = max(scores, key=scores.get)
    return (SourceCategory(best) if scores[best] > 0 else SourceCategory.other), scores


def derive_title(pages: list[str], filename: str) -> str:
    for line in (pages[0] if pages else "").splitlines():
        line = line.strip()
        if 12 <= len(line) <= 160 and sum(c.isalpha() for c in line) > len(line) * 0.6:
            return line
    return filename.rsplit(".", 1)[0][:200]


def document_metadata(pages: list[str]) -> dict:
    ids = Counter(i for p in pages for i in extract_identifiers(p))
    revision = re.search(r"\b(?:Revision|Rev\.?|Amendment)\s*([0-9A-Z][\w.-]{0,10})", "\n".join(pages[:2]))
    effective = re.search(
        r"\beffective\s+(?:date\s*)?(?:is\s*)?(?:on\s*)?([A-Z][a-z]+ \d{1,2}, \d{4})", "\n".join(pages[:3])
    )
    return {
        "identifiers": [i for i, _ in ids.most_common(40)],
        "revision": revision.group(1) if revision else None,
        "effective_date": effective.group(1) if effective else None,
        "total_chars": sum(len(p) for p in pages),
        "empty_pages": [n for n, p in enumerate(pages, 1) if not p.strip()],
    }


def primary_identifier(category: SourceCategory, metadata: dict) -> str | None:
    prefix = {"airworthiness_directive": "AD:", "ntsb_report": "NTSB:", "faa_regulation": "CFR:"}.get(category.value)
    if not prefix:
        return None
    for ident in metadata["identifiers"]:
        if ident.startswith(prefix) and not re.search(r"R\d+$", ident):
            return ident.replace(":", " ", 1)
    return None
