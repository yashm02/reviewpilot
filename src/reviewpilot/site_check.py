"""Checks on a live website: what the server sends, not what the code says.

One GET request to the page (plus one to the http:// version), then:
  security   HTTPS redirect, HSTS, Content-Security-Policy, clickjacking
             protection, nosniff, Referrer-Policy, cookie flags, version leaks,
             http:// resources on an https page (mixed content);
  basics     page title, meta description, viewport (mobile), <html lang>,
             images without alt text, response time and page size.
These are deterministic and cheap. They complement the code review: a site can
have perfect code and still be served without HTTPS or security headers.
"""

import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from reviewpilot.models import Finding

UA = "ReviewPilot-site-check/1.0"


@dataclass
class SiteReport:
    url: str
    status: int = 0
    seconds: float = 0.0
    bytes: int = 0
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _f(url: str, severity: str, category: str, title: str, why: str, fix: str) -> Finding:
    return Finding(
        path=url, line=0, severity=severity, category=category, title=title, explanation=why,
        suggestion=fix, confidence=0.9, source="site-check",
    )  # fmt: skip


def check(url: str, client: httpx.Client | None = None) -> SiteReport:
    if "://" not in url:
        url = "https://" + url
    report = SiteReport(url)
    http = client or httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": UA})
    try:
        started = time.perf_counter()
        r = http.get(url)
        report.seconds = round(time.perf_counter() - started, 2)
        report.status = r.status_code
        report.bytes = len(r.content)
        final = str(r.url)
        _headers(report, final, r)
        _cookies(report, final, r)
        if "text/html" in r.headers.get("content-type", ""):
            _html(report, final, r.text)
        if urlparse(final).scheme == "https":
            _http_redirect(report, http, final)
    except httpx.HTTPError as e:
        report.notes.append(f"could not fetch {url}: {type(e).__name__} {e}")
    finally:
        if client is None:
            http.close()
    if report.status >= 400:
        report.notes.append(f"the page returned HTTP {report.status}")
    return report


def _headers(report: SiteReport, url: str, r: httpx.Response) -> None:
    h = r.headers
    https = urlparse(url).scheme == "https"
    if not https:
        report.findings.append(_f(url, "high", "security", "Site is served over plain HTTP",
            "Everything sent between visitors and the site, including passwords and cookies, can "
            "be read or changed by anyone on the network (public Wi-Fi, ISPs).",
            "Serve the site over HTTPS (free certificates from Let's Encrypt or your host) and "
            "redirect all http:// requests to https://."))  # fmt: skip
    elif "strict-transport-security" not in h:
        report.findings.append(_f(url, "medium", "security", "Missing Strict-Transport-Security (HSTS)",
            "Without HSTS a visitor's first request can be downgraded to HTTP by an attacker.",
            "Send `Strict-Transport-Security: max-age=31536000; includeSubDomains`."))  # fmt: skip
    csp = h.get("content-security-policy", "")
    if not csp:
        report.findings.append(_f(url, "medium", "security", "No Content-Security-Policy",
            "A CSP limits where scripts can load from, which blunts cross-site scripting (XSS) "
            "if a bug lets an attacker inject HTML.",
            "Start with `Content-Security-Policy: default-src 'self'` and allow the domains you "
            "actually use (analytics, fonts, payment widgets). Test in report-only mode first."))  # fmt: skip
    if "x-frame-options" not in h and "frame-ancestors" not in csp:
        report.findings.append(_f(url, "low", "security", "Page can be embedded in other sites (clickjacking)",
            "Another site can load this page in an invisible frame and trick visitors into clicking.",
            "Send `X-Frame-Options: DENY` or `Content-Security-Policy: frame-ancestors 'none'`."))  # fmt: skip
    if h.get("x-content-type-options", "").lower() != "nosniff":
        report.findings.append(_f(url, "low", "security", "Missing X-Content-Type-Options: nosniff",
            "Browsers may guess file types, which can turn an uploaded file into running script.",
            "Send `X-Content-Type-Options: nosniff`."))  # fmt: skip
    if "referrer-policy" not in h:
        report.findings.append(_f(url, "low", "security", "No Referrer-Policy",
            "Full URLs (which can contain tokens or private paths) leak to other sites in the Referer header.",
            "Send `Referrer-Policy: strict-origin-when-cross-origin`."))  # fmt: skip
    leaks = [f"{k}: {h[k]}" for k in ("server", "x-powered-by", "x-aspnet-version")
             if k in h and re.search(r"\d", h[k])]  # fmt: skip
    if leaks:
        report.findings.append(_f(url, "low", "security", "Server software versions are disclosed",
            f"The response reveals {', '.join(leaks)}, which tells attackers which known bugs to try.",
            "Remove or genericise these headers in the web server or framework settings."))  # fmt: skip


def _cookies(report: SiteReport, url: str, r: httpx.Response) -> None:
    https = urlparse(url).scheme == "https"
    for raw in r.headers.get_list("set-cookie"):
        name = raw.split("=", 1)[0].strip()
        attrs = raw.lower()
        missing = [a for a, ok in (("Secure", "secure" in attrs or not https),
                                   ("HttpOnly", "httponly" in attrs),
                                   ("SameSite", "samesite" in attrs)) if not ok]  # fmt: skip
        if missing:
            report.findings.append(_f(url, "medium", "security", f"Cookie `{name}` is missing {', '.join(missing)}",
                "Without HttpOnly, JavaScript (including injected script) can read the cookie; without "
                "Secure it can travel over HTTP; without SameSite it is sent on cross-site requests (CSRF).",
                f"Set the cookie with `{'; '.join(missing)}` (e.g. `HttpOnly; Secure; SameSite=Lax`)."))  # fmt: skip


def _html(report: SiteReport, url: str, html: str) -> None:
    head = html[:200_000]  # HTML5 allows unquoted attributes (name=viewport): match both
    if urlparse(url).scheme == "https":
        # resources the page loads (not plain links to other pages)
        mixed = re.findall(
            r"""<(?:script|img|iframe|source|audio|video|embed)\b[^>]*\bsrc\s*=\s*["']?(http://[^"'\s>]+)"""
            r"""|<link\b[^>]*\bhref\s*=\s*["']?(http://[^"'\s>]+)""",
            head, re.I,
        )  # fmt: skip
        mixed = [a or b for a, b in mixed]
        if mixed:
            report.findings.append(_f(url, "medium", "security", "Insecure http:// resources on an https page",
                f"{len(mixed)} resource(s) load over plain HTTP (e.g. {mixed[0][:80]}). Browsers block "
                "them or show warnings, and they can be tampered with.",
                "Load every script, style, image and font over https://."))  # fmt: skip
    if not re.search(r"<title>\s*\S", head, re.I):
        report.findings.append(_f(url, "medium", "seo", "Page has no <title>",
            "The title is what search results and browser tabs show.",
            "Add a descriptive `<title>` (about 50-60 characters)."))  # fmt: skip
    if not re.search(r"""<meta[^>]+name\s*=\s*["']?description\b""", head, re.I):
        report.findings.append(_f(url, "low", "seo", "No meta description",
            "Search engines show the description under the title; without it they pick random text.",
            'Add `<meta name="description" content="...">` (about 150 characters).'))  # fmt: skip
    if not re.search(r"""<meta[^>]+name\s*=\s*["']?viewport\b""", head, re.I):
        report.findings.append(_f(url, "medium", "accessibility", "No viewport meta tag (not mobile-friendly)",
            "Phones render the page at desktop width and shrink it, so text is tiny.",
            '`<meta name="viewport" content="width=device-width, initial-scale=1">`'))  # fmt: skip
    if not re.search(r"<html[^>]*\blang\s*=", head, re.I):
        report.findings.append(_f(url, "low", "accessibility", "No language set on <html>",
            "Screen readers use it to pronounce the text correctly.",
            'Use `<html lang="en">` (or the page\'s language).'))  # fmt: skip
    images = re.findall(r"<img\b[^>]*>", head, re.I)
    no_alt = [i for i in images if not re.search(r"\balt\s*=", i, re.I)]
    if no_alt:
        report.findings.append(_f(url, "low", "accessibility", f"{len(no_alt)} image(s) without alt text",
            "Screen-reader users get no description, and search engines can't understand the images.",
            'Add `alt="short description"` (or `alt=""` for decorative images).'))  # fmt: skip


def _http_redirect(report: SiteReport, http: httpx.Client, final: str) -> None:
    plain = "http://" + final.split("://", 1)[1]
    try:
        r = http.get(plain)
    except httpx.HTTPError:
        return
    if not str(r.url).startswith("https://"):
        report.findings.append(_f(final, "medium", "security", "http:// version does not redirect to https://",
            "Visitors who type the address without https stay on an unencrypted connection.",
            "Redirect every http:// request to https:// with a 301."))  # fmt: skip
