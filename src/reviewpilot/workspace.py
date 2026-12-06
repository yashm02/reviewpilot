"""Read-only access to the code under review, confined to its folder.

Every path an agent asks for is resolved and checked to stay inside the
project root (no "../../etc/passwd", no symlink escapes). Output is capped so a
huge file cannot flood the model's context.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from reviewpilot.checks import iter_files
from reviewpilot.diff import Diff

MAX_READ_LINES = 400
MAX_SEARCH_RESULTS = 40
MAX_SEARCH_FILE_BYTES = 1_000_000
MAX_INSTRUCTIONS_CHARS = 4000
# The project owner's notes for the reviewer: what the project is for, what matters.
INSTRUCTION_FILES = ("REVIEWPILOT.md", ".reviewpilot.md", ".github/REVIEWPILOT.md")
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".bmp", ".avif", ".pdf", ".zip",
    ".gz", ".tar", ".tgz", ".7z", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".mp3", ".mp4",
    ".mov", ".webm", ".wav", ".so", ".dylib", ".dll", ".exe", ".bin", ".pyc", ".class", ".jar",
    ".db", ".sqlite", ".sqlite3", ".lockb",
}  # fmt: skip


class WorkspaceError(ValueError):
    """A request the workspace refuses (outside the project, missing file...)."""


def empty_diff() -> Diff:
    return Diff(files={}, text="")


@dataclass
class Workspace:
    root: Path
    diff: Diff = field(default_factory=empty_diff)
    title: str = ""
    description: str = ""
    cleanup_dir: Path | None = None  # temporary folder to delete when the review is done
    instructions: str = ""  # from REVIEWPILOT.md (for PRs: the BASE branch's copy)

    def resolve(self, rel: str) -> Path:
        candidate = (self.root / rel).resolve()
        root = self.root.resolve()
        if candidate != root and root not in candidate.parents:
            raise WorkspaceError(f"path outside the project: {rel}")
        return candidate

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        file = self.resolve(path)
        if not file.is_file():
            raise WorkspaceError(f"no such file: {path}")
        if file.suffix.lower() in BINARY_EXTS:
            raise WorkspaceError(f"{path} is a binary file")
        lines = file.read_text("utf-8", errors="replace").splitlines()
        start = max(1, start_line)
        if start > len(lines):
            return f"{path} has only {len(lines)} lines"
        end = min(len(lines), end_line or len(lines), start + MAX_READ_LINES - 1)
        body = "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(start, end + 1))
        more = f"\n... ({len(lines) - end} more lines)" if end < len(lines) else ""
        return f"{path} lines {start}-{end} of {len(lines)}:\n{body}{more}"

    def search(self, pattern: str, glob: str = "") -> str:
        """Regex search over source files (all text files, or those matching glob)."""
        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise WorkspaceError(f"invalid regular expression: {e}") from e
        root = self.root.resolve()
        files = sorted(root.glob(glob)) if glob else iter_files(root)
        hits = []
        for file in files:
            rel = file.relative_to(root)
            if (
                not file.is_file()
                or file.suffix.lower() in BINARY_EXTS
                or {".git", "node_modules", ".venv", "venv"} & set(rel.parts)
                or file.stat().st_size > MAX_SEARCH_FILE_BYTES
            ):
                continue
            for n, line in enumerate(file.read_text("utf-8", errors="replace").splitlines(), 1):
                if regex.search(line):
                    hits.append(f"{rel}:{n}: {line.strip()[:200]}")
                    if len(hits) >= MAX_SEARCH_RESULTS:
                        return "\n".join(hits) + f"\n... (stopped at {MAX_SEARCH_RESULTS} results)"
        return "\n".join(hits) or "no matches"

    def changed_files_summary(self) -> str:
        rows = []
        for f in self.diff.files.values():
            state = "added" if f.is_added else "deleted" if f.is_removed else "modified"
            rows.append(f"{f.path} ({state}, {len(f.added_lines)} added lines)")
        return "\n".join(rows) or "no changed files"

    def file_diff(self, path: str | None = None) -> str:
        if path is None:
            return self.diff.text
        f = self.diff.files.get(path)
        if f is None:
            raise WorkspaceError(f"{path} is not changed in this pull request")
        return f.patch


def read_instructions(root: Path) -> str:
    """The owner's REVIEWPILOT.md from a folder, capped."""
    for name in INSTRUCTION_FILES:
        file = root / name
        if file.is_file():
            return file.read_text("utf-8", errors="replace")[:MAX_INSTRUCTIONS_CHARS]
    return ""
