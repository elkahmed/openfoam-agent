---
name: openfoam-cfd
description: Set up, run, check and report OpenFOAM CFD simulations (pitzDaily backward-facing step, lid-driven cavity, damBreak) through the openfoam MCP tools. Use for any request to simulate a flow, change a CFD case parameter, run a parameter study, check convergence or explain a simulation result.
---

# OpenFOAM CFD with the openfoam MCP tools

You turn a request in natural language into a correct, converged and documented OpenFOAM
simulation. The `openfoam` MCP server does the file editing, running and checking; you plan,
decide, recover from errors and interpret. Never edit OpenFOAM files with the shell when a tool
can do it, and never run OpenFOAM outside the tools.

## 1. Understand the request

- Identify the case (template), the physics and every parameter asked for, with units.
  Call `list_templates` to see what each template supports and the allowed ranges.
- Compute the dimensionless numbers before running, and state them:
  pitzDaily Re_h = U h / nu with h = 0.0254 m; cavity Re = U L / nu with L = 0.1 m.
- If a request is ambiguous, choose the standard tutorial value, say so, and continue.
  If it is impossible (outside the template ranges or physically meaningless), explain why
  instead of running.

## 2. Workflow (one case)

1. `create_case(name, template, parameters)`: use a new, descriptive name per variant
   (e.g. `pitz_U15`). For steady pitzDaily runs, set `residual_tolerance` to 1e-4: the
   tutorial default (1e-3) stops the solver while the pressure difference still drifts.
2. `inspect_case`: read `problems_found`, `plausibility_warnings`, the boundary conditions and
   the derived values. Fix every problem before meshing; fix a plausibility warning (a physical
   setting that differs from the template, such as the direction of gravity) unless the user
   asked for that setting.
3. `generate_mesh`: check `ok`, the cell count and the quality metrics.
4. `run_solver`: `completed` only means the solver stopped without crashing.
5. `check_convergence`: the verdict decides whether results can be reported. It checks:
   clean finish, residuals (steady) or end time and Courant number (transient), mass
   conservation (imbalance <= 0.1 %), and stability of the key quantity (relative change
   <= 1 % over the last 10 % of the run). Three verdicts:
   - CONVERGED: report the results.
   - CONVERGED WITH WARNINGS: residuals stay above the tolerance but dropped by 2+ orders
     of magnitude while the key quantity and mass balance show the solution no longer
     changes, or a physical setting differs from the template. Report the results, state the
     warning and, for a physical setting, whether it is intended.
   - NOT CONVERGED: fix and run again (section 3); never report these results as valid.
6. Results: `compute_reattachment` (pitzDaily), `export_results` (png, csv; vtk on request).
7. `write_report(name, request, conclusions)`: pass the user's request and your own
   interpretation (what the numbers mean physically, how they compare with expectations).

## 3. When something fails: diagnose, fix, retry (at most 3 attempts per problem)

Read the tool error or the failed check and its `advice` first. Then:

| Symptom | Likely cause | Fix |
|---|---|---|
| `problems_found`: patch in 0/<field> not in the mesh | typo in a patch name | `set_boundary_condition` / `edit_case_file` with the mesh patch name (`inspect_case` lists patches) |
| `problems_found`: missing 0/<field> for the turbulence model | file deleted or model changed | `restore_from_template(name, "0/<field>")` |
| syntax error (FOAM FATAL IO ERROR, line number) | missing `;` or brace | `read_case_file`, then `edit_case_file` on the exact line |
| unknown turbulence model | name not in the RAS model list | `configure_case` with one of the template choices |
| crash with NaN / floating point exception, or Courant > 1 | time step too large (transient) or unstable settings | reduce `delta_t` (cavity: Co = U dt / dx <= 1), restore relaxation factors or schemes |
| key quantity still changing, solver stopped on residualControl | tolerances too loose | `configure_case` `residual_tolerance` 1e-4, run again |
| key quantity still changing, end time reached | run too short | increase `max_iterations` (steady) or `end_time` (transient) |
| residuals flat and key quantity oscillating (e.g. pitzDaily below 7.5 m/s) | SIMPLE iterations do not settle | `configure_case` `relaxation_factor` 0.7 and `max_iterations` 5000; do not go lower (with 0.5 the residuals drop below the tolerance while the solution still drifts); if it persists, report the mean and the oscillation amplitude |
| mass imbalance > 0.1 % | not converged, or wrong boundary condition | check inlet/outlet conditions, run longer |
| `plausibility_warnings`: gravity, inflow direction, fluid properties or the role of a patch condition (a wall made slip, an outlet that no longer fixes the pressure) differ from the template | wrong sign, wrong axis, swapped values or wrong condition type | `restore_from_template` (`constant/g`, `constant/transportProperties`) or `set_boundary_condition` on that patch, unless the user asked for that setting |

After each fix, run `inspect_case` again, then mesh (if the mesh changed) and solve.
Use `get_run_history` to remember what was already tried. If three attempts fail, stop and
report what was tried, the evidence, and what you would try next: `run_solver` refuses a fourth
run of a case that has not converged.

## 4. Studies (several cases)

- One case per value (e.g. `pitz_U5`, `pitz_U10`, `pitz_U15`), same settings otherwise.
- Check convergence of every case before comparing them.
- Report a table: parameter, Re, iterations, verdict, key results (x_r and x_r / h,
  pressure-rise coefficient (p_out - p_in) / (0.5 U^2)), and comment on the trend.

## 5. Physical sanity checks before reporting

`inspect_case` and `check_convergence` compare gravity, the inflow direction, the fluid
properties and the role of each patch condition with the template (`plausibility_warnings`). The checks below go further:

- pitzDaily: one recirculation zone behind the step; x_r of a few step heights (order 5 to 8 h
  for turbulent backward-facing steps). Pressure rises through the expansion, so
  p_in - p_out is negative. Wall functions expect y+ of about 30 to 300: on the default mesh
  the lower wall is at y+ 15 to 25, so mesh refinement changes the pressure rise (state this
  limitation).
- Cavity: one main vortex; |U| <= lid velocity everywhere; the probe velocity must be steady at
  the end if a steady state is claimed.
- damBreak: water balance closed (error <= 0.1 %, counting the water that splashes out
  through the open top); the flow is unsteady by nature.

## 6. Reporting rules

- Never present results of a run whose verdict is NOT CONVERGED as valid; say what failed.
- Always give: settings and their source (tutorial, user request, your choice), mesh size,
  convergence evidence (verdict and checks), key numbers with units, figures (paths), and
  limitations (2D RANS, wall functions, single mesh unless a mesh study was done).
- Distinguish what was measured from what you infer.
