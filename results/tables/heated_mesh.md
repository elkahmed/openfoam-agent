**Mesh study, heated cavity at Ra = 1e5 (buoyantBoussinesqSimpleFoam)**

| mesh | cells | Nusselt number | difference (%) | iterations | verdict | solver time (s) |
|---|---:|---:|---:|---:|---|---:|
| 20 x 20 | 400 | 4.882 | 8 | 127 | CONVERGED | 0.56 |
| 40 x 40 | 1 600 | 4.616 | 2.2 | 147 | CONVERGED | 1.2 |
| 80 x 80 | 6 400 | 4.546 | 0.59 | 479 | CONVERGED | 12.6 |
| 160 x 160 | 25 600 | 4.528 | 0.19 | 1 633 | CONVERGED | 130 |

Published value (de Vahl Davis 1983): 4.519. The Nusselt number is the heat that crosses the box divided by the heat that would cross still air. Monotonic convergence on the three finest meshes, observed order 2.0, extrapolated 4.522, GCI_fine 0.17 %.
