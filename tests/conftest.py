import os
import shutil
import subprocess
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def pytest_configure(config):
    config.addinivalue_line("markers", "docker: needs Docker and the OpenFOAM image (slow)")


def pytest_collection_modifyitems(config, items):
    marked = [i for i in items if "docker" in i.keywords]
    if marked and not docker_available():
        skip = pytest.mark.skip(reason="Docker is not running")
        for item in marked:
            item.add_marker(skip)


@pytest.fixture
def runs(tmp_path, monkeypatch):
    """An empty runs folder for the tools (cases are created there)."""
    root = tmp_path / "runs"
    root.mkdir()
    monkeypatch.setenv("OPENFOAM_AGENT_RUNS", str(root))
    return root


@pytest.fixture
def data_dir():
    return DATA
