"""Pack a repository into one long-context prompt.

Every tracked text file is emitted once, in a stable order, wrapped in a
``<file path=... kind=doc|code>`` element. Nothing is chunked, summarised or
retrieved: the model sees the whole repository in a single request.
"""

from __future__ import annotations

import fnmatch
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

DOC_EXTS = {".md", ".mdx", ".rst", ".txt", ".adoc"}
CODE_EXTS = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs",
    ".java", ".kt", ".rb", ".php", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs",
    ".swift", ".scala", ".sh", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".json",
}
DEFAULT_EXCLUDES = [
    "*.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "*.min.js",
    "*.map", "*.svg", "*.csv", "*.ipynb", "**/node_modules/**", "**/vendor/**",
    "**/dist/**", "**/build/**", "**/.git/**", "**/__snapshots__/**",
    "**/locale/**", "**/translations/**",
]
MAX_FILE_BYTES = 400_000
# Characters per token for mixed English prose and source code. Deliberately low, so the
# estimate errs high: measured ratios were 3.6 (httpx), 3.9 (click) and 4.6 (FastAPI docs).
CHARS_PER_TOKEN = 3.6


@dataclass
class PackedFile:
    path: str
    kind: str  # "doc" | "code"
    text: str


@dataclass
class Pack:
    root: Path
    files: list[PackedFile] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    @property
    def chars(self) -> int:
        return sum(len(f.text) for f in self.files)

    def estimated_tokens(self, chars_per_token: float = CHARS_PER_TOKEN) -> int:
        return int(self.render_chars() / chars_per_token)

    def render_chars(self) -> int:
        return sum(len(f.text) + len(f.path) + 40 for f in self.files)

    def by_path(self) -> dict[str, PackedFile]:
        return {f.path: f for f in self.files}

    def render(self) -> str:
        parts = [f"<repository name=\"{self.root.name}\" files=\"{len(self.files)}\">"]
        for f in self.files:
            parts.append(f"<file path=\"{f.path}\" kind=\"{f.kind}\">\n{f.text}\n</file>")
        parts.append("</repository>")
        return "\n".join(parts)


def _tracked_files(root: Path) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True, capture_output=True,
        ).stdout
        return sorted(p for p in out.decode("utf-8", errors="replace").split("\0") if p)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return sorted(
            str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()
        )


def _excluded(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, pat) or fnmatch.fnmatch("/" + path, pat) for pat in patterns)


def classify(path: str) -> str | None:
    suffix = Path(path).suffix.lower()
    if suffix in DOC_EXTS or Path(path).name.upper().startswith(("README", "CHANGELOG", "CHANGES")):
        return "doc"
    if suffix in CODE_EXTS:
        return "code"
    return None


def pack_repository(
    root: str | Path,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> Pack:
    """Collect every tracked doc and code file under ``root``.

    ``include`` keeps only paths matching one of the globs; ``exclude`` adds to
    the default exclusions. Docs are emitted before code so that claims are read
    first and checked against the implementation that follows.
    """
    root = Path(root).resolve()
    patterns = DEFAULT_EXCLUDES + list(exclude or [])
    pack = Pack(root=root)
    docs: list[PackedFile] = []
    code: list[PackedFile] = []
    for rel in _tracked_files(root):
        if include and not any(fnmatch.fnmatch(rel, pat) for pat in include):
            continue
        if _excluded(rel, patterns):
            pack.skipped.append((rel, "excluded"))
            continue
        kind = classify(rel)
        if kind is None:
            pack.skipped.append((rel, "type"))
            continue
        path = root / rel
        # Never follow links: a tracked symlink could point outside the checkout (for example
        # at credentials) or at a device file, and its target would be sent to the API.
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            pack.skipped.append((rel, "symlink"))
            continue
        try:
            if not path.is_file():
                pack.skipped.append((rel, "missing"))
                continue
            if path.stat().st_size > max_file_bytes:
                pack.skipped.append((rel, "size"))
                continue
            raw = path.read_bytes()
        except OSError:
            pack.skipped.append((rel, "unreadable"))
            continue
        if b"\0" in raw[:4096]:
            pack.skipped.append((rel, "binary"))
            continue
        text = raw.decode("utf-8", errors="replace")
        (docs if kind == "doc" else code).append(PackedFile(rel, kind, text))
    pack.files = docs + code
    return pack
