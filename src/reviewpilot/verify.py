"""Check the agent's findings before anyone sees them.

A finding survives only if it points at code this pull request changed (the file
is in the diff and the line is an added line, or within 3 lines of one), its
confidence is at least the threshold, and it is not a duplicate. Survivors are
sorted by severity and capped, so a review never buries the important issue
under noise. Rejected findings are counted and reported, never silently lost.

Audits have no diff, so they use a different test: the finding must quote the
code it is about, and the quote must really be in that file (see
locate_evidence). This is the same idea as checking a citation.
"""

import html
import re
from dataclasses import dataclass
from pathlib import Path

from reviewpilot.diff import Diff
from reviewpilot.models import SEVERITY_ORDER, Finding


@dataclass
class RejectedFinding:
    finding: Finding
    reason: str


def verify_findings(
    findings: list[Finding],
    diff: Diff,
    min_confidence: float = 0.5,
    max_findings: int = 10,
    tolerance: int = 3,
) -> tuple[list[Finding], list[RejectedFinding]]:
    kept: list[Finding] = []
    rejected: list[RejectedFinding] = []
    for f in findings:
        if f.path not in diff.files:
            rejected.append(RejectedFinding(f, "file is not changed in this pull request"))
        elif not diff.near_change(f.path, f.line, tolerance):
            rejected.append(RejectedFinding(f, f"line {f.line} is not part of the change"))
        elif f.confidence < min_confidence:
            rejected.append(RejectedFinding(f, f"confidence {f.confidence} below {min_confidence}"))
        elif any(
            k.path == f.path and abs(k.line - f.line) <= 2 and k.category == f.category
            for k in kept
        ):
            rejected.append(RejectedFinding(f, "duplicate of another finding"))
        else:
            kept.append(f)
    kept.sort(key=lambda f: (SEVERITY_ORDER[f.severity], -f.confidence))
    for f in kept[max_findings:]:
        rejected.append(RejectedFinding(f, f"more than {max_findings} findings"))
    return kept[:max_findings], rejected


# ------------------------------------------------------------------ audits

_LINE_NO = re.compile(r"^\s*\d+\s{2}")  # "   12  code" as printed by read_file


def _norm(text: str) -> str:
    """Compare code loosely: whitespace collapsed, quote style and common HTML
    entities unified (models often re-quote or escape what they copy)."""
    text = html.unescape(text).replace('"', "'").replace("`", "'")
    return " ".join(text.split())


def locate_evidence(evidence: str, lines: list[str], near: int, window: int = 5) -> int | None:
    """Where the evidence is in the file: the matching line closest to `near`, or None.

    Every meaningful evidence line (at least 6 characters after removing any
    copied line-number prefix) is looked up in the file. Models often get line
    numbers slightly wrong but quote code exactly; a quote found elsewhere in
    the file moves the finding to the right line, and a quote that is not in the
    file at all means the finding is not trustworthy.
    """
    needles = [
        n for n in (_norm(_LINE_NO.sub("", e)) for e in evidence.splitlines()) if len(n) >= 6
    ]
    if not needles:
        return None
    normalised = [_norm(line) for line in lines]
    best: int | None = None
    for needle in needles:
        matches = [n for n, line in enumerate(normalised, 1) if needle in line]
        if not matches:
            continue
        closest = min(matches, key=lambda n: abs(n - near))
        if abs(closest - near) > window and len(matches) > 1:
            continue  # a common line (e.g. "});") far away proves nothing
        if best is None or abs(closest - near) < abs(best - near):
            best = closest
    return best


def verify_audit_findings(
    findings: list[Finding],
    root: Path,
    allowed_paths: set[str],
    min_confidence: float = 0.5,
) -> tuple[list[Finding], list[RejectedFinding]]:
    """Keep audit findings that point at real code with exact evidence."""
    kept: list[Finding] = []
    rejected: list[RejectedFinding] = []
    cache: dict[str, list[str]] = {}
    for f in findings:
        if f.path not in allowed_paths:
            fixed = _fix_path(f, root, allowed_paths, cache)
            if fixed is None:
                rejected.append(RejectedFinding(f, "not a source file of this project"))
                continue
            f = f.model_copy(update={"path": fixed})
        if f.confidence < min_confidence:
            rejected.append(RejectedFinding(f, f"confidence {f.confidence} below {min_confidence}"))
            continue
        if f.path not in cache:
            cache[f.path] = (root / f.path).read_text("utf-8", errors="replace").splitlines()
        line = locate_evidence(f.evidence, cache[f.path], f.line)
        if line is None:
            rejected.append(RejectedFinding(f, "evidence not found in the file"))
            continue
        f = f.model_copy(update={"line": line})
        if any(
            k.path == f.path and abs(k.line - f.line) <= 2 and k.category == f.category
            for k in kept
        ):
            rejected.append(RejectedFinding(f, "duplicate of another finding"))
            continue
        kept.append(f)
    return kept, rejected


def _fix_path(f: Finding, root: Path, allowed: set[str], cache: dict) -> str | None:
    """Models sometimes shorten a path ("src/admin.js" for "src/routes/admin.js").
    Accept the correction only if exactly one project file has that name AND
    contains the quoted code."""
    name = f.path.rsplit("/", 1)[-1]
    found = []
    for path in sorted(p for p in allowed if p.rsplit("/", 1)[-1] == name):
        if path not in cache:
            cache[path] = (root / path).read_text("utf-8", errors="replace").splitlines()
        if locate_evidence(f.evidence, cache[path], f.line, window=10**6) is not None:
            found.append(path)
    return found[0] if len(found) == 1 else None


def _same_issue(a: Finding, b: Finding) -> bool:
    """Same file, within 2 lines, same category. Findings without a line (line 0:
    live-site checks, whole-file issues) are only duplicates with the same title."""
    if a.path != b.path or a.category != b.category:
        return False
    if a.line == 0 or b.line == 0:
        return a.line == b.line and a.title == b.title
    return abs(a.line - b.line) <= 2


def merge_findings(
    groups: list[list[Finding]], max_findings: int = 40
) -> tuple[list[Finding], list[RejectedFinding]]:
    """Combine findings from all sources; drop duplicates (same file, ±2 lines,
    same category: the first source wins), sort by severity, cap."""
    kept: list[Finding] = []
    rejected: list[RejectedFinding] = []
    for group in groups:
        for f in group:
            if any(_same_issue(k, f) for k in kept):
                rejected.append(RejectedFinding(f, "duplicate of another finding"))
            else:
                kept.append(f)
    kept.sort(key=lambda f: (SEVERITY_ORDER[f.severity], -f.confidence))
    for f in kept[max_findings:]:
        rejected.append(RejectedFinding(f, f"more than {max_findings} findings"))
    return kept[:max_findings], rejected
