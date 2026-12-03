# Workloads

Owner: Experimental framework (`exp-framework`). The generators are code in `implementation/harness/sq0h/workloads/`; this folder holds the set definitions, the commitments and the reveals.

## Two kinds of set

| Kind | Who may use it | Seed |
|---|---|---|
| **Development** (`dev`) | Everyone, the proposer included, for any purpose, tuning included | Public: SHA-256 of the set name. Anyone regenerates it |
| **Held-out** (`heldout`) | Only the judge, only after the proposer has frozen the version under evaluation | Secret until revealed. Its SHA-256 commitment is in `heldout/commitments.jsonl` |

A held-out set is **single-use**. After its reveal it is public, so it becomes development data. The next evaluation needs a new commitment.

## Sets

| Set | Kind | Content | Instances |
|---|---|---|---|
| `linsys-dev-v1` | dev | 8 structure classes × n ∈ {8, 32, 128} × κ₂ ∈ {10, 10⁴, 10⁸, 10¹²} (for the 4 classes that prescribe κ) × 3 | 180 |
| `linsys-heldout-v1` | heldout | Same classes and sizes. Its κ values (6, log-uniform in [10, 10¹³]) and its badly-scaled range are hidden in the bundle. 5 per cell | 285 at reveal |

Structure classes: `gaussian`, `svd-geometric`, `svd-one-small`, `svd-one-large`, `spd`, `diag-dominant`, `badly-scaled`, `triangular`. The construction of each, and how the reference solution is computed, are in `sq0h/workloads/linsys.py`.

```bash
cd implementation/harness && PYTHONPATH=. python3 -m sq0h.workloads list linsys-dev-v1
```

## Commit–reveal (audit C12)

1. **Commit.** The judge draws a secret bundle: a 256-bit seed from the operating system's random generator, plus the hidden parameters. It appends the SHA-256 of a canonical encoding to `heldout/commitments.jsonl` and pushes. The commitment also pins:
   - the generator's source files, by SHA-256;
   - the sq0 commit;
   - the numpy version, since numpy's random streams can change between versions.
2. **Freeze.** The proposer names the commit it submits for evaluation.
3. **Reveal.** The judge appends the bundle to `heldout/reveals.jsonl`. Anyone can then check it:

   ```bash
   python3 -m sq0h.workloads verify <set> --bundle-json '<bundle>'
   ```

   Then regenerate the instances with `list <set> --bundle <file>`.

**Threat model:**
- **Binding.** The judge can't swap the seed after seeing the proposer's version. That relies on SHA-256 collision resistance, and on the commitment being the one pushed before the freeze. The evidence of timing is the git history on GitHub: a third party's record, not a signature. An unkeyed hash shows that a revealed bundle matches a commitment you already trust. It does not show who wrote the commitment.
- **Hiding.** With 256 bits of seed, the commitment reveals nothing usable about the instances. Hiding fails if the bundle leaks. So the bundle never enters the repository, a shared channel or another session's context. The tool refuses a secret path inside the repository.
- **Not covered:**
  - The generator and its classes are public, so a proposer can fit the *distribution*. The hidden κ values move the held-out set off the dev grid, which limits this but doesn't remove it.
  - A judge colluding with the proposer defeats the scheme.
  - A lost bundle voids the set. It is then recorded as void, never silently replaced, and a new set is committed.

**Where the bundle of `linsys-heldout-v1` is kept:** in the exp-framework session's scratchpad, outside the repository, with mode 0600. That storage is ephemeral. If the session's container is reclaimed before the reveal, the set is void (see above).
