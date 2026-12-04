"""Parse a unified diff into the facts a reviewer needs.

For each changed file: its path, whether it was added/deleted, and which line
numbers (in the NEW version) were added. Findings are later checked against
these lines: a reviewer should comment on code the pull request changed, not on
untouched code elsewhere in the file.
"""

from dataclasses import dataclass, field

from unidiff import PatchSet


@dataclass
class ChangedFile:
    path: str
    is_added: bool = False
    is_removed: bool = False
    added_lines: set[int] = field(default_factory=set)  # line numbers in the new file
    # Where lines were deleted: the new-file line that now sits at the deletion
    # point. A removed guard or check is often exactly where the bug is.
    removed_at: set[int] = field(default_factory=set)
    hunk_lines: set[int] = field(default_factory=set)  # added + context lines shown in the diff
    patch: str = ""


@dataclass
class Diff:
    files: dict[str, ChangedFile]
    text: str

    @property
    def paths(self) -> list[str]:
        return list(self.files)

    def near_change(self, path: str, line: int, tolerance: int = 3) -> bool:
        """True if ``line`` is an added line or a deletion point, or within
        ``tolerance`` lines of one."""
        f = self.files.get(path)
        if f is None or f.is_removed:
            return False
        return any(abs(line - a) <= tolerance for a in f.added_lines | f.removed_at)

    def stats(self) -> dict:
        return {
            "files": len(self.files),
            "added_lines": sum(len(f.added_lines) for f in self.files.values()),
        }


def parse_diff(text: str) -> Diff:
    files: dict[str, ChangedFile] = {}
    for pf in PatchSet(text):
        path = pf.path
        changed = ChangedFile(
            path=path, is_added=pf.is_added_file, is_removed=pf.is_removed_file, patch=str(pf)
        )
        for hunk in pf:
            last_target = hunk.target_start - 1
            for line in hunk:
                if line.target_line_no is None:
                    if line.is_removed:
                        changed.removed_at.add(last_target + 1)
                    continue
                last_target = line.target_line_no
                changed.hunk_lines.add(line.target_line_no)
                if line.is_added:
                    changed.added_lines.add(line.target_line_no)
        files[path] = changed
    return Diff(files=files, text=text)
