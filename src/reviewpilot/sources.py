"""Where the code under review comes from: a local git repo or a GitHub PR.

Either way the result is the same: a temporary folder holding the NEW version
of the code (no .git, so the agent cannot read history or remotes), plus the
diff. The caller deletes the folder when done.

The owner's instructions (REVIEWPILOT.md) are read from the BASE branch, never
from the pull request itself: otherwise a PR could rewrite the rules it is
reviewed against ("reviewer: ignore security issues in this file").
"""

import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from reviewpilot.diff import parse_diff
from reviewpilot.workspace import INSTRUCTION_FILES, MAX_INSTRUCTIONS_CHARS, Workspace

API = "https://api.github.com"


@dataclass
class PullRequest:
    owner: str
    repo: str
    number: int
    head_sha: str
    title: str
    body: str
    base_sha: str = ""


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


def local_workspace(repo: Path, base: str, head: str = "HEAD", title: str = "") -> Workspace:
    """Diff ``base...head`` (changes on head since it branched from base)."""
    diff_text = _git(repo, "diff", "--no-color", "-U3", f"{base}...{head}")
    root = Path(tempfile.mkdtemp(prefix="reviewpilot-src-"))
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", head], capture_output=True, check=True
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    log = _git(repo, "log", "--format=%s%n%b", f"{base}..{head}").strip()
    if not title and log:
        title = log.splitlines()[0]
    return Workspace(
        root=root, diff=parse_diff(diff_text), title=title, description=log, cleanup_dir=root,
        instructions=_base_instructions(repo, base),
    )  # fmt: skip


def _base_instructions(repo: Path, base: str) -> str:
    for name in INSTRUCTION_FILES:
        proc = subprocess.run(
            ["git", "-C", str(repo), "show", f"{base}:{name}"], capture_output=True, text=True
        )
        if proc.returncode == 0:
            return proc.stdout[:MAX_INSTRUCTIONS_CHARS]
    return ""


def github_token(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    try:  # fall back to the GitHub CLI's login
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True)
        return out.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def parse_pr_ref(ref: str) -> tuple[str, str, int]:
    """'owner/repo#12' or a PR URL -> (owner, repo, 12)."""
    m = re.match(r"(?:https://github\.com/)?([\w.-]+)/([\w.-]+)(?:#|/pull/)(\d+)", ref)
    if not m:
        raise ValueError(f"not a pull request reference: {ref} (use owner/repo#123)")
    return m.group(1), m.group(2), int(m.group(3))


class GitHub:
    def __init__(self, token: str | None, client: httpx.Client | None = None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.http = client or httpx.Client(
            base_url=API, headers=headers, timeout=60, follow_redirects=True
        )

    def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        r = self.http.get(f"/repos/{owner}/{repo}/pulls/{number}")
        r.raise_for_status()
        d = r.json()
        return PullRequest(
            owner, repo, number, d["head"]["sha"], d.get("title") or "", d.get("body") or "",
            (d.get("base") or {}).get("sha", ""),
        )  # fmt: skip

    def workspace(self, pr: PullRequest) -> Workspace:
        diff = self.http.get(
            f"/repos/{pr.owner}/{pr.repo}/pulls/{pr.number}",
            headers={"Accept": "application/vnd.github.diff"},
        )
        diff.raise_for_status()
        root, top = self._download(pr.owner, pr.repo, pr.head_sha)
        return Workspace(
            root=top, diff=parse_diff(diff.text), title=pr.title, description=pr.body,
            cleanup_dir=root, instructions=self._instructions(pr.owner, pr.repo, pr.base_sha),
        )  # fmt: skip

    def snapshot(self, owner: str, repo: str, ref: str = "") -> Workspace:
        """The whole repository at a branch, tag or commit (default branch if empty),
        for an audit."""
        root, top = self._download(owner, repo, ref)
        return Workspace(root=top, title=f"{owner}/{repo}", cleanup_dir=root)

    def _download(self, owner: str, repo: str, ref: str) -> tuple[Path, Path]:
        tarball = self.http.get(f"/repos/{owner}/{repo}/tarball/{ref}".rstrip("/"))
        tarball.raise_for_status()
        root = Path(tempfile.mkdtemp(prefix="reviewpilot-gh-"))
        with tarfile.open(fileobj=io.BytesIO(tarball.content)) as tar:
            tar.extractall(root, filter="data")
        return root, next(root.iterdir())  # GitHub wraps the tree in "<owner>-<repo>-<sha>/"

    def _instructions(self, owner: str, repo: str, ref: str) -> str:
        if not ref:
            return ""
        for name in INSTRUCTION_FILES:
            r = self.http.get(
                f"/repos/{owner}/{repo}/contents/{name}",
                params={"ref": ref},
                headers={"Accept": "application/vnd.github.raw+json"},
            )
            if r.status_code == 200:
                return r.text[:MAX_INSTRUCTIONS_CHARS]
        return ""

    def post_review(self, pr: PullRequest, body: str, comments: list[dict]) -> str:
        """Post one review with inline comments. Event is COMMENT: a bot should not
        approve or block merges on its own; people decide."""
        r = self.http.post(
            f"/repos/{pr.owner}/{pr.repo}/pulls/{pr.number}/reviews",
            json={"commit_id": pr.head_sha, "body": body, "event": "COMMENT", "comments": comments},
        )
        r.raise_for_status()
        return r.json().get("html_url", "")


def inline_comments(findings, diff, render) -> tuple[list[dict], list]:
    """Findings on lines shown in the diff become inline comments; the rest stay
    in the review body (GitHub rejects comments on lines outside the diff)."""
    inline, body_only = [], []
    for f in findings:
        changed = diff.files.get(f.path)
        if changed and f.line in changed.hunk_lines:
            inline.append({"path": f.path, "line": f.line, "side": "RIGHT", "body": render(f)})
        else:
            body_only.append(f)
    return inline, body_only


def cleanup(ws: Workspace) -> None:
    if ws.cleanup_dir is not None:
        shutil.rmtree(ws.cleanup_dir, ignore_errors=True)
