"""Known vulnerabilities in the project's dependencies, from the OSV database.

OSV (osv.dev) is Google's open vulnerability database. It covers npm, PyPI
and other ecosystems and merges GitHub Security Advisories, PyPA and others.
Only package NAMES and VERSIONS are sent, never code.

Versions come from lockfiles, because they pin exact versions:
  package-lock.json (npm v1/v2/v3), requirements*.txt (== pins), uv.lock, poetry.lock.
yarn.lock and pnpm-lock.yaml are not parsed yet; the report says so.

Each vulnerable package becomes one finding, placed on the line of the manifest
that declares it (package.json / requirements.txt) when it is a direct
dependency, otherwise on its lockfile entry.
"""

import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from reviewpilot.models import SEVERITY_ORDER, Finding

OSV = "https://api.osv.dev/v1"
MAX_DETAILS = 80


@dataclass(frozen=True)
class Package:
    name: str
    version: str
    ecosystem: str  # npm | PyPI
    source: str  # file it came from
    direct: bool = False


@dataclass
class DepsReport:
    packages: int = 0
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    vulnerable: int = 0


# ------------------------------------------------------------------ lockfiles


_EXACT = re.compile(r"^\d+\.\d+\.\d+(?:-[\w.]+)?$")


def _package_json_pins(root: Path) -> tuple[list[Package], int]:
    """Without a lockfile: direct dependencies pinned to an exact version in
    package.json (ranges like ^1.2.0 could be any version, so they are skipped)."""
    try:
        data = json.loads((root / "package.json").read_text("utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return [], 0
    deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
    pinned = [
        Package(name, version, "npm", "package.json", True)
        for name, version in deps.items()
        if isinstance(version, str) and _EXACT.match(version)
    ]
    return pinned, len(deps) - len(pinned)


def _npm(root: Path) -> list[Package]:
    lock = root / "package-lock.json"
    if not lock.is_file():
        return []
    data = json.loads(lock.read_text("utf-8"))
    pkg = data.get("packages", {}).get("", {})
    direct = set(pkg.get("dependencies") or {}) | set(pkg.get("devDependencies") or {})
    out: dict[tuple, Package] = {}
    if "packages" in data:  # lockfile v2/v3
        for key, info in data["packages"].items():
            if not key or info.get("link") or "version" not in info:
                continue
            name = info.get("name") or key.rsplit("node_modules/", 1)[-1]
            out[(name, info["version"])] = Package(
                name,
                info["version"],
                "npm",
                lock.name,
                name in direct and key == f"node_modules/{name}",
            )
    else:  # lockfile v1

        def walk(deps: dict, top: bool):
            for name, info in (deps or {}).items():
                if "version" in info:
                    out[(name, info["version"])] = Package(
                        name, info["version"], "npm", lock.name, top
                    )
                walk(info.get("dependencies"), False)

        walk(data.get("dependencies"), True)
    return list(out.values())


_PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*==\s*([^\s;#]+)")


def _requirements(root: Path) -> list[Package]:
    out = []
    for file in sorted(root.glob("requirements*.txt")):
        for line in file.read_text("utf-8", errors="replace").splitlines():
            m = _PIN.match(line)
            if m:
                out.append(Package(m.group(1).lower(), m.group(2), "PyPI", file.name, True))
    return out


def _toml_lock(root: Path, name: str) -> list[Package]:
    file = root / name
    if not file.is_file():
        return []
    try:
        data = tomllib.loads(file.read_text("utf-8"))
    except tomllib.TOMLDecodeError:
        return []
    return [
        Package(p["name"].lower(), str(p["version"]), "PyPI", name)
        for p in data.get("package", [])
        if "name" in p
        and "version" in p
        and not (p.get("source") or {}).get("editable")
        and not (p.get("source") or {}).get("virtual")
    ]


def collect(root: Path) -> tuple[list[Package], list[str]]:
    notes = []
    packages = (
        _npm(root)
        + _requirements(root)
        + _toml_lock(root, "uv.lock")
        + _toml_lock(root, "poetry.lock")
    )
    for unsupported in ("yarn.lock", "pnpm-lock.yaml"):
        if (root / unsupported).is_file():
            notes.append(f"{unsupported} is not parsed yet: those dependencies were not checked")
    locks = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml")
    if (root / "package.json").is_file() and not any((root / f).is_file() for f in locks):
        pinned, ranged = _package_json_pins(root)
        packages += pinned
        if ranged:
            notes.append(
                f"no package-lock.json: {ranged} npm dependencies use version ranges and were "
                "not checked (commit a lockfile so all of them can be checked)"
            )
    unique = {(p.ecosystem, p.name, p.version): p for p in packages}
    return list(unique.values()), notes


# ------------------------------------------------------------------ OSV


def _severity(vuln: dict) -> str:
    label = str((vuln.get("database_specific") or {}).get("severity", "")).upper()
    return {"CRITICAL": "critical", "HIGH": "high", "MODERATE": "medium", "MEDIUM": "medium",
            "LOW": "low"}.get(label, "medium")  # fmt: skip


def _fixed_versions(vuln: dict, name: str) -> list[str]:
    fixed = []
    for affected in vuln.get("affected", []):
        if (affected.get("package") or {}).get("name", "").lower() != name.lower():
            continue
        for rng in affected.get("ranges", []):
            fixed += [e["fixed"] for e in rng.get("events", []) if "fixed" in e]
    return fixed


def _version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.+-]", v)[:4])


def _line_of(root: Path, file: str, name: str) -> int:
    path = root / file
    if not path.is_file():
        return 1
    needle = re.compile(rf'(^|["/\s]){re.escape(name)}(["\s=<>~!\[]|$)', re.I)
    for n, line in enumerate(path.read_text("utf-8", errors="replace").splitlines(), 1):
        if needle.search(line):
            return n
    return 1


def audit(root: Path, client: httpx.Client | None = None) -> DepsReport:
    root = root.resolve()
    packages, notes = collect(root)
    report = DepsReport(packages=len(packages), notes=notes)
    if not packages:
        if not notes:
            report.notes.append(
                "no lockfile or pinned requirements found: dependencies not checked"
            )
        return report
    http = client or httpx.Client(timeout=20)
    try:
        queries = [{"package": {"name": p.name, "ecosystem": p.ecosystem}, "version": p.version}
                   for p in packages]  # fmt: skip
        ids_per_package: list[list[str]] = []
        for start in range(0, len(queries), 1000):
            r = http.post(f"{OSV}/querybatch", json={"queries": queries[start : start + 1000]})
            r.raise_for_status()
            ids_per_package += [
                [v["id"] for v in res.get("vulns", [])] for res in r.json()["results"]
            ]
        details: dict[str, dict] = {}
        for vid in dict.fromkeys(i for ids in ids_per_package for i in ids):
            if len(details) >= MAX_DETAILS:
                report.notes.append(f"only the first {MAX_DETAILS} advisories were looked up")
                break
            r = http.get(f"{OSV}/vulns/{vid}")
            if r.status_code == 200:
                details[vid] = r.json()
    except (httpx.HTTPError, KeyError, ValueError) as e:
        report.notes.append(f"vulnerability database unavailable ({type(e).__name__}): not checked")
        return report
    finally:
        if client is None:
            http.close()

    for package, ids in zip(packages, ids_per_package, strict=True):
        vulns = [details[i] for i in ids if i in details]
        if not vulns:
            continue
        report.vulnerable += 1
        severity = min((_severity(v) for v in vulns), key=SEVERITY_ORDER.__getitem__)
        fixed = sorted(
            {f for v in vulns for f in _fixed_versions(v, package.name)}, key=_version_key
        )
        manifest = (
            "package.json" if package.ecosystem == "npm" and package.direct else package.source
        )
        advisories = "; ".join(
            f"{v['id']}: {v.get('summary') or 'see advisory'}" for v in vulns[:5]
        ) + (f"; and {len(vulns) - 5} more" if len(vulns) > 5 else "")
        kind = (
            "dependency" if package.direct else "indirect dependency (pulled in by another package)"
        )
        report.findings.append(
            Finding(
                path=manifest, line=_line_of(root, manifest, package.name), severity=severity,
                category="security",
                title=f"{package.name} {package.version} has {len(vulns)} known vulnerabilit"
                      f"{'y' if len(vulns) == 1 else 'ies'}",
                explanation=f"This {kind} has published security advisories: {advisories}.",
                suggestion=(f"Upgrade {package.name} to {fixed[-1]} or later"
                            if fixed else f"Check the advisories; no fixed version of {package.name} is listed")
                           + (" (update the package that depends on it)." if not package.direct else "."),
                confidence=0.95, evidence=f"{package.name}@{package.version}",
                source="dependency-check",
            )
        )  # fmt: skip
    return report
