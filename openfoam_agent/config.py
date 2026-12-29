"""Paths, Docker image and the thresholds used by the automatic checks."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

#: OpenFOAM image (ESI/OpenCFD v2406). Override with OPENFOAM_AGENT_IMAGE.
IMAGE = os.environ.get("OPENFOAM_AGENT_IMAGE", "opencfd/openfoam-default:2406")


def runs_root() -> Path:
    """Folder that holds one sub-folder per case (OPENFOAM_AGENT_RUNS, default ./runs)."""
    root = Path(os.environ.get("OPENFOAM_AGENT_RUNS", REPO_ROOT / "runs")).expanduser()
    if not root.is_absolute():
        root = (Path.cwd() / root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


# --- Acceptance thresholds of the automatic checks (see SKILL.md) -------------
#: |inflow - outflow| / inflow, in percent.
MASS_IMBALANCE_MAX_PCT = 0.1
#: heated cavity: |heat in - heat out| / heat in, in percent.
HEAT_IMBALANCE_MAX_PCT = 0.1
#: A key quantity is "stable" when it moves less than this (relative) over the
#: last part of the run.
KEY_QUANTITY_REL_TOL = 0.01
#: Fraction of the run used to judge stability, and its minimum length.
KEY_QUANTITY_WINDOW_FRACTION = 0.1
KEY_QUANTITY_WINDOW_MIN = 20
#: Largest Courant number accepted for the transient solvers used here.
COURANT_MAX = 1.0
#: A case may be run at most this many times in a row without a converged result (since it
#: was created or since its last CONVERGED verdict); run_solver then refuses to run it again.
MAX_ATTEMPTS = 3
#: Physical plausibility (physics.py): largest angle between a direction of a case (gravity,
#: inflow) and the same direction in its template, and largest relative difference between
#: the magnitudes of the two gravity vectors.
DIRECTION_MAX_ANGLE_DEG = 45.0
GRAVITY_MAX_REL_DIFF = 0.05
#: residuals above the tolerance that dropped by at least this many orders of magnitude are
#: accepted (CONVERGED WITH WARNINGS) when the key quantity is stable and mass is conserved
RESIDUAL_PLATEAU_MIN_DROP = 2
