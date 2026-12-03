# Lifecycle correction for `main`

**Status, 2026-12-02.**
- **Draft 1 is on `main`** as commit `a81963a` (17:52 UTC, unsigned, under the owner's author identity). Its lifecycle section matches the checked text byte for byte (SHA-256 `fd3b4362…`), and the rest of `ARCHITECTURE.md` is unchanged from `f2a1b54` [verified by this session and by an independent reviewer].
- **An independent adversarial review found defects in draft 1’s text, checker and adoption procedure** (review record `re-partial-adoption-and-signing / review:correction`). None of them makes the adopted text differ from the checked text; several make the adopted text claim more than was checked, and two are gaps in the rules. This is the Q3 case on this workstream's own output: a verifier found defective after the change it approved was adopted.
- **Draft 2** (this directory now) fixes them, and **is on `main` as `efc5f2c`** (18:15 UTC, unsigned, under the owner's author identity). Its section matches the checked text (`check_lifecycle_section.py --expect-sha256 0e8a817a…`: RESULT: PASS) and only `ARCHITECTURE.md` changed [verified by this session]. Its fixes have been checked only by this session, so under D24 they are drafted, not yet independently verified. The adoption prompt used for draft 2 is kept in the project's private repository.

Draft 1's files stay readable at commit `f2d7223` (section.md, checker) and `3cbfb3f` (prompt).

## Why there was a correction at all

`main`'s diagram before 2026-12-02 (`f2a1b54`) adopted the rollback arrow from Formal's checked correction (`eca.meta` draft.3, `ws/formal` @ `09f4922`) without the predecessor's same-step return. Of the 64 ways to adopt part of that six-part correction, 16 break an invariant the whole keeps, and `main` had adopted one of them (`../models/partial_adoption.py`; `../notes/partial-adoption.md`).

## Review findings and their disposition

D24 distinguishes confirmed defects from mitigated defects. Recording mitigation requires a fix and an independent check. Draft 2’s fixes have been checked by the proposing workstream, with independent verification still pending.

| Finding | Severity | What was wrong | Draft 2 |
|---|---|---|---|
| M-1 | major | Draft 1 said the old diagram "breaks rules 5 and 6"; rule 5 as worded did not fail, only Formal's stronger M5 ("the default is an adopted version") did | Rule 5 now states M5 as worded; the closing paragraph says exactly what failed. Fix drafted, not independently checked |
| M-2 | major | Draft 1 called the Python and TLA+ encodings "independent" and said they agree "on every verdict": both are Formal's, share one mapping, and only invariant verdicts were compared | Text now says "a Python explorer and a TLA+ transcription by the same workstream agree on every invariant verdict, which guards against transcription errors, not against modelling choices they share". Fix drafted |
| M-3 | major | Rule 5 could name a revoked version "the default for new work" (144 of 508 states) | Rule 5 now says new work has no accepted default until a successor is adopted. The checker reports the 144 states and that 51 can still reach an accepted default; in the other 93, every remaining version is revoked or terminal, so only a new version restores one. Fix drafted |
| M-4 | major | The `Adopted --> Adopted` "minor extension" arrow let a modified version stay Adopted without passing the gates, against rules 1 and 7, and the checker passed it silently | Arrow removed; rule 1 says a minor extension is a new version that enters as Proposed. The checker now fails on the self-loop. **Formal's `eca.meta` has the same self-loop**; a proposal to Formal follows. Fix drafted |
| M-5 | major | Rule 7 had no mechanism, and its only enforcement was an unkeyed hash for one edit, carried in an unsigned commit | Rule 7 now states the mechanism (the adoption record names both hashes; adoption refused unless equal). **What authenticates the record is open**: it depends on P3 (`../signing/P3-investigation.md`). Confirmed, partly mitigated |
| M-6 | major | Without the pin, the checker passed texts whose rendered diagram allows Proposed → Adopted; one decoy passed even with the pin | Checker v2: exactly one mermaid block, no HTML comments, only arrows inside it; fails on other headings mentioning the lifecycle and on any other state diagram in the file; **no PASS without the pin** (exit 2, UNPINNED). Fix drafted |
| M-7 | major | The prompt ended the replacement at a fixed heading while the checker used the next heading | Prompt v2 uses the checker's rule and asserts the next heading's name; it also checks that every line outside the section is unchanged. Fix drafted |
| M-8 | major | The prompt did not confine the push: no clean-tree check, local commits ahead of `origin` would have been pushed | Prompt v2: clean tree required, `main` reset to `origin/main`, exactly one commit ahead before the push, stop on any rejection. Fix drafted |
| m-1 | minor | M2 cannot fail in any checked configuration; M4 holds by the retire guard | Text says rules 2 and 4 "hold by construction of the model". Fix drafted |
| m-2 | minor | Formal's situation-4 predicate tests the state's first-discovery parent and undercounts; main's old diagram reached 2 of 4, not 1 | Checker v2 uses its own edge-based definitions (S1–S4, in its docstring). On the old diagram it reports S3 reachable and S1, S2, S4 unreachable under these stricter definitions. Fix drafted |
| m-3 | minor | Draft 1 said "the whole checked correction"; it adopts five of the six parts (the separate undeprecate edge D is subsumed by the same-step return) | Wording changed in the prompt and commit message. Fix drafted |
| m-4, m-5, m-7 | minor | Phrase heuristics are not semantics; the hash was not byte-exact (CRLF hashed like LF); some correct texts failed noisily | Pin mandatory; raw bytes hashed; `[*] --> Proposed` and `%%` lines allowed. Fix drafted |
| m-6 | minor | A diagram arrow for the same-step return reads as a separate step | Label now "Part of the successor's rollback, in the same step". Fix drafted |
| I-0 | info | `main` had moved: draft 1 was already applied | This README's status |

## Draft 2 results [computed]

```bash
python3 -I architecture/governance/lifecycle-correction/check_lifecycle_section.py architecture/governance/lifecycle-correction/section.md --expect-sha256 <hash printed by the checker>
```

| Text | States | Invariants | Situations S1–S4 | Structure | Result |
|---|---|---|---|---|---|
| `main` before 2026-12-02 (`f2a1b54`) | 151 | M5, M6 fail | 1 of 4 | **fails**: the same self-loop | FAIL |
| `main` now (`a81963a`, draft 1) | 508 | hold | 4 of 4 | **fails**: the minor-extension self-loop is not covered by the model | FAIL |
| Draft 2 (`section.md`) | 508 | hold | 4 of 4 | ok | PASS with the pin; UNPINNED without |

## Limits

- Formal's model has two versions of one contract. With three, this workstream's authority model found that rolling back past a version whose acceptance was revoked leaves it Deprecated with no adopted successor (`../models/`); the fix ("M6 applies to accepted versions") belongs in `eca.meta`.
- The checker understands structure. Labels and prose are tied to what was reviewed only by the hash pin. A reviewer reads the text; the pin makes sure the text adopted is the one read.
- Rule 7's mechanism names hashes. A hash proves the adopted text equals the reviewed text only when the record carrying it is authentic, which today it is not. [Details of the repository's signing and access-control setup are kept in the project's private repository.]
