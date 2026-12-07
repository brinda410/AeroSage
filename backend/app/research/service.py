from __future__ import annotations

import logging
import time
import uuid

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import log
from app.db.models import Conversation, Message, SourceCategory
from app.llm import get_llm
from app.research.answer import SYSTEM_PROMPT, AnswerIn, verify
from app.research.context import build_context
from app.retrieval.search import search

logger = logging.getLogger("aerosage.research")
HISTORY_TURNS = 6


class StandaloneQuery(BaseModel):
    query: str


CONDENSE_PROMPT = """Rewrite the user's latest message as a standalone search query for aviation documents.
Resolve pronouns and references ("that AD", "the second one") using the conversation. Keep identifiers
(AD numbers, CFR sections, part numbers, aircraft models) exactly. Return only the query."""


def _history_text(conv: Conversation) -> str:
    lines = []
    for m in conv.messages[-HISTORY_TURNS:]:
        lines.append(f"{m.role.upper()}: {m.content[:800]}")
    return "\n".join(lines)


def ask(
    db: Session,
    conv: Conversation,
    question: str,
    document_ids: list[uuid.UUID] | None = None,
    categories: list[SourceCategory] | None = None,
) -> Message:
    s = get_settings()
    llm = get_llm()
    t0 = time.perf_counter()

    history = _history_text(conv)
    query = question
    if conv.messages:
        query = llm.complete_json(CONDENSE_PROMPT, f"Conversation:\n{history}\n\nLatest message: {question}",
                                  StandaloneQuery).query or question

    result = search(db, conv.owner_id, query, k=12, document_ids=document_ids, categories=categories)
    context, sources = build_context(result.passages, s.context_char_budget)

    if not sources:
        payload = {
            "insufficient_evidence": True,
            "statements": [{"kind": "not_established", "citations": [],
                            "text": "No indexed document matched this question. Add relevant documents to the repository "
                                    "or widen the filters."}],
            "removed_statements": [], "verification": {"citations_proposed": 0, "citations_verified": 0,
                                                       "statements_removed": 0},
        }
    else:
        prompt = f"{context}\n\nConversation so far:\n{history or '(none)'}\n\nQuestion: {question}"
        payload = verify(llm.complete_json(SYSTEM_PROMPT, prompt, AnswerIn), sources)

    payload["retrieval"] = {
        "standalone_query": query,
        "query_identifiers": result.query_identifiers,
        "channels": result.channels,
        "timings_ms": {k: round(v, 1) for k, v in result.timings_ms.items()},
        "sources": [
            {"source_id": sid, "document_id": str(cs.passage.document_id), "document_title": cs.passage.document_title,
             "page_number": cs.passage.page_number, "score": round(cs.passage.score, 5), "ranks": cs.passage.ranks,
             "used": any(c["source_id"] == sid for st in payload["statements"] for c in st["citations"]),
             "flags": cs.flags}
            for sid, cs in sources.items()
        ],
    }
    payload["security"] = {"flagged_sources": [sid for sid, cs in sources.items() if cs.flags]}
    payload["llm"] = {"provider": llm.name, "model": llm.model}
    payload["latency_ms"] = round((time.perf_counter() - t0) * 1000)

    content = "\n".join(st["text"] for st in payload["statements"])
    if not conv.messages:
        conv.title = question[:120]
    db.add(Message(conversation_id=conv.id, role="user", content=question, payload={}))
    msg = Message(conversation_id=conv.id, role="assistant", content=content, payload=payload)
    db.add(msg)
    db.commit()
    log(logger, "answer", conversation_id=str(conv.id), sources=len(sources),
        verified=payload["verification"]["citations_verified"], latency_ms=payload["latency_ms"])
    return msg
