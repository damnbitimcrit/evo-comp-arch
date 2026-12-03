# Measurement log

Every claim about speed, energy, accuracy or overhead in Square 0 needs an entry here, with the exact command that reproduces it. That includes the overhead of the contracts themselves. This log becomes the cost model.

## Ownership

**Status: schema v1, Experimental.** The Experimental framework workstream (`exp-framework`) owns the schema and its tools from 2026-11-30. The lead workstream introduced v0 on that date to start collecting measurements.

**One file per workstream.** Append to the workstream’s `<tag>.jsonl`, such as `lead.jsonl` or `ref-impl.jsonl`. The log combines these files.

**Public snapshot.** In this repository some records are replaced by stubs that keep `schema`, `id`, `date` and `workstream` and carry `"redacted": true` and a note; the full records are in the project's private repository.

Records are append-only. A correction is a new record whose `supersedes` names the old `id`. Nobody edits or deletes a record, their own included.

## What changed in v1, and why

The v0 survey of 2026-11-30 read all 151 records on `lead/step0`, `ws/formal` and `ws/wp1`. The numbers come from `python3 -m sq0h.mlog migration` (see Tools). It found seven uncertainty kinds where v0 documented three.

| v0 kind | Records | What it actually holds |
|---|---|---|
| `exact` | 70 | Exact counts and observations |
| `interval.abs` | 27 | All 27 are interquartile ranges of run times (`M-formal-0014`–`0040`). That is spread of runs, not a bound on the reported median |
| `relative-spread` | 25 | A spread estimate in a note |
| `unstated` | 17 | No bound; some carry n, min, max and a standard deviation |
| `sample` | 6 | n, min, max, sd |
| `range` | 5 | min and max over runs |
| `single run` | 1 | n = 1 |

So v0 mixed two different things under one field:
- **dispersion**, how much individual runs varied;
- **a bound**, what the reported value's error is at most, or where the true quantity lies with stated confidence.

They answer different questions. A median of 300 runs has a much tighter confidence interval than the runs' interquartile range. Under v0's own rule ("every value carries a bound"), 18 records carry none.

v1 makes four changes:
1. **Dispersion and bound are separate fields.** `stats` holds what was observed. `uncertainty` holds a bound with a named meaning.
2. **Bound kinds are formal's** (`eca.spec.uncertainty` §3 on `ws/formal`): `exact`, `abs`, `rel`, `prob.abs`, `prob.rel`, `dist.moments`. It adds `abs.interval`, the asymmetric interval adopted in D-formal-29, and one statistical kind, `ci`. `unknown` is refused: a record with no bound is not a measurement.
3. **A `ci` names its estimand, method, level, n and stopping rule.** Coverage belongs to the procedure. A procedure that retried or stopped early must name a method whose coverage survives that (D-formal-26 and D-formal-34; formal's adaptive-validity study supplies the methods).
4. **Records can enter the cost model.** An optional `cost` block places a record by engine mix, workload, quantity and component.

## v1 record

The structure is in [`schema/v1.json`](schema/v1.json) (JSON Schema 2020-12). The validator adds the rules a schema cannot express.

| Field | Required | Meaning |
|---|---|---|
| `schema` | yes | `"measurement-log/1"` |
| `id` | yes | `M-<tag>-NNNN`. The tag equals `workstream` and the file name. Numbers increase within the file |
| `date` | yes | ISO 8601 date. `time` (UTC, `…Z`) is optional and written by the tools |
| `workstream` | yes | Your tag |
| `subject` | yes | What was measured, **self-contained**: never "same" or "as above" |
| `metric`, `value`, `unit` | yes | The quantity, its value and its unit (`"n/a"` if none) |
| `uncertainty` | yes | A bound, one of the kinds below. `unknown` is refused |
| `class` | yes | `measured`, `computed` or `observed` |
| `command` | yes | The exact command line, or a list of them. Placeholders ("see above", "n/a") are refused |
| `environment` | yes | An object with `host` and `sq0_commit` (or `repo_commit`): the code measured, plus tool versions |
| `stats` | no | Dispersion of runs: `n`, `warmup`, `mean`, `median`, `sd`, `min`, `max`, `q1`, `q3`, `cv`, `successes`, optionally `samples` |
| `noise` | no | The host-noise verdict (`quiet`, `noisy`, `unchecked`) and the checks behind it |
| `seeds` | no | Every seed the run used |
| `cost` | no | `mix`, `workload`, `workload_set` (`dev`, `heldout`, `synthetic`, `none`), `quantity` (`time`, `energy_proxy`, `accuracy_forward`, `accuracy_backward`, `memory`, `bytes`, `iterations`, `ratio`, `rate`), `component` (`compute`, `conversion`, `switching`, `contract`, `verification`, `total`), `size` |
| `writer` | no | The tool that wrote the record. This is a provenance claim, **not authentication**: anyone with write access to the file can set it |
| `prototype_limit` | no | Which part of the result comes from the vehicle (QEMU, TCG, an emulator, Python) rather than the architecture |
| `supersedes` | no | The `id` this record corrects |
| `refs`, `detail`, `gate`, `notes` | no | Related ids; free detail; Gate 1 evidence fields (formal's Gate 1 text §3.4); notes |

### Uncertainty kinds

| `kind` | Statement | Fields |
|---|---|---|
| `exact` | The value is exactly as recorded: a count, a size, an observation | — |
| `abs`, `rel` | \|value − true\| ≤ eps (times \|true\| for `rel`) | `eps`, `derivation` |
| `abs.interval` | The true quantity lies in [lo, hi] (D-formal-29) | `lo`, `hi`, `derivation` |
| `ci` | A confidence interval for a named estimand of the measured process | `estimand`, `lo`, `hi`, `level`, `method`, `n`, `stopping`, `derivation`; optional `sides`, `assumptions`, `quantile` |
| `prob.abs`, `prob.rel` | \|error\| ≤ eps with probability ≥ 1 − delta | `eps`, `delta`, `derivation`, optional `scope` |
| `dist.moments` | Bounds on the error's mean and variance | `mu`, `sigma`, `derivation`, optional `family`, `corr` |

`derivation` is formal's: `certified`, `measured`, `modelled` or `claimed` (`eca.spec.uncertainty` §4). For a `ci`:
- `modelled` means the method rests on an assumption not checked for this sample (for example normality for a t-interval);
- `measured` means it rests only on independent, identically distributed runs.

### Revision 2 (2026-12-02, additive)

This revision answers formal's proposals P-LOG-1 to P-LOG-4 (`eca.spec.adaptive` §3.5 on `ws/formal`). Every revision-1 record stays valid.

| Addition | Field or rule | Answers |
|---|---|---|
| Every attempt of an adaptive procedure is recorded | `attempts`: `examined`, `attempt_index`, `seed_index`, `nonce_digest`, `logged_ids` | P-LOG-1 |
| A rate carries its counts | **Error** if a `ci` with estimand `proportion` lacks `stats.successes` | P-LOG-2 |
| A fixed-n interval needs a fixed-n plan | **Error** if a `ci`'s `stopping` does not say "fixed", unless its `method` names a sequential method (confidence sequence, SEQ-Z, CS-T, e-process) | P-LOG-2 |
| The plan a record belongs to | `plan`: `id`, `spec_path`, `spec_sha256`, `design` (`fixed-n`, `curtailed`, `sequential`, `adaptive-other`, `not-a-sampling-plan`), `preregistration` (`commit`, `hash`, `published`, `note`), `submission_index`. **Warning** if a measured interval has no plan | P-LOG-2, P-LOG-3 |
| A measured δ used as an error model | `calibration`: `population`, `epoch`, `alpha_cal` | P-LOG-4 |

The runner writes the `plan` block itself. It refuses to run from an uncommitted tree, so the spec and the code are in the commit named under `preregistration.commit` before the run starts. Whether that commit had been *pushed* before the run, which is what makes it a public preregistration, is outside what the runner can see. Hence `published: false`. Records are append-only, so a later record (with `refs` to the run's records) can attest publication from the push history.

## Migration note (v0 → v1)

- **v0 records stay as written.** No record is rewritten. Every tool reads both schemas.
- **The v1 reader normalizes v0 records on read** (`sq0h.mlog.core.normalize`):
  - `exact` → `exact`.
  - `interval.abs` → `abs.interval` with derivation `claimed`, flagged as ambiguous, since v0 never said whether it bounds the value. A note mentioning an IQR, range, min or max is flagged as dispersion.
  - `stddev`, `sample`, `range` and `relative-spread` → `stats`, with no bound.
  - `unstated` and `single run` → no bound.
- **Validator levels for v0 records:**
  - A v0 record with no bound is an **error**, because it breaks v0's own rule.
  - Dispersion and ambiguous kinds are **warnings**.
  - An error on a record that a later record supersedes is reported as `superseded`.
- **To upgrade a v0 record,** append a v1 record with `supersedes` naming it. Reuse the original runs' samples if you kept them; otherwise re-measure.
- **New records are v1.** The writer (`sq0h.mlog.writer.append`) refuses a record that fails v1 validation.

## Tools

From `implementation/harness/`, with `PYTHONPATH=.`:

```bash
python3 -m sq0h.mlog validate                 # this repo's log; exit 1 on any error
```

```bash
python3 -m sq0h.mlog validate ../../../sq0-formal/evidence/measurement-log   # another branch, from a worktree
```

```bash
python3 -m sq0h.mlog query --metric 'time' --workstream exp-framework
```

```bash
python3 -m sq0h.mlog costview                 # engine mix x workload x quantity/component
```

```bash
python3 -m sq0h.mlog migration                # how each v0 record maps to v1
```

The benchmark runner (`python3 -m sq0h.run <experiment.json>`) appends v1 records to `exp-framework.jsonl` automatically. Each workstream can use the writer for its own file, `sq0h.mlog.writer.append(record, tag="<tag>")`. Run it from your own branch; the writer only appends to `<tag>.jsonl`.

## v0 (frozen)

v0 records (`"schema": "measurement-log/0"`) have these fields: `schema`, `id`, `date`, `workstream`, `subject`, `metric`, `value`, `unit`, `uncertainty` (documented kinds `exact`, `interval.abs`, `stddev`), `class`, `command`, `environment`, and optionally `prototype_limit`, `supersedes` and `notes`. Their meaning is as in the lead's v0 text of 2026-11-30, read with the caveats above.
