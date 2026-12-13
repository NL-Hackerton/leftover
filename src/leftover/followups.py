"""Real-leftover benchmark mined from git history.

A *follow-up* commit is one whose message says it finishes or fixes something an
earlier pull request missed ("follow-up to #123", "forgot to ...", "missed in #123").
For each confirmed pair, the benchmark state is the repository right before the
follow-up commit, the change shown to the model is the original pull request's diff,
and the ground truth is the set of locations the follow-up commit had to touch.

    python -m leftover.followups mine <repo>              # list candidate pairs
    python -m leftover.followups build <repo> <follow-up-sha> <original-sha> --work W
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from .holdout import HOLDOUT_SUFFIXES, SKIP_PATH, _find_block, _git, parse_patch

# Follow-up fixes often land in configuration or templates, so those count as ground truth too.
TRUTH_SUFFIXES = (*HOLDOUT_SUFFIXES, ".ini", ".toml", ".cfg", ".html", ".txt", ".yml", ".yaml")

FOLLOW_UP = re.compile(
    r"follow[- ]?up|forgot|forgotten|missed|missing (?:\w+ ){0,3}(?:from|in) #|leftover|left over|"
    r"remaining (?:\w+ ){0,2}(?:occurrences|usages|references|places)|also (?:update|change|rename|apply)|"
    r"(?:update|fix|rename)s? (?:the )?(?:other|remaining)",
    re.IGNORECASE,
)
PR_REF = re.compile(r"#(\d{2,6})")


def mine(repo: Path, limit: int = 4000) -> list[dict]:
    log = _git(repo, "log", f"-n{limit}", "--format=%H%x00%s%x00%b%x1e")
    subjects: dict[str, str] = {}
    entries = []
    for raw in log.split("\x1e"):
        raw = raw.strip("\n")
        if not raw:
            continue
        sha, subject, body = (raw.split("\0") + ["", ""])[:3]
        subjects[sha] = subject
        entries.append((sha, subject, body))
    by_pr: dict[str, str] = {}
    for sha, subject, _ in entries:
        m = re.search(r"\(#(\d+)\)\s*$", subject) or re.match(r"Merge pull request #(\d+)", subject)
        if m:
            by_pr.setdefault(m.group(1), sha)
    pairs = []
    for sha, subject, body in entries:
        text = f"{subject}\n{body}"
        if not FOLLOW_UP.search(text):
            continue
        own = re.search(r"\(#(\d+)\)\s*$", subject) or re.match(r"Merge pull request #(\d+)", subject)
        refs = [r for r in PR_REF.findall(text) if not own or r != own.group(1)]
        originals = [by_pr[r] for r in refs if r in by_pr and by_pr[r] != sha]
        pairs.append({
            "follow_up": sha, "subject": subject, "refs": refs,
            "original": originals[0] if originals else None,
            "original_subject": subjects.get(originals[0]) if originals else None,
        })
    return pairs


def build(repo: Path, follow_up: str, original: str, work: Path, exclude: list[str] | None = None) -> dict | None:
    repo = repo.resolve()
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    state = _git(repo, "rev-parse", f"{follow_up}^1").strip()
    fix_patch = _git(repo, "diff", "--unified=3", "--no-renames", f"{follow_up}^1", follow_up)
    _, hunks, status = parse_patch(fix_patch)
    case_id = f"{repo.name}-fu-{follow_up[:8]}"
    dest = work / case_id
    if dest.exists():
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(dest)], capture_output=True, check=False)
    _git(repo, "worktree", "add", "--detach", "--force", str(dest), state)
    truth = []
    for path, hs in hunks.items():
        if status.get(path) != "M" or SKIP_PATH.search(path) or not path.endswith(TRUTH_SUFFIXES):
            continue
        text = (dest / path).read_text(encoding="utf-8", errors="replace").split("\n")
        for h in hs:
            start = _find_block(text, h.old_block)
            if start is not None:
                truth.append({"path": path, "line_start": start + 1, "line_end": start + len(h.old_block),
                              "hunk": "\n".join([h.header, *h.lines])})
    if not truth:
        _git(repo, "worktree", "remove", "--force", str(dest))
        return None
    diff = _git(repo, "diff", "--unified=5", f"{original}^1", original)
    case = {
        "id": case_id, "repo": repo.name, "kind": "follow_up", "commit": follow_up, "parent": state,
        "original": original, "title": _git(repo, "log", "-1", "--format=%s", original).strip(),
        "follow_up_subject": _git(repo, "log", "-1", "--format=%s", follow_up).strip(),
        "held_out": truth, "diff": diff, "exclude": exclude or [],
    }
    (work / f"{case_id}.json").write_text(json.dumps(case, indent=2))
    return case


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="leftover-followups")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mine")
    m.add_argument("repo")
    m.add_argument("--limit", type=int, default=4000)
    b = sub.add_parser("build")
    b.add_argument("repo")
    b.add_argument("follow_up")
    b.add_argument("original")
    b.add_argument("--work", required=True)
    b.add_argument("--exclude", action="append")
    args = ap.parse_args(argv)
    if args.cmd == "mine":
        for p in mine(Path(args.repo), args.limit):
            if p["original"]:
                print(json.dumps(p))
        return 0
    case = build(Path(args.repo), args.follow_up, args.original, Path(args.work), args.exclude)
    print(json.dumps({k: case[k] for k in ("id", "title", "follow_up_subject")} | {"held_out": len(case["held_out"])}) if case else "no usable ground truth")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
