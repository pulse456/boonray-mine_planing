# Runtime preflight

An initial short engineering attempt used the document runtime, which lacks OR-Tools. The full-preview implementation stopped before completing. One short-only record used the fallback solver; that record is excluded from analysis. Its original files remain in the initial 实验归档 directory for traceability. No formal run used that runtime.

The diagnostic now requires the frozen experiments' Python 3.12 environment, NumPy 2.2.6, SciPy 1.14.1 and OR-Tools 9.15.6755. It checks that SimpleMinCostFlow is available before starting simulation. All accepted engineering and formal records use the separate 实验归档_同源运行时 directory. No frozen archive or manuscript was changed.
