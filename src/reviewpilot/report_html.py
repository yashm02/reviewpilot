"""The audit as a self-contained HTML page: something to send to a client.

One file, no external requests (fonts, scripts and styles are inline), readable
in light and dark mode, and printable to PDF from any browser (File > Print).

Everything that comes from the audited project (code, file names, the model's
explanations) is HTML-escaped: the report must not become an XSS vector when
it shows a project's malicious code.
"""

import re
from datetime import date
from html import escape

from reviewpilot.report import SOURCE

SEVERITIES = ["critical", "high", "medium", "low"]

CSS = """
:root { --bg:#ffffff; --fg:#1d2433; --muted:#5b6475; --card:#f5f7fa; --line:#dfe3ea;
  --critical:#b3261e; --high:#d9480f; --medium:#b7791f; --low:#4a6fa5; --ok:#2f855a; --code:#eef1f5; }
@media (prefers-color-scheme: dark) { :root { --bg:#12161d; --fg:#e6e9ef; --muted:#9aa3b2;
  --card:#1b212b; --line:#2b3340; --critical:#f2766b; --high:#f59e5b; --medium:#e5c15a;
  --low:#8fb3e6; --ok:#68d391; --code:#232b37; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg);
  font:15px/1.55 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
main { max-width: 900px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: 28px; margin: 0 0 4px; } h2 { font-size: 20px; margin: 36px 0 12px; }
.muted { color: var(--muted); } .small { font-size: 13px; }
.cards { display:grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap:12px; margin:20px 0; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px; }
.card b { display:block; font-size:26px; line-height:1.2; }
.sev { display:inline-block; font-size:12px; font-weight:600; text-transform:uppercase;
  letter-spacing:.04em; padding:2px 8px; border-radius:999px; color:#fff; }
.sev.critical { background:var(--critical); } .sev.high { background:var(--high); }
.sev.medium { background:var(--medium); } .sev.low { background:var(--low); }
.c-critical { color:var(--critical); } .c-high { color:var(--high); }
.c-medium { color:var(--medium); } .c-low { color:var(--low); }
ul.facts { padding-left: 18px; } ul.facts li { margin: 4px 0; }
.finding { border:1px solid var(--line); border-left:5px solid var(--line); border-radius:10px;
  padding:14px 16px; margin:14px 0; background:var(--bg); break-inside: avoid; }
.finding.critical { border-left-color:var(--critical); } .finding.high { border-left-color:var(--high); }
.finding.medium { border-left-color:var(--medium); } .finding.low { border-left-color:var(--low); }
.finding h3 { font-size:16px; margin:6px 0; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size:13px; }
code { background:var(--code); padding:1px 5px; border-radius:4px; word-break: break-word; }
pre { background:var(--code); padding:10px 12px; border-radius:8px; overflow-x:auto; white-space:pre-wrap; }
table { width:100%; border-collapse:collapse; font-size:14px; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
.table-wrap { overflow-x:auto; }
footer { margin-top:40px; font-size:13px; color:var(--muted); }
@media print { body { background:#fff; color:#000; } main { padding:0; } .finding { page-break-inside: avoid; } }
"""


def _e(text) -> str:
    return escape(str(text or ""))


def _rich(text: str) -> str:
    """Escaped text with `inline code` shown as code. Multi-line text (usually a
    code fix) becomes a preformatted block."""
    text = (text or "").strip()
    if "\n" in text:
        return f"<pre>{_e(text.strip('`'))}</pre>"
    return "<p>" + re.sub(r"`([^`]+)`", r"<code>\1</code>", _e(text)) + "</p>"


def audit_html(result, title: str | None = None, prepared_for: str = "") -> str:
    inv = result.inventory
    findings = result.findings
    counts = {s: sum(f.severity == s for f in findings) for s in SEVERITIES}
    files_done, files_all, lines_done, lines_all = result.coverage
    ai = result.provider != "static"
    name = title or result.project

    cards = "".join(
        f'<div class="card"><b class="c-{s}">{counts[s]}</b>{s.title()}</div>' for s in SEVERITIES
    )
    if ai:
        pct = f"{lines_done / lines_all:.0%}" if lines_all else "0%"
        cards += f'<div class="card"><b>{pct}</b>of code reviewed by AI</div>'

    facts = []
    if ai:
        facts.append(
            f"AI review covered {files_done} of {files_all} source files "
            f"({lines_done:,} of {lines_all:,} lines)."
        )
    else:
        facts.append("Automated checks only (no AI review).")
    if result.tests is not None:
        failing = ", ".join(result.tests.failing[:8])
        facts.append(
            f"Tests: {_e(result.tests.short())}." + (f" Failing: {_e(failing)}." if failing else "")
        )
    if result.lint is not None:
        facts.append(f"Linters: {len(result.lint.issues)} warnings.")
    facts.append(f"Secret scan: {result.secrets_found} possible secret(s) in the code.")
    if result.deps is not None:
        facts.append(
            f"Dependencies: {result.deps.packages} checked, {result.deps.vulnerable} with "
            "known vulnerabilities."
        )
    if result.site is not None:
        facts.append(
            f"Live site {_e(result.site.url)}: HTTP {result.site.status}, "
            f"{result.site.seconds}s, {result.site.bytes / 1024:.0f} KB."
        )
    notes = (
        result.notes
        + (result.lint.notes if result.lint else [])
        + (result.deps.notes if result.deps else [])
        + (result.site.notes if result.site else [])
    )
    facts += [f"Note: {_e(n)}" for n in notes]

    overview = ""
    if result.overview is not None:
        o = result.overview
        flows = (
            f"<p><b>Critical flows:</b> {_e('; '.join(o.critical_flows))}</p>"
            if o.critical_flows
            else ""
        )
        overview = (
            f"<h2>What this project is</h2><p>{_e(o.purpose)}</p>"
            f"<p><b>Stack:</b> {_e(o.tech_stack)}</p>{flows}"
        )

    items = []
    for i, f in enumerate(findings, 1):
        where = f.path if f.line == 0 else f"{f.path}:{f.line}"
        evidence = (
            f"<pre>{_e(f.evidence.strip())}</pre>"
            if f.evidence and f.source in ("ai", "linter")
            else ""
        )
        items.append(
            f'<article class="finding {f.severity}">'
            f'<span class="sev {f.severity}">{f.severity}</span> '
            f'<span class="muted small">{_e(f.category)} · found by '
            f"{_e(SOURCE.get(f.source, f.source))}</span>"
            f"<h3>{i}. {_e(f.title)}</h3>"
            f"<p><code>{_e(where)}</code></p>{_rich(f.explanation)}{evidence}"
            f"<p><b>How to fix</b></p>{_rich(f.suggestion)}</article>"
        )
    findings_html = "".join(items) or "<p>No problems found in the reviewed code and checks.</p>"

    rows = []
    done = {id(r.area): r for r in result.area_results}
    for a in result.areas:
        r = done.get(id(a))
        rows.append(
            f"<tr><td>{_e(a.name)}</td><td>{len(a.files)}</td><td>{a.lines}</td>"
            f"<td>{_e(r.status if r else 'not reviewed')}</td>"
            f"<td>{r.findings if r else '–'}</td><td>{_e((r.summary or r.message) if r else '')}</td></tr>"
        )
    coverage = (
        '<h2>Coverage</h2><div class="table-wrap"><table><tr><th>Area</th><th>Files</th>'
        "<th>Lines</th><th>Status</th><th>Findings</th><th>Notes</th></tr>"
        + "".join(rows)
        + "</table></div>"
        if ai
        else ""
    )
    prepared = f" · prepared for {_e(prepared_for)}" if prepared_for else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Code audit: {_e(name)}</title><style>{CSS}</style></head>
<body><main>
<h1>Code audit: {_e(name)}</h1>
<p class="muted">{date.today().strftime("%d %B %Y")}{prepared} · {_e(inv.stack())}</p>
<div class="cards">{cards}</div>
<h2>Summary</h2><ul class="facts">{"".join(f"<li>{x}</li>" for x in facts)}</ul>
{overview}
<h2>Findings ({len(findings)})</h2>{findings_html}
{coverage}
<footer><p>Method: automated checks (linters, the project's tests in an isolated sandbox,
a secret scan, known-vulnerability lookup of dependencies{
        ", live-site headers" if result.site else ""
    }){
        " and an AI review of the code, area by area. Every AI finding was checked against the code it quotes"
        if ai
        else ""
    }; {len(result.rejected)} unverifiable or duplicate finding(s) were removed.</p>
<p>An automated audit finds many problems but cannot prove their absence. Treat this report
as a strong first pass, not a guarantee of security.</p></footer>
</main></body></html>
"""
