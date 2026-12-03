# architecture/governance

The Recursive evolution workstream (`ws/recursive-evolution`) maintains this research and proposal record. Adoption and gate changes require an explicit [project decision](../decisions/README.md).

The workstream studies whether the architecture can change the rules that govern its own evolution without compromising its integrity:
- **Q1.** How do verification and governance evolve through a separate, higher-authority process without that process becoming a new frozen layer?
- **Q2.** What prevents circular self-approval when proposer, verifier and governance share code, data or training?
- **Q3.** How should trust be revised when a verifier is found defective after it has approved changes?

## Contents

| Path | What it is | Question |
|---|---|---|
| [`authority-model.md`](authority-model.md) | `eca.gov.authority`: Formal's lifecycle (`eca.meta`) plus who may pass each gate, as a state machine with safety, reachability and anti-freeze properties | Q1, Q2, Q3 |
| [`models/`](models/) | Two blind encodings of that model (Python explorer, TLA+), their cross-check, the adversarial review (`REVIEW.md`), and the partial-adoption analysis of Formal's lifecycle | Q1–Q3 |
| [`who-may-change-what.md`](who-may-change-what.md) | Proposed answers to the governance questions wp1 and Formal passed to this workstream, from one set of rules | Q1 |
| [`graphs/self-approval.md`](graphs/self-approval.md) | The session structure as a self-approval graph, with three proposals | Q2 |
| [`graphs/`](graphs/) | `selfapproval.py` (cycles and common causes per judgment), `trilemma.py` (frozen / circular / external), `derive_evidence.py` (facts from git), `campaign_size.py` | Q1, Q2 |
| [`trust/`](trust/) | `revise.py`: the re-verify set over provenance and a Bayesian belief update | Q3 |
| [`sim/DESIGN.md`](sim/DESIGN.md) | Design of a sandboxed contract-evolution simulator, with preregistered hypotheses | Q1–Q3 |
| [`lifecycle-correction/`](lifecycle-correction/) | The lifecycle correction applied on `main` (`a81963a`, then `efc5f2c` after review), its checker and review record | Q1, Q3 |
| `signing/` | Separate signing identities and owner-exclusive authorization. Kept in the project's private repository, because it describes the development repository's access setup | Q2 |
| [`notes/`](notes/) | Syntheses of workstream research logs and supporting reader reports; partial adoption; Gödel II and Löb | all |
| [`prior-art/`](prior-art/) | Governance prior art extending the Prior-art workstream: 81 precedents across 8 clusters, each with a second source check | all |

## Run

From the repository root, standard library only:

```bash
python3 -I -m unittest discover -s architecture/governance/graphs
```

```bash
python3 -I -m unittest discover -s architecture/governance/trust
```

```bash
python3 -I architecture/governance/graphs/selfapproval.py architecture/governance/graphs/sessions.json
```

The model checks and their commands are in [`models/CROSSCHECK.md`](models/CROSSCHECK.md).

## Boundaries

- No code here acts on the real repository's contracts, verifiers, gates or approval rules. The simulator, when built, runs in its own sandbox and reads only its own configuration.
- Cross-workstream inputs are read from their branches. Propose changes to another workstream’s files in [proposals](../proposals/).
