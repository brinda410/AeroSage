"""Chunks never cross a page, so each one has a single page number and offsets into that page."""
from __future__ import annotations

import re
from dataclasses import dataclass

_SENT_END = re.compile(r"(?<=[.;:!?])\s+|\n{2,}")
_HEADING = re.compile(r"^(?:\(?[a-z0-9]{1,3}[.)]\s+)?[A-Z][A-Za-z0-9 ,/&()'-]{3,80}$")


@dataclass(frozen=True)
class ChunkSpan:
    page_number: int
    start: int
    end: int
    heading: str | None


def _units(text: str) -> list[tuple[int, int]]:
    spans, pos = [], 0
    for m in _SENT_END.finditer(text):
        if text[pos:m.start()].strip():
            spans.append((pos, m.start()))
        pos = m.end()
    if text[pos:].strip():
        spans.append((pos, len(text)))
    return spans


def _heading_before(text: str, offset: int) -> str | None:
    for line in reversed(text[:offset].splitlines()[-8:]):
        line = line.strip()
        if _HEADING.match(line) and not line.endswith("."):
            return line[:300]
    return None


def chunk_page(page_number: int, text: str, max_words: int, overlap_words: int) -> list[ChunkSpan]:
    units = _units(text)
    words = [len(text[s:e].split()) for s, e in units]
    out: list[ChunkSpan] = []
    i = 0
    while i < len(units):
        j, total = i, 0
        while j < len(units) and (total == 0 or total + words[j] <= max_words):
            total += words[j]
            j += 1
        start, end = units[i][0], units[j - 1][1]
        out.append(ChunkSpan(page_number, start, end, _heading_before(text, start)))
        if j >= len(units):
            break
        k, back = j, 0
        while k - 1 > i and back < overlap_words:
            k -= 1
            back += words[k]
        i = max(k, i + 1)
    return out


def chunk_pages(pages: list[str], max_words: int, overlap_words: int) -> list[ChunkSpan]:
    return [span for n, text in enumerate(pages, 1) for span in chunk_page(n, text, max_words, overlap_words)]
