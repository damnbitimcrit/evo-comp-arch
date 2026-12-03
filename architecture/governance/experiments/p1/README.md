# P1 arm M: seeded-defect review experiment

Approved by the owner in D-recursive-evolution-03. Design and analysis plan: [`PREREGISTRATION.md`](PREREGISTRATION.md), committed before any item was seeded or reviewed.

| File | What it is |
|---|---|
| `PREREGISTRATION.md` | Question, items, classes, access separation, conditions, scoring, analysis plan, predictions, limits |
| `prompts/` | Context sheet, reviewer prompts (plain, adversarial), scorer prompts, system prompts |
| `run_cli.py` | Runs each call in a sealed, tool-less `claude -p` process and audits its stream |
| `analyze.py` | The preregistered analysis (Wilson intervals, co-miss, joint miss, rescue rate, bootstrap) |
| `test_analyze.py`, `test_run_cli.py` | Tests on synthetic data, and negative controls for the audit |

The items and the key are not here until the reveal. Before the first review, only the bundle's SHA-256 is committed (`COMMITMENT.md`).

```bash
python3 -I -m unittest discover -s architecture/governance/experiments/p1
```
