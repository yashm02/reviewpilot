"""What a review is made of."""

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "high", "medium", "low"]
Category = Literal[
    "bug", "security", "performance", "maintainability", "test", "accessibility", "seo"
]
Verdict = Literal["approve", "comment", "request_changes"]

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class Finding(BaseModel):
    path: str = Field(description="File path relative to the repository root, as in the diff")
    line: int = Field(description="Line number in the NEW version of the file")
    severity: Severity
    category: Category
    title: str = Field(description="One short line naming the problem")
    explanation: str = Field(description="What goes wrong, when, and why it matters")
    suggestion: str = Field(description="A concrete fix, ideally a corrected code snippet")
    confidence: float = Field(ge=0, le=1, description="How sure you are this is a real problem")
    # Audits: the exact code the finding is about, checked against the file.
    evidence: str = ""
    # Who produced it: ai | linter | secret-scan | dependency-check | site-check | tests
    source: str = "ai"


class Review(BaseModel):
    summary: str
    verdict: Verdict
    findings: list[Finding] = []
