"""Find what a change forgot: every other place that must change for a diff to be complete.

The model receives the change (a unified diff) *and* the entire repository after the
change, in one request. It reports locations in the current files that still reflect the
old behaviour or are inconsistent with the change. Each location is a verbatim quote of
the current text, which is mechanically located in the files and rejected when it falls
inside lines the diff already changed.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import savant
from .audit import parse_json
from .pack import CHARS_PER_TOKEN, Pack
from .verify import locate

SYSTEM_PROMPT = """You are Leftover, a reviewer that finds what a code change forgot.

You receive a change in progress (a unified diff) and the complete repository as it is
after that change. Changes are often incomplete: a renamed parameter is still used under the
old name elsewhere, one implementation of an interface is updated but its siblings are not,
a new option is added to one entry point but not to the parallel sync/async or CLI variant,
a behaviour change is not reflected in docs, examples, type stubs, tests or configuration.

Find every location in the current repository that must also change for this change to be
complete and consistent. Use the whole repository: the places that matter usually look
nothing like the diff text.

Rules:
- Report only locations that are NOT already changed by the diff.
- Each location must be justified by the intent of the diff, not by unrelated issues.
- `quote` is copied verbatim from the current file: one contiguous span of 20 to 300
  characters that is the exact text needing the change (or, for a missing addition, the
  line right before where it belongs).
- Prefer precision: list a location only if a careful maintainer would agree it must change.
"""

USER_TEMPLATE = """{repository}

<change>
{diff}
</change>

The repository above is the state after the change. List every other location that must
also change for this change to be complete. Return JSON only, matching the schema."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["intent", "locations"],
    "properties": {
        "intent": {"type": "string"},
        "locations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["path", "quote", "kind", "reason", "suggested_change", "confidence"],
                "properties": {
                    "path": {"type": "string"},
                    "quote": {"type": "string"},
                    "kind": {
                        "type": "string",
                        "enum": ["call_site", "sibling_implementation", "docs", "example", "tests", "types", "config", "other"],
                    },
                    "reason": {"type": "string"},
                    "suggested_change": {"type": "string"},
                    "confidence": {"type": "number"},
                },
            },
        },
    },
}

RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "leftover", "strict": True, "schema": SCHEMA}}

_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def changed_lines(diff: str) -> dict[str, set[int]]:
    """New-side line numbers touched by each file in a unified diff (added lines plus
    the line after a deletion).

    Hunk bodies are consumed by the line counts in their ``@@`` header, so content lines
    that happen to start with ``+++`` or ``---`` are never mistaken for file headers.
    """
    touched: dict[str, set[int]] = {}
    path = None
    line = old_left = new_left = 0
    for row in diff.split("\n"):
        if old_left > 0 or new_left > 0:
            if row.startswith("+"):
                touched.setdefault(path, set()).add(line)
                line += 1
                new_left -= 1
            elif row.startswith("-"):
                touched.setdefault(path, set()).add(line)
                old_left -= 1
            elif not row.startswith("\\"):
                line += 1
                old_left -= 1
                new_left -= 1
            continue
        if row.startswith("+++ "):
            target = row[4:].strip()
            path = None if target == "/dev/null" else re.sub(r"^b/", "", target)
            continue
        m = _HUNK.match(row)
        if m and path is not None:
            old_left = int(m.group(1)) if m.group(1) is not None else 1
            line = int(m.group(2))
            new_left = int(m.group(3)) if m.group(3) is not None else 1
    return touched


@dataclass
class LeftoverResult:
    repository: str
    intent: str
    usage: dict
    seconds: float
    request_id: str | None
    locations: list[dict] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)


def verify_locations(locations: list[dict], pack: Pack, diff: str) -> list[dict]:
    files = pack.by_path()
    touched = changed_lines(diff)
    out = []
    for i, loc in enumerate(locations, 1):
        path = loc.get("path", "").removeprefix("./")
        item = dict(loc, id=f"L{i:03d}", path=path, status="unverified")
        target = files.get(path)
        hit = locate(loc.get("quote", ""), target.text) if target else None
        if hit is None:
            # The model sometimes names the wrong file; accept the quote elsewhere only if it is
            # long enough and occurs in exactly one file, so generic lines cannot match by chance.
            quote = loc.get("quote", "").strip()
            owners = [f for f in pack.files if quote in f.text] if len(quote) >= 20 else []
            if len(owners) == 1:
                hit = locate(quote, owners[0].text)
                item.update(path=owners[0].path, corrected_from=path)
        if hit:
            item.update(hit)
            lines = files[item["path"]].text.split("\n")
            # Reports show the file's own text, not the model's (possibly fuzzy-matched) quote.
            item["text"] = "\n".join(lines[hit["line_start"] - 1 : hit["line_end"]])
            span = set(range(hit["line_start"], hit["line_end"] + 1))
            item["status"] = "already_changed" if span & touched.get(item["path"], set()) else "verified"
        out.append(item)
    return out


def normalised_confidence(value) -> float:
    """The model is asked for a 0-1 confidence but sometimes answers on a 0-10 or 0-100 scale."""
    try:
        c = float(value)
    except (TypeError, ValueError):
        return 0.0
    if c > 10:
        c /= 100
    elif c > 1:
        c /= 10
    return max(0.0, min(1.0, c))


def apply_min_confidence(locations: list[dict], threshold: float) -> None:
    """Hide verified locations below ``threshold`` (status ``low_confidence``)."""
    if threshold <= 0:
        return
    for loc in locations:
        if loc["status"] == "verified" and normalised_confidence(loc.get("confidence")) < threshold:
            loc["status"] = "low_confidence"


def git_diff(repo: Path, base: str, head: str | None = None) -> str:
    """The change since the branch left ``base``: ``base...head``, or merge-base..working tree.

    Diffing against the tip of ``base`` would also show newer commits on ``base`` as reverted.
    Output options are pinned so user git configuration cannot change the patch format.
    """
    git = ["git", "-C", str(repo), "-c", "core.quotePath=false"]
    fmt = ["--unified=5", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/"]
    if head:
        args = [*git, "diff", *fmt, f"{base}...{head}"]
    else:
        start = subprocess.run([*git, "merge-base", base, "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        args = [*git, "diff", *fmt, start]
    return subprocess.run(args, check=True, capture_output=True, text=True, errors="replace").stdout


def estimated_tokens(pack: Pack, diff: str) -> int:
    return pack.estimated_tokens() + int(len(diff) / CHARS_PER_TOKEN)


def run_leftover(pack: Pack, diff: str, *, reasoning_effort: str = "high", log_path: Path | None = None, label: str = "leftover") -> LeftoverResult:
    estimate = estimated_tokens(pack, diff)
    if estimate > savant.CONTEXT_LIMIT * 0.97:
        raise SystemExit(
            f"The repository plus the diff is about {estimate:,} tokens, above Savant's 4M context. "
            "Leave out large generated or vendored trees with --exclude, or narrow the scope with --include."
        )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": USER_TEMPLATE.format(repository=pack.render(), diff=diff)},
    ]
    c = savant.complete(messages, reasoning_effort=reasoning_effort, response_format=RESPONSE_FORMAT, log_path=log_path, label=label)
    try:
        data = parse_json(c.content)
    except ValueError as exc:
        if log_path is not None:
            (log_path.parent / "raw-response.txt").write_text(c.content, encoding="utf-8")
        raise SystemExit(f"Savant returned an answer that is not the expected JSON ({exc}); it was saved next to the report.") from exc
    return LeftoverResult(
        repository=pack.root.name,
        intent=data.get("intent", ""),
        usage=c.usage,
        seconds=c.seconds,
        request_id=c.request_id,
        locations=verify_locations(data.get("locations", []), pack, diff),
    )
