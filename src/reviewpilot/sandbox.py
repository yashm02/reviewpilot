"""Run untrusted code (the pull request's tests) safely.

A pull request can contain anything, including a test that deletes files or
uploads secrets. So tests and linters never run directly on your machine:

  DockerSandbox — a throwaway container per command: no network, 1 GB memory,
                  1 CPU, 256 processes, non-root user, and a COPY of the
                  repository (the original is never mounted).
  LocalSandbox  — a plain subprocess on a copy of the repository, with a
                  timeout. For trusted code only: tests, CI, demos.
"""

import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

SANDBOX_IMAGE = "reviewpilot-sandbox:1"
SANDBOX_DOCKERFILE = Path(__file__).parent / "sandbox.Dockerfile"
OUTPUT_LIMIT = 6000


@dataclass
class RunResult:
    command: list[str]
    exit_code: int
    output: str
    seconds: float
    timed_out: bool = False

    def summary(self) -> str:
        state = "TIMED OUT" if self.timed_out else f"exit code {self.exit_code}"
        return f"$ {' '.join(self.command)}\n({state}, {self.seconds}s)\n{self.output}"


def _truncate(text: str, limit: int = OUTPUT_LIMIT) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n... [{len(text) - limit} characters cut] ...\n{text[-half:]}"


def _copy_repo(root: Path) -> Path:
    dest = Path(tempfile.mkdtemp(prefix="reviewpilot-")) / "repo"
    shutil.copytree(
        root, dest, ignore=shutil.ignore_patterns(".git", ".venv", "venv", "__pycache__")
    )
    return dest


class LocalSandbox:
    name = "local"

    def __init__(self, timeout: int = 120):
        self.timeout = timeout

    def run(self, root: Path, command: list[str]) -> RunResult:
        work = _copy_repo(root)
        # "python" means this interpreter, which has ruff and pytest installed.
        argv = [sys.executable, *command[1:]] if command[0] == "python" else command
        started = time.perf_counter()
        try:
            proc = subprocess.run(
                argv, cwd=work, capture_output=True, text=True, timeout=self.timeout
            )
            out = proc.stdout + proc.stderr
            return RunResult(command, proc.returncode, _truncate(out), _secs(started))
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or "") + (e.stderr or "") if isinstance(e.stdout, str) else ""
            return RunResult(command, -1, _truncate(out), _secs(started), timed_out=True)
        finally:
            shutil.rmtree(work.parent, ignore_errors=True)


class DockerSandbox:
    name = "docker"

    def __init__(self, image: str = SANDBOX_IMAGE, timeout: int = 180):
        self.image = image
        self.timeout = timeout

    def run(self, root: Path, command: list[str]) -> RunResult:
        work = _copy_repo(root)
        work.chmod(0o777)  # the container's non-root user writes caches here
        docker = [
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "1g", "--cpus", "1", "--pids-limit", "256",
            "--user", "65534:65534",  # nobody
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp",
            "-v", f"{work}:/work", "-w", "/work",
            self.image, *command,
        ]  # fmt: skip
        started = time.perf_counter()
        try:
            proc = subprocess.run(docker, capture_output=True, text=True, timeout=self.timeout)
            out = proc.stdout + proc.stderr
            return RunResult(command, proc.returncode, _truncate(out), _secs(started))
        except subprocess.TimeoutExpired:
            return RunResult(command, -1, "", _secs(started), timed_out=True)
        finally:
            shutil.rmtree(work.parent, ignore_errors=True)


def build_image(image: str = SANDBOX_IMAGE) -> None:
    subprocess.run(
        [
            "docker",
            "build",
            "-t",
            image,
            "-f",
            str(SANDBOX_DOCKERFILE),
            str(SANDBOX_DOCKERFILE.parent),
        ],
        check=True,
    )


def image_exists(image: str = SANDBOX_IMAGE) -> bool:
    proc = subprocess.run(["docker", "image", "inspect", image], capture_output=True)
    return proc.returncode == 0


def _secs(start: float) -> float:
    return round(time.perf_counter() - start, 2)
