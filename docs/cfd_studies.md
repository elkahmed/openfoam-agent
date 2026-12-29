# CFD studies and validation

These studies answer one question before we let an agent work on our cases: what does a
correct and converged result look like? The last one, the heated cavity, was added after the
experiments with the agents.

`make studies` runs the 43 cases below (about an hour with 6 in parallel) and `make figures`
draws the figures and tables in `results/figures` and `results/tables`.

## Completion is not convergence

With the tutorial's tolerance (1e-3), simpleFoam stops after about 285 iterations and reports
convergence, while the pressure difference is still oscillating: it changes by 5 to 7 % over
the last 10 % of the iterations. With 1e-4 the change falls below 0.5 % after about 375
iterations; 1e-5 is never reached (residual plateau) and changes the results by less than
0.3 %.

![Tolerance study](../results/figures/tolerance_study.png)

| U (m/s) | tolerance | iterations | change of p_in - p_out, last 10 % | x_r / h | verdict |
|---|---|---:|---:|---:|---|
| 10 | 1e-3 | 283 | 4.8 % | 6.94 | NOT CONVERGED |
| 10 | 1e-4 | 373 | 0.17 % | 7.02 | CONVERGED |
| 10 | 1e-5 | 5000 | 0.007 % | 7.02 | CONVERGED WITH WARNINGS |
| 15 | 1e-3 | 289 | 7.0 % | 7.02 | NOT CONVERGED |
| 15 | 1e-4 | 377 | 0.40 % | 7.08 | CONVERGED |
| 15 | 1e-5 | 5000 | 0.003 % | 7.08 | CONVERGED WITH WARNINGS |

Our first prototype, shown at the midterm defense, reported the 1e-3 runs as converged. We now
use 1e-4 for pitzDaily, and the Skill tells the agent why.

## pitzDaily: inlet velocity, turbulence model, mesh

Velocity sweep (k-epsilon, 12 225 cells): the reattachment length grows slowly with the
Reynolds number, from 6.88 h at Re_h = 12 700 to 7.10 h at Re_h = 50 800, and the
pressure-rise coefficient C_p = (p_out - p_in) / (U^2 / 2) from 0.075 to 0.123. Mass
imbalance stays below 0.001 %. At 5 m/s (Re_h = 12 700) the run does not settle with the
relaxation factor of the tutorial. With a smaller factor it does (see below), and it gives almost
the same values: 6.87 h and 0.075.

![Velocity sweep](../results/figures/velocity_sweep.png)

Turbulence models at 10 m/s: k-epsilon gives the shortest recirculation (7.02 h); RNG
k-epsilon 7.65 h, k-omega SST 7.88 h; realizable k-epsilon reattaches only on the inclined
wall of the contraction (8.17 h), so its value depends on the geometry downstream.

![Wall shear stress](../results/figures/turbulence_models_wall_shear.png)

The experiment measured a reattachment length of 7 step heights for the non-reacting flow at
13.3 m/s, Re_h = 22 100 (Pitz & Daily 1983, as reported by Cannon et al. 2001;
[source and quote](../validation/pitz_daily1983.json)). k-epsilon agrees with it (+0.3 %); RNG,
SST and realizable k-epsilon predict a longer recirculation (+9 to +17 %). The value is quoted
to the nearest step height, the tutorial is a 2D version of the rig with a uniform inlet, and
the first cells lie below the y+ range of the wall functions, so the agreement of k-epsilon
should not be over-read ([table](../results/tables/turbulence_models.md)).

![Reattachment length by turbulence model](../results/figures/turbulence_models_reattachment.png)

Mesh study at 10 m/s (3 093 to 48 900 cells): the reattachment length varies by only 1.2 %
(6.93 to 7.02 h), but the pressure-rise coefficient falls from 0.123 to 0.085. The
first-cell y+ on the lower wall falls from 31 to 5 at the same time: the wall functions change
regime, so the meshes do not converge towards one solution and the Richardson extrapolation
(GCI, Celik et al. 2008) does not apply ([table](../results/tables/mesh_study.md)).

![Mesh study](../results/figures/mesh_study.png)

At 5 m/s with the tutorial's under-relaxation (0.9) the SIMPLE iterations never settle (the
pressure difference oscillates by about 5 %). A factor of 0.7 settles them; with 0.5 the
residuals fall below the tolerance after 2 014 iterations while the solution still drifts by
6 %, a case that only the key-quantity check catches.

![Relaxation](../results/figures/relaxation_study.png)

The converged result itself depends on the relaxation factor. At 10 m/s, run for 8 000
iterations, each factor settles on its own pressure-rise coefficient: C_p falls by about
0.3 % for each 0.1 taken from the factor (0.10757 at 0.9, 0.10636 at 0.5), while the
reattachment length stays within 0.1 %. OpenFOAM's interpolation of the face fluxes uses the
diagonal of the relaxed momentum equation, so the converged fluxes keep a trace of the factor
([table](../results/tables/relaxation_u10.md)). The grader takes this into account (see
[benchmark.md](benchmark.md)).

![Relaxation factor and converged result](../results/figures/relaxation_u10.png)

Velocity and pressure fields at 10 m/s, and the residuals of that run:

![Velocity field](../results/figures/pitz_velocity_field.png)
![Pressure field](../results/figures/pitz_pressure_field.png)
![Residuals](../results/figures/pitz_residuals.png)

## Lid-driven cavity against Ghia et al. (1982)

icoFoam at Re = 100 on four meshes (20 x 20 to 128 x 128, Courant number 0.8, 5 s of flow).
The centreline velocities agree with Ghia, Ghia & Shin (1982) within 1.3 % of the lid
velocity on every mesh and within 0.5 % (RMS) from 40 x 40 on
([table](../results/tables/cavity_validation.md)).

![Cavity vs Ghia](../results/figures/cavity_ghia.png)

## damBreak

interFoam with the tutorial settings (2 268 cells, adaptive time step): 2.16 % of the water
splashes out through the open top, and the water balance closes with an error of 0.0002 %.

![damBreak](../results/figures/dambreak_snapshots.png)

## Sphere: drag against the standard curve

simpleFoam, laminar, at Re = 100 on four meshes cut by snappyHexMesh (surface levels 2 to 5,
19k to 251k cells): the drag coefficient converges monotonically to 1.101 (extrapolated 1.100,
grid convergence index 0.11 % on the finest mesh, with the local refinement ratio of 2), 1.3 %
above the standard drag curve of Clift, Grace & Weber (1978), Cd = 24/Re (1 + 0.1935
Re^0.6305) = 1.087. From Re = 20 to 200 on the finest mesh it stays 0.7 to 1.5 % above the
curve; the box blocks 0.8 % of the cross-section, which raises the drag a little. The flow
separates between Re = 20 and 50, and the recirculation grows to 1.4 D at Re = 200
([mesh](../results/tables/sphere_mesh.md), [Reynolds number](../results/tables/sphere_re.md)). The
wake length was not compared with published values.

![Sphere](../results/figures/sphere_study.png)

![Sphere, velocity on the mid-plane](../results/figures/sphere_velocity_field.png)

## Heated cavity: heat transfer against de Vahl Davis (1983)

A closed square box of 0.1 m filled with air. The left wall is hot, the right wall is cold, the
top and the bottom are insulated. The air rises along the hot wall and comes down along the cold
wall. In the other cases the solver computes the velocity and the pressure, plus the turbulence
or the fraction of water. Here it also solves an equation for the temperature, and the
temperature moves the air, because hot air is lighter (buoyantBoussinesqSimpleFoam, Boussinesq
approximation, laminar).

The key quantity is the average Nusselt number of the hot wall: the heat that crosses the box,
divided by the heat that would cross it if the air did not move. We ran four temperature
differences from 0.01 to 10 K, which give Rayleigh numbers from 1e3 to 1e6, on 160 x 160 cells.
The largest difference with the values of de Vahl Davis (1983) is 0.7 % on the Nusselt number, and
0.6 % on the largest velocities of the centrelines ([table](../results/tables/heated_ra.md)).

![Heated cavity](../results/figures/heated_cavity.png)

At Ra = 1e5, the difference falls from 8 % on 20 x 20 cells to 0.6 % on 80 x 80 (the default
mesh of the template) and 0.2 % on 160 x 160. The observed order is 2.0 and the grid convergence
index 0.17 % on the finest mesh ([table](../results/tables/heated_mesh.md)). The 7 runs converge,
and the heat that enters by the hot wall leaves by the cold wall (largest difference 0.0014 %).

The reference values come from the validation pages of Cardinal (Argonne National Laboratory),
which quote them ([source](../validation/de_vahl_davis1983.csv)); we did not read the original
article.
