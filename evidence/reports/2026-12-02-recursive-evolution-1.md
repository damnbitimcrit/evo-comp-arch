# Recursive evolution: report 1 (first milestone)

- **Date:** 2026-12-02 · **Workstream:** `recursive-evolution` · **Branch:** `ws/recursive-evolution`
- **Design doc:** The live artifact was inaccessible. This report uses the Markdown and PDF exports. The Markdown is byte-identical to the copy Formal pinned on 2026-11-30 (SHA-256 `796ddf21…`, PDF `80c35784…`), identified at bootstrap as **revision 63**; the revision number is unconfirmed.
- **Other branches read** (read-only worktrees): `ws/formal` @ `09f4922`, `ws/exp-framework` @ `59bee8c`, `ws/ref-impl` @ `19915b4`, `ws/prior-art` @ `1fd8b0c`, `ws/wp1` @ `289ffce`, `main` @ `efc5f2c`.
- **Environment:** Intel Xeon 2.30 GHz, 4 vCPU, 15 GiB RAM, 60 GB free disk; Python 3.13.18; OpenJDK 21; no KVM (not needed). TLA+ tools downloaded from the release URL Formal pinned; it now serves a different build (TLC 2026.12.01, SHA-256 `71c10e61…`), recorded in the measurement log. The workflow tool runs at most 2 agents at a time per workflow on 4 CPUs; several workflows ran in parallel.

## 1. What was built

Everything is in `architecture/governance/` (README there lists it all), plus proposals in `architecture/proposals/` and `architecture/limits-register/proposals/`.

| Deliverable | Where | Status |
|---|---|---|
| **Authority-layer model** (`eca.gov.authority` draft.1): Formal's lifecycle plus who may pass each gate, with safety, anti-freeze and recovery properties, seven mutants | `authority-model.md`, `models/` | Two blind encodings (Python, TLA+) and a reviewer's third agree on identical state and edge sets. **Two adversarial reviews: it proves less than claimed** (§2). Draft.2 planned |
| **Self-approval graph** of the session structure, with three proposals | `graphs/self-approval.md`, `graphs/` | Done |
| **Trust revision**: re-verify set over provenance and a Bayesian update; the project's real ledger | `trust/` | Done |
| **Simulator design**, six preregistered hypotheses | `sim/DESIGN.md` | Design only (the milestone asked for the design) |
| **Gödel II and Löb** for ECA (audit B10) | `notes/godel-lob.md` | Done, source-checked |
| **Partial adoption** as a failure mode (owner's request) | `notes/partial-adoption.md`, `models/partial_adoption.py` | Done |
| **Lifecycle correction for `main`** (owner's request) | `lifecycle-correction/` | Draft 1 applied as `a81963a`, independently reviewed, draft 2 applied as `efc5f2c` |
| **P3 investigation**: signing identities, owner-exclusive authorization; read-only | `signing/P3-investigation.md` | Done; no credential or key changed |
| **Governance prior art**: 81 precedents in 8 clusters, each source-checked; re-verification of Prior-art's 8 governance records | `prior-art/`, `architecture/proposals/2026-12-02-recursive-evolution-prior-art-f13f14-reverification.md` | Done |
| **Research-log curation** | `notes/2026-12-02-synthesis-1.md`, `notes/reader-reports-2026-12-02/`, `evidence/research-log/recursive-evolution.md` | Synthesis 1 done |

Commands: each file's header or README gives them. The main ones:

```bash
python3 -I architecture/governance/graphs/selfapproval.py architecture/governance/graphs/sessions.json
```

```bash
python3 -I architecture/governance/models/partial_adoption.py --tlc <path to tla2tools.jar>
```

```bash
python3 -I architecture/governance/lifecycle-correction/check_lifecycle_section.py ARCHITECTURE.md --expect-sha256 0e8a817a34533c28d3f3a6f1be10c72b87149cc5df392238d412cd6b14a86c49
```

## 2. Results

Measurements: `evidence/measurement-log/recursive-evolution.jsonl`, 18 records, all computed or observed, validated against exp-framework's schema v1 (0 errors). Highlights:

- **Q1. The busiest layer is the top one.** 43 of 66 real Generation 1 and 2 proposals change verification and governance rules, which only the owner approves [computed over readers' labels]. Precedents that changed their top without freezing it are circular with an outside check (IETF, TUF, DNSSEC); purely circular ones failed (Nomic, Compound, Maker); ECA today is purely external, so every upper change waits on the owner (`graphs/authority-structures.out`).
- **Q1. Partial adoption breaks verified changes.** Of 64 ways to adopt part of Formal's checked lifecycle correction, 16 break an invariant the whole keeps; `main` had adopted one of them. Rule 7 ("the version adopted is the version verified") now on `main` has near-verbatim precedent in SLSA v1.2, *Clinton v. City of New York*, Gerrit and GitHub.
- **Q2. No judgment between sessions is independent evidence.** 10 of 11 real judgments have a cycle in which the judged party can shape its judge; the designed independent verifier has never verified the proposer and imports the proposer's types. Correlated judges cannot calibrate each other without outside ground truth (limits proposal RE-1), which is why the seeded-defect campaign (P1) is the route.
- **Q3. Re-verify sets exist and nobody tracks them.** 16 of 16 passing approvals in the real ledger fall in some re-verify set; at least three are unprocessed (ref-impl's codec; the lineage-based independence assertions; six first-pass reviews).
- **Q2/Q3 on this session's own work.** Independent reviewers found defects in three of this session's artifacts after they were written, and in one after it was adopted on `main`. Twice the defect was declared independence, the error this workstream reports in others. Each was recorded as confirmed and not mitigated (D24) and fixed or scheduled.

## 3. Where the doc is wrong or incomplete

Proposed edits E1–E6 in `architecture/proposals/2026-12-02-recursive-evolution-doc-edits.md`: split "Who may change what" into verification and governance and name who changes the table (E1); say what protects principle 12 (E2); state Gödel II and Löb precisely, with their scope (E3); correct the Nomic and Tezos sentence (E4); rollback past a revoked version (E5); record the owner's load in open decision 14 (E6). The lifecycle on `main` is now corrected (`efc5f2c`); the doc's own diagram (PDF p. 13) still lacks rollback. Changes to Formal's contracts are in `architecture/proposals/2026-12-02-recursive-evolution-to-formal.md` (8 items).

## 4. Pending project decisions

| # | Decision | Recommendation |
|---|---|---|
| RE-1 | [An access-control item; details are kept in the project's private repository.] | Owner decision |
| RE-2 | Share the live doc with this session, or confirm the export is the current revision | Share it, or confirm "revision 63 is current" |
| RE-3 | Run the cross-session seeded-defect campaign (P1) | Yes, as a pilot of about 80 seeded defects, with the lead's coordination; seeds written by this session and, if possible, by a person or another model family; never anywhere they could be adopted |
| RE-4 | P3 stage 1: owner-held signing of decision statements | Yes. Start stage 0 now (provenance labels on the register; a read-only verifier); stage 1 when convenient |
| RE-5 | Entrench principle 12, or keep it protected by the owner's judgment | Keep it owner-protected for now, with floors set from above (`who-may-change-what.md` R5); revisit after model draft.2 |
| RE-6 | `who-may-change-what.md`: rules R1–R8 and the 19 answers to the questions wp1 and Formal passed here | Review; adopt R1–R4 first (proposing carries no authority; direction decides the approver; a judge's inputs are part of the judge; approve and install content) |
| RE-7 | Where the simulator lives | `architecture/governance/sim/`, as a research tool with no access to the repository's contracts |
| RE-8 | Formal's open F-D3 | "Proposed" for unverified drafts |

## 5. Next

1. **Authority model draft.2** per `models/REVIEW.md`: derived independence with correlated blind spots, declared versus true relaxation, discovery with an actor and false alarms, revision that follows adoption authority, a versioned meta layer.
2. **Build the simulator** and run its preregistered hypotheses H1–H6, with the analytic and mutant self-checks in its design.
3. **P1 pilot** if approved (RE-3); **P3 stage 0** verifier.
4. Independent check of the lifecycle draft-2 fixes (they are on `main`, checked so far only by this session).
5. Synthesis 2 of all research logs.
