"""Render a review as Markdown (terminal, file, or GitHub PR comment)."""

from reviewpilot.agent import AgentResult

ICON = {"critical": "🛑", "high": "🔴", "medium": "🟠", "low": "🟡"}
VERDICT = {
    "approve": "✅ Looks good",
    "comment": "💬 Comments",
    "request_changes": "❌ Changes requested",
}


def to_markdown(result: AgentResult) -> str:
    r = result.review
    lines = [f"## ReviewPilot: {VERDICT.get(r.verdict, r.verdict)}", "", r.summary, ""]
    if result.status != "completed":
        lines += [f"> ⚠️ Review status: **{result.status}**. {result.message}", ""]
    if r.findings:
        lines.append(f"### Findings ({len(r.findings)})")
        for i, f in enumerate(r.findings, 1):
            lines += [
                "",
                f"**{i}. {ICON.get(f.severity, '')} {f.title}** — `{f.path}:{f.line}` "
                f"({f.severity}, {f.category}, confidence {f.confidence:.0%})",
                "",
                f.explanation,
                "",
                "Suggested fix:",
                "",
                _block(f.suggestion),
            ]
    else:
        lines.append("No problems found in the changed code.")
    used = result.usage
    lines += [
        "",
        "---",
        f"<sub>{result.provider} · {result.model} · {result.turns} turns · "
        f"{len(result.steps)} tool calls · "
        f"{used.get('input_tokens', 0)}/{used.get('output_tokens', 0)} tokens · {result.seconds}s"
        + (f" · {len(result.rejected)} unverifiable finding(s) removed" if result.rejected else "")
        + "</sub>",
    ]
    return "\n".join(lines)


def comment_body(finding) -> str:
    """Text of one inline GitHub comment."""
    return (
        f"**{ICON.get(finding.severity, '')} {finding.title}** "
        f"({finding.severity}, {finding.category})\n\n"
        f"{finding.explanation}\n\nSuggested fix:\n\n{_block(finding.suggestion)}"
    )


def _block(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        return text
    return f"```\n{text}\n```" if "\n" in text or "(" in text or "=" in text else text
