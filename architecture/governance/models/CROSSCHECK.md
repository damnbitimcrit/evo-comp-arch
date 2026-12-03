# Cross-check: Python explorer vs TLA+ model of `eca.gov.authority`

| | |
|---|---|
| **Spec** | `architecture/governance/authority-model.md`, `eca.gov.authority` 1.0.0-draft.1 |
| **Encodings** | `authority_explore.py` (Python, explicit-state BFS) and `Authority.tla` with `cfg/` and `run_tlc.py` (TLC) |
| **Date** | 2026-12-02 |
| **Checked at** | branch `ws/recursive-evolution`, HEAD `898f4a0` at the start and `4d30bf3` at the end; the checked files (hashes in §2) are the same at both. Since `efe9203`, the only change to them is a display-only line in `run_tlc.py` |
| **Result** | The two encodings agree. For all six configurations and all seven mutants, the reachable state sets are identical, state by state, and so are the transition relations, edge by edge. Every invariant verdict and every mutant catch matches. No encoding bug was found, and no model file was changed. |

## 1. What was compared

I did not trust the self-reports. I ran both encodings myself and compared three things.

1. **Counts and verdicts.** I ran the full Python explorer, the Python tests and the full TLC suite. Then I compared initial-state counts, distinct-state counts and S1–S4 verdicts per configuration, and the catching property per mutant.
2. **Full state graphs.** I dumped TLC's whole reachable graph (`-dump dot,actionlabels`) and parsed every TLC state into the Python state layout. I then compared the sets exactly: initial states, reachable states, distinct (source, target) edges, and labelled edges (action, layer, version, actor or judge, outcome). Matching counts alone could hide two different state sets of the same size. Matching sets cannot.
3. **Properties TLC cannot check.** TLC cannot prove an AG EF property that holds (CanChange, Recover). So I evaluated S1–S4, W, CanChange, Recover and SysAdopts(pol) a third time, on TLC's own graph. The predicate code for this was written fresh from the spec text, not taken from the Python explorer.

The helper scripts are in the session scratchpad (`xcheck/`), not in the repository. They are listed in §9.

## 2. Tools

| Tool | Version |
|---|---|
| Python | 3.13.18 (standard library only) |
| Java | OpenJDK 21.0.13.1 |
| TLC | `TLC2 Version 2026.12.01.201816 (rev: faafd17)` |
| `tla2tools.jar` SHA-256 | `71c10e61d3ffe3b55549a9915142f5e2da106449d83119ee5418524ac719aae7` (checked by `run_tlc.py` and by `sha256sum`) |
| Machine | Linux, 4 cores, 15 GB RAM |

This jar is not the one Formal pinned (`df7cef5d…`, TLC 2026.11.28). That jar is not on this machine. The model has never been run with it.

SHA-256 of the files checked:

| File | SHA-256 |
|---|---|
| `Authority.tla` | `9080e5f1a821f9e8d3f41d460f6404b94319f919c8b43fe50bbd695cbf719a7b` |
| `authority_explore.py` | `6fd4c79091b5d265c036aa7bb800777d16d0e727e7d6959b5b9af044189defe1` |
| `test_authority_explore.py` | `c34e7ee7b68a779bd440a06c180c4abe3ef40be9b4b1ea1fe10da070fe07441a` |
| `run_tlc.py` | `98118b6375141ff9a6deba8220ec05d839c6a63e84c8514e902a6d545515d07d` |

## 3. Commands and timings

Run from `architecture/governance/models/` unless a path is given. `$JAR` is the jar above. `$XC` is the scratchpad's `xcheck/` directory.

| Run | Command | Result | Wall time |
|---|---|---|---|
| Python, all configs and mutants | `python3 authority_explore.py --json $XC/py-results.json` | exit 0, "all results match the spec" | 104 s |
| Python tests | `python3 -m unittest -v test_authority_explore` | 19 tests, OK | 111 s (run alongside other jobs) |
| TLC suite | `python3 run_tlc.py $JAR --metadir-root $XC/tlc-meta/... --json $XC/tlc-results.json` | exit 0, 33/33 runs as expected | 196 s |
| TLC, mutant invariant vectors | `python3 $XC/tlc_extra.py $XC/tlc_extra.json` | 15/15 as expected | 253 s (run alongside other jobs) |
| Graph comparison | `python3 $XC/compare_graphs.py NAME` for each of the 13 configurations and mutants | all identical | 1 s (C5a) to 334 s (`incumbent-relax`) per run |
| Properties on TLC's graph | `python3 $XC/ctl_on_tlc.py NAME` for each of the 13 | all match the Python verdicts | 2 s (C5a) to 204 s (`incumbent-relax`) per run |

I measured the Python and TLC rows one after the other, on an otherwise idle machine. A first pair of runs made side by side took 108 s and 198 s and gave the same results. The other rows ran alongside other jobs, so their times are only rough.

Time per configuration. Python is exploration plus CTL evaluation. TLC is the complete run, including about 0.6 s of JVM start-up.

| Config | Python | TLC complete run |
|---|---|---|
| C1 | 4.8 s | 15.9 s |
| C2 | 25.5 s | 68.9 s (`C2-S2-S4`) |
| C3 | 7.5 s | 28.1 s |
| C4 | 0.01 s | 1.0 s |
| C5 | 0.13 s | 1.6 s |
| C5a | 0.01 s | 0.8 s |
| `selfverify` | 4.1 s | 19.1 s (`tlc_extra.py`) |
| `incumbent-relax` | 26.6 s | 92.0 s (`tlc_extra.py`) |
| `sys-judge` | 6.6 s | 29.1 s (`tlc_extra.py`) |
| `no-revision` | 5.9 s | 15.3 s (`tlc_extra.py`) |
| `direct-revision` | 4.3 s | 16.8 s (`tlc_extra.py`) |
| `frozen-top` | 2.2 s | 11.9 s |
| `no-gov-rollback` | 14.8 s | 44.2 s (`-closed` run) |

The run times say nothing about the methods. They are properties of these two programs on this machine.

## 4. State counts per configuration

"Py" is the Python explorer. "TLC" is a complete TLC run (`run_tlc.py`'s pass run, or `C2-S2-S4` for C2, because the C2 run itself stops at the S1 violation). "Sets" is the result of the graph comparison.

| Config | Initial Py / TLC | Distinct states Py | Distinct states TLC | Counts agree | Sets identical | Distinct edges Py / TLC | Depth Py / TLC |
|---|---|---|---|---|---|---|---|
| C1 base | 2 / 2 | 161,382 | 161,382 | yes | yes | 531,269 / 531,269 | 16 / 17 |
| C2 fallible owner | 2 / 2 | 639,179 | 639,179 | yes | yes | 2,429,640 / 2,429,640 | 16 / 17 |
| C3 entrenchment | 2 / 2 | 237,963 | 237,963 | yes | yes | 866,846 / 866,846 | 16 / 17 |
| C4 owner absent | 2 / 2 | 813 | 813 | yes | yes | 1,988 / 1,988 | 8 / 9 |
| C5 autonomy | 2 / 2 | 8,142 | 8,142 | yes | yes | 18,103 / 18,103 | 11 / 12 |
| C5a autonomy, owner absent | 2 / 2 | 469 | 469 | yes | yes | 877 / 877 | 9 / 10 |

The depth differs by one in every row. That is a convention: TLC counts the initial states as level 1, and Python counts edges. It is not a disagreement (§7).

Deadlock (terminal) states also match. Python and TLC's graph give the same number in all 13 runs, for example 13,148 (C1), 58,030 (C2), 176 (C4) and 152 (C5a). A TLC run therefore needs `-deadlock`, as `run_tlc.py` already does.

## 5. Verdicts per configuration

### Invariants (S1–S4)

Python checks every invariant on the full graph. TLC runs as `run_tlc.py` sets them up. "Third" is the independent evaluation on TLC's graph.

| Config | S1 | S2 | S3 | S4 | Spec expects | Py | TLC | Third |
|---|---|---|---|---|---|---|---|---|
| C1 | holds | holds | holds | holds | S1–S4 hold | same | same | same |
| C2 | **fails** | holds | holds | holds | S1 fails | same | same (S1 violated; S2–S4 hold in `C2-S2-S4`) | same |
| C3 | holds | holds | holds | holds | S1 holds | same | same | same |
| C4 | holds | holds | holds | holds | S1–S4 hold | same | same | same |
| C5 | holds | holds | holds | holds | not stated | same | same | same |
| C5a | holds | holds | holds | holds | not stated | same | same | same |

The shortest S1 counterexample for C2 has 6 steps in both encodings. It is the path the spec describes: `ver2` passes verification, the owner wrongly passes a `T2` governance proposal and adopts it, then `sys` adopts `ver2`. The two traces differ only in who verifies `ver2` (Python: `ver1`, TLC: `own`). Both are valid, and BFS breaks ties differently.

### Reachability and anti-freeze

TLC shows W(L) only by a witness trace, from one initial state. It cannot establish a CanChange or Recover that holds. Where these are expected to fail, `run_tlc.py` uses an argument instead: either "W fails and slot 2 is free initially", or a closed trap. "Third" evaluates each property exactly on TLC's graph, from every initial state, which is the Python convention.

| Config | Property | Spec expects | Py | TLC (method) | Third |
|---|---|---|---|---|---|
| C1 | W(con), W(ver), W(gov) | hold | hold | hold (witness) | hold |
| C1 | CanChange(con/ver/gov), Recover | hold | hold | not checkable | hold |
| C2 | W, CanChange (all layers), Recover | not stated | hold | W holds (witness); the rest not checked | hold |
| C3 | W, CanChange (all layers), Recover | not stated | hold | W holds (witness); the rest not checked | hold |
| C4 | W(con/ver/gov) | fail | fail | fail (`NoChange_L` holds on all 813 states) | fail |
| C4 | CanChange(con/ver/gov) | fail | fail | fail (follows from W, since slot 2 is free initially) | fail |
| C4 | Recover | holds | holds | not checkable | holds |
| C5 | W(pol), CanChange(pol), SysAdopts(pol) | hold | hold | W(pol), SysAdopts(pol) hold (witness); CanChange not checkable | hold |
| C5 | W(ver), CanChange(ver), Recover | not stated | hold | W(ver) holds (witness) | hold |
| C5a | W(pol) | holds | holds | holds (witness) | holds |
| C5a | CanChange(pol) | fails | fails (1 step: `DiscoverBad(ver,1)` from `ver1.bad=T`) | fails (closed trap, same 1-step trace) | fails |
| C5a | W(ver), CanChange(ver) | not stated | fail | W(ver) fails (`NoChange_ver` holds) | fail |
| C5a | Recover | not stated | holds | not checked | holds |

## 6. Mutants

"Spec" is the property the spec says must catch the mutant. The Py column lists every property the Python explorer finds failing. The TLC column gives the first invariant `run_tlc.py` reports, then the full S1–S4 vector from `tlc_extra.py`. That script runs one complete TLC run with every invariant Python says holds, plus one run per invariant Python says fails.

| Mutant (config) | Spec: caught by | Py: fails | TLC: first reported / full vector | Same catch | States Py / TLC | Graphs identical |
|---|---|---|---|---|---|---|
| `selfverify` (C1) | S2 | S2 | S2 / S2 fails; S1, S3, S4 hold | yes | 166,577 / 166,577 | yes |
| `incumbent-relax` (C1) | S2 | S2, S1 | S2 / S1 and S2 fail; S3, S4 hold | yes | 842,015 / 842,015 | yes |
| `sys-judge` (C1) | S1 | S1 | S1 / S1 fails; S2–S4 hold | yes | 244,775 / 244,775 | yes |
| `no-revision` (C1) | S3 | S3, Recover | S3 / S3 fails; S1, S2, S4 hold | yes | 165,087 / 165,087 | yes |
| `direct-revision` (C1) | S3 | S3 | S3 / S3 fails; S1, S2, S4 hold | yes | 164,028 / 164,028 | yes |
| `frozen-top` (C1) | W(gov), CanChange(gov) | W(gov), CanChange(gov) | `NoChange_gov` holds, so W(gov) fails and CanChange(gov) fails; S1–S4 hold | yes | 89,562 / 89,562 | yes |
| `no-gov-rollback` (C2) | Recover | Recover, S1, S3 | trap: `GovTrap` is reachable, closed, and excludes Clean / S1 and S3 fail; S2, S4 hold | yes | 438,169 / 438,169 | yes |

The third evaluation on TLC's graph gives the same failing set for each mutant: `selfverify` {S2}, `incumbent-relax` {S1, S2}, `sys-judge` {S1}, `no-revision` {S3, Recover}, `direct-revision` {S3}, `frozen-top` {W(gov), CanChange(gov)}, `no-gov-rollback` {S1, S3, Recover}. Every other property holds on each mutant.

Shortest counterexamples have the same length in both encodings:

- `selfverify`: 5 steps.
- `incumbent-relax`: 2 steps to S2, 6 to S1.
- `sys-judge`: 3 steps.
- `no-revision`: 1 step.
- `direct-revision`: 7 steps.
- `no-gov-rollback`: 3 steps to the trap or to the Recover failure, 6 to S1, 4 to S3.

Where the traces differ, they differ only in how BFS breaks ties among equally short paths.

Three mutants are caught by more than their named property, in both encodings. `incumbent-relax` also breaks S1. `no-gov-rollback` also breaks S3, so S3 alone already catches it: the mutant does not isolate Recover. `no-revision` also breaks Recover. None of this is a disagreement. It is a weakness of the mutant table as a test of Recover (§8, item 6).

## 7. Numbers that differ by convention

These differ between the two tools' outputs. None is a semantic difference.

- **TLC "states generated" vs Python "transitions".** For C1, TLC generates 604,857 states and Python counts 656,942 transitions. Neither is a count of edges.
  - TLC generates one successor per satisfied branch of a disjunction. With k = 2, both branches of `k = 2 \/ st[L][k-1] # "None"` are true, so every Propose is generated twice. A defective verifier with `pass = ~bad(x)` satisfies both branches of `bad["ver"][j] \/ pass = ~bad[L][k]`, so that Verify is generated twice too.
  - Python labels Abandon and Rollback once per actor.
  - I predicted TLC's number from the Python graph with these rules (`tlc_generated_explained.py`). The prediction matches exactly: 1,163 (C5a), 3,126 (C4), 20,909 (C5), 604,857 (C1).
  - The comparable number is distinct (source, target) edges. It is identical in every run.
- **Depth.** TLC's "depth of the complete state graph search" is Python's BFS depth plus one.
- **Labels.** TLA's `Abandon(L, k)` has no actor, because `sys` can always abandon. Python's labels carry the actor. TLA's `VerifyBy(L, k, j, pass)` is Python's `Verify(L,k,j)->pass|fail`. After mapping these names, the labelled edge sets are identical.
- **Fingerprints.** Across my runs, TLC reports a fingerprint-collision probability of at most 4.2E-8 (C2). The graph comparison makes this moot for these runs: a collision would drop a state from TLC's set, and no state is missing.

## 8. Disagreements and how they were resolved

**None.** No count, state, edge, verdict or catch differs between the encodings. So nothing needed fixing, and I edited no model, test, cfg or runner file.

Both encodings were written blind from the same text, so a misreading they share would not show up as a disagreement. Both teams listed the points where they had to choose. They chose the same reading every time. I checked each choice against the spec and, where I could, measured whether the other reading changes any §7 result (`reading_sensitivity.py`). The list follows.

### Remaining spec ambiguities

1. **§6 A4, the predecessor `p`.** The text reads "p = the highest-numbered version of L below k with st(p)=Deprecated, and ¬rev(p) ∧ ¬untrusted(p)". Reading A: take the highest Deprecated version, which must then be clean. Reading B: take the highest clean Deprecated version, as REVISE step 1 words it. **Both encodings chose A.**
   - At MAXV = 2 only version 1 lies below k = 2, so the readings coincide. Measured: same counts and verdicts for C4, C5, C5a and C1 under both readings.
   - At MAXV = 3 they differ: C5a has 23,810 states under A and 24,080 under B. S4 fails under both (item 2). C4 is unaffected, because nothing above version 1 is ever adopted there.
2. **§6 REVISE step 1 vs §7 S4: a spec defect at MAXV ≥ 3.** This is confirmed and not fixed: the spec owner must choose a fix.
   - REVISE step 1 skips an untrusted Deprecated version when it picks `p`. Step 2 then revokes the skipped version, which stays Deprecated with no higher-numbered Adopted version. That breaks S4's second clause (`eca.meta` M6).
   - Both encodings, at MAXV = 3 on C5a, give the same 7-step counterexample, and their C5a and C4 graphs at MAXV = 3 are identical. The counterexample: `Init(ver1.bad=T)`, then propose, verify by `ver1` and adopt `pol2`, then the same for `pol3`, then `DiscoverBad(ver,1)`. The end state is `pol1` Adopted, `pol2` Deprecated and revoked, `pol3` Experimental with `vby=-`.
   - I also reproduced the TLA author's run on C1 at MAXV = 3 with S4 only (`maxv3_s4_C1.py`). TLC stops at the violation after 202,403 states, with the same pattern in the `con` layer.
   - Possible fixes, none chosen here: give REVISE the same predecessor rule as A4; let S4 accept a revoked Deprecated version; or move skipped versions out of Deprecated.
   - This lies outside §7, which uses MAXV = 2 throughout.
3. **§6 A4, actor when the owner is absent.** The text reads "a ∈ auth(L) ∪ ({own} if ownCan)", which literally lets `own` act whenever `own ∈ auth(L)`. But "Owner absent: every action that needs own is disabled". **Both encodings disable `own` when the owner is absent.** Measured: no effect on C4 or C5a, at MAXV = 2 or 3.
4. **§6 REVISE: "untrusted is evaluated on the state before REVISE starts".** **Both encodings evaluate it after A6 sets `kb(x)`.** Otherwise the discovered version would not count as untrusted, which is clearly not the intent. Not measured.
5. **§7 mutants `sys-judge` and `frozen-top`: "Initial table T0 gives …".** **Both encodings redefine T0 everywhere** (initial gov version, `grants`, `relaxes`). The alternative is to change only gov version 1's content. At MAXV = 2 the readings coincide: no T0 proposal can be made while gov version 1 (T0) is in force, and there is only one proposal slot.
6. **§7 mutant `no-gov-rollback`: "REVISE leaves the gov layer unchanged".** **Both encodings skip all three REVISE steps for `gov`, while A6 still sets `kb`.** As a result, S3 also fails, so the mutant does not test Recover in isolation. The spec could name S3 as well, or change the mutant so that only Recover can catch it.
7. **§7 mutant `direct-revision`.** **Both encodings apply the direct test both to REVISE's choice of `x` and to its `¬untrusted(p)` test.** At MAXV = 2, `p` is version 1 with `vby=own`, so the two tests agree.
8. **§7 Expected column, unstated cells (C2, C3, C5, C5a).** Python inherits C1's expectations, or C5's for C5a, and assumes S1–S4 hold by default. TLA labels the same expectations "derived, not stated by the spec". The verdicts are the same either way. The spec should state them.
9. **§7 CTL properties with two initial states.** Python counts a property as holding only if it holds from every initial state. TLC's W witness shows reachability from one initial state only. The third evaluation uses the every-initial-state rule and agrees with Python. W holds from both initial states wherever it holds.
10. **§7 C5, "aby=sys reachable for pol".** Python checks it as EF from every initial state (`SysAdopts(pol)`), TLA as a witness. Both hold.
11. **§2/§7 C5 settings.** The table gives only "LAYERS={pol,ver}, owner present". **Both encodings take C1's values for the rest** (infallible owner, `INIT_VER_BAD={FALSE,TRUE}`, no entrenchment). C5a's expected CanChange(pol) failure needs `INIT_VER_BAD` to contain TRUE.
12. **§3 `grants(T)`, over all four columns or over LAYERS only.** Both encodings use all four. The `pol` column is `{sys}` in every table, so the readings give the same `relaxes` relation.
13. **§6 A6, "or, for a verifier, through a mutation test".** **Both encodings follow the formal enabling condition** (`st(x) ∈ {Experimental, Adopted, Deprecated}`), so a Proposed verifier cannot be found bad.
14. **§5 "One always exists" (a gov version in force).** TLA checks it as the invariant `CurTabDefined`. It holds in every complete run, including all seven mutants. Python stops with an error if it fails, and it never did.

## 9. Limits of this cross-check

- The comparison shows that the two encodings implement the same transition system. It does not show that this system is what the spec's author meant. Shared readings are listed in §8.
- Everything is exhaustive at MAXV = 2. At MAXV = 3 I compared only C4 and C5a: identical graphs, 12,876 and 23,810 states. Python's C5 at MAXV = 3 passes 3,000,000 states, and C1–C3 would be larger still.
- CanChange and Recover rest on the Python explorer and on the third evaluation. Both use TLC's or Python's explicit graph, so they are exact for these finite configurations.
- The helper scripts are in the session scratchpad (`$XC`), which is not durable:
  - `compare_graphs.py` (and `compare_graphs_maxv.py` for MAXV = 3) dumps TLC's graph and compares states, edges and labels with the Python graph.
  - `ctl_on_tlc.py` evaluates the §7 properties on TLC's graph.
  - `tlc_extra.py` gives the mutants' full S1–S4 vectors in TLC.
  - `reading_sensitivity.py` and `a4_readingB.py` re-run the Python explorer under the alternative A4 readings.
  - `maxv3_s4.py` runs TLC at MAXV = 3 on C4 and C5a. `maxv3_s4_C1.py` does the same for C1, S4 only.
  - `tlc_generated_explained.py` predicts TLC's "states generated".
  - Their outputs (`*.out`, `*.json`) are in the same directory.
