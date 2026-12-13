"""Line-preserving chunking and BM25 ranking for the short-context retrieval baseline.

The benchmark's BM25 condition gives Savant the diff plus the top-ranked chunks of
the repository, so the only difference from the whole-repository condition is how
much of the repository the model sees.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]+")


@dataclass
class Chunk:
    path: str
    kind: str
    start_line: int
    text: str


def chunk_file(path: str, kind: str, text: str, max_chars: int) -> list[Chunk]:
    """Split a file on line boundaries into chunks of at most ``max_chars`` characters."""
    chunks: list[Chunk] = []
    buf: list[str] = []
    size = 0
    start = 1
    for i, line in enumerate(text.split("\n"), 1):
        if buf and size + len(line) > max_chars:
            chunks.append(Chunk(path, kind, start, "\n".join(buf)))
            buf, size, start = [], 0, i
        buf.append(line)
        size += len(line) + 1
    if buf and "".join(buf).strip():
        chunks.append(Chunk(path, kind, start, "\n".join(buf)))
    return chunks


def terms(text: str) -> list[str]:
    """Lower-cased identifier tokens; snake_case names also contribute their parts."""
    out = []
    for tok in _TOKEN.findall(text):
        low = tok.lower()
        out.append(low)
        if "_" in low:
            out.extend(p for p in low.split("_") if len(p) > 2)
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(1, len(docs))
        df = Counter(t for d in self.tf for t in d)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def top(self, query: list[str], k: int) -> list[int]:
        """Indices of the ``k`` highest-scoring documents for ``query``."""
        q = Counter(query)
        scores = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            norm = self.k1 * (1 - self.b + self.b * self.len[i] / self.avg)
            for t in q:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + norm)
            scores.append(s)
        return sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:k]
