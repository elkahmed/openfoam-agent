**Mesh study, 3D sphere at Re = 100 (simpleFoam, laminar, snappyHexMesh)**

| surface level | cells | surface cell (D) | iterations | Cd | Cd vs standard curve (%) | wake length L / D | verdict | solver time (s) |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| 2 | 18 875 | 0.125 | 152 | 1.147 | 5.55 | 0.601 | CONVERGED | 37.2 |
| 3 | 25 919 | 0.0625 | 148 | 1.109 | 2 | 0.628 | CONVERGED | 56.3 |
| 4 | 58 787 | 0.0312 | 142 | 1.103 | 1.46 | 0.8 | CONVERGED | 128 |
| 5 | 251 319 | 0.0156 | 185 | 1.101 | 1.28 | 0.85 | CONVERGED | 1 002 |

Re = 100; standard drag curve (Clift, Grace & Weber 1978): Cd = 1.087. Surface cell size in diameters: D / 2^(level + 1). Cd: monotonic convergence on the three finest meshes (refinement ratio 2 near the sphere), observed order 1.6, extrapolated 1.100, GCI_fine 0.11 %. L/D: monotonic convergence on the three finest meshes (refinement ratio 2 near the sphere), observed order 1.8, extrapolated 0.8704, GCI_fine 2.99 %.
