"""Read-only access to the repository under review, confined to its folder.

Every path an agent asks for is resolved and checked to stay inside the
repository root (no "../../etc/passwd", no symlink escapes). Output is capped
so a huge file cannot flood the model's context.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from reviewpilot.diff import Diff

MAX_READ_LINES = 400
MAX_SEARCH_RESULTS = 40
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache"}


class WorkspaceError(ValueError):
    """A request the workspace refuses (outside the repo, missing file...)."""


@dataclass
class Workspace:
    root: Path
    diff: Diff
    title: str = ""
    description: str = ""
    cleanup_dir: Path | None = None  # temporary folder to delete when the review is done

    def resolve(self, rel: str) -> Path:
        candidate = (self.root / rel).resolve()
        root = self.root.resolve()
        if candidate != root and root not in candidate.parents:
            raise WorkspaceError(f"path outside the repository: {rel}")
        return candidate

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        file = self.resolve(path)
        if not file.is_file():
            raise WorkspaceError(f"no such file: {path}")
        lines = file.read_text("utf-8", errors="replace").splitlines()
        start = max(1, start_line)
        end = min(len(lines), end_line or len(lines), start + MAX_READ_LINES - 1)
        if start > len(lines):
            return f"{path} has only {len(lines)} lines"
        body = "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(start, end + 1))
        more = f"\n... ({len(lines) - end} more lines)" if end < len(lines) else ""
        return f"{path} lines {start}-{end} of {len(lines)}:\n{body}{more}"

    def search(self, pattern: str, glob: str = "**/*.py") -> str:
        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise WorkspaceError(f"invalid regular expression: {e}") from e
        hits = []
        root = self.root.resolve()
        for file in sorted(root.glob(glob)):
            if not file.is_file() or SKIP_DIRS & set(file.relative_to(root).parts):
                continue
            for n, line in enumerate(file.read_text("utf-8", errors="replace").splitlines(), 1):
                if regex.search(line):
                    hits.append(f"{file.relative_to(root)}:{n}: {line.strip()[:200]}")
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
