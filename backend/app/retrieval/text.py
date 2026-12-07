"""Identifier extraction and normalization shared by ingestion and search."""
from __future__ import annotations

import re

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # "AD 2023-12-05", "2023-12-05R1", "AD 2020-24-12 R1"
    ("AD", re.compile(r"\b(?:AD\s*)?((?:19|20)\d{2}-\d{2}-\d{2})(?:\s*R(\d+))?\b", re.I)),
    # "14 CFR 91.409", "§ 43.13", "section 121.135", "FAR 61.57"
    ("CFR", re.compile(r"(?:14\s*CFR\s*(?:§|part|section)?\s*|§\s*|\bFAR\s*|\bsection\s+)(\d{1,3}\.\d{1,4}[a-z]?)", re.I)),
    ("PART", re.compile(r"\b14\s*CFR\s*part\s*(\d{1,3})\b", re.I)),
    # "ERA22LA123", "CEN19FA045", "DCA20MA002"
    ("NTSB", re.compile(r"\b((?:ERA|CEN|WPR|ANC|DCA|GAA)\d{2}[A-Z]{2}\d{3}[A-Z]?)\b")),
    # "N123AB", "N9876"
    ("REG", re.compile(r"\b(N[1-9]\d{0,4}[A-HJ-NP-Z]{0,2})\b")),
    # "ATA 32", "ATA chapter 28"
    ("ATA", re.compile(r"\bATA\s*(?:chapter\s*)?(\d{2})\b", re.I)),
    # "AC 43.13-1B", "AC 120-71A"
    ("AC", re.compile(r"\bAC\s*(\d{2,3}[.-]\d{1,3}(?:-\d+)?[A-Z]?)\b")),
]


def extract_identifiers(text: str) -> list[str]:
    found: set[str] = set()
    for kind, pat in _PATTERNS:
        for m in pat.finditer(text):
            if kind == "AD":
                found.add(f"AD:{m.group(1)}")
                if m.group(2):
                    found.add(f"AD:{m.group(1)}R{m.group(2)}")
            elif kind == "REG":
                if len(m.group(1)) >= 3:
                    found.add(f"REG:{m.group(1).upper()}")
            else:
                found.add(f"{kind}:{m.group(1).upper()}")
    return sorted(found)


ABBREVIATIONS = {
    "ad": "airworthiness directive",
    "ac": "advisory circular",
    "cfit": "controlled flight into terrain",
    "loc-i": "loss of control in flight",
    "imc": "instrument meteorological conditions",
    "vmc": "visual meteorological conditions",
    "ifr": "instrument flight rules",
    "vfr": "visual flight rules",
    "mel": "minimum equipment list",
    "ndt": "nondestructive testing",
    "ica": "instructions for continued airworthiness",
    "stc": "supplemental type certificate",
    "tcds": "type certificate data sheet",
    "sb": "service bulletin",
    "egt": "exhaust gas temperature",
    "fod": "foreign object debris",
}

_WORD = re.compile(r"[A-Za-z][A-Za-z-]*")


def expand_abbreviations(query: str) -> str:
    extra = [ABBREVIATIONS[w.lower()] for w in _WORD.findall(query) if w.lower() in ABBREVIATIONS]
    return " ".join([query, *dict.fromkeys(extra)])


def normalize_for_match(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("­", "").replace("-\n", "")
    return re.sub(r"\s+", " ", text).strip().lower()
