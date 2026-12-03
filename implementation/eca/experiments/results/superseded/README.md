# Superseded results (kept for the record; do not cite)

These three files came from runs launched on 2026-12-02 with a shell line that
exported `OPENBLAS_NUM_THREADS=1` only inside the first of four background
jobs. They ran with OpenBLAS's default thread count while three other
experiment processes shared the 4 vCPUs. Their `meta.OPENBLAS_NUM_THREADS` is
`unset`. Iteration counts and energy-proxy counts do not depend on threads;
wall times and the summation order of BLAS calls can. So the runs were
repeated single-threaded, and the files one level up replace these:

- `hybrid-sweep-spd.json` -> `../hybrid-sweep-spd.json`
- `hybrid-sensitivity.json` -> `../hybrid-sensitivity.json`
- `hybrid-coordinated.json` -> `../hybrid-coordinated.json`
