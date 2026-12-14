"""Command-line entry point: ``leftover``."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .pack import pack_repository


def _pack_from(args: argparse.Namespace):
    return pack_repository(args.repo, include=args.include, exclude=args.exclude)


def cmd_pack(args: argparse.Namespace) -> int:
    pack = _pack_from(args)
    docs = [f for f in pack.files if f.kind == "doc"]
    print(json.dumps({
        "repository": pack.root.name,
        "files": len(pack.files),
        "doc_files": len(docs),
        "code_files": len(pack.files) - len(docs),
        "chars": pack.chars,
        "estimated_tokens": pack.estimated_tokens(),
        "skipped": len(pack.skipped),
    }, indent=2))
    if args.write:
        Path(args.write).write_text(pack.render(), encoding="utf-8")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    from .audit import run_audit
    from .report import write_reports

    pack = _pack_from(args)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"[leftover] {pack.root.name}: {len(pack.files)} files, ~{pack.estimated_tokens():,} tokens in one request", flush=True)
    result = run_audit(pack, reasoning_effort=args.effort, log_path=out / "requests.jsonl")
    (out / "audit.json").write_text(json.dumps(result.to_json(), indent=2), encoding="utf-8")
    paths = write_reports(result, out)
    counts = {s: sum(1 for f in result.findings if f["status"] == s) for s in ("verified", "partial", "unverified")}
    print(json.dumps({
        "prompt_tokens": result.usage.get("prompt_tokens"),
        "completion_tokens": result.usage.get("completion_tokens"),
        "seconds": result.seconds,
        "findings": counts,
        "reports": [str(p) for p in paths],
    }, indent=2))
    if args.fail_on_verified and counts["verified"]:
        return 1
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    """Re-render reports from a saved audit.json (for example with source links)."""
    from types import SimpleNamespace

    from .report import write_reports

    data = json.loads(Path(args.audit).read_text(encoding="utf-8"))
    out = Path(args.out or Path(args.audit).parent)
    out.mkdir(parents=True, exist_ok=True)
    for p in write_reports(SimpleNamespace(**data), out, source_url=args.source_url):
        print(p)
    return 0


def cmd_pr(args: argparse.Namespace) -> int:
    from .pr import LeftoverResult, apply_min_confidence, git_diff, run_leftover
    from .report import write_leftover_reports

    pack = _pack_from(args)
    if args.head and _rev(pack.root, args.head) != _rev(pack.root, "HEAD"):
        # Replay mode: the change is base..head, the repository is today's checkout. Useful for
        # asking what an already merged PR still left behind; locations refer to the checkout.
        print(f"[leftover] note: the checkout is not at --head; reviewing {args.base}...{args.head} against the current checkout "
              "(line numbers refer to the checkout, so the already-changed filter is approximate)", file=sys.stderr)
    diff = git_diff(pack.root, args.base, args.head)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if not diff.strip():
        result = LeftoverResult(pack.root.name, f"No changes between {args.base} and {args.head or 'the working tree'}.", {}, 0.0, None)
        write_leftover_reports(result, out, args.source_url)
        print(f"[leftover] {result.intent} Nothing to review.")
        return 0
    print(f"[leftover] {pack.root.name}: change of {diff.count(chr(10)):,} diff lines + {len(pack.files)} files (~{pack.estimated_tokens():,} tokens) in one request", flush=True)
    result = run_leftover(pack, diff, reasoning_effort=args.effort, log_path=out / "requests.jsonl")
    apply_min_confidence(result.locations, args.min_confidence)
    paths = write_leftover_reports(result, out, args.source_url)
    verified = [loc for loc in result.locations if loc["status"] == "verified"]
    print(json.dumps({
        "intent": result.intent,
        "prompt_tokens": result.usage.get("prompt_tokens"),
        "seconds": result.seconds,
        "verified_locations": len(verified),
        "reports": [str(p) for p in paths],
    }, indent=2))
    return 1 if args.fail_on_leftover and verified else 0


def _rev(repo: Path, rev: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", rev], check=True, capture_output=True, text=True).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="leftover", description="Find what a change forgot by reading the whole repository in one SubQ Savant request.")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("repo", help="path to a repository checkout")
        p.add_argument("--include", action="append", help="glob of paths to keep (repeatable)")
        p.add_argument("--exclude", action="append", help="extra glob to skip (repeatable)")

    p_pr = sub.add_parser("pr", help="find what a change forgot: places that still need the same change")
    common(p_pr)
    p_pr.add_argument("--base", default="origin/main", help="base revision (default: origin/main)")
    p_pr.add_argument("--head", help="head revision (default: the working tree)")
    p_pr.add_argument("--out", default="leftover-report", help="output directory")
    p_pr.add_argument("--effort", default="high", choices=["low", "high", "max"], help="Savant reasoning effort")
    p_pr.add_argument("--fail-on-leftover", action="store_true", help="exit 1 when a verified leftover is found (for CI)")
    p_pr.add_argument("--source-url", help="link locations in the comment, e.g. https://github.com/org/repo/blob/<sha>")
    p_pr.add_argument("--min-confidence", type=float, default=0.0,
                      help="hide locations the model rated below this confidence (0-1); 0.85 trades some recall for precision")
    p_pr.set_defaults(func=cmd_pr)

    p_audit = sub.add_parser("audit", help="whole-repository audit: documentation that contradicts the code")
    common(p_audit)
    p_audit.add_argument("--out", default="leftover-audit", help="output directory")
    p_audit.add_argument("--effort", default="high", choices=["low", "high", "max"], help="Savant reasoning effort")
    p_audit.add_argument("--fail-on-verified", action="store_true", help="exit 1 when verified drift is found (for CI)")
    p_audit.set_defaults(func=cmd_audit)

    p_pack = sub.add_parser("pack", help="show what would be sent, without calling the API")
    common(p_pack)
    p_pack.add_argument("--write", help="write the rendered prompt to this file")
    p_pack.set_defaults(func=cmd_pack)

    p_render = sub.add_parser("render", help="re-render reports from a saved audit.json")
    p_render.add_argument("audit", help="path to audit.json")
    p_render.add_argument("--out", help="output directory (default: next to audit.json)")
    p_render.add_argument("--source-url", help="base URL for line links, e.g. https://github.com/org/repo/blob/<sha>")
    p_render.set_defaults(func=cmd_render)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
