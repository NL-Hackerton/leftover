"""Mechanical grounding of model findings.

Every finding cites a documentation quote and an implementation quote. A finding is
shown as verified only when both quotes are found in the files the model saw. This
turns free-form model output into claims a reviewer can click through.
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from .pack import Pack

FUZZY_THRESHOLD = 92.0
_WS = re.compile(r"\s+")


def _normalise(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace; return the normalised text and an index map back to the source."""
    out: list[str] = []
    index: list[int] = []
    prev_space = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if prev_space:
                continue
            out.append(" ")
            index.append(i)
            prev_space = True
        else:
            out.append(ch)
            index.append(i)
            prev_space = False
    return "".join(out), index


def locate(quote: str, text: str) -> dict | None:
    """Find ``quote`` in ``text``. Returns match kind, score and 1-based line span."""
    quote = quote.strip()
    if len(quote) < 8:
        return None
    pos = text.find(quote)
    if pos >= 0:
        return _span(text, pos, pos + len(quote), "exact", 100.0)
    norm_text, index = _normalise(text)
    norm_quote = _WS.sub(" ", quote)
    pos = norm_text.find(norm_quote)
    if pos >= 0:
        return _span(text, index[pos], index[pos + len(norm_quote) - 1] + 1, "whitespace", 100.0)
    alignment = fuzz.partial_ratio_alignment(norm_quote, norm_text, score_cutoff=FUZZY_THRESHOLD)
    if alignment is not None:
        start = index[alignment.dest_start]
        end = index[max(alignment.dest_end - 1, alignment.dest_start)] + 1
        return _span(text, start, end, "fuzzy", round(alignment.score, 1))
    return None


def _span(text: str, start: int, end: int, kind: str, score: float) -> dict:
    line_start = text.count("\n", 0, start) + 1
    line_end = text.count("\n", 0, end) + 1
    return {"match": kind, "score": score, "line_start": line_start, "line_end": line_end}


def _ground(side: dict, files: dict, pack: Pack) -> dict:
    path = side.get("path", "").removeprefix("./")
    quote = side.get("quote", "")
    result = dict(side, path=path, found=False)
    target = files.get(path)
    if target is not None:
        hit = locate(quote, target.text)
        if hit:
            result.update(hit, found=True)
            return result
    # The model sometimes cites the right text under a sibling path. Accept it elsewhere only when
    # the quote is long enough and occurs in exactly one other file.
    stripped = quote.strip()
    owners = [f for f in pack.files if f.path != path and stripped in f.text] if len(stripped) >= 20 else []
    if len(owners) == 1:
        hit = locate(quote, owners[0].text)
        if hit:
            result.update(hit, found=True, path=owners[0].path, corrected_from=path)
    return result


def verify_findings(findings: list[dict], pack: Pack) -> list[dict]:
    files = pack.by_path()
    verified = []
    for i, finding in enumerate(findings, 1):
        doc = _ground(finding.get("doc", {}), files, pack)
        code = _ground(finding.get("code", {}), files, pack)
        if doc["found"] and code["found"]:
            status = "verified"
        elif doc["found"] or code["found"]:
            status = "partial"
        else:
            status = "unverified"
        verified.append(dict(finding, id=f"D{i:03d}", doc=doc, code=code, status=status))
    return verified
