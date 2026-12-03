# Decision register

This register records approved project decisions, one file per decision. Cite the governing decision by ID (for example, `D10`).

The register was established on 2026-11-30 under [D15](D15-shared-source-of-truth.md). WP1 recorded the initial decisions. D01–D10 retain their Step 0 identifiers.

## Rules

- **Approval authority.** Project leadership makes adoption decisions. The register preserves the approving authority, decision wording and scope. Record proposals and audit recommendations in [proposals](../proposals/).
- **One file per decision**, named `<ID>-<topic>.md`, so parallel branches don't conflict.
- **Identifiers (D-wp1-30).** Every decision recorded from now on gets the ID `D-<tag>-NN`, where `<tag>` is the recording workstream’s tag (`lead`, `formal`, `prior-art`, `ref-impl`, `exp-framework`, `recursive-evolution`, `wp1`) and `NN` counts up within that tag. IDs are collision-free by construction, the same way measurement IDs `M-<tag>-NNNN` are. Cite a decision by its full ID, never by its number alone.
  - **D01–D24** are a closed legacy block. They were numbered before the scheme existed and are identical on every branch, so they keep their short IDs. No new decision gets a short ID.
  - **The number continues from the recorder's last decision,** so `D-formal-36` follows `D-formal-35` and `D-wp1-31` follows `D-wp1-30`. Two tags may use the same number; the tag tells them apart.
  - **One decision, one ID.** If multiple workstreams record the same approval, cite the first record as canonical.
  - **Renumbering** keeps the old ID in a `Formerly:` line in the header, so old citations can still be resolved.
- **Status values:** `approved`, `approved (provisional)`, `approved, conditional`, `investigation approved`, `proposals approved, adoption pending`, `deferred investigation`, `superseded`.

## Historical branch index

This table records the workstream branches that carried the listed decisions during integration. The files in this directory are the current index.

| ID | Formerly | Topic | Branch |
|---|---|---|---|
| D01–D24 | (legacy block) | see the files | `ws/wp1`, `ws/prior-art` (copies) |
| D-wp1-25 | D25 on `ws/wp1` | Computational Accumulation | `ws/wp1` |
| D-wp1-26 | D26 on `ws/wp1` | Foundational completeness | `ws/wp1` |
| D-wp1-27 | D27 on `ws/wp1` | Accumulation exploration scope | `ws/wp1` |
| D-wp1-28 | — | Device trust: four separate dimensions; openness for the trusted foundation; restricted participation for proprietary and defective hardware | `ws/wp1` |
| D-wp1-29 | — | Three ownership models; single-owner accumulation is primary | `ws/wp1` |
| D-wp1-30 | — | Collision-free decision identifiers | `ws/wp1` |
| D-wp1-31 | — | Transitions between ownership models; devices in several pools; single-owner experience first | `ws/wp1` |
| D-wp1-32 | — | Separate ownership, administration, possession and usage rights (deferred) | `ws/wp1` |
| D-wp1-33 | — | Instruction page-fault interception selected on fault coverage and overhead together (refines D-prior-art-04) | `ws/wp1` |
| D-wp1-34 | — | Learned Tier 1 adoption: all mandatory guarantees preserved plus a meaningful overall advantage, not per-metric dominance (refines D-prior-art-07) | `ws/wp1` |
| D-wp1-35 | — | The objective is the truth about ECA, not a demonstration that it works; negative results count; challenge the criteria; never conceal unfavorable evidence | `ws/wp1` |
| D-wp1-36 | — | Assurance must be structural: hidden tests, independently defined acceptance criteria, reproducible experiments, auditors from different model families | `ws/wp1` |
| D-wp1-37 | — | Structural assurance adopted: exp-framework holds hidden tests with real access separation; non-Anthropic auditors; human review before a gate passes; Formal and exp-framework define criteria, owner freezes; pre-registration; preserve negative results, failed campaigns and superseded criteria | `ws/wp1` |
| D-wp1-38 | — | Access separation and preservation approved (owner sets up); campaign register equally important; assurance sized for Gate 1, then back to engineering | `ws/wp1` |
| D-prior-art-01 | — | Prefer open, reproducible implementations; proprietary development tools not categorically excluded from experimental work | `ws/prior-art` |
| D-prior-art-02 | — | Newly authored Xvisor-derived files GPL-2.0-or-later where inherited licensing permits; existing obligations kept; independent ECA components MIT (refines D17) | `ws/prior-art` |
| D-prior-art-03 | — | Gate 2 planning requirements G2-R1 to G2-R7 adopted; Gate 2 criterion unchanged | `ws/prior-art` |
| D-prior-art-04 | — | Instruction page faults included in the fault-coverage investigation | `ws/prior-art` |
| D-prior-art-05 | — | CVA6 is the initial hardware candidate, not an architectural dependency | `ws/prior-art` |
| D-prior-art-06 | — | Proprietary development tools stay experimental; admission to the trusted foundation deferred | `ws/prior-art` |
| D-prior-art-07 | — | CPU-scale Tier 1 retraining authorized; rules stay baseline and fallback; adoption only on demonstrated improvement; no spending | `ws/prior-art` |
| D-formal-25 | D25 on `ws/formal` | Gate 1: non-trapping detection reported, not gated | `ws/formal` |
| D-formal-26 | D26 on `ws/formal` | Gate 1: statistically justified sample sizes | `ws/formal` |
| D-formal-27 | D27 on `ws/formal` | Gate 1: clean HALT is containment, reported apart from recovery | `ws/formal` |
| D-formal-28 | D28 on `ws/formal` | Evolvable codes in the exchange format | `ws/formal` |
| D-formal-29 | D29 on `ws/formal` | One uncertainty representation for every engine | `ws/formal` |
| D-formal-30 | D30 on `ws/formal` | trit5 control codes stay inside the waist | `ws/formal` |
| D-formal-31 | D31 on `ws/formal` | Waivers accept residual risk, do not create certainty | `ws/formal` |
| D-formal-32 | D32 on `ws/formal` | Control codes 243 and 246 | `ws/formal` |
| D-formal-33 | D33 on `ws/formal` | Exchange authentication: guarantees, not one mechanism | `ws/formal` |
| D-formal-34 | D34 on `ws/formal` | Statistically valid guarantees under adaptive execution | `ws/formal` |
| D-formal-35 | D35 on `ws/formal` | Economical exchange encoding without loss | `ws/formal` |

Formal's files on `ws/formal` still carry the short numbers D25–D35. The integrated records use `D-formal-NN` with a `Formerly:` line. Bare D25–D35 citations in pre-integration records refer to the decision from the originating workstream.

The register originated on `ws/wp1`. See the [coordination guide](../coordination/README.md) for pending decisions and workstream handoffs.
