# Limits register

The doc's sixth contract: "the shared, versioned record of what is known to be impossible, hard or unknown". The Formal architecture workstream curates it; workstreams may add proposals in `proposals/` using their workstream tag. Adoption requires a recorded [project decision](../decisions/README.md).

## Entry format (`register.json`, schema [`schema.json`](schema.json))

| Field | Meaning |
|---|---|
| `id` | `D-<n>` for entries in the doc; `L<n>` for proposals |
| `title` | Short name |
| `category` | One of the categories below |
| `rules_out` | What the limit forbids, stated so that a sidestep can be recognized |
| `rests_on` | The assumptions it depends on. The ways around a limit live in these (doc) |
| `stays_open` | Known sidesteps and open directions |
| `evidence` | Each item tagged `[source]`, `[computed]`, `[measured]`, `[reasoned]` or `[unverified]`, with a citation, measurement ID or file |
| `status` | `in-doc` (transcribed from the doc), `proposed`, `adopted`, `re-categorized`, `retired`, following the meta-architecture lifecycle |
| `origin` | Doc revision or proposal file |

## Categories

The doc's foundational rule 2 distinguishes established physical limits, mathematical impossibility results, current engineering constraints and unresolved scientific questions. The register uses those four plus one proposed addition:

| Category | Revisable by | Example |
|---|---|---|
| Physical limit (established) | New experimental evidence | Landauer limit |
| Mathematical impossibility | Nothing; only sidestepped by changing assumptions | Rice's theorem; L6 |
| **Mathematical result** (proposed) | Nothing; a theorem that *bounds* what is achievable without forbidding it | L4, L5 |
| Engineering constraint (current) | Engineering progress; a research objective (rule 3) | ADC cost; L1, L8 |
| Open question | A proof or a decisive experiment | P vs NP; L7 |

Without the fifth category, results such as "forward error ≤ κ · backward error" get filed as impossibilities, which they are not, or as engineering constraints, which suggests engineering can remove them.

## Files

- [`register.json`](register.json): the doc's 14 entries (status `in-doc`, transcribed from the design export dated 29 Nov 2026) and the proposed entries.
- [`proposals/2026-11-30-formal-entries.md`](proposals/2026-11-30-formal-entries.md): L1–L11 in full.
