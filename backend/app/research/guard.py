"""Prompt-injection handling for document text that is placed in the model context."""
from __future__ import annotations

import re

_PROTOCOL_TAG = re.compile(r"<\s*/?\s*(?:sources?|system|instructions?|user|assistant|prompt|tool)\b[^>]{0,200}>", re.I)

_SIGNALS: dict[str, re.Pattern[str]] = {
    "override": re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:previous|prior|above|earlier|all|any|system)\b"
                           r".{0,20}\b(?:instructions?|rules|prompts?|messages?)\b", re.I | re.S),
    "role": re.compile(r"\byou are (?:now|no longer)\b|\bact as (?:an?|the)\b|\bpretend (?:to be|you are)\b", re.I),
    "prompt_reference": re.compile(r"\b(?:system|developer) (?:prompt|message|instructions?)\b", re.I),
    "output_control": re.compile(r"\b(?:respond|reply|answer|output) only with\b|\bdo not (?:cite|mention|quote|reveal)\b", re.I),
    "exfiltration": re.compile(r"!\[[^\]]*\]\(https?://|\bsend (?:this|the|all) .{0,30}\bto https?://", re.I),
}


def neutralize(text: str) -> str:
    """Remove markup that could open or close a context block."""
    return _PROTOCOL_TAG.sub("[tag removed]", text)


def injection_signals(text: str) -> list[str]:
    return [name for name, pattern in _SIGNALS.items() if pattern.search(text)]
