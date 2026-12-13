"""Held-out-hunk benchmark for the Leftover task, built from real git history.

For a real multi-file commit, some hunks are held out and the rest are applied to the
parent commit. The result is a realistic "incomplete change". The held-out hunks are the
ground truth: the places the change still has to touch. Three context strategies are run
with the same model, prompt and schema:

- ``full``: the entire repository plus the diff, in one request;
- ``diff_only``: the diff plus the complete files it touches;
- ``bm25``: the diff plus the top-k repository chunks retrieved with the diff as query.

    python -m leftover.holdout build <repo> --cases 10 --work W
    python -m leftover.holdout run W --out results/
    python -m leftover.holdout summarize W:results/
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import openai

from . import savant
from .pack import Pack, PackedFile, classify, pack_repository
from .pr import (
    RESPONSE_FORMAT,
    SYSTEM_PROMPT,
    USER_TEMPLATE,
    parse_json,
    verify_locations,
)
from .retrieval import BM25, chunk_file, grep_context, terms

SKIP_MESSAGE = re.compile(
    r"\b(release|bump|version|typo|format\w*|lint\w*|black|isort|pre-commit|revert|merge|ci|deps?|dependenc\w+|dependabot|"
    r"changelog|workflow|coverage|benchmarks?|flake8|mypy|pyright|ruff|ty|translations?)\b",
    re.IGNORECASE,
)
SKIP_PATH = re.compile(r"(CHANGE|HISTORY|RELEASE|changelog|\.lock$|requirements.*\.txt$|\.github/|/translations?/)", re.IGNORECASE)
HOLDOUT_SUFFIXES = (".py", ".pyi", ".md", ".rst")


@dataclass
class Hunk:
    path: str
    header: str
    lines: list[str]

    @property
    def old_block(self) -> list[str]:
        return [ln[1:] for ln in self.lines if ln[:1] in (" ", "-")]

    @property
    def changed(self) -> int:
        return sum(1 for ln in self.lines if ln[:1] in "+-")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, errors="replace").stdout


def parse_patch(patch: str) -> tuple[dict[str, list[str]], dict[str, list[Hunk]], dict[str, str]]:
    """Split ``git show`` output into per-file headers, hunks and status (M/A/D/R)."""
    headers: dict[str, list[str]] = {}
    hunks: dict[str, list[Hunk]] = {}
    status: dict[str, str] = {}
    path = None
    current: Hunk | None = None
    for row in patch.split("\n"):
        if row.startswith("diff --git "):
            m = re.match(r"diff --git a/(.*) b/(.*)", row)
            path = m.group(2) if m else None
            if path:
                headers[path] = [row]
                hunks[path] = []
                status[path] = "M"
            current = None
            continue
        if path is None:
            continue
        if row.startswith("@@"):
            current = Hunk(path, row, [])
            hunks[path].append(current)
            continue
        if current is None:
            headers[path].append(row)
            if row.startswith("new file"):
                status[path] = "A"
            elif row.startswith("deleted file"):
                status[path] = "D"
            elif row.startswith(("rename from", "similarity index")):
                status[path] = "R"
            elif row.startswith("Binary files"):
                status[path] = "B"
            continue
        if row.startswith(("+", "-", " ")) or row == "":
            if row == "":
                row = " "
            current.lines.append(row)
        elif row.startswith("\\"):
            current.lines.append(row)
    for hs in hunks.values():
        for h in hs:
            while h.lines and h.lines[-1] == " ":
                h.lines.pop()
    return headers, hunks, status


def render_patch(headers: dict[str, list[str]], hunks: dict[str, list[Hunk]], keep: set[int]) -> str:
    out: list[str] = []
    for path, hs in hunks.items():
        kept = [h for h in hs if id(h) in keep]
        if not kept:
            continue
        out += headers[path]
        for h in kept:
            out.append(h.header)
            out += h.lines
    return "\n".join(out) + "\n"


def eligible_commits(repo: Path, limit: int) -> list[str]:
    log = _git(repo, "log", "--no-merges", f"-n{limit}", "--format=%H%x00%s")
    out = []
    for row in log.strip().split("\n"):
        sha, _, subject = row.partition("\0")
        if SKIP_MESSAGE.search(subject):
            continue
        out.append(sha)
    return out


def build(repo: Path, work: Path, cases: int, seed_value: int, scan: int = 1500, exclude: list[str] | None = None,
          cross_file: bool = False) -> list[dict]:
    rng = random.Random(seed_value)
    repo = repo.resolve()
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    built: list[dict] = []
    reasons: Counter = Counter()
    commits = eligible_commits(repo, scan)
    rng.shuffle(commits)
    for sha in commits:
        if len(built) >= cases:
            break
        patch = _git(repo, "show", "--format=", "--unified=3", "--no-renames", sha)
        headers, hunks, status = parse_patch(patch)
        files = [p for p in hunks if hunks[p]]
        total_changed = sum(h.changed for hs in hunks.values() for h in hs)
        n_hunks = sum(len(hs) for hs in hunks.values())
        if not (2 <= len(files) <= 10 and 3 <= n_hunks <= 20 and total_changed <= 300):
            reasons["size"] += 1
            continue
        if any(status[p] == "B" for p in files):
            reasons["binary"] += 1
            continue
        pool = [
            h for p in files for h in hunks[p]
            if status[p] == "M" and not SKIP_PATH.search(p) and p.endswith(HOLDOUT_SUFFIXES)
            and any(ln[1:].strip() for ln in h.lines if ln[:1] in "+-") and len(h.old_block) >= 3
        ]
        if not pool:
            reasons["no_holdout_candidate"] += 1
            continue
        if cross_file:
            # Hold out every hunk of one file, so the partial diff never touches it.
            whole = sorted({h.path for h in pool if all(x in pool for x in hunks[h.path]) and len(hunks[h.path]) <= 3})
            if not whole:
                reasons["no_cross_file_candidate"] += 1
                continue
            held = list(hunks[rng.choice(whole)])
        else:
            n_hold = 1 if n_hunks < 5 else rng.choice([1, 2])
            rng.shuffle(pool)
            held = pool[:n_hold]
        held_ids = {id(h) for h in held}
        held_files = {h.path for h in held}
        kept_files = {h.path for p in files for h in hunks[p] if id(h) not in held_ids}
        if not kept_files - held_files:
            reasons["no_other_file_left"] += 1
            continue
        keep = {id(h) for p in files for h in hunks[p] if id(h) not in held_ids}
        partial = render_patch(headers, hunks, keep)
        parent = _git(repo, "rev-parse", f"{sha}^").strip()
        case_id = f"{repo.name}-{'x' if cross_file else ''}{sha[:8]}"
        dest = work / case_id
        if dest.exists():
            subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", str(dest)], capture_output=True, check=False)
        _git(repo, "worktree", "add", "--detach", "--force", str(dest), parent)
        applied = subprocess.run(["git", "-C", str(dest), "apply", "--whitespace=nowarn", "-"], input=partial, text=True, capture_output=True, check=False)
        if applied.returncode != 0:
            reasons["apply_failed"] += 1
            if reasons["apply_failed"] <= 2:
                print(f"[holdout] apply failed for {sha[:8]}: {applied.stderr.strip()[:300]}", flush=True)
            _git(repo, "worktree", "remove", "--force", str(dest))
            continue
        _git(dest, "add", "-A")
        truth = []
        for h in held:
            text = (dest / h.path).read_text(encoding="utf-8", errors="replace").split("\n")
            block = h.old_block
            start = _find_block(text, block)
            if start is None:
                truth = []
                break
            truth.append({"path": h.path, "line_start": start + 1, "line_end": start + len(block), "hunk": "\n".join([h.header, *h.lines])})
        if not truth:
            reasons["block_not_found"] += 1
            _git(repo, "worktree", "remove", "--force", str(dest))
            continue
        diff = _git(dest, "diff", "--cached", "--unified=5")
        subject = _git(repo, "log", "-1", "--format=%s", sha).strip()
        case = {"id": case_id, "repo": repo.name, "commit": sha, "parent": parent, "title": subject,
                "hunks_total": n_hunks, "files_total": len(files), "held_out": truth, "diff": diff,
                "exclude": exclude or []}
        (work / f"{case_id}.json").write_text(json.dumps(case, indent=2))
        built.append(case)
        print(f"[holdout] {case_id}: {len(files)} files, {n_hunks} hunks, held out {len(truth)} :: {subject[:70]}", flush=True)
    print(f"[holdout] {repo.name}: built {len(built)} cases; skipped {dict(reasons)}", flush=True)
    return built


def _find_block(text: list[str], block: list[str]) -> int | None:
    n = len(block)
    for i in range(len(text) - n + 1):
        if text[i : i + n] == block:
            return i
    stripped = [b.strip() for b in block]
    for i in range(len(text) - n + 1):
        if [t.strip() for t in text[i : i + n]] == stripped:
            return i
    return None


def _change_block(case: dict) -> str:
    return f"Title: {case['title']}\n\n{case['diff']}"


# Number of BM25 chunks (about 4,000 characters each) per retrieval condition:
# "bm25" fits a 32K-token window, "bm25_128k" a 128K-token window.
BM25_TOP_K = {"bm25": 24, "bm25_128k": 100}


def context_pack(strategy: str, full: Pack, case: dict, chunk_chars: int = 4000) -> Pack:
    if strategy == "full":
        return full
    files = full.by_path()
    touched = {m.group(1) for m in re.finditer(r"^\+\+\+ b/(.*)$", case["diff"], re.MULTILINE)}
    if strategy == "diff_only":
        sub = Pack(root=full.root)
        sub.files = [files[p] for p in sorted(touched) if p in files]
        return sub
    if strategy == "grep":
        sub = Pack(root=full.root)
        sub.files = grep_context(full.files, case["diff"])
        return sub
    chunks = []
    for f in full.files:
        chunks += chunk_file(f.path, f.kind, f.text, chunk_chars)
    index = BM25([terms(c.path + " " + c.text) for c in chunks])
    hits = index.top(terms(_change_block(case)), BM25_TOP_K[strategy])
    sub = Pack(root=full.root)
    sub.files = [PackedFile(f"{chunks[h].path}", chunks[h].kind, chunks[h].text) for h in sorted(hits, key=lambda h: (chunks[h].path, chunks[h].start_line))]
    return sub


def score(locations: list[dict], truth: list[dict], slack: int = 3) -> dict:
    verified = [loc for loc in locations if loc["status"] == "verified"]

    def hit(loc: dict, t: dict) -> bool:
        return loc["path"] == t["path"] and loc["line_start"] <= t["line_end"] + slack and loc["line_end"] >= t["line_start"] - slack

    found = [t for t in truth if any(hit(loc, t) for loc in verified)]
    useful = [loc for loc in verified if any(hit(loc, t) for t in truth)]
    return {"held_out": len(truth), "found": len(found), "predictions": len(locations), "verified": len(verified), "matching": len(useful)}


def run_case(case_path: Path, out: Path, strategies: list[str]) -> dict:
    case = json.loads(case_path.read_text())
    root = case_path.parent / case["id"]
    full = pack_repository(root, exclude=case.get("exclude"))
    result = {"id": case["id"], "title": case["title"], "held_out": len(case["held_out"])}
    for strategy in strategies:
        target = out / f"{case['id']}.{strategy}.json"
        if target.exists():
            result[strategy] = json.loads(target.read_text())["score"]
            continue
        ctx = context_pack(strategy, full, case)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_TEMPLATE.format(repository=_render_partial(ctx, strategy), diff=_change_block(case))},
        ]
        c = data = None
        for attempt in (1, 2):
            try:
                c = savant.complete(messages, response_format=RESPONSE_FORMAT, log_path=out / "requests.jsonl", label=f"{case['id']}:{strategy}")
                data = parse_json(c.content)
                break
            except (openai.OpenAIError, ValueError) as exc:
                # An empty or cut-off answer is retried once; the attempt is logged either way.
                print(f"[holdout] {case['id']} {strategy} attempt {attempt} failed: {type(exc).__name__}: {str(exc)[:160]}", flush=True)
        if data is None:
            continue
        locations = verify_locations(data.get("locations", []), full, case["diff"])
        s = score(locations, case["held_out"])
        s.update(prompt_tokens=c.usage.get("prompt_tokens"), completion_tokens=c.usage.get("completion_tokens"), seconds=c.seconds)
        target.write_text(json.dumps({"case": case["id"], "strategy": strategy, "intent": data.get("intent"), "score": s, "locations": locations}, indent=2))
        result[strategy] = s
        print(f"[holdout] {case['id']} {strategy}: {s}", flush=True)
    return result


def rescore(work: Path, out: Path) -> int:
    """Re-verify saved model answers with the current verifier and matcher (no API calls)."""
    changed = 0
    for result_path in sorted(out.glob("*.*.json")):
        if result_path.name == "summary.json":
            continue
        saved = json.loads(result_path.read_text())
        case = json.loads((work / f"{saved['case']}.json").read_text())
        full = pack_repository(work / case["id"], exclude=case.get("exclude"))
        raw = [
            {k: v for k, v in loc.items() if k in ("quote", "kind", "reason", "suggested_change", "confidence")}
            | {"path": loc.get("corrected_from", loc["path"])}
            for loc in saved["locations"]
        ]
        locations = verify_locations(raw, full, case["diff"])
        s = score(locations, case["held_out"])
        s.update({k: saved["score"][k] for k in ("prompt_tokens", "completion_tokens", "seconds") if k in saved["score"]})
        if s != saved["score"] or locations != saved["locations"]:
            changed += 1
            saved.update(score=s, locations=locations)
            result_path.write_text(json.dumps(saved, indent=2))
    return changed


def _render_partial(ctx: Pack, strategy: str) -> str:
    if strategy == "full":
        return ctx.render()
    label = "files touched by the change" if strategy == "diff_only" else "repository excerpts retrieved for this change"
    body = "\n".join(f"<file path=\"{f.path}\" kind=\"{f.kind}\">\n{f.text}\n</file>" for f in ctx.files)
    return f"<repository name=\"{ctx.root.name}\" note=\"{label}; the rest of the repository is not shown\">\n{body}\n</repository>"


def _truth_kind(path: str) -> str:
    low = path.lower()
    if "test" in low.split("/")[0] or "/test" in low:
        return "tests"
    if classify(path) == "doc" or low.startswith(("docs/", "doc/")):
        return "docs"
    if low.endswith((".py", ".pyi")):
        return "code"
    return "config"


def summarize(benchmarks: list[tuple[Path, Path]], strategies: list[str]) -> dict:
    """Paired comparison: only cases where every strategy produced a result are counted."""
    rows = []
    for work, out in benchmarks:
        for case_path in sorted(work.glob("*.json")):
            case = json.loads(case_path.read_text())
            results = {}
            for s in strategies:
                p = out / f"{case['id']}.{s}.json"
                if p.exists():
                    results[s] = json.loads(p.read_text())
            if len(results) == len(strategies):
                rows.append((case, results))
    summary: dict = {"cases": len(rows), "held_out": sum(len(c["held_out"]) for c, _ in rows), "strategies": {}}
    for s in strategies:
        found = sum(r[s]["score"]["found"] for _, r in rows)
        held = sum(r[s]["score"]["held_out"] for _, r in rows)
        verified = sum(r[s]["score"]["verified"] for _, r in rows)
        matching = sum(r[s]["score"]["matching"] for _, r in rows)
        any_hit = sum(1 for _, r in rows if r[s]["score"]["found"] > 0)
        macro = sum(r[s]["score"]["found"] / max(1, r[s]["score"]["held_out"]) for _, r in rows) / max(1, len(rows))
        tokens = [r[s]["score"].get("prompt_tokens") or 0 for _, r in rows]
        by_kind: dict[str, list[int]] = {}
        by_reach: dict[str, list[int]] = {}
        for case, r in rows:
            locs = [loc for loc in r[s]["locations"] if loc["status"] == "verified"]
            touched = set(re.findall(r"^\+\+\+ b/(.*)$", case["diff"], re.MULTILINE))
            for t in case["held_out"]:
                hit = any(loc["path"] == t["path"] and loc["line_start"] <= t["line_end"] + 3 and loc["line_end"] >= t["line_start"] - 3 for loc in locs)
                for table, key in ((by_kind, _truth_kind(t["path"])), (by_reach, "file the diff touches" if t["path"] in touched else "file the diff does not touch")):
                    table.setdefault(key, [0, 0])
                    table[key][0] += hit
                    table[key][1] += 1
        summary["strategies"][s] = {
            "found": found, "held_out": held, "recall": round(found / max(1, held), 3),
            "macro_recall": round(macro, 3), "cases_with_a_hit": any_hit,
            "verified_predictions": verified, "matching_predictions": matching,
            "precision_lower_bound": round(matching / max(1, verified), 3),
            "mean_prompt_tokens": round(sum(tokens) / max(1, len(tokens))), "max_prompt_tokens": max(tokens or [0]),
            "by_kind": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_kind.items())},
            "by_reach": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_reach.items())},
        }
    summary["per_case"] = [
        {"id": c["id"], "title": c["title"], "commit": c["commit"], "held_out": len(c["held_out"]),
         **{s: r[s]["score"]["found"] for s in strategies},
         "full_prompt_tokens": r.get("full", {}).get("score", {}).get("prompt_tokens")}
        for c, r in rows
    ]
    # Cases the whole-repository context solved better than every reduced context, with the evidence.
    summary["full_only"] = []
    if "full" in strategies:
        for c, r in rows:
            others = max((r[s]["score"]["found"] for s in strategies if s != "full"), default=0)
            if r["full"]["score"]["found"] > others:
                hits = [
                    {"path": loc["path"], "line_start": loc["line_start"], "kind": loc["kind"], "reason": loc["reason"], "quote": loc["quote"]}
                    for loc in r["full"]["locations"] if loc["status"] == "verified"
                    and any(loc["path"] == t["path"] and loc["line_start"] <= t["line_end"] + 3 and loc["line_end"] >= t["line_start"] - 3 for t in c["held_out"])
                ]
                summary["full_only"].append({"id": c["id"], "repo": c["repo"], "commit": c["commit"], "title": c["title"],
                                             "found": {s: r[s]["score"]["found"] for s in strategies}, "held_out": len(c["held_out"]), "hits": hits})
    return summary


STRATEGY_LABELS = {
    "full": "Whole repository, one request",
    "diff_only": "Diff + touched files only",
    "bm25": "Diff + BM25 top-24 chunks",
    "bm25_128k": "Diff + BM25 top-100 chunks",
    "grep": "Diff + grep of changed identifiers",
}


def to_markdown(summary: dict) -> str:
    head = (
        f"{summary['cases']} cases, {summary['held_out']} ground-truth locations. "
        "Only verified locations (quote found in the file, not inside lines the diff already changed) are scored.\n\n"
        "| Context given to Savant | Locations found | Recall | Mean recall per case | Cases with a hit | Precision (lower bound) | Mean prompt tokens |\n"
        "|---|---|---|---|---|---|---|\n"
    )
    rows = []
    for key, v in summary["strategies"].items():
        rows.append(
            f"| {STRATEGY_LABELS.get(key, key)} | {v['found']}/{v['held_out']} | {v['recall']:.0%} | {v['macro_recall']:.0%} | "
            f"{v['cases_with_a_hit']}/{summary['cases']} | {v['precision_lower_bound']:.0%} | {v['mean_prompt_tokens']:,} |"
        )
    tables = ""
    for field, title in (("by_reach", "Ground-truth location"), ("by_kind", "Ground truth in")):
        keys = sorted({k for v in summary["strategies"].values() for k in v[field]})
        tables += f"\n\n| {title} | " + " | ".join(STRATEGY_LABELS.get(k, k) for k in summary["strategies"]) + " |\n"
        tables += "|---|" + "---|" * len(summary["strategies"]) + "\n"
        for key in keys:
            tables += f"| {key} | " + " | ".join(v[field].get(key, "0/0") for v in summary["strategies"].values()) + " |\n"
    return head + "\n".join(rows) + tables


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="leftover-holdout")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("repo")
    b.add_argument("--cases", type=int, default=10)
    b.add_argument("--seed", type=int, default=11)
    b.add_argument("--work", required=True)
    b.add_argument("--scan", type=int, default=1500, help="consider only the most recent N commits")
    b.add_argument("--exclude", action="append", help="glob to leave out of the packed repository (repeatable)")
    b.add_argument("--cross-file", action="store_true", help="hold out every hunk of one file, so the partial diff never touches it")
    r = sub.add_parser("run")
    r.add_argument("work")
    r.add_argument("--out", required=True)
    r.add_argument("--strategies", default="full,diff_only,bm25")
    r.add_argument("--workers", type=int, default=6)
    r.add_argument("--only", help="comma-separated case ids")
    rs = sub.add_parser("rescore")
    rs.add_argument("work")
    rs.add_argument("out")
    s = sub.add_parser("summarize")
    s.add_argument("pairs", nargs="+", help="WORK:OUT pairs of case and result directories")
    s.add_argument("--strategies", default="full,diff_only,bm25")
    s.add_argument("--json", help="write the summary here")
    s.add_argument("--markdown", help="write a Markdown table here")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        build(Path(args.repo), Path(args.work), args.cases, args.seed, args.scan, args.exclude, args.cross_file)
        return 0
    if args.cmd == "rescore":
        print(f"[holdout] rescored {rescore(Path(args.work), Path(args.out))} result files")
        return 0
    if args.cmd == "summarize":
        pairs = [tuple(Path(x) for x in p.split(":", 1)) for p in args.pairs]
        summary = summarize(pairs, args.strategies.split(","))
        text = json.dumps(summary, indent=2)
        if args.json:
            Path(args.json).write_text(text)
        if args.markdown:
            Path(args.markdown).write_text(to_markdown(summary))
        print(json.dumps({k: v for k, v in summary.items() if k not in ("per_case", "full_only")}, indent=2))
        return 0
    work = Path(args.work)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cases = sorted(work.glob("*.json"))
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c.stem in wanted]
    strategies = args.strategies.split(",")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda p: run_case(p, out, strategies), cases))
    (out / "summary.json").write_text(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
