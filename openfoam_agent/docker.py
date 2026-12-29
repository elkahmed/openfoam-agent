"""Run OpenFOAM commands inside the Docker image.

Every command runs in a fresh container with the runs folder mounted at /runs.
The image entrypoint (/openfoam/run) loads the OpenFOAM environment and then
changes to $HOME, so `docker run -w` has no effect: we `cd` explicitly.
"""
from __future__ import annotations

import contextlib
import shlex
import shutil
import subprocess
import uuid
from pathlib import Path

from . import config
from .errors import FoamAgentError, FoamTimeoutError

CONTAINER_RUNS = "/runs"


def _docker() -> str:
    exe = shutil.which("docker")
    if exe is None:
        raise FoamAgentError("Docker is not installed or not on PATH.")
    return exe


def _container_name() -> str:
    return f"openfoam-agent-{uuid.uuid4().hex[:12]}"


def run(command: str, case: str | None = None, timeout: float = 1800,
        root: Path | None = None) -> subprocess.CompletedProcess:
    """Run a bash command in the OpenFOAM container.

    `case` is a folder name under the runs root; the command runs inside it. After `timeout`
    seconds the container is stopped and FoamTimeoutError raised.
    """
    root = root or config.runs_root()
    name = _container_name()
    workdir = f"{CONTAINER_RUNS}/{case}" if case else CONTAINER_RUNS
    script = f"cd {shlex.quote(workdir)} && {command}"
    try:
        return subprocess.run(
            [_docker(), "run", "--rm", "--name", name, "-v", f"{root}:{CONTAINER_RUNS}",
             config.IMAGE, "bash", "-c", script],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        # the timeout stops the docker client only: the solver goes on until its container is killed
        with contextlib.suppress(subprocess.TimeoutExpired):
            subprocess.run([_docker(), "kill", name], capture_output=True, timeout=60)
        raise FoamTimeoutError(f"command timed out after {timeout:.0f} s: {command}") from exc


def check_available() -> dict:
    """Report whether the Docker daemon answers and the OpenFOAM image is present."""
    info = subprocess.run([_docker(), "info", "--format", "{{.ServerVersion}}"],
                          capture_output=True, text=True)
    if info.returncode != 0:
        raise FoamAgentError("The Docker daemon is not running: start Docker Desktop.")
    image = subprocess.run([_docker(), "image", "inspect", config.IMAGE, "--format", "{{.Id}}"],
                           capture_output=True, text=True)
    return {"docker_version": info.stdout.strip(), "image": config.IMAGE,
            "image_present": image.returncode == 0, "image_id": image.stdout.strip()[:19]}
