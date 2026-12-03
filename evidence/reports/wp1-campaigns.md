# wp1 campaign register (append-only)

Every campaign wp1 has run, however it ended, including failed, stopped and superseded ones and negative results (D-wp1-37 item 6). Entries are only added or given a later status line; nothing is removed or rewritten.

A campaign is one orchestrated run (its script is in `evidence/reports/wp1-agent-results/workflow-scripts/`, its agents' final reports in `evidence/reports/wp1-agent-results/<run>.jsonl`), or one experiment inside a run where that is what matters.

**Assurance level of everything below.** Every campaign was planned by the wp1 session and carried out, checked and summarized by agents of one model family (Anthropic) on one host. None was pre-registered, none ran against hidden tests, none was reproduced on a clean machine by an outsider, and none was audited by another model family or a human. "Checked" below means checked by a second agent of the same family (D-wp1-36).

## Campaigns, 2026-11-30 to 2026-12-02

| # | Run | What it set out to do | How it ended | What it found against the work, or negative results |
|---|---|---|---|---|
| C1 | `wf_3b9ee053-a57` first milestone | trit5; Xvisor with an unmodified Linux on RISC-V H; partial x86 baseline of llm.asm Phase 04 | completed; each build re-run by a second same-family agent | [Details of unresolved upstream issues are kept in the project's private repository.] |
| C2 | `wf_09efc3cb-385` seven proposals | write and review the six opportunities and the A10 correction | completed | the reviews found real defects in every proposal (wrong lattice orderings, a math error, self-declared identities, non-verbatim quotes) |
| C3 | `wf_5d0a5e37-fe9` effect commitment | proposal and two reviews | completed | the output-commit invariant proved narrower than claimed: it covers mediated state changes, not information leaks |
| C4 | `wf_b4dc2914-524` revisits | guest-trust panel; consolidation of two proposals | completed; the consolidation reviewer returned "not ok" | "lock held" cannot be derived without guest data; the consolidated effect file grew instead of shrinking; missing state-machine exits remained |
| C5 | `wf_20cb1234-9d7` report 1 | report, reconciliation, limits, research log, check | completed | the checker moved "reproduce PASS for `extable`" from superseded back to open and corrected the counts; four defects had been filed as "resolved" when only confirmed, which the owner rejected (D24) |
| C6 | `wf_96bd1134-5e8` fault path | mapping, design, core, crash module, integration, two verifications | **failed**: the integration agent and both verifiers were refused by a model usage limit | the design and the core were done; nothing was verified |
| C7 | `wf_ab078061-bd3` owner follow-ups | D23 probe, a private follow-up, two proposals, reconciliation revision | three checks **failed** on the same usage limit; re-run in C11 | **negative result (D23):** [details of an unresolved upstream issue are kept in the project's private repository]. The first containment proposal did not survive its review |
| C8 | `wf_711226c5-daf` unification v1 | explore five capabilities | **stopped and superseded** by C10 after new owner guidance (D-wp1-28, D-wp1-29) | none; its lanes were cut off unfinished |
| C9 | `wf_f3ac66e5-445` Computational Accumulation | single-owner proposal and cost model | **stopped twice** for new owner guidance, then completed | **negative result:** on the model's assumptions an old laptop or desktop almost never pays for throughput work while a newer device is free; the review found two accounting errors in the script |
| C10 | `wf_a7e25d70-477` unification v2 | the five capabilities across three ownership models | **stopped** by the owner's stop request before the technical critique; that critique continues in C12 | four claimed unifications survived only in narrower form |
| C11 | `wf_7cb07a02-82d` resume after the limit | finish integration; verify; three follow-up checks | integration and the three checks completed; **verification stopped part-way** by the owner's stop, never completed | the integrator found the approved default `SQ0_AUTHZ=doc` violates D21; [details of an unresolved upstream issue and its reproduction are kept in the project's private repository]; D23 confirmed by a second party |
| C12 | `wf_cffbadc9-b24` milestone 2 | apply D21, D20, G2-R4, D-prior-art-04 changes; verify; reconcile accumulation; report 2 | in progress; **stopped twice** to add standing rules and to correct the instruction-page-fault selection rule (D-wp1-33) | pending |
| C13 | `wf_34d0adb9-e0d` llm.asm Phase 06 | assess the ZeroApp-2B weights as Tier 2 | completed | **negative result:** the weights cannot be wp1's Tier 2 (no PASS/HALT output; no valid RISC-V); no reduction of the Gate 1b training need shown; upstream A1, A2, A3 and N1 unfixed |
| C14 | `wf_52a281e7-47b` red team | same-family adversarial review of ECA and wp1 | in progress | pending. Its findings are same-family hypotheses for outside auditors, not evidence (D-wp1-36) |

## Superseded criteria, defaults and plans (kept, with what replaced them)

| What | Superseded by | Why |
|---|---|---|
| Gate 1 as the doc first wrote it | D04 refinements, D19, D-formal-25 to -27 | owner decisions; the original text stays in the doc |
| Step 0 plan item "reproduce PASS (`extable`)" on the x86 baseline | still open, not superseded (C5 correction) | needs Phase 04's unpublished weights |
| `SQ0_AUTHZ=doc` as the default | `SQ0_AUTHZ=enforce` (C12, in progress) | the doc default let guest-written state grant PATCH, against D21 |
| Instruction-page-fault default chosen by overhead alone (first C12 brief) | selection on coverage and overhead together | owner, D-wp1-33 |
| Fault routing Tier 2 first (doc) | rollback first, switchable | owner, D10 |
| Device-level output buffering as the whole design | universal effect commitment (proposal) | owner, D12 |
| "Only verified content on `ws/wp1`" | everything on `ws/wp1`, with status labels | owner, 2026-12-02 |

## Status updates (appended)

- **2026-12-02:** the owner confirmed the register's purpose: "Failed, interrupted and unfavorable experiments must remain part of the project's history" (D-wp1-38).
- **2026-12-02, C15 started:** `wf_5939030c-56f` ROLLBACK design (task 6) after the D23 bypass; reading and design only, no QEMU while C12 measures timings. Outcome to be appended.
