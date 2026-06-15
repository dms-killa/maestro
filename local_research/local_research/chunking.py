"""Word-window chunking.

Small models have small *effective* context. We feed them short, overlapping
windows so that no single call has to attend over more than a few hundred words.
"""
from __future__ import annotations

import re
from typing import List

_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def chunk_words(text: str, size: int, overlap: int) -> List[str]:
    """Split ``text`` into overlapping windows of ~``size`` words."""
    words = normalize(text).split(" ")
    if not words or words == [""]:
        return []
    if len(words) <= size:
        return [" ".join(words)]
    step = max(1, size - max(0, overlap))
    chunks: List[str] = []
    for start in range(0, len(words), step):
        window = words[start : start + size]
        if not window:
            break
        chunks.append(" ".join(window))
        if start + size >= len(words):
            break
    return chunks
