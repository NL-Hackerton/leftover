"""Whole-repository documentation drift audit in one Savant request."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import savant
from .pack import Pack
from .verify import verify_findings

SYSTEM_PROMPT = """You are an auditor that finds documentation drift.

Documentation drift is a statement in the documentation (Markdown/reST pages, README,
changelog entries that describe current behaviour, docstrings or code comments) that is
contradicted by the implementation shipped in the same repository. Examples: a documented
default value that differs from the code, a parameter, option, flag, method, class or
environment variable that the docs describe but that was renamed or removed, an exception
type or return value that differs, an example that cannot run against the current API, a
version or compatibility claim that the packaging metadata contradicts.

You receive the entire repository in one message. Use all of it: a claim on one page may be
contradicted by code in a different package, by configuration, or by the combination of
several files. Work systematically through every documentation file and check each concrete,
checkable claim against the implementation.

Rules:
- Report only contradictions you can prove from the provided files. No style issues,
  typos, missing docs, or speculation about behaviour outside the repository.
- Do not report historical changelog entries that describe past versions.
- `doc.quote` and `code.quote` must be copied verbatim from the cited files: one contiguous
  span, 20 to 300 characters, exact characters including punctuation. Pick the span that
  states the claim and the span that contradicts it.
- If the contradiction depends on more than one implementation file, put the most direct
  one in `code` and name the others in `related_paths`.
- Prefer fewer, certain findings over many weak ones.
"""

USER_TEMPLATE = """{repository}

Audit the repository above for documentation drift. Return JSON only, matching the schema."""

FINDING_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings", "doc_files_reviewed"],
    "properties": {
        "doc_files_reviewed": {"type": "integer"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "title", "category", "severity", "doc", "code",
                    "related_paths", "explanation", "suggested_fix", "confidence",
                ],
                "properties": {
                    "title": {"type": "string"},
                    "category": {
                        "type": "string",
                        "enum": [
                            "default_value", "renamed_or_removed", "signature",
                            "behavior", "exception", "example", "version", "config", "other",
                        ],
                    },
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "doc": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["path", "quote"],
                        "properties": {"path": {"type": "string"}, "quote": {"type": "string"}},
                    },
                    "code": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["path", "quote"],
                        "properties": {"path": {"type": "string"}, "quote": {"type": "string"}},
                    },
                    "related_paths": {"type": "array", "items": {"type": "string"}},
                    "explanation": {"type": "string"},
                    "suggested_fix": {"type": "string"},
                    "confidence": {"type": "number"},
                },
            },
        },
    },
}

RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "drift_audit", "strict": True, "schema": FINDING_SCHEMA},
}


@dataclass
class AuditResult:
    repository: str
    files: int
    doc_files: int
    estimated_tokens: int
    usage: dict
    seconds: float
    request_id: str | None
    model: str
    findings: list[dict] = field(default_factory=list)
    doc_files_reviewed: int | None = None
    raw: str = ""

    def to_json(self) -> dict:
        return asdict(self)


def parse_json(text: str) -> dict:
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


def run_audit(
    pack: Pack,
    *,
    reasoning_effort: str = "high",
    log_path: Path | None = None,
    label: str = "audit",
) -> AuditResult:
    estimated = pack.estimated_tokens()
    if estimated > savant.CONTEXT_LIMIT * 0.97:
        raise SystemExit(
            f"Repository is ~{estimated:,} tokens, above Savant's 4M context. Narrow it with --include."
        )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": USER_TEMPLATE.format(repository=pack.render())},
    ]
    completion = savant.complete(
        messages,
        reasoning_effort=reasoning_effort,
        response_format=RESPONSE_FORMAT,
        log_path=log_path,
        label=label,
    )
    data = parse_json(completion.content)
    findings = verify_findings(data.get("findings", []), pack)
    return AuditResult(
        repository=pack.root.name,
        files=len(pack.files),
        doc_files=sum(1 for f in pack.files if f.kind == "doc"),
        estimated_tokens=estimated,
        usage=completion.usage,
        seconds=completion.seconds,
        request_id=completion.request_id,
        model=completion.model,
        findings=findings,
        doc_files_reviewed=data.get("doc_files_reviewed"),
        raw=completion.content,
    )
