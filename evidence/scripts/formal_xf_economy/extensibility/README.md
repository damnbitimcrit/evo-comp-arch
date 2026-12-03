# Forward-compatibility harness (D-formal-40)

**What it is.** A candidate-agnostic harness for the properties D-formal-40 requires of a compact layer for `eca.xf`:
- whatever modes a reader knows, it never misreads;
- it refuses only what depends on the unknown element;
- it forwards opaquely, and identities stay stable;
- validity does not depend on the reader's mode set;
- archives stay readable;
- capabilities are negotiated, with authentication;
- non-critical extensions survive relays;
- with P9 from the owner's follow-up, later representations decode without an update.

A codec takes part by implementing a small adapter (`api.py`). The harness builds values and generations (`model.py`), checks P1–P9 (`props.py`), and measures its own power with mutants (`adapters/mutants.py`).

**Status.** Evidence for the D-formal-40 resolution. Nothing here is adopted. Standard library only.

**Decisions.**
- D-formal-40: extensibility before compression; P9 is in its follow-up.
- D-formal-28: unknown non-critical elements are forwarded; unknown critical ones stop their dependants; negotiation is authenticated.
- D-formal-33: guarantees, not mechanisms.
- D-formal-35: economy without loss.
- D-formal-41: report what fails and what is unmeasured first.

Evidence tags: **[computed]** (this directory, command below), **[source]** (file opened and cited), **[reasoned]**, **[unverified]**.

```bash
cd /home/user/sq0
python3 -B evidence/scripts/formal_xf_economy/extensibility/run.py --json evidence/scripts/formal_xf_economy/extensibility/results.json
#   about 50 s; exit 0 = the harness's controls behave (positive control passes, every mutant detected)
python3 -B evidence/scripts/formal_xf_economy/extensibility/run.py --adapters synthesis --only P2,P5 --no-mutants
```

`run.py` sets `sys.dont_write_bytecode`, so it writes nothing outside this directory. `-B` does the same for the interpreter. The candidate codec, `semantics.py` and `xf.py` live elsewhere.

## 1. Results (2026-12-02) [computed]

`results.json` holds every number below, with failure examples.

| | P1 never misread | P2 refusal scope | P3 opaque forwarding | P4 identity | P5 canonicality | P6 archival | P6r (added) | P7 negotiation | P8 extensions survive relays | P9 later representations |
|---|---|---|---|---|---|---|---|---|---|---|
| **synthesis** (the candidate) | PASS | **FAIL** | **FAIL** | **FAIL** | **FAIL** | PASS | **FAIL** | **FAIL** | **FAIL** | NOT_PROVIDED |
| draft2-inline (baseline, uncompressed) | PASS | PASS | PASS | PASS | PASS | PASS | PASS | **FAIL** | PASS | NOT_PROVIDED |
| control (positive control, not a candidate) | PASS | PASS | PASS | PASS | PASS | PASS | FAIL | PASS | PASS | SCORE 3 of 5 |

Mutants of the control (harness power): **10 of 10 detected** by the property each targets (sec 5).

P6r was tried with one relay policy only: the relay writes its own newest version. An oldest-version relay was not tried. Under `api.py` rule 3, synthesis's P6r FAIL therefore means "this relay fails", not "no conforming relay passes".

### 1.1 What the synthesis candidate fails, and why

**P5, the owner's concern, fails by construction of DESIGN.md sec 4.4.**
- *P5b:* bytes that use nothing an older reader lacks are still refused by it. In 15 of 70 cases, 170 values are refused only by the older reader, always with `E_VERSION`. All 15 cases come from the default writer; the `iso` policy has 0.
  - Plain values (no magnitudes, no seed, no extension) written by the G2 default writer: G2 accepts 10 of 10, G1 accepts 0.
  - The I-values of the MODE and SEEDS workloads behave the same way (G1 and G2 respectively accept 0 of 20).
- *Label versus content.* The adapter's `diagnose` re-encodes each group under every older version.
  - Groups whose body is canonical under an older version, but labelled with a newer one: 1 of 1 at G3 and 5 of 5 in each G4–G8 archive (default writer); 0 under `iso`.
  - An older reader that knows every element their content uses, but not the label's version, refuses them for the label alone.
- *P5a passes* (0 of 56 cases): sec 4.4 keeps one CANON per GROUP version, so newer readers accept every older group.
- *The trade.* Sec 4.4 bought P5a by giving each mode set its own version. That converts every new mode into a version that older readers refuse wholesale, which is the coupling D-formal-40 names. The canonical rule ("the admissible mode with the shortest body", sec 4.2 step 4 [source]) refers to modes the bytes do not use. Any reader must therefore know the whole mode set of the version to judge validity.

**P2 fails for the format (default writer); a writer policy avoids it.**
- *Default writer:* 1,180 of 1,818 must-deliver values are refused.
  - Per element, at consecutive generations: MODE 20 of 20, SEEDS 20 of 20, CRIT 20 of 20, ETYPE 20 of 20 and KIND 20 of 20 independent values are refused, because they share a group with a value that needs the new element.
  - COLUMN and IGN: 0.
- *`iso` writer:* 0. This writer isolates runs of values that carry possibly-unknown elements (sec 6.1, "SHOULD isolate") and labels each group with the oldest version whose CANON gives the same bytes (F3).
- *What `iso` does not fix.*
  - The reader does not require minimal labels, so bytes from any conforming default writer still fail P2 and P5b.
  - `iso` costs bytes: the G8 archive is 4,783 B against 2,252 B for the default writer. That is a worst case: the harness's workloads interleave in blocks of 3–5. It is not economy evidence.
  - The encoder re-encodes each group under every older CANON.
- *Attribution passes, by position only.* Every refusal carries the group's member count n. Because encoders preserve order, the harness could always tell which positions were refused (0 unattributable cases). The reader cannot name the refused members' digests: they are inside the refused group (S-O7 row below).

**P4 fails for a GROUP-level column (sec 9's compact path).**
- *COLUMN:* 20 of 40 values change identity between the VEXT path (G3 writer, or `iso`) and the GROUP-column path (G4+ default writer). The leaf identity, SHA-256(0x00 ‖ X_j) (sec 5.1 [source]), does not cover a future column's contribution, and sec 5.1 says so. A signature over identities made on one path does not verify on the other.
- *MODE, SEEDS and IGN:* 0 of 40 differ. POW2 versus no POW2 and SEEDS form 3 versus form 0 leave every leaf unchanged, as DESIGN.md claims.
- *Group roots [INFO]* differ whenever the partition differs (2–3 distinct root lists per workload, default versus `iso`). That is S-O2: a signature over a root does not survive re-grouping.

**P3 fails only through P4.**
- `forward` changes no byte (0 of 14 cases), and refused groups are forwarded in place by their offset and length.
- After a re-encoding relay of G1..G7, the downstream G8 reader loses 0 values and changes 0.
- The identity tag fails in 4 cases: an `iso` (VEXT) stream re-encoded by a G4–G7 relay, whose writer moves the attribute into the GROUP column (6 values each).
- Position-bound per-unit tags verify for 124 of 252 units: a re-encoding relay breaks order binding (SG-4). This is INFO and is expected.

**P8 fails for the GROUP-column path only.**
- A G3 relay that forwards a subset of a group drops the unknown column (Rule 5.3: not the same group). The attribute is silently lost on 12 values per case, 24 in total.
- The VEXT path (`iso`) and the IGN children (VEXT and templates) lose nothing: all 24 losses among the 896 checked extensions are on the column path.
- This is the cost DESIGN.md weakness 9 states [source]; the harness confirms it, it does not discover it.

**P7 fails; part of it is NOT_PROVIDED.**
- *No capability list.* All 8 simulated generations produce one identical advertisement: the HELLO carries `eca.xf` labels only, no GROUP versions or modes. A session writer cannot tell what its peer reads.
  - The `newest` session policy is unsafe: G1 and G2 peers refuse 54 of 54 values.
  - The `conservative` policy (always write G1) is safe for all 8 peers. It meets the letter of "never sends a mode the reader did not advertise", not the intent: it can never use an element newer than G1.
- *Authenticated negotiation: NOT_PROVIDED.* The synthesis has no negotiation of its own. DESIGN.md sec 5.4(d) defers it to D-formal-33 [source], and draft.2 `AUTH` is handshake-only (RS-1: confirmed, not mitigated).

**P6r (added check) fails.**
- A G8 relay that re-encodes a G1 or G2 archive, changing no value, makes it unreadable to G1 and G2 readers (54 of 54 values, both writer policies): the relay writes its own newest GROUP version.
- The positive control fails too (18 values), because its relay also writes with its newest writer. This is a property of re-encoding relays without a downstream advertisement, not of synthesis alone. Draft.2 inline passes: it has no modes.

**P9 is NOT_PROVIDED [reasoned].**
- The synthesis has no descriptor interpreter. Sec 4.4 makes every future representation a new GROUP version, simulated here as version 900+k.
- The newest reader refuses all five catalog representations with `E_VERSION` and misreads none. The score of 0 of 5 follows from the design; it is not a measurement.

**What passes.**
- *P1:* 0 misread of 1,463 delivered values (2,037 refused) over 70 (stream, older reader) cases, both writer policies, every simulated generation.
- *P6:* 0 of 72 (writer, later-or-equal reader) cases fail.

These are exhaustive over the constructed cases. They are not rates.

### 1.2 The baseline and the control

**draft2-inline** passes everything except P7 (same reasons as synthesis: one advertisement, no capability list) and P9 (NOT_PROVIDED). Uncompressed per-value records give per-value refusal, stable identity, and survival of extensions through relays: draft.2 already has the forward-compatibility properties that the compact layer loses. It is 5,913 B for the G8 archive, against 2,252 B (synthesis default).

**control** is a per-value, self-describing JSON format, not compact (25,636 B). It exists to show that P1–P8 and a P9 score can be met together. It passes P1–P8 and scores 3 of 5 on P9:
- its interpreter (ops `mul2`, `add2`, `muli`, `max2`) decodes FR1–FR3 exactly;
- it refuses FR4 (block max) and FR5 (sqrt), which lie outside it, without misreading.

It buys P5 by leaving the choice between plain magnitudes and a mode free: a covert channel of about one bit per value. The harness does not score that (sec 3).

### 1.3 The six disputed findings and the open questions, as far as this harness reaches

| Item | What the harness shows |
|---|---|
| review 1 R5, refusal scope (row 6) | The substance stands: refusal is per group, and with the default writer it reaches 1,180 independent values (P2). The dispute was strict `decode()` versus `decode_report()`. The harness uses the salvaging reader (`walk(salvage=True)`) and still finds it. Mitigation exists only as an encoder SHOULD (`iso`). Under D24 that is confirmed, not mitigated |
| review 2 R5, GREASE and group-level children (row 7) | The harness uses that mechanism for a future column. It shows the costs, P4 (identity excludes it) and P8 (lost on subset relays); it does not test the second-encoding channel |
| review 1 R1 (row 5), R3 (row 4); review 2 R2 (row 3) | Not measured. Reference annotations are outside the rich value (S-O8). Reader divergence and shift width are not forward-compatibility properties. P4 does show that SEEDS form changes leave leaves unchanged |
| review 1 R4, review 2 R4 (fixed by sec 4.4) | The fix trades P5a (pass) for P5b and P2 (fail), and costs a CANON per version for every reader (3 at G8 here) |
| S-O3, S-O6 | Each is a GROUP version under sec 4.4, so each reproduces the P5b and P2 failures for the groups that carry it |
| S-O2 | Root lists change with the partition (P4, INFO). Leaf identities survive (except COLUMN) |
| S-O7 | A refusal report gives n, not the refused members' digests, so a coordinator can count the refused values but not name them. Dependent operations themselves are not measured: no workload has lineage (sec 3, item 2) |
| S-O1, S-O4, S-O5, S-O8 | Not measured here |

**A direction, not tested [reasoned].** Along a linear chain of generations, P5b could hold if minimal labelling were normative and every reader enforced it (a group whose body is canonical under an older version is `E_NONCANONICAL` at every reader). P2 would also need isolation to be a MUST. Neither survives two independent extensions (two vendors' modes). A canonical rule can be independent of the reader's mode set only if it refers to elements the bytes actually use.

## 2. What is tested

### 2.1 The generations (`model.py`)

The generations form a chain: G(k+1) knows everything Gk knows, plus one element.

| Generation | Element | Class of the values that carry it |
|---|---|---|
| G2 | MODE: a new magnitude mode | E |
| G3 | SEEDS: a new seed form | E |
| G4 | COLUMN: a per-member attribute, safe-to-ignore and copy-safe (record type `COL_T`) | N |
| G5 | IGN: a safe-to-ignore, not-copy-safe child at value and BOUND level (`IGN_T`) | N |
| G6 | CRIT: a must-understand child (key `x_crit`) | D |
| G7 | ETYPE: etype `f8e4m3` | D |
| G8 | KIND: bound kind `abs.ulp` | D |

**Classes.** What a value depends on comes from its content (`model.elements`, `model.expectation`), never from an adapter's report:
- E: an encoding element may be used for it, so a reader lacking it may refuse it;
- N: it carries a non-critical extension, so it must be delivered;
- D: it carries a critical element, so a reader lacking it must refuse it;
- I: it depends on nothing new.

**Workloads.** Every workload interleaves blocks of E, N or D values with blocks of I values. `archive(g)` is everything a Gg writer can express.

### 2.2 The properties (`props.py`)

| Id | Check |
|---|---|
| P1 | Every value an older reader delivers equals the source on everything that reader must understand. Unknown non-critical extensions are compared under P8 |
| P2 | Every must-deliver value is delivered exactly, for every (writer, older reader) pair; every refusal carries a count |
| P3 | `forward` is byte-identical. After `reencode` relays of G1..G7, a G8 reader gets every value exactly, and an identity tag (HMAC over the identity list) still verifies. Units forwarded verbatim keep their content tags. Position-bound tags are INFO |
| P4 | A value's identity is the same under every writer generation and policy, and equals `identity_of(value)` when the adapter provides it. Group roots are INFO |
| P5 | P5a: newer readers accept older writers' bytes. P5b: bytes that need nothing an older reader lacks get the same verdict from it as from the writer's generation. P5c: single-bit flips of older archives that the older reader accepts in full must be accepted alike by G8 |
| P6 | Every reader at or after the writer's generation decodes every archive exactly |
| P6r | (Added, not in the task's list.) A G8 re-encoding relay leaves an archive readable by its writer's generation |
| P7 | Advertisements distinguish capability sets. Some session policy is safe for every peer and writes no more than the peer's own generation would. The handshake detects a downgrade (responder's advertisement replaced by an older one) and tampering |
| P8 | Non-critical extensions arrive intact at a G8 reader after `reencode` and `subset` relays that lack them |
| P9 | Over the catalog `model.FUTURE_REPS` (FR1–FR5), the newest reader decodes exactly or refuses, never misreads. The score counts exact decodes that are also more compact than the newest writer without that representation. A claimed representation that is not decoded is FAIL |

**Statuses.**
- PASS holds on every constructed case. FAIL is a counterexample.
- NOT_PROVIDED means the candidate has no mechanism, so the property is not satisfied.
- A property holds for a FORMAT only if it holds for every conforming writer policy the adapter lists. The best policy is reported separately.

### 2.3 Authentication stand-ins

HMAC-SHA256 under an endpoint key that relays do not hold. It stands in for what a D-formal-33 profile would give; it is not an admitted profile, and it models no replay protection or key schedule.

The identities themselves (leaf hashes, roots, digests) are unkeyed. They detect accidental corruption, and let a party holding an authenticated copy check content. They do not stop an intermediary that rewrites content and recomputes them.

## 3. What this harness does not measure (read before relying on a PASS)

1. **Parallel extensions.** Generations form a chain. Two independent extensions (two vendors adding different modes, with neither reader knowing the other's) are not modelled. Minimal-version labelling, which would rescue P5b on a chain, fails there [reasoned].
2. **Lineage dependants.** D-formal-28 refinement 2 concerns dependent operations. No workload has `INPUTS` or sibling links, so "a value citing a refused value must not commit" is never exercised, for any adapter. P2 measures which values are refused, not what depends on them.
3. **Simulated generations.**
   - For synthesis, only G1 (v240) and G2 (v1, POW2) are the codec as built.
   - G3 (SEEDS form 3 as GROUP v2), G4 (a GROUP-level column with a root binding) and G6 (a G6 reader that retains the new must-understand type) are this harness's simulations of DESIGN.md sec 4.4 and sec 9. Verdicts that depend on them are P1 and P6 (their G3, G4 and G6 cases), P2 (SEEDS, CRIT), P3, P4 and P8 (COLUMN), and P5 (SEEDS); another realisation could differ.
   - G1 = v240 is a modelling shift: the proposal's first version is v1 with POW2. The mechanism under test (a new mode is a new version) is the same.
4. **Bytes.** Writer-produced bytes drive P1, P2, P4 and P6. Adversarial bytes enter only through P5c's random single-bit flips. Synthesis rejects nearly all of them at its root or framing: only 18 of 1,200 were accepted in full by the older reader, so P5c's 0 violations bound the violation rate only weakly (one-sided 95 % bound 0.153, Clopper-Pearson, for that flip distribution on these streams). Where the 18 landed [computed] (`results.json`: P5, metrics, P5c, `accepted_where`):
   - 10 are in the HELLO record (nonce, and the offer's `min`), and the values are unchanged.
   - 8 are inside the simulated G4 column record of the G6 archive (default writer). Its root binding fails, and the simulated reader then ignores the column, reporting it only as a reader note. The values arrive without their non-critical attribute.
   - DESIGN.md sec 9 makes the binding a MUST, but does not say what a reader does when it fails [source]. Ignoring the column is this simulation's choice. The alternative, refusing the group, costs P2. Either way it is an open question for sec 9.
   - INFO, integrity rather than forward compatibility: of the flips accepted in full, the values differ from the source for 8 of 18 on synthesis (all in the column record above), 380 of 397 on draft.2 inline, and 239 of 259 on the control. Draft.2 and the control carry no per-value integrity check unless a value has a `DIGEST`. Like the synthesis root, such a check is unkeyed: it detects accidental corruption only.
5. **Encoding uniqueness.** The harness does not score encoding uniqueness or covert channels. P5 and "one canonical encoding" pull against each other; the control passes P5 by leaving the mode choice free. A candidate can look good here by giving up canonicality.
6. **Error codes.** Only accept or refuse and the values are compared. Rule 5.3 for relays that change a value is not tested.
7. **Scale.** Workloads are small: 40 values per element and 54–90 per archive, in blocks of 3–5. Byte counts are INFO, not economy evidence. Times are vehicle costs.
8. **P9 catalog.** The catalog is the harness author's choice of "plausible" future representations, and it drives any score. The control's interpreter rounds with the same method as the catalog's definitions, so its 3 of 5 says nothing beyond the control. The interpreter's cost and attack surface (D-formal-40) are not measured.
9. **P7 and P6r.** P7 uses one value set and two attacker behaviours. P6r depends on the relay's writer policy.
10. **Independence.** The harness does not use the candidate's self-tests or self-reports, and value dependence is derived from content. It is not independent of its author: the same model family wrote the harness, all adapters, the mutants and the synthesis codec. Shared assumptions (for instance, how sec 9's future column would be realised) are a common cause. The mutants show the checks can fail for the seeded defect classes. They do not show that every defect of a class is caught.

## 4. Writing an adapter

Implement `api.Adapter` in `adapters/<name>.py`, set `ADAPTER`, and add the name to `adapters/__init__.py`. The methods are listed below; the rules at the top of `api.py` are binding, in particular: implement the candidate as specified, return None where it has no mechanism, list every conforming writer policy, and report refusal counts.

| Method | Purpose |
|---|---|
| `encode(values, gen, policy)` | a generation-`gen` writer |
| `decode(stream, gen) -> Outcome` | a salvaging generation-`gen` reader: values with identities, refusals with counts |
| `relay(stream, gen, op, pred)` | op is `forward`, `reencode` or `subset` |
| `units(stream)` | forwarding units, for record tags |
| `advertise(gen)`, `session_encode(...)`, `handshake(...)` | P7; may return None |
| `encode_future(values, rep)`, `p9_claims(rep)` | P9 |
| `identity_of(value)`, `unit_identities(...)`, `diagnose(...)` | optional diagnostics |

## 5. Harness power: mutants of the positive control [computed]

Each mutant breaks one property of the control. Every one fails its target; collateral failures are listed in `results.json`. P6r fails for the control itself, and therefore for every mutant.

| Mutant | Defect | Target | Detected |
|---|---|---|---|
| M1 | skips unknown critical extensions and unknown etypes and kinds | P1 | yes (also P3, P9) |
| M2 | stops the stream at the first refusal | P2 | yes |
| M3 | relay drops what it cannot decode | P3 | yes |
| M4 | identity = hash of the encoded unit | P4 | yes |
| M5 | rejects plain magnitudes where a known mode would be shorter (the first synthesis draft's rule) | P5 | yes (also P6) |
| M5b | every unit carries its writer's generation, and readers refuse newer ones (the GROUP-version gate in another design) | P5 | yes (also P2) |
| M6 | G5+ readers drop the G2 mode | P6 | yes (also P2, P3, P5, P7) |
| M7 | session writer ignores the advertisement; handshake does not bind capabilities | P7 | yes |
| M8 | re-encoding relay strips unknown non-critical children | P8 | yes (also P3) |
| M9 | newest reader has no interpreter but claims one | P9 | yes |

**Known blind spots.**
- M4 passes P3: the control's relays re-emit identical units, so identity over bytes survives them.
- P5c accepted 259–397 of 600 flips in full for the JSON control and for draft.2, so it has power there; it has almost none on synthesis (sec 3, item 4).

## 6. Files

| File | Holds |
|---|---|
| `api.py` | `Adapter`, `Item`, `Outcome`, `align`; the rules for adapter authors |
| `model.py` | generations, elements, workloads, `elements`/`expectation`, comparison (`core`, `same`), HMAC stand-ins, `upper95`, the P9 catalog, the temporary registry extension for G7 and G8 |
| `props.py` | P1–P9 and P6r |
| `run.py` | runner, mutant matrix, exit status, `--json` |
| `adapters/synthesis.py` | the candidate, with simulations of later generations and the `default` and `iso` writer policies |
| `adapters/draft2.py` | draft.2 inline baseline |
| `adapters/control.py`, `adapters/mutants.py` | positive control, and its mutants |
| `results.json` | the run reported in sec 1 and sec 5 |
