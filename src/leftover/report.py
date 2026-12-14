"""Markdown, SARIF and static HTML reports for an audit result."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
STATUS_ORDER = {"verified": 0, "partial": 1, "unverified": 2}


def _sorted(findings: list[dict]) -> list[dict]:
    return sorted(findings, key=lambda f: (STATUS_ORDER[f["status"]], SEVERITY_ORDER.get(f.get("severity"), 3)))


def _loc(side: dict) -> str:
    if side.get("found"):
        return f"{side['path']}:{side['line_start']}"
    return f"{side.get('path', '?')} (quote not found)"


def markdown(result) -> str:
    usage = result.usage or {}
    lines = [
        f"# Documentation drift report: {result.repository}",
        "",
        f"- Files in context: {result.files} ({result.doc_files} documentation)",
        f"- Prompt tokens (one request): {usage.get('prompt_tokens', 'n/a')}",
        f"- Model: {result.model} · {result.seconds}s",
        "",
    ]
    for f in _sorted(result.findings):
        lines += [
            f"## {f['id']} [{f['status']}] {f['title']}",
            "",
            f"- Category: {f['category']} · Severity: {f['severity']}",
            f"- Documentation: `{_loc(f['doc'])}`",
            f"  > {f['doc'].get('quote', '').strip()}",
            f"- Implementation: `{_loc(f['code'])}`",
            "  ```",
            f"  {f['code'].get('quote', '').strip()}",
            "  ```",
            f"- Why: {f['explanation']}",
            f"- Fix: {f['suggested_fix']}",
            "",
        ]
    return "\n".join(lines)


def sarif(result) -> dict:
    results = []
    for f in result.findings:
        if f["status"] != "verified":
            continue
        doc = f["doc"]
        results.append({
            "ruleId": f"drift/{f['category']}",
            "level": {"high": "error", "medium": "warning"}.get(f["severity"], "note"),
            "message": {"text": f"{f['title']}: {f['explanation']}"},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": doc["path"]},
                    "region": {"startLine": doc["line_start"], "endLine": doc["line_end"]},
                }
            }],
            "relatedLocations": [{
                "id": 1,
                "message": {"text": "contradicting implementation"},
                "physicalLocation": {
                    "artifactLocation": {"uri": f["code"]["path"]},
                    "region": {"startLine": f["code"]["line_start"], "endLine": f["code"]["line_end"]},
                },
            }],
        })
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": {"name": "Leftover audit"}}, "results": results}],
    }


_CSS = """
:root{--bg:#0d1117;--fg:#e6edf3;--muted:#8b949e;--line:#30363d;--card:#161b22;--ok:#3fb950;--warn:#d29922;--bad:#f85149;--acc:#58a6ff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 20px}h1{margin:0 0 4px;font-size:26px}.sub{color:var(--muted)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:24px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}.stat b{display:block;font-size:24px}
.stat span{color:var(--muted);font-size:13px}.filters{margin:8px 0 16px;display:flex;gap:8px;flex-wrap:wrap}
.filters button{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:999px;padding:4px 12px;cursor:pointer}
.filters button.on{border-color:var(--acc);color:var(--acc)}
.f{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:12px 0}
.f h2{font-size:17px;margin:0 0 8px}.tag{display:inline-block;font-size:12px;border-radius:6px;padding:1px 8px;margin-right:6px;border:1px solid var(--line)}
.verified{color:var(--ok);border-color:var(--ok)}.partial{color:var(--warn);border-color:var(--warn)}.unverified{color:var(--bad);border-color:var(--bad)}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:10px 0}@media(max-width:760px){.pair{grid-template-columns:1fr}}
.side{border:1px solid var(--line);border-radius:8px;overflow:hidden}.side .h{background:#1f2630;padding:6px 10px;font-size:13px;color:var(--muted)}
.side pre{margin:0;padding:10px;white-space:pre-wrap;word-break:break-word;font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}
p.why{margin:6px 0}p.fix{margin:6px 0;color:var(--muted)}
"""

_JS = """
document.querySelectorAll('.filters button').forEach(b=>b.onclick=()=>{
document.querySelectorAll('.filters button').forEach(x=>x.classList.remove('on'));b.classList.add('on');
const s=b.dataset.s;document.querySelectorAll('.f').forEach(f=>f.style.display=(s==='all'||f.dataset.s===s)?'':'none');});
"""


def html_report(result, source_url: str | None = None) -> str:
    usage = result.usage or {}
    esc = html.escape
    counts = {s: sum(1 for f in result.findings if f["status"] == s) for s in STATUS_ORDER}

    def link(side: dict) -> str:
        label = esc(_loc(side))
        if source_url and side.get("found"):
            return f'<a href="{esc(source_url)}/{esc(side["path"])}#L{side["line_start"]}-L{side["line_end"]}">{label}</a>'
        return label

    cards = []
    for f in _sorted(result.findings):
        cards.append(f"""<section class="f" data-s="{f['status']}">
<h2>{esc(f['id'])} · {esc(f['title'])}</h2>
<span class="tag {f['status']}">{f['status']}</span><span class="tag">{esc(f['category'])}</span><span class="tag">{esc(f['severity'])}</span>
<div class="pair"><div class="side"><div class="h">Documentation · {link(f['doc'])}</div><pre>{esc(f['doc'].get('quote', '').strip())}</pre></div>
<div class="side"><div class="h">Implementation · {link(f['code'])}</div><pre>{esc(f['code'].get('quote', '').strip())}</pre></div></div>
<p class="why">{esc(f['explanation'])}</p><p class="fix">Fix: {esc(f['suggested_fix'])}</p></section>""")
    prompt_tokens = usage.get("prompt_tokens")
    tokens = f"{prompt_tokens:,}" if isinstance(prompt_tokens, int) else "n/a"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Leftover audit · {esc(result.repository)}</title><style>{_CSS}</style></head><body><main>
<h1>Leftover audit · {esc(result.repository)}</h1>
<div class="sub">Documentation that contradicts the code, found by reading the whole repository in one SubQ Savant request.</div>
<div class="stats">
<div class="stat"><b>{tokens}</b><span>prompt tokens, one request</span></div>
<div class="stat"><b>{result.files}</b><span>files in context ({result.doc_files} docs)</span></div>
<div class="stat"><b>{counts['verified']}</b><span>verified drifts (both quotes found)</span></div>
<div class="stat"><b>{result.seconds:.0f}s</b><span>wall time · {esc(result.model)}</span></div>
</div>
<div class="filters"><button class="on" data-s="all">All {len(result.findings)}</button><button data-s="verified">Verified {counts['verified']}</button><button data-s="partial">Partial {counts['partial']}</button><button data-s="unverified">Unverified {counts['unverified']}</button></div>
{''.join(cards)}
</main><script>{_JS}</script></body></html>"""


def write_reports(result, out: Path, source_url: str | None = None) -> list[Path]:
    paths = [out / "report.md", out / "report.html", out / "report.sarif"]
    paths[0].write_text(markdown(result), encoding="utf-8")
    paths[1].write_text(html_report(result, source_url), encoding="utf-8")
    paths[2].write_text(json.dumps(sarif(result), indent=2), encoding="utf-8")
    return paths


def _plain(text: str) -> str:
    """Model-written prose for a PR comment: no @mentions, no Markdown links or images."""
    text = " ".join(str(text).split())
    return text.replace("@", "@\u200b").replace("](", "]\u200b(").replace("<", "&lt;")


def _fence(text: str) -> list[str]:
    """Wrap text in a code fence longer than any backtick run inside it."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"  {fence}", *(f"  {row}" for row in text.split("\n")), f"  {fence}"]


def leftover_markdown(result, source_url: str | None = None) -> str:
    """A pull-request comment: what the change does and what it still has to touch.

    The quoted code is the file's own text at the verified lines. With ``source_url``
    (e.g. ``https://github.com/org/repo/blob/<sha>``) every location links to those lines.
    """
    verified = [loc for loc in result.locations if loc["status"] == "verified"]
    tokens = (result.usage or {}).get("prompt_tokens")
    if result.request_id is None and not tokens:
        summary = "No request was sent."
    elif isinstance(tokens, int):
        summary = f"Read the whole repository with the change in one SubQ Savant request ({tokens:,} tokens, {result.seconds:.0f}s)."
    else:
        summary = "Read the whole repository with the change in one SubQ Savant request."
    lines = ["<!-- leftover -->", "### Leftover: places this change still has to touch", "", f"Intent: {_plain(result.intent)}", "", summary, ""]
    if not verified:
        lines.append("No verified leftovers.")
    for loc in verified:
        where = f"{loc['path']}:{loc['line_start']}"
        label = f"[`{where}`]({source_url.rstrip('/')}/{loc['path']}#L{loc['line_start']}-L{loc['line_end']})" if source_url else f"`{where}`"
        lines += [
            f"- **{label}** ({loc['kind']}) {_plain(loc['reason'])}",
            *_fence(loc.get("text", loc["quote"]).rstrip()),
            f"  Suggested: {_plain(loc['suggested_change'])}",
        ]
    dropped = len(result.locations) - len(verified)
    if dropped:
        lines += ["", f"<sub>{dropped} suggestion(s) hidden: quote not found in the files, inside lines the change already edits, or below --min-confidence.</sub>"]
    return "\n".join(lines) + "\n"


def leftover_sarif(result) -> dict:
    results = [{
        "ruleId": f"leftover/{loc['kind']}",
        "level": "warning",
        "message": {"text": f"{loc['reason']} Suggested: {loc['suggested_change']}"},
        "locations": [{"physicalLocation": {
            "artifactLocation": {"uri": loc["path"]},
            "region": {"startLine": loc["line_start"], "endLine": loc["line_end"]},
        }}],
    } for loc in result.locations if loc["status"] == "verified"]
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": {"name": "Leftover"}}, "results": results}],
    }


def leftover_html(result) -> str:
    esc = html.escape
    verified = [loc for loc in result.locations if loc["status"] == "verified"]
    tokens = (result.usage or {}).get("prompt_tokens")
    cards = "".join(
        f"""<section class="f"><h2>{esc(loc['path'])}:{loc['line_start']}</h2>
<span class="tag verified">{esc(loc['kind'])}</span>
<div class="side"><div class="h">Current text</div><pre>{esc(loc.get('text', loc['quote']).rstrip())}</pre></div>
<p class="why">{esc(loc['reason'])}</p><p class="fix">Suggested: {esc(loc['suggested_change'])}</p></section>"""
        for loc in verified
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Leftover · {esc(result.repository)}</title><style>{_CSS}</style></head><body><main>
<h1>Leftover · {esc(result.repository)}</h1><div class="sub">{esc(result.intent)}</div>
<div class="stats"><div class="stat"><b>{f'{tokens:,}' if isinstance(tokens, int) else 'n/a'}</b><span>prompt tokens, one request</span></div>
<div class="stat"><b>{len(verified)}</b><span>verified leftovers</span></div><div class="stat"><b>{result.seconds:.0f}s</b><span>wall time</span></div></div>
{cards}</main></body></html>"""


def write_leftover_reports(result, out: Path, source_url: str | None = None) -> list[Path]:
    paths = [out / "leftover.md", out / "leftover.html", out / "leftover.sarif", out / "leftover.json"]
    paths[0].write_text(leftover_markdown(result, source_url), encoding="utf-8")
    paths[1].write_text(leftover_html(result), encoding="utf-8")
    paths[2].write_text(json.dumps(leftover_sarif(result), indent=2), encoding="utf-8")
    paths[3].write_text(json.dumps(result.to_json(), indent=2), encoding="utf-8")
    return paths
