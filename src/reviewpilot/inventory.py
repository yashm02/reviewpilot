"""Map a whole project for an audit: which files exist, which matter most, and
how to split the review into pieces a model can handle.

  scan()        lists reviewable source files (skipping dependencies, builds,
                binaries, minified and huge files), counts lines, detects
                languages and frameworks, and scores each file's risk;
  plan_areas()  groups files by folder into "areas" of at most ~1,200 lines and
                16 files (small areas are merged), riskiest first. The audit reviews areas in that order
                until its budget ends, and reports what it did not reach.

Risk is a simple, explainable score: where the file lives (auth, payments,
admin, API routes, uploads...) and what it contains (raw SQL, request input,
HTML injection, eval, cookies, file paths...). It decides the ORDER of review,
nothing else.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from reviewpilot.checks import iter_files

LANGUAGE = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
    ".cjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript",
    ".cts": "TypeScript", ".vue": "Vue", ".svelte": "Svelte", ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "CSS", ".sass": "CSS", ".less": "CSS", ".php": "PHP", ".rb": "Ruby",
    ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".cs": "C#", ".sql": "SQL", ".sh": "Shell",
    ".ejs": "Template", ".hbs": "Template", ".handlebars": "Template", ".mustache": "Template",
    ".pug": "Template", ".jade": "Template", ".njk": "Template", ".jinja": "Template",
    ".jinja2": "Template", ".j2": "Template", ".twig": "Template", ".erb": "Template",
    ".liquid": "Template", ".astro": "Astro",
    ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML", ".conf": "Config", ".ini": "Config",
}  # fmt: skip
SPECIAL_FILES = {
    "Dockerfile": "Docker", "docker-compose.yml": "YAML", "package.json": "JSON",
    "nginx.conf": "Config", ".htaccess": "Config", "Procfile": "Config", "vercel.json": "JSON",
    "netlify.toml": "TOML", "firebase.json": "JSON", "firestore.rules": "Config",
    "composer.json": "JSON", "manage.py": "Python",
}  # fmt: skip
LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json", "uv.lock",
    "poetry.lock", "Pipfile.lock", "composer.lock", "Gemfile.lock", "bun.lockb", "Cargo.lock",
}  # fmt: skip
MAX_FILE_BYTES = 300_000

PATH_RISK = [
    (re.compile(r"auth|login|logout|signin|signup|register|session|passw|token|jwt|oauth|sso"), 5, "authentication"),
    (re.compile(r"pay|checkout|billing|stripe|razorpay|paypal|invoice|order|cart|wallet"), 5, "payments/orders"),
    (re.compile(r"admin|dashboard|staff|manage|permission|role"), 4, "admin/permissions"),
    (re.compile(r"upload|download|file|storage|media|import|export"), 4, "files"),
    (re.compile(r"api|route|controller|handler|server|middleware|view|endpoint|webhook"), 3, "request handling"),
    (re.compile(r"db|model|query|sql|repo|schema|migration|prisma|orm"), 3, "database"),
    (re.compile(r"config|setting|env|secret|key"), 2, "configuration"),
    (re.compile(r"user|account|profile|customer"), 2, "user data"),
]  # fmt: skip
CONTENT_RISK = [
    (re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\b.+\b(FROM|INTO|SET|WHERE)\b", re.I), "raw SQL"),
    (re.compile(r"req\.(query|params|body|cookies)|request\.(args|form|GET|POST|json|files)|\$_(GET|POST|REQUEST|COOKIE)"), "request input"),
    (re.compile(r"innerHTML|outerHTML|dangerouslySetInnerHTML|document\.write|v-html|\|safe\b|mark_safe|<%-|\{\{\{|!\{|\|raw\b|<%==|html_safe|set:html"), "HTML injection risk"),
    (re.compile(r"\beval\(|new Function\(|\bexec\(|child_process|subprocess|os\.system|shell=True"), "code/command execution"),
    (re.compile(r"cookie|Set-Cookie|res\.cookie|set_cookie", re.I), "cookies"),
    (re.compile(r"redirect|Location:", re.I), "redirects"),
    (re.compile(r"readFile|createReadStream|sendFile|open\(|path\.join|os\.path\.join"), "file paths"),
    (re.compile(r"md5|sha1|createHash|bcrypt|scrypt|pbkdf2|crypto", re.I), "cryptography"),
    (re.compile(r"Access-Control-Allow|cors\(", re.I), "CORS"),
    (re.compile(r"(password|secret|api[_-]?key|token)\s*[:=]", re.I), "credentials"),
]  # fmt: skip
TEST_NAME = re.compile(r"(^|/)(tests?|__tests__|spec)/|(\.|_)(test|spec)\.\w+$|(^|/)test_\w+\.py$")


@dataclass
class SourceFile:
    path: str
    lines: int
    language: str
    risk: int = 0
    reasons: list[str] = field(default_factory=list)
    is_test: bool = False


@dataclass
class Area:
    name: str
    files: list[SourceFile]

    @property
    def lines(self) -> int:
        return sum(f.lines for f in self.files)

    @property
    def risk(self) -> int:
        return max((f.risk for f in self.files), default=0)


@dataclass
class Inventory:
    root: Path
    files: list[SourceFile]
    skipped: Counter
    languages: Counter
    frameworks: list[str]
    lockfiles: list[str]

    @property
    def total_lines(self) -> int:
        return sum(f.lines for f in self.files)

    def get(self, path: str) -> SourceFile | None:
        return next((f for f in self.files if f.path == path), None)

    def tree(self, prefix: str = "", limit: int = 300) -> str:
        rows = [
            f"{f.path} ({f.lines} lines, {f.language}{', test' if f.is_test else ''})"
            for f in self.files
            if f.path.startswith(prefix)
        ]
        if len(rows) > limit:
            rows = [*rows[:limit], f"... and {len(rows) - limit} more files"]
        return "\n".join(rows) or f"no reviewable files under '{prefix}'"

    def stack(self) -> str:
        langs = ", ".join(f"{name} ({n})" for name, n in self.languages.most_common(6))
        frameworks = ", ".join(self.frameworks) or "none detected"
        return f"Languages (files): {langs or 'none'}. Frameworks: {frameworks}."


def _language(path: Path) -> str | None:
    if path.name in SPECIAL_FILES:
        return SPECIAL_FILES[path.name]
    if path.name.startswith(".env"):
        return None  # secrets are handled by the secret scanner, never sent to a model
    return LANGUAGE.get(path.suffix.lower())


def _score(rel: str, text: str, is_test: bool, language: str = "") -> tuple[int, list[str]]:
    lowered = rel.lower()
    score, reasons = 0, []
    for pattern, weight, label in PATH_RISK:
        if label == "request handling" and language in ("Template", "HTML", "CSS"):
            continue  # "views/" holds templates in Express or Rails, not request handlers
        if pattern.search(lowered):
            score += weight
            reasons.append(label)
    for pattern, label in CONTENT_RISK:
        if pattern.search(text):
            score += 1
            reasons.append(label)
    if is_test:
        score = max(0, score - 6)
    return score, reasons


def _frameworks(root: Path) -> list[str]:
    found: list[str] = []
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text("utf-8"))
            deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            deps = {}
        for name, label in [
            ("next", "Next.js"), ("react", "React"), ("vue", "Vue"), ("nuxt", "Nuxt"),
            ("svelte", "Svelte"), ("@angular/core", "Angular"), ("express", "Express"),
            ("fastify", "Fastify"), ("koa", "Koa"), ("@nestjs/core", "NestJS"),
            ("hono", "Hono"), ("prisma", "Prisma"), ("mongoose", "Mongoose"),
            ("firebase", "Firebase"), ("@supabase/supabase-js", "Supabase"),
        ]:  # fmt: skip
            if name in deps:
                found.append(label)
    py_text = " ".join(
        (root / f).read_text("utf-8", errors="replace").lower()
        for f in ("requirements.txt", "pyproject.toml", "Pipfile")
        if (root / f).is_file()
    )
    for name, label in [("django", "Django"), ("flask", "Flask"), ("fastapi", "FastAPI")]:
        if name in py_text:
            found.append(label)
    if (root / "wp-config.php").is_file() or (root / "wp-content").is_dir():
        found.append("WordPress")
    if (root / "composer.json").is_file():
        found.append("PHP/Composer")
    return found


def scan(root: Path) -> Inventory:
    root = root.resolve()
    files: list[SourceFile] = []
    skipped: Counter = Counter()
    langs: Counter = Counter()
    lockfiles: list[str] = []
    for path in iter_files(root):
        rel = str(path.relative_to(root))
        if path.name in LOCKFILES:
            lockfiles.append(rel)
            continue
        language = _language(path)
        if language is None:
            skipped["not source code"] += 1
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            skipped["too large"] += 1
            continue
        if ".min." in path.name or path.suffix == ".map":
            skipped["minified/generated"] += 1
            continue
        text = path.read_text("utf-8", errors="replace")
        lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
        if lines and len(text) / lines > 400:
            skipped["minified/generated"] += 1
            continue
        is_test = bool(TEST_NAME.search(rel))
        risk, reasons = _score(rel, text, is_test, language)
        files.append(SourceFile(rel, lines, language, risk, reasons, is_test))
        langs[language] += 1
    return Inventory(root, files, skipped, langs, _frameworks(root), lockfiles)


def plan_areas(inv: Inventory, max_lines: int = 1200, max_files: int = 16) -> list[Area]:
    """Group files by top-level folder, split groups that are too big, riskiest first."""
    groups: dict[str, list[SourceFile]] = {}
    for f in inv.files:
        parts = f.path.split("/")
        key = "/".join(parts[:2]) if len(parts) > 2 else parts[0] if len(parts) > 1 else "(root)"
        groups.setdefault(key, []).append(f)
    areas: list[Area] = []
    for key, members in groups.items():
        members.sort(key=lambda f: (-f.risk, f.path))
        chunk: list[SourceFile] = []
        part = 1
        for f in members:
            if chunk and (
                sum(c.lines for c in chunk) + f.lines > max_lines or len(chunk) >= max_files
            ):
                areas.append(Area(f"{key} (part {part})", chunk))
                chunk, part = [], part + 1
            chunk.append(f)
        if chunk:
            areas.append(Area(key if part == 1 else f"{key} (part {part})", chunk))
    areas.sort(key=lambda a: (-a.risk, -a.lines, a.name))
    return _merge_small(areas, max_files)


def _merge_small(areas: list[Area], max_files: int, target: int = 400) -> list[Area]:
    """Fold small areas together up to about `target` lines: each area is a
    separate model conversation, so ten 30-line areas waste time and money, while
    one huge area spreads the model's attention too thin."""
    merged: list[Area] = []
    for area in areas:
        host = next(
            (
                m
                for m in merged
                if m.lines + area.lines <= target and len(m.files) + len(area.files) <= max_files
            ),
            None,
        )
        if host is None:
            merged.append(Area(area.name, list(area.files)))
        else:
            host.files += area.files
            host.name = f"{host.name} + {area.name}"
    merged.sort(key=lambda a: (-a.risk, -a.lines, a.name))
    return merged
