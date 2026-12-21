# Ready-to-run OpenFOAM cases

These three cases are the folders that the `create_case` tool gives the agent with the default
parameters: the OpenFOAM v2406 tutorial, plus the monitors and settings that the template
adds (see [`openfoam_agent/templates.py`](../openfoam_agent/templates.py)). The agent starts
from them and changes them through the tools (`list_templates` gives the parameters and their
allowed ranges). The faults of the level-3 benchmark tasks are made in these cases
([`benchmark/tasks.json`](../benchmark/tasks.json), entry `setup`).

| Case | Solver | Physics | Geometry | Mesh | Default run |
|---|---|---|---|---:|---|
| `pitzDaily` | simpleFoam | steady, incompressible, turbulent (RANS, k-epsilon); Re_h = U h / nu = 25 400 | 2D backward-facing step, step height h = 25.4 mm, then a contraction | 12 225 cells | U = 10 m/s; stops when the residuals reach the residualControl tolerances (U, k, epsilon 1e-3; p 1e-2): 283 iterations |
| `cavity` | icoFoam | transient, incompressible, laminar; Re = U L / nu = 10 | 2D square cavity, L = 0.1 m, lid moving in x | 400 cells (20 x 20) | lid at 1 m/s, nu = 0.01 m2/s, dt = 0.005 s to t = 0.5 s: 100 time steps |
| `damBreak` | interFoam | transient, two-phase (water and air, VOF), laminar | 2D tank 0.584 m x 0.584 m with an obstacle on the floor (0.024 m x 0.048 m); water column 0.146 m x 0.292 m on the left | 2 268 cells | to t = 1 s with an adaptive time step (maxCo 1): 501 time steps |

The mesh sizes and run lengths are those of `./Allrun` in the Docker image below.

## Boundary conditions

| Case | Patch | Conditions |
|---|---|---|
| pitzDaily | `inlet` | U fixed (10 0 0) m/s; p zero gradient; k from a turbulence intensity of 5 %, epsilon (or omega) from a mixing length of 2.54 mm |
| | `outlet` | U zero gradient; p fixed at 0 |
| | `upperWall`, `lowerWall` | no slip; wall functions for k, epsilon (or omega) and nut |
| | `frontAndBack` | empty (2D) |
| cavity | `movingWall` | U fixed (1 0 0) m/s; p zero gradient |
| | `fixedWalls` | no slip; p zero gradient |
| | `frontAndBack` | empty (2D) |
| damBreak | `leftWall`, `rightWall`, `lowerWall` | no slip; p_rgh fixedFluxPressure; alpha.water zero gradient |
| | `atmosphere` | U pressureInletOutletVelocity; p_rgh totalPressure; alpha.water inletOutlet (air can enter, water can leave) |
| | `defaultFaces` | empty (2D) |

## What the templates change in the tutorials

- `system/monitors`, included in the `functions` of `system/controlDict`: function objects that
  are written at every iteration or time step and read by the automatic checks:
  - pitzDaily: the mean pressure and the flow rate on the inlet and the outlet;
  - cavity: probes of U and p;
  - damBreak: the volume of water and the water that leaves through `atmosphere`.
- pitzDaily: the tutorial fixes k and epsilon at the inlet with values set for 10 m/s. The
  template computes them from a turbulence intensity and a mixing length instead, so that they
  follow the inlet velocity. At 10 m/s, the two set-ups give the same values.
- damBreak: as in the tutorial, the initial fields are in `0.orig`; `Allrun` copies them to `0`
  before `setFields` fills the water column.

## Run a case

With Docker (the image used everywhere in this project), from the repository root:

```bash
docker run --rm -v "$PWD/cases/pitzDaily:/case" opencfd/openfoam-default:2406 \
    bash -c "cd /case && ./Allrun"      # then ./Allclean the same way
```

With OpenFOAM v2406 installed locally: `cd cases/pitzDaily && ./Allrun`.

`Allrun` runs the same steps as the `generate_mesh` and `run_solver` tools: blockMesh (and
setFields for damBreak), checkMesh, then the solver, each with a log file. `Allclean` removes
everything that `Allrun` writes; `.gitignore` lists those files too. The convergence checks are
not part of `Allrun`: they are in the tools (`check_convergence`).

## Keep the folder up to date

`make cases` rewrites the three folders from the templates (`cases/export.py`), and
`tests/test_cases.py` fails when they differ from what `create_case` gives.

The case files come from the OpenFOAM v2406 tutorials (OpenCFD Ltd, GPL-3.0).
