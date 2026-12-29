**Lid-driven cavity at Re = 100 against Ghia et al. (1982)**

| mesh | cells | time step (s) | Courant | u: RMS error | u: max error | v: RMS error | v: max error | \|U\| centre / U_lid | verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 20 x 20 | 400 | 0.004 | 0.8 | 0.00607 | 0.0127 | 0.00618 | 0.00875 | 0.202 | CONVERGED |
| 40 x 40 | 1 600 | 0.002 | 0.8 | 0.00113 | 0.00269 | 0.00428 | 0.00854 | 0.213 | CONVERGED |
| 80 x 80 | 6 400 | 0.001 | 0.8 | 0.00206 | 0.00444 | 0.00488 | 0.00903 | 0.216 | CONVERGED |
| 128 x 128 | 16 384 | 6.25e-04 | 0.8 | 0.00237 | 0.00482 | 0.00498 | 0.00914 | 0.217 | CONVERGED |

Errors are differences in velocity divided by the lid velocity, at the 15 interior points of Ghia's Tables I (u on x = L/2) and II (v on y = L/2); icoFoam, t = 5 s. Ghia's centre values give |U| / U_lid = 0.2129.
