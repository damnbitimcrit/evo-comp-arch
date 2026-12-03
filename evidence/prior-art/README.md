# Prior art

Owned by the prior-art workstream (tag `prior-art`, branch `ws/prior-art`). This folder turns the design doc's references and novelty claims into a ledger with source, verification and coverage status.

**Public snapshot.** The claims ledger (`claims.jsonl`, `claims.md`), the research agents' raw outputs (`raw/`) and the workflow scripts (`workflows/`) are kept in the project's private repository: the ledger describes unresolved upstream issues, the raw outputs hold copied abstracts and contact data, and the workflow scripts are agent prompts. The summaries in this folder are public. Where they cite a ledger record (`PA-…`, `F…`, `W-…`, `NEW-…`), the record is not public, and the Rebuild commands below need the private inputs.

| File | Holds |
|---|---|
| `claims.jsonl` | The claims ledger: one record per factual claim, reference or novelty claim in the doc (including Appendix B), audit section F (F1–F15), and the WP1 citation checks. **Source of truth.** |
| `claims.md` | `claims.jsonl` rendered for reading. Generated; don't edit |
| `version-pins.md` | Pinned commits: llama.cpp TQ1_0, CVA6 H-extension, Xvisor and Bao on QEMU 8.2, QEMU's RISC-V IOMMU |
| `f1-gap-search.md` | The F1 search protocol ("nobody combines these layers"), run 1: strings, databases, dates, hit counts, close hits |
| `patents.md` | Patent landscape in five areas. Landscape only: no freedom-to-operate or infringement opinions |
| `opportunities.md` | Opportunity map: where prior art stops, unexplored combinations, which ones Phase 1 can test, ranked by strength of evidence |
| `reuse-map.md` | Best existing open project per build-plan component, with licence, maturity and compatibility with llm.asm (MIT) and eiln/ane (GPL-2.0-only OR MIT) |
| `inaccessible.md` | Every source that couldn't be opened, and why, with which ones the open-access waterfall later recovered (generated) |
| `access-waterfall.md` | The open-access fallback process and source-provenance standard; reachable endpoints; EPO OPS deferral; Lens quota |
| `licence-notes.md` | Licensing rechecks: Capstone against the LLVM exception; eBPF licence string against source licence |
| `ane-projects.md` | ane-infer (= rs-ane-infer), maderix/ANE and references: mechanisms classified reusable or Apple-specific |
| `llmasm-phase06.md` | llm.asm Phase 06 and its weights: licences, lineage, provenance, duplication watch (prior-art's half of the split with wp1); §6 re-runs the watch at llm.asm `2a1ebaa` (00-engine) |
| `coverage-gaps.md` | Parts of doc claims the ledger covers only in part |
| `f1-search-log.md` | Every F1 query and close hit (generated) |
| `workflows/` | The workflow scripts that produced `raw/`, for re-running |
| `raw/` | The research agents' structured outputs, verbatim, plus `adjudications.json` (the workstream's rulings where a second-agent re-check disagreed; same model family, so independence is not established) |
| `tools/` | `assemble.py` (raw → `claims.jsonl`), `render_claims.py`, `render_f1.py`, `render_patents.py`, `render_inaccessible.py`, `render_doc_edits.py` (generated views), `pins.sh` (version pins), `oa_find.py` (waterfall helper) |

## Rebuild

```bash
python3 -I evidence/prior-art/tools/assemble.py
```

```bash
python3 -I evidence/prior-art/tools/render_claims.py
```

```bash
bash evidence/prior-art/tools/pins.sh /tmp/pins-work
```

## Ledger record (`prior-art-claims/0`)

| Field | Meaning |
|---|---|
| `id` | `PA-<SECTION>-NN` for doc claims; `F1`–`F15` (with `F2a`/`F2b`) for audit items; `W-NN` for wp1's citation requests; `D11` for the llm.asm PR and issue check; `NEW-<cluster>-NN` for claims an agent found that weren't in the seed list |
| `claim`, `doc_section` | The claim as the doc states it, and where |
| `claim_type` | `factual`, `reference`, `novelty`, `audit-F` or `wp1-request` |
| `doc_tier` | The doc's own label: `read-in-full`, `search-summary`, `memory`, `unsourced`, or `audit` |
| `verdict` | `confirmed`, `partly`, `refuted` or `unverifiable` (definitions at the top of `claims.md`) |
| `evidence_class` | `[source]`, `[computed]`, `[measured]`, `[reasoned]` or `[unverified]` |
| `sources[]` | `url`, `title`, `accessed` (date), `version` (DOI, arXiv version, RFC, commit, spec revision), `opened`, `primary`, `access_note` |
| `quote_or_location` | A short exact quote or an exact location |
| `notes`, `proposed_doc_edit` | Reasoning, kept apart from what the source says; the edit where reality differs from the doc |
| `cluster`, `priority` | Research cluster, and priority 1–7 from the workstream prompt (F6, F2, F4, F3, F10, F8, rest) |
| `verification` | The second-agent re-check: `agreed`, `revised` (verifier's more conservative verdict applied), `disputed`, `disputed-adjudicated` (ruling recorded), or `none`. The re-checking agent was another Anthropic model of the same family, so this is **not an independent check** (D-wp1-36, D-ref-impl-01). An `agreed` status shows two same-family agents read the source the same way; it does not show the verdict is right |

## Rules this folder follows

- Only a primary source that was opened counts as confirmation. A search-engine summary is a lead.
- No paywall was circumvented. What couldn't be accessed is in `inaccessible.md`.
- Every source has an access date. The research ran on 2026-11-30 and 2026-12-02 (857 and 441 source accesses respectively, at the last count); each source carries its own date.
- For a novelty claim, "no evidence found" is recorded as `unverifiable` with the searches that found nothing. It is never `confirmed`, and it is kept separate from evidence of absence.
- Nobody outside the project was contacted.
