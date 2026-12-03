# Bounded case-specific SS AMBC B parameter tuning

Scientific source freeze: study.py and tuning_dispatch.py, plus the read-only
independent metaheuristic source. The V12 physical kernel, routine joint noise,
public safety constraints and return guard stay unchanged. D3QN networks stay
frozen; no new neural training. All changes are explicit configuration knobs.

Per case: 16 candidates x 3 exploration seeds, top 3 x 5 validation seeds,
one predeclared 6-point coordinate neighborhood x 3 exploration seeds, top 2
x 5 validation seeds, and 5 fixed-one-minute MCF validation reference runs.
ALNS and GA retain the previously selected independent 512-evaluation configs;
20 matching historical validation records are reused across both cases.

The formal gate requires BOTH cases to exceed ALNS, GA and fixed-one-minute MCF
validation mean tonnage with all audits passed. The gate is not a statistical
significance claim. If it fails, test seeds remain unopened and this bounded
search stops. A new scope/version is required for further parameter expansion.

Outputs and case manifests are on D under the thesis folder
SSAMBCB分工况参数优化_20261022. Simulation uses the established Python 3.12;
Word authoring and rendering use the bundled document Python. The adjacent
V23 packaged-render adapter can export through Word and bundled Poppler if no
LibreOffice is bundled on Windows; desktop LibreOffice is not used.

The report must distinguish validation selection from independent confirmation,
show coal and spoil separately, and never claim global optimality from this
limited representative search.
