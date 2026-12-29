"""The ready-to-run cases in cases/ are what create_case gives the agent (cases/export.py)."""
import importlib.util
import re
from pathlib import Path

import pytest

CASES = Path(__file__).resolve().parent.parent / "cases"
#: files that ./Allrun writes (also in .gitignore); ./Allclean removes them
OUTPUT = re.compile(r"(^|/)(log\.[^/]*|postProcessing|processor\d+|VTK|polyMesh)(/|$)"
                    r"|^[^/]+/(\d*[1-9][\d.]*|0\.\d+)(/|$)|^damBreak/0/")


def _files(root: Path) -> dict[str, bytes]:
    files = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not OUTPUT.search(rel):
            files[rel] = p.read_bytes()
    return files


@pytest.mark.docker
def test_cases_folder_is_up_to_date(tmp_path, runs):
    spec = importlib.util.spec_from_file_location("export_cases", CASES / "export.py")
    export = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(export)
    names = export.export(tmp_path)
    assert names == ["pitzDaily", "cavity", "damBreak", "sphere", "heatedCavity"]
    for name in names:
        fresh, kept = _files(tmp_path / name), _files(CASES / name)
        assert fresh == kept, f"cases/{name} is out of date: run `make cases`"
        assert (CASES / name / "Allrun").stat().st_mode & 0o111, "Allrun must be executable"


def test_output_pattern():
    for path in ("pitzDaily/log.simpleFoam", "pitzDaily/283/U", "cavity/0.5/U",
                 "pitzDaily/constant/polyMesh/faces", "damBreak/0/alpha.water", "damBreak/1/U",
                 "pitzDaily/postProcessing/x/0/y.dat", "cavity/processor0/0/U"):
        assert OUTPUT.search(path), path
    for path in ("pitzDaily/0/U", "damBreak/0.orig/U", "pitzDaily/system/controlDict",
                 "cavity/Allrun", "damBreak/constant/g"):
        assert not OUTPUT.search(path), path
