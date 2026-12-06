"""Run untrusted code (the project's tests) safely.

A pull request or a client's project can contain anything, including a test
that deletes files or uploads secrets. So tests and linters never run directly
on your machine:

  DockerSandbox — a throwaway container per command: no network, 1 GB memory,
                  1 CPU, 256 processes, non-root user, no extra kernel
                  capabilities, and a COPY of the code (the original is never
                  mounted).
  LocalSandbox  — a plain subprocess on a copy of the code, with a timeout.
                  For trusted code only: tests, CI, demos.

Dependencies. A command may come with a `setup` step (e.g. `npm ci
--ignore-scripts`) that installs the project's packages. Only that step gets
network access, and it is chosen so it runs no project code: npm install
scripts are disabled and pip may only install pre-built wheels. The prepared
copy is cached for the rest of the review, and every command still runs on a
fresh copy of it with the network off.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

SANDBOX_IMAGE = "reviewpilot-sandbox:2"
SANDBOX_DOCKERFILE = Path(__file__).parent / "sandbox.Dockerfile"
OUTPUT_LIMIT = 6000
SETUP_TIMEOUT = 300
# Never copied in: version control, local environments and installed packages
# (installed packages are platform-specific; the setup step installs them fresh).
COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "venv", "__pycache__", "node_modules", ".rp_deps", ".pytest_cache"
)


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


def _copy(src: Path, ignore=COPY_IGNORE) -> Path:
    dest = Path(tempfile.mkdtemp(prefix="reviewpilot-")) / "repo"
    shutil.copytree(src, dest, ignore=ignore, symlinks=True)
    return dest


def _secs(start: float) -> float:
    return round(time.perf_counter() - start, 2)


class _Base:
    """Shared logic: copy the code, run the optional setup once, run the command."""

    timeout: int

    def __init__(self):
        self._prepared: dict[tuple, tuple[Path, RunResult]] = {}

    def _exec(self, work: Path, command: list[str], env: dict, network: bool, timeout: int):
        raise NotImplementedError

    def run(
        self,
        root: Path,
        command: list[str],
        setup: list[str] | None = None,
        env: dict[str, str] | None = None,
    ) -> RunResult:
        env = env or {}
        if setup:
            key = (str(Path(root).resolve()), tuple(setup))
            if key not in self._prepared:
                prepared = _copy(Path(root))
                installed = self._exec(prepared, setup, env, True, SETUP_TIMEOUT)
                self._prepared[key] = (prepared, installed)
            prepared, setup_result = self._prepared[key]
            if setup_result.exit_code != 0 or setup_result.timed_out:
                return RunResult(
                    command, setup_result.exit_code or 1,
                    "Installing dependencies failed, so the command did not run.\n"
                    + setup_result.summary(),
                    setup_result.seconds, setup_result.timed_out,
                )  # fmt: skip
            work = _copy(prepared, ignore=None)
        else:
            work = _copy(Path(root))
        try:
            return self._exec(work, command, env, False, self.timeout)
        finally:
            shutil.rmtree(work.parent, ignore_errors=True)

    def close(self) -> None:
        for prepared, _result in self._prepared.values():
            shutil.rmtree(prepared.parent, ignore_errors=True)
        self._prepared.clear()


class LocalSandbox(_Base):
    name = "local"

    def __init__(self, timeout: int = 120):
        super().__init__()
        self.timeout = timeout

    def _exec(self, work, command, env, network, timeout) -> RunResult:
        # "python" means this interpreter, which has ruff and pytest installed.
        argv = [sys.executable, *command[1:]] if command[0] == "python" else command
        if shutil.which(argv[0]) is None and not Path(argv[0]).exists():
            return RunResult(command, 127, f"{argv[0]}: command not found", 0.0)
        started = time.perf_counter()
        try:
            proc = subprocess.run(
                argv, cwd=work, capture_output=True, text=True, timeout=timeout,
                env={**os.environ, **env},
            )  # fmt: skip
            out = proc.stdout + proc.stderr
            return RunResult(command, proc.returncode, _truncate(out), _secs(started))
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or "") + (e.stderr or "") if isinstance(e.stdout, str) else ""
            return RunResult(command, -1, _truncate(out), _secs(started), timed_out=True)


class DockerSandbox(_Base):
    name = "docker"

    def __init__(self, image: str = SANDBOX_IMAGE, timeout: int = 180):
        super().__init__()
        self.image = image
        self.timeout = timeout

    def _exec(self, work, command, env, network, timeout) -> RunResult:
        work.chmod(0o777)  # the container's non-root user writes caches and packages here
        env_flags = [x for k, v in env.items() for x in ("-e", f"{k}={v}")]
        name = f"reviewpilot-{uuid.uuid4().hex[:12]}"
        docker = [
            "docker", "run", "--rm", "--name", name,
            "--network", "bridge" if network else "none",
            "--memory", "1g", "--cpus", "1", "--pids-limit", "256",
            "--user", "65534:65534",  # nobody
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp", "-e", "CI=1",
            "-e", "NO_COLOR=1", *env_flags,
            "-v", f"{work}:/work", "-w", "/work",
            self.image, *command,
        ]  # fmt: skip
        started = time.perf_counter()
        try:
            proc = subprocess.run(docker, capture_output=True, text=True, timeout=timeout)
            out = proc.stdout + proc.stderr
            code = proc.returncode
            if code == 127 or "executable file not found" in out[:400]:
                code = 127
            return RunResult(command, code, _truncate(out), _secs(started))
        except subprocess.TimeoutExpired:
            # stopping the docker client does not stop the container: kill it
            subprocess.run(["docker", "kill", name], capture_output=True)
            return RunResult(command, -1, "", _secs(started), timed_out=True)


def build_image(image: str = SANDBOX_IMAGE) -> None:
    subprocess.run(
        ["docker", "build", "-t", image, "-f", str(SANDBOX_DOCKERFILE),
         str(SANDBOX_DOCKERFILE.parent)],
        check=True,
    )  # fmt: skip


def image_exists(image: str = SANDBOX_IMAGE) -> bool:
    proc = subprocess.run(["docker", "image", "inspect", image], capture_output=True)
    return proc.returncode == 0
