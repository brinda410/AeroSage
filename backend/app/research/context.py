from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.research.guard import injection_signals, neutralize
from app.retrieval.search import Passage

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class ContextSource:
    source_id: str
    passage: Passage
    flags: list[str] = field(default_factory=list)


def build_context(passages: list[Passage], char_budget: int) -> tuple[str, dict[str, ContextSource]]:
    blocks, sources, used = [], {}, 0
    for p in passages:
        body = neutralize(_CONTROL.sub("", p.text))
        flags = injection_signals(body)
        label = neutralize(p.document_title + (f" ({p.document_identifier})" if p.document_identifier else ""))
        label = label.replace('"', "'")
        flag_attr = ' flagged="contains instruction-like text"' if flags else ""
        sid = f"S{len(sources) + 1}"
        block = f'<source id="{sid}" document="{label}" page="{p.page_number}"{flag_attr}>\n{body}\n</source>'
        if used + len(block) > char_budget and sources:
            break
        sources[sid] = ContextSource(sid, p, flags)
        blocks.append(block)
        used += len(block)
    return "<sources>\n" + "\n\n".join(blocks) + "\n</sources>", sources
