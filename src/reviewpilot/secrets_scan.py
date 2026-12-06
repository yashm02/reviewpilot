"""Find secrets committed to the code: API keys, private keys, passwords, tokens.

Pattern-based and deterministic (no model involved), so it is fast, free and
repeatable. Two kinds of rules:
  * provider formats with a recognisable prefix (AWS, GitHub, Stripe, Razorpay,
    Google, Slack, Anthropic/OpenAI, private-key blocks, JWTs, database URLs
    with a password) — high confidence;
  * generic assignments like `api_key = "..."` or `password: "..."` — lower
    confidence, with obvious placeholders ("changeme", "your-key-here",
    "${VAR}", process.env...) ignored.
Committed `.env` files are reported too. Values are always masked in the
report: a security report must not spread the secret further.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from reviewpilot.checks import iter_files
from reviewpilot.inventory import LOCKFILES
from reviewpilot.models import Finding
from reviewpilot.workspace import BINARY_EXTS

MAX_BYTES = 1_000_000

PROVIDER_RULES = [
    ("AWS access key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"), "critical"),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"), "critical"),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b"), "critical"),
    ("Stripe secret key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}\b"), "critical"),
    ("Razorpay live key", re.compile(r"\brzp_live_[A-Za-z0-9]{10,}\b"), "high"),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), "high"),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "high"),
    ("Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}"), "critical"),
    ("OpenAI API key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}"), "critical"),
    ("JSON Web Token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "medium"),
    ("Database URL with password", re.compile(r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|amqp)://[^:\s/@]+:([^@\s/]{3,})@"), "high"),
]  # fmt: skip
GENERIC = re.compile(
    r"""(?ix)
    \b[\w.-]*(?:secret|passw(?:or)?d|pwd|api[_-]?key|apikey|access[_-]?token|auth[_-]?token|
              private[_-]?key|client[_-]?secret|signing[_-]?key)[\w-]*\b
    ["']?\s*(?::|=|=>)\s*
    (["'`])([^"'`\s]{8,})\1
    """
)
PLACEHOLDER = re.compile(
    r"(?i)^(?:x+|\*+|\.+|<.*>|\$\{.*\}|\{\{.*\}\}|%\(.*\)s|process\.env.*|os\.environ.*)$"
    r"|change[-_ ]?me|your[-_ ]|example|placeholder|dummy|sample|redacted|replace[-_ ]?me|"
    r"xxxx|test[-_]?(?:key|secret|token|password)|not[-_]?a[-_]?real|fake|todo"
)
ENV_FILE = re.compile(r"^\.env(\.(?!example$|sample$|template$|dist$)[\w.-]+)?$")
ENV_SECRET_KEY = re.compile(
    r"(?i)(secret|passw|pwd|token|api[_-]?key|private|credential|dsn|database_url)"
)


@dataclass
class SecretHit:
    path: str
    line: int
    rule: str
    severity: str
    masked: str


def mask(value: str) -> str:
    value = value.strip()
    return value[:4] + "…" + f"({len(value)} chars)" if len(value) > 6 else "…"


def _is_test(rel: str) -> bool:
    return bool(re.search(r"(^|/)(tests?|__tests__|spec|fixtures?)/|\.(test|spec)\.", rel))


def scan(root: Path) -> list[SecretHit]:
    root = root.resolve()
    hits: list[SecretHit] = []
    for path in iter_files(root):
        rel = str(path.relative_to(root))
        if path.suffix.lower() in BINARY_EXTS or path.name in LOCKFILES:
            continue
        if path.stat().st_size > MAX_BYTES:
            continue
        text = path.read_text("utf-8", errors="replace")
        if ENV_FILE.match(path.name):
            hits += _scan_env_file(rel, text)
            continue
        for n, line in enumerate(text.splitlines(), 1):
            hits += _scan_line(rel, n, line)
    return hits


def _scan_env_file(rel: str, text: str) -> list[SecretHit]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        key, sep, value = line.partition("=")
        value = value.strip().strip("'\"")
        if not sep or key.strip().startswith("#") or not value or PLACEHOLDER.search(value):
            continue
        if ENV_SECRET_KEY.search(key):
            out.append(
                SecretHit(rel, n, f"Committed .env value ({key.strip()})", "high", mask(value))
            )
    return out


def _scan_line(rel: str, n: int, line: str) -> list[SecretHit]:
    out = []
    for rule, pattern, severity in PROVIDER_RULES:
        m = pattern.search(line)
        if m:
            value = (
                m.group(1)
                if m.groups() and m.group(1) and rule.startswith("Database")
                else m.group(0)
            )
            if PLACEHOLDER.search(value):
                continue
            out.append(SecretHit(rel, n, rule, severity, mask(value)))
    if not out:
        m = GENERIC.search(line)
        if m and not PLACEHOLDER.search(m.group(2)) and not _looks_like_code(m.group(2)):
            severity = "low" if _is_test(rel) else "high"
            out.append(SecretHit(rel, n, "Hard-coded credential", severity, mask(m.group(2))))
    return out


def _looks_like_code(value: str) -> bool:
    # e.g. password = "user.password" or token = "Bearer ${t}" are not secrets
    if re.search(r"[(){}\[\]$]|^[a-z_]+\.[a-z_]+$", value):
        return True
    return value.isalpha() and value.islower() and len(value) < 16


def to_findings(hits: list[SecretHit]) -> list[Finding]:
    return [
        Finding(
            path=h.path,
            line=h.line,
            severity=h.severity,
            category="security",
            title=f"{h.rule} committed to the code",
            explanation=(
                f"A value that looks like a secret ({h.masked}) is stored in the source code. "
                "Anyone with access to the code, its history, backups or a leaked copy can use it."
            ),
            suggestion=(
                "Revoke and rotate this secret now (it is in the git history), then load it from "
                "an environment variable or a secret manager, and keep .env files out of git."
            ),
            confidence=0.95 if h.rule != "Hard-coded credential" else 0.7,
            evidence=h.masked,
            source="secret-scan",
        )
        for h in hits
    ]


def redact(text: str) -> str:
    """Mask anything in `text` that the rules recognise as a secret."""
    for _rule, pattern, _severity in PROVIDER_RULES:
        text = pattern.sub(lambda m: mask(m.group(0)), text)
    return GENERIC.sub(
        lambda m: (
            m.group(0).replace(m.group(2), mask(m.group(2)))
            if not PLACEHOLDER.search(m.group(2)) and not _looks_like_code(m.group(2))
            else m.group(0)
        ),
        text,
    )
