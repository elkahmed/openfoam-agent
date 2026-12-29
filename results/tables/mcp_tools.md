**The 20 tools of the openfoam MCP server**

| tool | arguments | purpose |
|---|---|---|
| list_templates |  | List the case templates (pitzDaily, cavity, damBreak, sphere, heatedCavity) with their solver, physics, and the parameters that configure_case accepts (units, defaults, allowed ranges) |
| create_case | name, template, parameters, overwrite | Create a new case folder from a template and optionally set parameters, e.g. create_case("pitz_U15", "pitzDaily", {"inlet_velocity": 15}) |
| list_cases |  | List existing cases with their template, mesh status and last action |
| inspect_case | name | Read a case: files, solver, parameters (with derived Reynolds number), boundary conditions per field and patch, mesh, numerics, problems_found (syntax errors, missing files, patch-name mismatches...) and plausibility_warnings (physical settings that differ from the template: gravity, inflow direction, fluid properties, role of the velocity and pressure condition of each patch), without running anything |
| configure_case | name, parameters | Set template parameters, e.g. {"inlet_velocity": 15, "turbulence_model": "kOmegaSST"} |
| set_boundary_condition | name, field, patch, type, value, extra | Replace the boundary condition of one patch in 0/\<field>, e.g. field="U", patch="inlet", type="fixedValue", value=[15, 0, 0] |
| set_parameter | name, file, entry, value | Set any entry of an OpenFOAM dictionary file, e.g. file="system/controlDict", entry="endTime", value="1000"; nested entries use '/', e.g. entry= "relaxationFactors/equations/U" |
| read_case_file | name, file, tail_lines | Read a file of the case (e.g. "system/fvSolution" or "log.simpleFoam"); tail_lines returns only the last lines (useful for logs) |
| edit_case_file | name, file, old_text, new_text | Replace one exact occurrence of old_text by new_text in a case file (for fixes that the other tools cannot express, such as a syntax error) |
| restore_from_template | name, file | Copy a file (e.g. "0/epsilon") back from the case's template, for example when it was deleted or damaged |
| generate_mesh | name | Generate the mesh (blockMesh; setFields for damBreak; snappyHexMesh for sphere) and check it (checkMesh) |
| run_solver | name | Run the solver of the case (controlDict 'application'); previous results are removed |
| analyze_residual | name | Residuals of the last run: final value vs tolerance per field, orders of magnitude dropped, trend at the end (decreasing / flat / increasing), Courant number, continuity errors, bounding warnings |
| check_mass_balance | name | Mass conservation: inflow vs outflow through the open patches at the latest time (closed domains: continuity errors; damBreak: water balance, counting the water that leaves through the open top) |
| check_key_quantities | name | Whether the monitored key quantity (pitzDaily: inlet-outlet pressure difference; cavity: velocity at the centre; sphere: drag coefficient; heatedCavity: average Nusselt number of the hot wall) still changes at the end of the run |
| check_convergence | name | Overall verdict before any report: solver finished cleanly, residuals, mass conservation, key quantity stable (and Courant number for transient runs, heat conservation for heatedCavity) |
| compute_reattachment | name | pitzDaily: reattachment length x_r of the recirculation zone behind the step (sign change of the wall shear stress on the lower wall), in m and in step heights |
| export_results | name, formats | Export results to \<case>/results: "png" (velocity and pressure fields, residuals, key quantity), "csv" (fields, residuals, monitors, velocity profiles), "vtk" (ParaView) |
| write_report | name, request, conclusions | Write \<case>/results/report.md: settings and sources, results and figures, convergence and conservation checks, limitations |
| get_run_history | name, last | What was done so far (case creation, changes, runs, check verdicts), newest last |
