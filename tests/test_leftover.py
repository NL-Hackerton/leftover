from pathlib import Path

from leftover.holdout import _find_block, parse_patch, render_patch, score
from leftover.pack import Pack, PackedFile
from leftover.pr import changed_lines, verify_locations

PATCH = """diff --git a/pkg/api.py b/pkg/api.py
index 1111111..2222222 100644
--- a/pkg/api.py
+++ b/pkg/api.py
@@ -1,4 +1,4 @@
 def get(url, timeout=5):
-    return send("GET", url, timeout)
+    return send("GET", url, timeout, follow=True)
 
 
@@ -10,3 +10,3 @@ def post(url, data):
     body = encode(data)
-    return send("POST", url, body)
+    return send("POST", url, body, follow=True)
 
diff --git a/docs/api.md b/docs/api.md
index 3333333..4444444 100644
--- a/docs/api.md
+++ b/docs/api.md
@@ -3,3 +3,3 @@ Requests
 Calls do not follow redirects.
-Use `follow=False` to keep it that way.
+Pass `follow=True` to follow them.
 Done.
"""


def test_parse_and_render_partial_patch_keeps_headers():
    headers, hunks, status = parse_patch(PATCH)
    assert status == {"pkg/api.py": "M", "docs/api.md": "M"}
    assert [len(hunks[p]) for p in hunks] == [2, 1]
    held = hunks["pkg/api.py"][1]
    keep = {id(h) for hs in hunks.values() for h in hs if h is not held}
    partial = render_patch(headers, hunks, keep)
    assert partial.count("diff --git") == 2
    assert 'send("POST", url, body, follow=True)' not in partial
    assert held.old_block == ["    body = encode(data)", '    return send("POST", url, body)']


def test_find_block_tolerates_indentation_changes():
    text = ["x = 1", "  body = encode(data)", '  return send("POST", url, body)']
    assert _find_block(text, ["    body = encode(data)", '    return send("POST", url, body)']) == 1
    assert _find_block(text, ["nothing like it"]) is None


def test_changed_lines_maps_new_side_lines():
    touched = changed_lines(PATCH)
    assert touched["pkg/api.py"] == {2, 11}
    assert touched["docs/api.md"] == {4}


def test_verify_locations_rejects_lines_the_change_already_edits():
    pack = Pack(root=Path("/tmp/r"))
    pack.files = [PackedFile("pkg/api.py", "code", 'def get(url, timeout=5):\n    return send("GET", url, timeout, follow=True)\n\n\ndef head(url):\n    return send("HEAD", url, None)\n')]
    locs = verify_locations([
        {"path": "pkg/api.py", "quote": 'return send("HEAD", url, None)', "kind": "call_site", "reason": "", "suggested_change": "", "confidence": 1},
        {"path": "pkg/api.py", "quote": 'return send("GET", url, timeout, follow=True)', "kind": "call_site", "reason": "", "suggested_change": "", "confidence": 1},
        {"path": "pkg/api.py", "quote": "this text does not exist anywhere", "kind": "other", "reason": "", "suggested_change": "", "confidence": 1},
    ], pack, PATCH)
    assert [loc["status"] for loc in locs] == ["verified", "already_changed", "unverified"]


def test_score_counts_each_held_out_hunk_once_with_line_slack():
    truth = [{"path": "a.py", "line_start": 10, "line_end": 12}, {"path": "b.md", "line_start": 1, "line_end": 2}]
    locs = [
        {"status": "verified", "path": "a.py", "line_start": 14, "line_end": 14},
        {"status": "verified", "path": "a.py", "line_start": 11, "line_end": 11},
        {"status": "verified", "path": "c.py", "line_start": 1, "line_end": 1},
        {"status": "unverified", "path": "b.md", "line_start": 1, "line_end": 1},
    ]
    s = score(locs, truth)
    assert (s["found"], s["verified"], s["matching"]) == (1, 3, 2)
    assert score(locs, truth, slack=0)["matching"] == 1
