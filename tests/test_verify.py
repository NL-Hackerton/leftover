from pathlib import Path

from leftover.pack import Pack, PackedFile
from leftover.verify import locate, verify_findings

DOC = """# Limits

The default `keepalive_expiry` is 5 seconds, after which idle
connections are closed.
"""

CODE = """class Limits:
    def __init__(self, *, keepalive_expiry: float | None = 20.0) -> None:
        self.keepalive_expiry = keepalive_expiry
"""


def make_pack() -> Pack:
    pack = Pack(root=Path("/tmp/repo"))
    pack.files = [PackedFile("docs/limits.md", "doc", DOC), PackedFile("pkg/config.py", "code", CODE)]
    return pack


def test_locate_exact_and_whitespace_tolerant():
    exact = locate("keepalive_expiry: float | None = 20.0", CODE)
    assert exact["match"] == "exact" and exact["line_start"] == 2
    wrapped = locate("is 5 seconds, after which idle connections are closed.", DOC)
    assert wrapped["match"] == "whitespace" and (wrapped["line_start"], wrapped["line_end"]) == (3, 4)


def test_locate_rejects_text_that_is_not_there():
    assert locate("the default keepalive is 90 seconds forever", DOC) is None


def finding(doc_path, doc_quote, code_path, code_quote):
    return {
        "title": "keepalive_expiry default", "category": "default_value", "severity": "medium",
        "doc": {"path": doc_path, "quote": doc_quote}, "code": {"path": code_path, "quote": code_quote},
        "related_paths": [], "explanation": "", "suggested_fix": "", "confidence": 0.9,
    }


def test_verify_statuses_and_path_correction():
    pack = make_pack()
    out = verify_findings([
        finding("docs/limits.md", "The default `keepalive_expiry` is 5 seconds", "pkg/config.py", "keepalive_expiry: float | None = 20.0"),
        finding("docs/limits.md", "The default `keepalive_expiry` is 5 seconds", "pkg/other.py", "keepalive_expiry: float | None = 20.0"),
        finding("docs/limits.md", "The default `keepalive_expiry` is 5 seconds", "pkg/config.py", "keepalive_expiry = 99 made up"),
        finding("docs/x.md", "nothing like this exists anywhere", "pkg/config.py", "nor does this line at all"),
    ], pack)
    assert [f["status"] for f in out] == ["verified", "verified", "partial", "unverified"]
    assert out[1]["code"]["path"] == "pkg/config.py" and out[1]["code"]["corrected_from"] == "pkg/other.py"
