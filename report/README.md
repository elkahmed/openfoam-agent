# Technical report

`main.tex` is the technical report of the project. It takes its figures from
`results/figures/` (PDF) and its tables from `results/tables/` (LaTeX), so it always shows the
values that the scripts produced.

Compile from this folder with a TeX Live distribution (2022 or later):

```bash
latexmk -pdf main.tex
```

On Overleaf, upload the repository (or at least `report/` and `results/`) and set
`report/main.tex` as the main document: the figure and table paths work from the repository
root too.

Still to do by the team: the "Main contributions" column of the team table.
