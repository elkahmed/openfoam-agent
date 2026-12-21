"""Write the ready-to-run cases of this folder from the templates of openfoam_agent.

Each case is the folder that create_case gives the agent with the default parameters: the
OpenFOAM v2406 tutorial, plus the monitors and settings that the template adds
(openfoam_agent/templates.py). Allrun and Allclean run the same steps as the generate_mesh and
run_solver tools. Run `make cases` after a change to the templates: tests/test_cases.py checks
that this folder is up to date.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

ALLRUN = """#!/bin/sh
cd "${{0%/*}}" || exit                                # Run from this directory
. ${{WM_PROJECT_DIR:?}}/bin/tools/RunFunctions        # Tutorial run functions
#------------------------------------------------------------------------------
# Written by cases/export.py: the steps of the generate_mesh and run_solver tools.

{steps}

#------------------------------------------------------------------------------
"""

ALLCLEAN = """#!/bin/sh
cd "${{0%/*}}" || exit                                # Run from this directory
. ${{WM_PROJECT_DIR:?}}/bin/tools/CleanFunctions      # Tutorial clean functions
#------------------------------------------------------------------------------

{clean}

#------------------------------------------------------------------------------
"""


def _script(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(0o755)


def export(dest: Path) -> list[str]:
    """Write one folder per template into dest (replacing it) and return their names."""
    from openfoam_agent import case
    from openfoam_agent.templates import TEMPLATES

    previous = os.environ.get("OPENFOAM_AGENT_RUNS")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["OPENFOAM_AGENT_RUNS"] = tmp
        try:
            for name, template in TEMPLATES.items():
                case.create_case(name, name)
                src, out = Path(tmp) / name, dest / name
                if out.exists():
                    shutil.rmtree(out)
                shutil.copytree(src, out, ignore=shutil.ignore_patterns(
                    "case.json", "Allrun", "Allclean"))
                from_orig = (out / "0.orig").is_dir()
                if from_orig:   # as in the tutorial, Allrun starts from a copy of 0.orig
                    shutil.rmtree(out / "0")
                steps = (["restore0Dir", ""] if from_orig else []) + [
                    f"runApplication {step}" for step in template.preprocess + ["checkMesh"]]
                steps += ["runApplication $(getApplication)"]
                _script(out / "Allrun", ALLRUN.format(steps="\n".join(steps)))
                _script(out / "Allclean", ALLCLEAN.format(
                    clean="cleanCase0" if from_orig else "cleanCase"))
        finally:
            if previous is None:
                os.environ.pop("OPENFOAM_AGENT_RUNS", None)
            else:
                os.environ["OPENFOAM_AGENT_RUNS"] = previous
    return list(TEMPLATES)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(HERE.parent))    # the repository root, for openfoam_agent
    names = export(HERE)
    print("written: " + ", ".join(f"cases/{n}" for n in names))
