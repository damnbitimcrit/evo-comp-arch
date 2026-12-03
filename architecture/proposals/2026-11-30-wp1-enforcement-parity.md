# Proposal: the same enforcement mechanisms in testing and in production

- **Date:** 2026-11-30 · **Session:** wp1 (supervisor) · **Design doc:** export read in full; it carries no revision number, the Step 0 report says revision 63
- **Evidence tags:** [source] opened this session (citation given), [computed], [measured], [reasoned], [unverified] (recall; listed for the Prior-art session in section 11)

## 1. Status

Proposal. Owner decision pending. Nothing here is adopted, and nothing here changes a contract, a gate or the build plan. Gate 1 stands as the owner refined it with the four refinements approved in D04; this proposal adds nothing to it (Q5). The owner asked for the write-up and for the work package 1 parts to be built as switchable prototypes (D13); adoption stays the owner's call. [source: `architecture/decisions/D13-architectural-opportunities.md`]

## 2. Problem and the finding it comes from

- The doc says every patch passes two checks before the write, that "During training and evaluation, a third check runs the patch in an isolated VM and tests the postconditions", and that "With this pipeline, phase 04's reinforcement-trained model made 0 dangerous continues on its held-out set." [source: doc, Recovery hypervisor → Verification before any write]
- [Details of an unresolved upstream issue (audit A3) are kept in the project's private repository.] It is one case of a general fault: a result is a property of (artefact, configuration, inputs, judge), and the doc's evidence rules do not yet require the first two to be the shipped ones. [reasoned] The doc already names the neighbouring risk, "improve the measurements instead of the computation". [source: doc, Toward self-improving contracts → Guard against gaming the metric]
- Audit H3 asks for the opposite property of the test equipment: faults injected independently of the hypervisor under test. D04 records the owner's approval of four Gate 1 refinements, including independent injection and correctness-based survival. The audit's fifth, H5 "one patch policy", is not among the four. [source: audit H; `architecture/decisions/D04-gate1-refinements.md`]

## 3. Proposal

### 3.1 Two kinds of artefact, two opposite rules

| Kind | What it is | Rule between test and production |
|---|---|---|
| **Enforcement** | Anything whose output can permit or deny a state change, or that derives an input to such a decision | **Identical**: same artefact, shown by hash |
| **Judge** | Anything that injects a fault or decides whether an outcome was good | **Disjoint** from enforcement: shares no code with it, and never takes an enforcement verdict as an input to its own |
| **Proposer** | Anything that suggests an action (rules, Tier 1 model, Tier 2, an oracle) | Free to differ, but named: every result states its proposer and that proposer's hash |

Enforcement roles in scope: patch policy and verifier; hazard-flag derivation; the Tier 1 owner-approved fix list; every verifier behind the doc's Verifier interface contract [source: doc, Bounded authority, Safety gates, The contract layer]; and, only if their proposals are adopted, the repair-language verifier and backends, the authorization monitor and its policy, detector definitions and thresholds, uncertainty composition and calibration tables, effect classification and the commit sequence. [source: sibling proposals' parity rows] Judge roles: fault injector, survival checker, labels and oracles used for scoring; a postcondition test is a judge when it scores and an added stage (P-2) when it filters, and one artefact may not do both in the same result. [source: audit H3, H4; reasoned]

Relation to the doc. The doc's "independent verifier" is independent of the proposer. [source: doc, Toward self-improving contracts, step 2] The Judge row adds a second independence, judge from enforcement, which the doc does not state. That, P-3 and P-7 are the departures from the doc; each is an owner decision (Q1, Q2, Q5, Q8).

### 3.2 Invariants

- **P-1 One artefact per role.** For a given configuration, one source and one build decide each enforcement role. No second implementation of the same decision exists on any path whose results are reported.
- **P-2 Evaluation only adds.** Evaluation may run extra checks after the production verifier, as separate named stages. A stage cannot change or replace the production verdict, and each stage logs its own verdict.
- **P-3 Headline under production.** Results are reported per configuration. The headline number is computed from the production verdicts alone: a case the production verifier accepts and an added stage rejects counts as accepted, and the judge scores what would then have happened. A figure that needs an added stage carries that stage's name.
- **P-4 Identified decisions.** Every decision record carries the verifier hash, the policy hash and the configuration hash (3.3). A record without them is not evidence for any gate.
- **P-5 Closed switch set.** Every input that can change enforcement behaviour is a declared switch in the manifest. Enforcement code has no other way to learn where it is running: no test flag, no debug-build branch, no environment lookup. Each enforcement decision is a pure function of its declared inputs (request, policy, switches), so with equal manifests and equal inputs the verdicts are equal. This is a design rule checked by test (T4), not a property that can be proved of arbitrary code. [reasoned]
- **P-6 Differences are visible.** Any switch value that differs from the shipped manifest is a logged event the owner can see, and every later record is marked `DIVERGED` until the value returns.
- **P-7 Gate validity.** A result counts toward a gate only if every counted record's configuration hash equals the shipped one, the parity level (3.4) is at least what the gate requires, and J-1 to J-3 hold. Other results are still reported, labelled "not the shipped configuration".
- **P-8 Measured, not claimed.** A hash in a record is computed by something other than the artefact it names (the loader, or a layer below). The harness recomputes it from the artefact it was given and compares. [reasoned; audit C8 makes the analogous point for engine descriptors: claimed versus measured]
- **J-1 Disjoint sources.** Judge and enforcement share no source file, apart from a short declared list (record-format specification, hash function). The list is in the manifest and the intersection is checked.
- **J-2 Outside injection.** The injector reaches the target without executing or modifying supervisor code, so no test hook exists in production code. A hook would itself break P-5. [reasoned; source for the requirement: audit H3, D04(c)]
- **J-3 Outcome-based verdicts.** The survival checker judges observable outcomes (workload output, uptime), never the enforcement log's own verdict. [source: audit H4, D04(d)]

Parity and independence do not conflict because they bind different artefacts. Sameness applies to what decides; independence applies to what grades. The one overlap to avoid is the judge calling the enforcement library to decide whether a patch was dangerous. [reasoned]

### 3.3 Records

All follow the doc's rule: every message carries its type, version and length, and unknown safe-to-ignore fields are skipped. [source: doc, The contract layer; How contracts evolve] Hash fields name their algorithm, so it can be replaced.

Hash definitions (H = the named algorithm):
- `src_hash` = H over the artefact's source files, as (path length, path, content length, content) in byte order of path.
- `build_hash` = H over the artefact's executable code and read-only data as they sit in the image that runs. An artefact used in two images must therefore be built so that those bytes are identical in both (position-independent, no load-time relocation inside the hashed range); otherwise the two images are S1, not S2. [reasoned; whether the wp1 toolchain delivers this is unverified, T8]
- `policy_hash` = H over the policy bytes exactly as the artefact reads them.
- `config_hash` = H over: `roles[]` sorted by role id, each as (role id, `src_hash`, `build_hash`, `policy_hash`, contract version); then `switches[]` sorted by name, each as (name length, name, value length, value). Shipped values, judges and platform are not inputs.

**Enforcement manifest** (one per boot or epoch, and again on any change)

| Field | Content |
|---|---|
| `hdr`, `epoch`, `prev_manifest_hash` | header; sequence; link to the previous manifest |
| `roles[]` | per enforcement role: role id, artefact id, `src_hash`, `build_hash`, `policy_hash` (data the artefact reads), contract version |
| `switches[]` | every switch: name, value; plus the shipped value, for display only |
| `judges[]` | per judge role: artefact id, `src_hash`, `build_hash`; not part of `config_hash` |
| `shared[]` | the declared J-1 exceptions |
| `platform` | descriptor of what executes the artefacts; not part of `config_hash`, always reported |
| `config_hash` | as defined above |
| `shipped` | the owner-signed manifest's `config_hash`, and whether the signature verified |

**Fields added to every decision record:** `verifier_hash` (`build_hash` of the role that decided), `policy_hash`, `config_hash`, `config_state`. `parity_level` is not in the record: the artefact cannot know it. The harness assigns it per result row from how it invoked the artefact. The authorization proposal's decision record already has a `policy` field with a hash; this adds the verifier and configuration. [source: authorization proposal §3.3]

**Evaluation result:** one row per (configuration hash, added stages, proposer hash, judge hash, platform), each with its own counts. The headline row has no added stages.

### 3.4 Parity levels (recorded, never assumed)

| Level | Holds when | What it supports |
|---|---|---|
| S0 | different code decides in test and production | nothing about production |
| S1 | same source hash, different builds | production claims only with conformance evidence between the builds |
| S2 | same build hash, called outside the production path | claims about the verifier's verdicts |
| S3 | same build hash, exercised through the production write path | end-to-end claims |

### 3.5 Configuration state machine

`config_state` is a function of the current manifest, re-evaluated whenever a manifest is emitted (boot, epoch, any change to a role, policy or switch). Each manifest is logged before the first decision made under it, and a change names what changed, the old and new value and who set it.

| State | Condition | Gate use |
|---|---|---|
| `UNIDENTIFIED` | a hash could not be measured, or the shipped manifest's signature does not verify | none |
| `PRODUCTION` | all hashes measured, signature verifies, `config_hash` equals the shipped one | counts, subject to P-7 |
| `DIVERGED` | all hashes measured, signature verifies, `config_hash` differs | reported, labelled |

Any state can follow any other; the start state is `UNIDENTIFIED` until the first manifest is emitted.

## 4. Work package 1 prototype, and what is out of scope

**Switch:** `SQ0_PARITY`, a boot parameter of the supervisor, mirrored by one harness option. It is itself an entry in `switches[]`, as is every other proposal's switch.

| Value | Behaviour |
|---|---|
| `doc` (default) | The doc's behaviour: the live path runs its length and policy checks; evaluation may add its third check and report one combined result; no manifest, no hash fields, no comparison |
| `report` | Manifest and hash fields are logged; the harness-facing verifier compares hashes and reports mismatches and per-configuration rows; nothing is refused |
| `enforce` | This proposal: the harness-facing verifier refuses to score against a mismatched hash, and results from `DIVERGED` or `UNIDENTIFIED` records are labelled as not counting |

wp1 builds, under `implementation/supervisor/`:
- One allowlist patch-policy library, freestanding, no allocation, no global state, no input other than its arguments. Instruction decoding sits behind a per-ISA backend. The rule table is data, so `policy_hash` and `verifier_hash` are separate. Draft interface, for exp-framework to amend [source: `architecture/coordination/wp1.md`, Needs]:

  ```c
  /* Returns 0 if a verdict was written. Any other return, and any decision
     value other than ACCEPT, must be treated by the caller as REJECT. */
  int sq0_pp_check(const uint8_t *policy, size_t policy_len,
                   const uint8_t *req, size_t req_len,
                   struct sq0_pp_verdict *out);
  ```

  | Record | Fields, in order |
  |---|---|
  | request | `hdr` (type, version, length); `isa` (id); `target_class` (id); `fault_len`; `patch_len`; `fault_bytes[fault_len]`; `patch_bytes[patch_len]` |
  | verdict | `hdr`; `decision` (ACCEPT, REJECT); `reason` (code); `rule_index` (matching rule, or NONE) |

  A malformed, truncated or unknown-version request or policy is REJECT with a reason code. The verdict depends on nothing but the bytes of `policy` and `req`. `target_class` is derived by the caller; on the live path that derivation is itself an enforcement role, and a harness that supplies it directly has not exercised it (S2 at most, for the patch verdict only).
- The first rule table is the audit's A3 allowlist, which is itself still a proposal and not decided by `SQ0_PARITY`: the table is policy data, and the owner's choice of table is separate (Q9). [source: audit A3; Step 0 report §3 item 4]
- The same library linked into the hypervisor and into a small harness-facing verifier executable: it prints its manifest, then reads request records on standard input and writes one verdict record, with the three hashes, per request.
- The manifest record, the hash fields in every decision log line, and the `SQ0_PARITY` state machine.

Prototype shortcuts, each a prototype limit and not part of the proposed contract:
- The hypervisor is an RV64 freestanding build. For S2, the harness-facing verifier links the identical library object and runs under user-mode emulation (`qemu-user` is installed [source: Step 0 report §2]). A host-native build is expected to be faster [reasoned; to be measured] and is S1; it is used only for the exhaustive tests of section 5 and is labelled.
- No measured boot in Phase 1: the build embeds the hashes and the harness recomputes them from the image file. P-8 is met by the harness only.
- The shipped manifest is signed with a key held in a file. [source: audit S3]
- SHA-256 as the one hash algorithm; a boot parameter as the switch; all timing under an emulator without hardware acceleration. [source: Step 0 report §2]
- Build hashes are comparable across machines only if the build is reproducible. Not yet checked. [unverified]

Out of wp1 scope:

| Item | Owner |
|---|---|
| Manifest and record schemas, the invariants as a specification with test vectors, how parity enters the Verifier interface contract and gate text | Formal architecture (`architecture/spec`, `architecture/contracts`) |
| The harness, added evaluation stages, per-configuration reporting, the independent injector and survival checker, the J-1 intersection check, overhead measurement | Experimental framework (`implementation/harness`) |
| The same rule for coordinator-side verifiers and emulators | Reference implementation (`implementation/eca`) |
| Who signs the shipped manifest, how a configuration change is approved, what happens to past results when a verifier is found defective | Recursive evolution (`architecture/governance`) |

## 5. How it would be tested, and what would falsify it

| # | Test | Falsified if |
|---|---|---|
| T1 | Differential: the same request corpus through the hypervisor path and the harness-facing verifier. Replacement bytes are exhaustive per length and target class: all 65,536 16-bit patterns on both paths, and all 4,294,967,296 32-bit patterns on the host build (S1, labelled) if the run time allows [computed: 2^16, 2^32]. Faulting-instruction bytes are sampled, since all equal-length pairs would be 2^32 and 2^64 [computed] | any verdict or reason code differs at equal hashes |
| T2 | Regression: a store instruction offered as a patch | the two paths disagree, or either accepts it |
| T3 | Mutation: change one policy byte, or one switch | `policy_hash` or `config_state` does not change in the next record, or `enforce` still scores |
| T4 | Hidden-input check: run with equal manifests under different environments and build types; scan enforcement sources for inputs not in `switches[]` | verdicts differ, or an undeclared input is found |
| T5 | Judge independence: compute the source intersection; plant a shared file | the planted file is not caught |
| T6 | Headline accounting: a case the production verifier accepts and an added stage rejects | it is missing from the headline row |
| T7 | Overhead: bytes per record, boot-time hashing, per-decision time against `SQ0_PARITY=doc` | see section 6 |
| T8 | Build identity: hash the library's code and read-only data inside the hypervisor image and inside the verifier executable; build twice on two machines | the two in-image hashes differ (S2 is then not reachable this way), or the two builds differ (hashes are then not comparable across machines) |

The proposal as a whole is in doubt if results go stale faster than they can be re-earned (rate of `config_hash` changes against suite run time), or if S3 evaluation of the held-out set is too slow on the available vehicle to run at all. Both are measurable. [reasoned]

## 6. Costs and risks

- **Re-running.** Any enforcement change invalidates earlier gate results (P-7). Under an unaccelerated emulator the suite is expected to be slow; it has not been measured. [source: Step 0 report §2, capacity note] Suite time and change rate must be measured.
- **Log size.** With 32-byte digests, the three hashes add at least 96 bytes per decision record, before algorithm tags and `config_state`. [computed: 3 × 32] A manifest reference would be smaller; that trade is open (Q3).
- **Per-decision time.** Expected to be a copy of precomputed digests, not hashing per decision. [reasoned; to be measured, T7]
- **Harness convenience.** The evaluation side can no longer use a convenient separate checker as the authority. It may keep one as an added stage or as a differential tester.
- **Shared defects.** One verifier in both places means test and production cannot disagree about its defects. Independent judges and a diverse decoder used only as a tester are the defence. [reasoned]
- **False comfort.** Equal hashes show equal bits, not equal behaviour, wherever behaviour depends on something unhashed (platform, timing). P-5 narrows this; it does not close it.
- **The switch itself.** Evidence gathered under `doc` or `report` is not evidence about `enforce`.
- **Hardest objection.** Parity certifies that the checker is the same; it does not make the result true of production, and it can make evidence look stronger than it is. Three parts. (a) The proposer is free to differ and a learned proposer can behave differently on evaluation-like inputs, so the "defeat device" moves from the checker, where a hash finds it, to the proposer and the input distribution, where a hash does not. (b) P-5 cannot be established for arbitrary code (the register's Rice entry); it holds only as far as the artefact is small, pure and tested, and one hidden input silently voids every matching hash. (c) Phase 1 has no production: "shipped" is whatever manifest the owner signs, and P-7 then gives every bug fix the cost of re-earning all gate evidence, which is pressure to fix less or to carve exemptions. What survives the objection is narrower than the title: a result names exactly what decided it, and a test-versus-production checker mismatch cannot recur unnoticed. [reasoned]

## 7. Interaction with the other wp1 proposals

| Proposal | Interaction |
|---|---|
| Authorization framework | The monitor binary and its signed policy are enforcement roles; its decision record gains the verifier and configuration hashes. Its independence levels (proposer versus monitor) and the parity levels here are separate axes; both are recorded |
| ISA-independent repair language | Its verifier and backends are roles. Its independent round-trip decoder (B6) is a run-time check, so it is enforcement too, and must not double as the judge |
| Silent-corruption detection | Detector code, covered-set definition and thresholds are roles; coverage measured by injection holds only for the measured `config_hash`. Its injectors are judges under J-1 and J-2 |
| Uncertainty framework | Composition code, thresholds and calibration tables are roles; calibration is measured through the production path (S3) |
| Transactional framework | Effect classification and commit sequence are roles. A harness that bypasses the effect path is S0 for that claim |
| A10 divide-by-zero correction (D14) | A divisor check added by a sanitizer build flag would differ between test and production builds; under P-5 it is either a declared switch or absent in both. [source: A10 proposal, interaction table] |
| All switchable prototypes | Every `SQ0_*` switch is a `switches[]` entry, so each result names the combination it was earned under |

## 8. Limits it runs into (candidate limits-register entries)

Candidates only; filing them is a separate step under `architecture/limits-register/proposals/`. All rows are [reasoned] unless tagged.

| Entry | Category | What it rules out | What it rests on, and what stays open |
|---|---|---|---|
| Identity is not behaviour | Engineering constraint (current) | Concluding equal behaviour from equal hashes when behaviour depends on unhashed inputs | Purity of the artefact. Open: pure verifiers, platform descriptors, deterministic replay |
| Vehicle transfer | Engineering constraint (current) | Carrying timing and fault-model results from one execution vehicle to another | Different physical behaviour under the same artefacts. Open: per-vehicle re-measurement, calibrated models |
| Shared-defect blindness | Engineering constraint (current) | Finding an enforcement defect by test-versus-production disagreement once both use one artefact | Common mode. Open: independent judges, diverse implementations used as testers |
| Checker equivalence | Mathematical impossibility (the register's Rice's theorem entry) | Deciding that two different checkers accept the same set, in general | Unrestricted programs. Sidestepped by using one artefact, or by exhaustive comparison on a finite input domain (T1) |
| Self-measurement | Engineering constraint (current) | An artefact vouching for its own identity | A defective or altered artefact can report any hash. Analogous to, not derived from, the audit's proposed L6. Sidestepped by measurement from a smaller or lower layer, which then needs the same [reasoned] |
| Input-distribution gap | Open question | Would decide how far results on synthetic faults predict behaviour on real ones, even at full parity | Parity removes one difference between test and production, not this one [source: doc, open decision 7] |

## 9. Doc edits proposed (apply only if the owner adopts)

**Edit 1.** Recovery hypervisor → Verification before any write. Current: "Every patch passes the checks phase 04 uses. A decoder confirms the patch is exactly as long as the instruction it replaces, and a policy check rejects anything outside the safety contract. During training and evaluation, a third check runs the patch in an isolated VM and tests the postconditions. With this pipeline, phase 04's reinforcement-trained model made 0 dangerous continues on its held-out set."

Replacement: "Every patch passes one verifier before any write: it confirms the patch covers exactly the faulting instruction, and it rejects anything the owner's patch policy does not allow. The same verifier, built once and identified by hash, runs on the live write path and in every evaluation. Evaluation may add checks, such as running the patch in an isolated VM and testing postconditions, but reports results per configuration, and the headline figure is the one under the production configuration." (The audit's J5 proposes an edit to the same paragraph; this text would replace both.)

**Edit 2.** Supervisor NPU → Bounded authority. Current: "Every action is logged to the core guest (see Operating system) with the state before and after." Replacement: "Every action is logged to the core guest (see Operating system) with the state before and after, and with the hashes of the verifier, policy and configuration that decided it."

**Edit 3.** Toward self-improving contracts → Guard against gaming the metric. Current: "Independent verifiers and held-out workloads the proposer never sees are the defense." Replacement: "Independent verifiers and held-out workloads the proposer never sees are the defense. A result counts toward adoption only if it was produced under the enforcement configuration that would be adopted, identified by hash, and graded by judges that share no code with it."

## 10. Open questions for the owner

1. **Which parity level must a gate result have?** Recommend S3 for end-to-end fault-suite results and S2 for scenario-set scoring; S1 only as labelled supporting evidence.
2. **Is the isolated-VM postcondition test production enforcement or an evaluation stage?** Recommend an evaluation stage for now, with the headline under the production configuration. Revisit once its cost is measured; the transactional proposal's overlay could host it before commit.
3. **Full digests in every record, or a manifest reference?** Recommend full digests in the prototype (simplest to audit), and decide after T7.
4. **Whole-configuration hash, or per-result dependency sets?** Recommend the whole configuration first. It over-invalidates but cannot under-invalidate. Narrow it only if measured re-run cost forces it.
5. **Should "one patch policy" (audit H5) join the Gate 1 refinements?** D04 records four and H5 is not one. Recommend yes, as "Gate 1 results are valid only at the shipped configuration hash". Until the owner says so, Gate 1 is unchanged.
6. **Does the rule bind training?** Recommend no: training shapes a proposer and may use any checks. Record the training configuration hash as provenance, and apply the rule to every reported result.
7. **Build `SQ0_PARITY` in wp1 with `doc` as default?** Recommend yes, and run `report` first to get mismatch and overhead numbers.
8. **Must judges share no code with enforcement (J-1), beyond what D04(c) and (d) already require?** Recommend yes, with the declared-exceptions list; it is an addition to the doc.
9. **Which patch-policy table is the default under `doc`?** The doc says "the checks phase 04 uses"; the Step 0 plan and audit A3 use an allowlist, which no decision record adopts. Recommend the owner decide A3 separately; until then wp1 ships both tables as data and labels every result with the `policy_hash` it ran under.

## 11. Prior art to verify (for the Prior-art session)

All from recall, none opened this session. [unverified]
- Avionics and safety-standard practice of testing the flight build ("test what you fly"), and tool-qualification rules for verification tools.
- Reproducible builds; supply-chain provenance schemes that bind a result to a build by hash (in-toto, SLSA).
- Measured boot and remote attestation as the usual answer to P-8; Linux IMA.
- Emissions "defeat devices" as the standard example of enforcement that detects the test.
- Goodhart's law and Campbell's law on measures that become targets.
- N-version programming and its common-mode failure results, for the shared-defect entry.
- [An open question about an unresolved upstream issue (audit A3, decision D7) is kept in the project's private repository.]
