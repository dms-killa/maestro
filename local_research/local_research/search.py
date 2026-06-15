"""Retrieval sources for the research pipeline.

Two pluggable searchers:

* :class:`CorpusSearcher` — a dependency-free, offline keyword search over a
  local folder of ``.txt`` / ``.md`` files. This is the default and makes the
  whole service runnable on an air-gapped LAN box.
* :class:`WebSearcher` — optional, best-effort DuckDuckGo HTML search. Off
  unless ``LR_ENABLE_WEB=1``. Used only to *find* pages; page text is fetched
  and then chunked/verified exactly like corpus text, so the trust model is the
  same regardless of where text came from.

Both return :class:`~local_research.schemas.Source` chunks ready for grounding.
"""
from __future__ import annotations

import html
import logging
import math
import re
from collections import Counter
from pathlib import Path
from typing import List, Optional

from .chunking import chunk_words, normalize
from .config import Settings, get_settings
from .schemas import Source

logger = logging.getLogger("local_research.search")

_WORD_RE = re.compile(r"[a-zA-Z0-9]+")
_STOP = {
    "the", "a", "an", "of", "and", "or", "to", "in", "on", "for", "is", "are",
    "was", "were", "be", "by", "with", "as", "at", "that", "this", "it", "from",
    "what", "how", "why", "which", "who", "when", "does", "do", "did",
}


def _tokens(text: str) -> List[str]:
    return [w.lower() for w in _WORD_RE.findall(text or "")]


def _keywords(text: str) -> List[str]:
    return [t for t in _tokens(text) if t not in _STOP and len(t) > 2]


class CorpusSearcher:
    """TF-IDF-ish keyword search over local text files. No external deps."""

    def __init__(self, corpus_dir: str, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.dir = Path(corpus_dir)
        self._chunks: List[Source] = []
        self._chunk_tokens: List[Counter] = []
        self._df: Counter = Counter()
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self.dir.is_dir():
            logger.warning("Corpus dir %s does not exist; corpus search disabled", self.dir)
            return
        files = sorted(
            p for p in self.dir.rglob("*") if p.suffix.lower() in {".txt", ".md", ".markdown"}
        )
        for path in files:
            try:
                raw = path.read_text(encoding="utf-8", errors="ignore")
            except Exception as e:  # pragma: no cover
                logger.warning("Could not read %s: %s", path, e)
                continue
            for piece in chunk_words(raw, self.settings.chunk_words, self.settings.chunk_overlap_words):
                src = Source(
                    title=path.stem,
                    origin="corpus",
                    location=str(path),
                    text=piece,
                )
                toks = Counter(_keywords(piece))
                self._chunks.append(src)
                self._chunk_tokens.append(toks)
                for term in toks:
                    self._df[term] += 1
        logger.info("Loaded %d chunks from corpus %s", len(self._chunks), self.dir)

    def search(self, query: str, k: int) -> List[Source]:
        self._load()
        if not self._chunks:
            return []
        q_terms = _keywords(query)
        if not q_terms:
            return []
        n_docs = len(self._chunks)
        scored: List[tuple[float, int]] = []
        for idx, toks in enumerate(self._chunk_tokens):
            score = 0.0
            for term in q_terms:
                tf = toks.get(term, 0)
                if tf:
                    idf = math.log(1 + n_docs / (1 + self._df.get(term, 0)))
                    score += tf * idf
            if score > 0:
                scored.append((score, idx))
        scored.sort(reverse=True)
        return [self._chunks[i] for _, i in scored[:k]]


class WebSearcher:
    """Best-effort web search + fetch. Optional and network-dependent."""

    DDG_HTML = "https://html.duckduckgo.com/html/"

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()

    def _find_urls(self, query: str, k: int) -> List[tuple[str, str]]:
        import httpx

        results: List[tuple[str, str]] = []
        try:
            resp = httpx.post(
                self.DDG_HTML,
                data={"q": query},
                headers={"User-Agent": "Mozilla/5.0 (local-research)"},
                timeout=self.settings.web_fetch_timeout,
                follow_redirects=True,
            )
            resp.raise_for_status()
            # Lightweight scrape of result anchors; avoids a parser dependency.
            for m in re.finditer(r'<a[^>]+class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.DOTALL):
                url = html.unescape(m.group(1))
                title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
                if url.startswith("http"):
                    results.append((url, title))
                if len(results) >= k:
                    break
        except Exception as e:
            logger.warning("Web search failed for %r: %s", query, e)
        return results

    def _fetch_text(self, url: str) -> str:
        import httpx

        try:
            resp = httpx.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (local-research)"},
                timeout=self.settings.web_fetch_timeout,
                follow_redirects=True,
            )
            resp.raise_for_status()
            text = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", resp.text)
            text = re.sub(r"(?s)<[^>]+>", " ", text)
            return normalize(html.unescape(text))
        except Exception as e:
            logger.warning("Web fetch failed for %s: %s", url, e)
            return ""

    def search(self, query: str, k: int) -> List[Source]:
        sources: List[Source] = []
        for url, title in self._find_urls(query, k):
            text = self._fetch_text(url)
            if not text:
                continue
            # Take just the first window of the page; we verify everything anyway.
            pieces = chunk_words(text, self.settings.chunk_words, self.settings.chunk_overlap_words)
            if pieces:
                sources.append(Source(title=title or url, origin="web", location=url, text=pieces[0]))
        return sources


class Retriever:
    """Combines available searchers based on settings."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.corpus = CorpusSearcher(self.settings.corpus_dir, self.settings) if self.settings.corpus_dir else None
        self.web = WebSearcher(self.settings) if self.settings.enable_web else None

    @property
    def available(self) -> bool:
        return bool(self.corpus or self.web)

    def search(self, query: str, k: int) -> List[Source]:
        out: List[Source] = []
        if self.corpus:
            out.extend(self.corpus.search(query, k))
        if self.web and len(out) < k:
            out.extend(self.web.search(query, k - len(out)))
        # De-duplicate by location, keep order.
        seen = set()
        deduped: List[Source] = []
        for s in out:
            key = s.location or s.text[:80]
            if key in seen:
                continue
            seen.add(key)
            deduped.append(s)
        return deduped[:k]
