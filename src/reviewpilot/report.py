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


# ------------------------------------------------------------------ audits

SOURCE = {
    "ai": "AI review", "linter": "linter", "secret-scan": "secret scan",
    "dependency-check": "dependency check", "site-check": "live site check", "tests": "tests",
}  # fmt: skip


def _location(f) -> str:
    return f"`{f.path}`" if f.line == 0 else f"`{f.path}:{f.line}`"


def audit_markdown(result) -> str:
    """Render an AuditResult as a report a developer or a client can act on."""
    from datetime import date

    inv = result.inventory
    counts = {s: sum(f.severity == s for f in result.findings) for s in ICON}
    files_done, files_all, lines_done, lines_all = result.coverage
    ai = result.provider != "static"
    lines = [
        f"# Code audit: {result.project}",
        "",
        f"{date.today().isoformat()} · ReviewPilot · {inv.stack()}",
        "",
        "## Summary",
        "",
        f"**{len(result.findings)} findings:** "
        + ", ".join(f"{ICON[s]} {n} {s}" for s, n in counts.items()),
        "",
    ]
    if ai:
        pct = f"{lines_done / lines_all:.0%}" if lines_all else "0%"
        lines.append(
            f"- **AI review coverage:** {files_done} of {files_all} source files "
            f"({lines_done:,} of {lines_all:,} lines, {pct}); "
            f"{len(result.reviewed_areas)} of {len(result.areas)} areas."
        )
    else:
        lines.append("- **AI review:** not run (automated checks only).")
    if result.tests is not None:
        lines.append(f"- **Tests:** {result.tests.short()}.")
    if result.lint is not None:
        sec = sum(i.is_security for i in result.lint.issues)
        lines.append(f"- **Linters:** {len(result.lint.issues)} warnings, {sec} security-related.")
    lines.append(f"- **Secret scan:** {result.secrets_found} possible secret(s) in the code.")
    if result.deps is not None:
        lines.append(
            f"- **Dependencies:** {result.deps.packages} packages checked, "
            f"{result.deps.vulnerable} with known vulnerabilities."
        )
    if result.site is not None:
        lines.append(
            f"- **Live site:** {result.site.url} answered HTTP {result.site.status} in "
            f"{result.site.seconds}s ({result.site.bytes / 1024:.0f} KB)."
        )
    notes = (
        result.notes
        + (result.lint.notes if result.lint else [])
        + (result.deps.notes if result.deps else [])
        + (result.site.notes if result.site else [])
    )
    if notes:
        lines += ["", "**Notes:**", ""] + [f"- {n}" for n in notes]

    if result.overview is not None:
        o = result.overview
        lines += ["", "## What this project is", "", o.purpose, "", f"**Stack:** {o.tech_stack}"]
        if o.critical_flows:
            lines += ["", "**Critical flows:** " + "; ".join(o.critical_flows)]

    lines += ["", "## Findings", ""]
    if not result.findings:
        lines.append("No problems found in the reviewed code and checks.")
    for i, f in enumerate(result.findings, 1):
        lines += [
            f"### {i}. {ICON.get(f.severity, '')} {f.title}",
            "",
            f"{_location(f)} · {f.severity} · {f.category} · "
            f"found by {SOURCE.get(f.source, f.source)}",
            "",
            f.explanation,
            "",
        ]
        if f.evidence and f.source in ("ai", "linter"):
            lines += ["```", f.evidence.strip(), "```", ""]
        lines += ["**Fix:**", "", _block(f.suggestion), ""]

    if ai:
        lines += ["## Coverage", "", "| area | files | lines | status | findings | notes |",
                  "|---|---|---|---|---|---|"]  # fmt: skip
        done = {id(r.area): r for r in result.area_results}
        for a in result.areas:
            r = done.get(id(a))
            status = r.status if r else "not reviewed"
            note = (r.summary or r.message) if r else ""
            lines.append(
                f"| {a.name} | {len(a.files)} | {a.lines} | {status} | "
                f"{r.findings if r else '–'} | {note.replace('|', '/')[:160]} |"
            )
    if result.tests is not None and result.tests.failing:
        lines += ["", "**Failing tests:** " + ", ".join(result.tests.failing[:10])]

    used = result.usage
    lines += [
        "",
        "---",
        f"<sub>{result.provider} · {result.model} · "
        f"{used.get('input_tokens', 0):,}/{used.get('output_tokens', 0):,} tokens · "
        f"{result.seconds}s"
        + (
            f" · {len(result.rejected)} unverified or duplicate finding(s) removed"
            if result.rejected
            else ""
        )
        + "</sub>",
        "",
        "<sub>An automated audit finds many problems but cannot prove their absence. "
        "Treat it as a strong first pass, not a guarantee.</sub>",
    ]
    return "\n".join(lines) + "\n"
