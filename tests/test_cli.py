import json
import re
import subprocess
from pathlib import Path

import pytest

from leftover import cli, savant
from leftover.pack import pack_repository
from leftover.pr import changed_lines, git_diff


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "api.py").write_text("def fetch(url, timeout=5):\n    return url\n")
    (tmp_path / "docs.md").write_text("# Usage\n\nCall `fetch(url, timeout=5)` to download a page.\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "-c", "user.email=t@example.com", "-c", "user.name=t", "add", ".")
    git(tmp_path, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init")
    (tmp_path / "api.py").write_text("def fetch(url, deadline=5):\n    return url\n")
    return tmp_path


def fake_completion(locations: list[dict]):
    def complete(messages, **kwargs):
        assert "<repository" in messages[1]["content"] and "<change>" in messages[1]["content"]
        content = json.dumps({"intent": "Rename timeout to deadline", "locations": locations})
        return savant.Completion(content, "", {"prompt_tokens": 1234}, "req-1", 1.0, "subq-savant-1.4")
    return complete


def loc(path: str, quote: str) -> dict:
    return {"path": path, "quote": quote, "kind": "docs", "reason": "old name", "suggested_change": "rename", "confidence": 0.9}


def test_pr_reports_only_verified_locations_outside_the_diff(repo, monkeypatch):
    monkeypatch.setattr(savant, "complete", fake_completion([
        loc("docs.md", "Call `fetch(url, timeout=5)` to download a page."),
        loc("api.py", "def fetch(url, deadline=5):"),
        loc("docs.md", "a sentence the model made up entirely"),
    ]))
    out = repo / "report"
    code = cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(out), "--fail-on-leftover"])
    assert code == 1
    data = json.loads((out / "leftover.json").read_text())
    assert [x["status"] for x in data["locations"]] == ["verified", "already_changed", "unverified"]
    comment = (out / "leftover.md").read_text()
    assert "docs.md:3" in comment and "api.py" not in comment
    sarif = json.loads((out / "leftover.sarif").read_text())
    assert len(sarif["runs"][0]["results"]) == 1


def test_pr_without_changes_still_writes_reports_and_sends_nothing(repo, monkeypatch):
    git(repo, "checkout", "-q", "--", "api.py")

    def must_not_call(*a, **k):
        raise AssertionError("no request expected for an empty diff")

    monkeypatch.setattr(savant, "complete", must_not_call)
    out = repo / "report"
    assert cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(out), "--fail-on-leftover"]) == 0
    assert "No verified leftovers." in (out / "leftover.md").read_text()
    assert json.loads((out / "leftover.sarif").read_text())["runs"][0]["results"] == []


def test_pr_refuses_a_repository_above_the_context_limit(repo, monkeypatch):
    monkeypatch.setattr(savant, "CONTEXT_LIMIT", 10)
    monkeypatch.setattr(savant, "complete", fake_completion([]))
    with pytest.raises(SystemExit, match="above Savant's 4M context"):
        cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(repo / "report")])


def test_changed_lines_is_not_fooled_by_content_that_looks_like_headers():
    diff = (
        "diff --git a/q.sql b/q.sql\n--- a/q.sql\n+++ b/q.sql\n"
        "@@ -1,3 +1,3 @@\n select 1;\n--- old comment\n+++ new comment\n select 2;\n"
    )
    assert changed_lines(diff) == {"q.sql": {2}}


def test_diff_starts_where_the_branch_left_base(repo):
    base = _branch(repo)
    git(repo, "checkout", "-q", "-b", "feature")
    git(repo, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qam", "rename")
    git(repo, "checkout", "-q", base)
    (repo / "docs.md").write_text("# Usage\n\nSomeone else rewrote the docs on main.\n")
    git(repo, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qam", "newer work on main")
    git(repo, "checkout", "-q", "feature")
    working_tree_diff = git_diff(repo, base)  # the branch's commits count, main's newer commit does not
    assert "deadline" in working_tree_diff and "Someone else" not in working_tree_diff
    branch_diff = git_diff(repo, base, "feature")
    assert branch_diff.count("deadline") == 1 and "Someone else" not in branch_diff


def _branch(repo: Path) -> str:
    return subprocess.run(["git", "-C", str(repo), "branch", "--show-current"], check=True, capture_output=True, text=True).stdout.strip()


def test_pack_never_follows_symlinks(tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("AWS_SECRET=hunter2\n")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "notes.txt").symlink_to(outside)
    (root / "app.py").write_text("print('hi')\n")
    git(root, "init", "-q")
    git(root, "add", ".")
    pack = pack_repository(root)
    assert [f.path for f in pack.files] == ["app.py"]
    assert ("notes.txt", "symlink") in pack.skipped


def test_comment_shows_file_text_and_neutralises_model_markup(repo, monkeypatch):
    monkeypatch.setattr(savant, "complete", fake_completion([
        dict(loc("docs.md", "Call `fetch(url, timeout=5)` to download a pages."), reason="ping @maintainer, see [x](https://evil.example)"),
    ]))
    out = repo / "report"
    cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(out), "--source-url", "https://github.com/o/r/blob/abc"])
    comment = (out / "leftover.md").read_text()
    assert "to download a page." in comment and "pages." not in comment
    assert "@maintainer" not in comment and "](https://evil.example)" not in comment
    assert re.search(r"\]\(https://github\.com/o/r/blob/abc/docs\.md#L\d+-L3\)", comment)


def test_min_confidence_hides_weak_locations_and_reads_any_scale(repo, monkeypatch):
    monkeypatch.setattr(savant, "complete", fake_completion([
        dict(loc("docs.md", "Call `fetch(url, timeout=5)` to download a page."), confidence=90),  # 0-100 scale
        dict(loc("api.py", "    return url"), confidence=0.4),
    ]))
    out = repo / "report"
    cli.main(["pr", str(repo), "--base", "HEAD", "--out", str(out), "--min-confidence", "0.85"])
    data = json.loads((out / "leftover.json").read_text())
    assert [x["status"] for x in data["locations"]] == ["verified", "low_confidence"]
