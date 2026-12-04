"""Check the agent's findings before anyone sees them.

A finding survives only if it points at code this pull request changed (the file
is in the diff and the line is an added line, or within 3 lines of one), its
confidence is at least the threshold, and it is not a duplicate. Survivors are
sorted by severity and capped, so a review never buries the important issue
under noise. Rejected findings are counted and reported, never silently lost.
"""

from dataclasses import dataclass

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
