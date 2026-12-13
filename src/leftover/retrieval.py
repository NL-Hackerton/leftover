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

from .pack import PackedFile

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


_COMMON = {
    "self", "return", "import", "from", "none", "true", "false", "class", "def", "async", "await",
    "with", "else", "elif", "while", "for", "pass", "raise", "yield", "lambda", "assert", "print",
    "str", "int", "bool", "dict", "list", "tuple", "type", "typing", "optional", "any", "args", "kwargs",
    "value", "name", "test", "this", "that", "the", "and", "not",
}


def changed_identifiers(diff: str) -> list[str]:
    """Identifiers on added or removed diff lines, removed ones first (old names are what
    a forgotten place still uses)."""
    removed: list[str] = []
    added: list[str] = []
    for row in diff.split("\n"):
        if row.startswith(("+++", "---")) or not row[:1] in ("+", "-"):
            continue
        target = removed if row[0] == "-" else added
        for tok in _TOKEN.findall(row[1:]):
            if len(tok) >= 4 and tok.lower() not in _COMMON and tok not in target:
                target.append(tok)
    return removed + [t for t in added if t not in removed]


def grep_context(files: list, diff: str, budget_chars: int = 340_000, window: int = 25, max_files_per_name: int = 40) -> list:
    """What an agent with grep would read: for each changed identifier, rarest first, the
    lines around every whole-word occurrence in the repository, until the budget is spent."""

    names = changed_identifiers(diff)
    owners = {n: [f for f in files if re.search(rf"\b{re.escape(n)}\b", f.text)] for n in names}
    ranked = sorted((n for n in names if 0 < len(owners[n]) <= max_files_per_name), key=lambda n: len(owners[n]))
    spans: dict[str, set[int]] = {}
    by_path = {f.path: f for f in files}
    used = 0
    for name in ranked:
        pattern = re.compile(rf"\b{re.escape(name)}\b")
        for f in owners[name]:
            lines = f.text.split("\n")
            for i, line in enumerate(lines):
                if not pattern.search(line):
                    continue
                new = set(range(max(0, i - window), min(len(lines), i + window + 1))) - spans.get(f.path, set())
                cost = sum(len(lines[j]) + 1 for j in new)
                if used + cost > budget_chars:
                    return _snippets(spans, by_path)
                spans.setdefault(f.path, set()).update(new)
                used += cost
    return _snippets(spans, by_path)


def _snippets(spans: dict, by_path: dict) -> list[PackedFile]:
    out = []
    for path in sorted(spans):
        lines = by_path[path].text.split("\n")
        keep = sorted(spans[path])
        parts, prev = [], None
        for j in keep:
            if prev is not None and j != prev + 1:
                parts.append("...")
            parts.append(lines[j])
            prev = j
        out.append(PackedFile(path, by_path[path].kind, "\n".join(parts)))
    return out
