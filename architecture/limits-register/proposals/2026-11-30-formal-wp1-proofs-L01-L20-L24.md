# Limits register: proofs owed for wp1's L01, L20 and L24

- **Date:** 2026-11-30 · **Session:** `formal` (Formal architecture workstream) · **Status:** proposals. Adoption into the doc's register is the owner's call.
- **Entries:** WP1-L01 "Detection needs redundancy", WP1-L20 "Guest-semantic observation, including lock state" (the impossibility form), WP1-L24 "Guest claims cannot grant against a hostile guest". wp1 marked all three "proof owed: Formal".
- **Read in full:** wp1's limits file (`origin/ws/wp1:architecture/limits-register/proposals/2026-11-30-wp1-limits.md`, cited as *wp1*); its sources on `origin/ws/wp1`: `architecture/proposals/2026-11-30-wp1-silent-corruption-detection.md` (*SC*), `…-authorization-framework.md` (*AF*), `…-authorization-guest-trust.md` (*GT*); the design doc export (*doc*: Engineering philosophy, Limits register, Design principles, Recovery hypervisor); this register's `README.md`, `schema.json`, `register.json` and `proposals/2026-11-30-formal-entries.md` (L1 to L11).
- **Evidence tags:** `[source]` a text opened in this session and cited; `[computed]` output of a script in [`2026-11-30-formal-wp1-proofs-L01-L20-L24/`](2026-11-30-formal-wp1-proofs-L01-L20-L24/); `[reasoned]` an argument, including the proofs written out here; `[unverified]` recall, or a citation not opened.
- **Scripts:** standard-library Python, exact arithmetic, run as `python3 -I <script>` from the helper directory. Each exits non-zero if a check fails. Their outputs are committed beside them as `*.out`. All three pass `[computed]`. The adversarial verifier's `verify_adversarial.py` (see Verification at the end) also passes `[computed]`.
- **Provisional register ids:** `L101`, `L120`, `L124` (100 + wp1's number). wp1's ids are local to its file and L1 to L11 are taken. The curator assigns final numbers when it merges. The rule is stated so that parallel proof files cannot collide.

## Summary

| wp1 id | wp1's claim and category | Verdict | Category proposed | Main change |
|---|---|---|---|---|
| L01 | Detection needs redundancy. "Mathematical result", proof owed | **Proved in a corrected form.** True as stated for detection without false alarms. Overstated for detectors that may raise false alarms, and (added in verification) where the fault event itself can be observed: an indicator that correct runs never set detects with no information about the intended state | Mathematical impossibility | The precise statement says what "valid" and "second source" mean. Invariants are not a second source: they shrink the valid set. With false alarms allowed, flagging atypical valid states beats chance with no side information. "Coverage bounded by redundancy" becomes an exact bound: the fault model's chromatic number, not a proportion of bits |
| L20 | Lock state cannot be derived from outside the guest. AF: engineering constraint; GT: "mathematical impossibility, relative to an interface", proof owed | **Proved in a corrected form.** "No sound, non-constant predicate" is true for the interface wp1 names (machine state and trap history, with no instruction count) under the event reading, where the best sound predicate is constant. It is false on interfaces that can reveal a store-free run (the full trace, or an exact instruction count), where the best predicate clears exactly those degenerate runs, and under the state reading (corrected in verification; the first version said "false as worded" without qualification). What holds: no sound predicate clears any run that contains a store (event form), or any state whose memory differs from a lock-free reference image (state form). The proof also needs the interface to carry no lock convention. With the code visible and interpreted, the impossibility is a different one: a reduction to D-6 | Mathematical impossibility (relative to the interface) | AF's "general form", read as worded, is the same theorem, not an engineering constraint. Its engineering content belongs to the ways around |
| L24 | Guest claims cannot grant. "Mathematical impossibility, as an instance of self-certification", proof owed | **Proved**, under a precise assumption (detachability). It is **not** an instance of L6: no arithmetic, provability or diagonalization is involved, and it holds in a two-state model | Mathematical impossibility | It proves more than GT's G-1 sketch: every sound rule is dominated by the best claim-free rule, so G-1's direction is forced by soundness. It does not depend on the audit's L6 being filed |

The doc's rule for the register is the test applied throughout: "Each entry records what kind of limit it is, what it rules out, and what it rests on, because the ways around a limit live in its assumptions. … Mathematical results cannot be overturned, only sidestepped by changing their assumptions." [source: doc, Engineering philosophy → Limits register] So each section ends with the assumptions numbered, and each listed way around names the assumption it drops.

---

## L01. Detection needs redundancy

### L01.1 What wp1 claims

"Rules out: detecting a corruption that turns one valid state into another valid state, by an observer with no second source of information about what the state should be. Rests on: an indistinguishability argument … Open, or would lift it: nothing lifts it; it is sidestepped by paying for redundancy, whether stored (ECC, digests), repeated (re-run) or analytical (invariants, verifiers). Coverage is then bounded by the redundancy paid for." [source: wp1 §4, WP1-L01; SC §3.7, §8 row 1]

### L01.2 Model

- **States.** A finite or countable set `S`: everything the detector can read, including any check bits stored with the data.
- **Correct worlds.** A set `Ω`. A world `ω` determines the intended state `X(ω) ∈ S` and the detector's **side information** `Z(ω) ∈ 𝒵`. Side information is everything the detector knows other than the state it reads: a digest taken at a checkpoint, a replica's state, recorded inputs, the problem's inputs for a workload verifier. Fixed knowledge (the program, the invariants, the code's structure) is part of the detector's definition, not of `Z`.
- **Correct observations.** `Obs = {(X(ω), Z(ω)) : ω ∈ Ω}`. A state `y` is **valid given `z`** if `(y, z) ∈ Obs`.
- **Corruption.** A correct world `ω` and a state `y ≠ X(ω)`. The detector observes `(y, Z(ω))`. If the fault also changes the side information, to `z'`, the observation is `(y, z')` and everything below applies to that pair.
- **Detector.** A deterministic `D : S × 𝒵 → {OK, ALARM}`, or a randomized `φ : S × 𝒵 → [0, 1]` (the probability of ALARM). No bound on its computation.
- **Zero false alarms.** `D(o) = OK` for every `o ∈ Obs`.

wp1's "valid state" and "no second source" are, in this model, "`y` is valid given `Z(ω)`" and "`𝒵` is a single point, or the side information the detector holds after the fault, `z'`, is a value that some correct world with intended state `y` also produces". (Corrected in verification. The first version read "or `Z` carries nothing about `X` beyond `y`". That is not sufficient: side information can be independent of `X` in every correct run and still detect, if the fault changes it. L01.4 item 5 gives the example.)

### L01.3 Statements and proofs

**Theorem 1 (characterization).**
(a) A corruption `(ω, y)` is detected by some zero-false-alarm detector if and only if `(y, Z(ω)) ∉ Obs`.
(b) `D*(o) = ALARM ⇔ o ∉ Obs` has zero false alarms and detects every detectable corruption at once.
(c) *wp1's L01.* If the detector has no side information (`𝒵 = {z₀}`) and `y` is a valid state (`y = X(ω')` for some correct world `ω'`), no zero-false-alarm detector detects the corruption, deterministic or randomized, whatever its computing power.

*Proof.* (b) `D*` raises no alarm on `Obs` by definition. It raises one on every observation outside `Obs`. (a) "If" is (b). "Only if": if `(y, Z(ω)) ∈ Obs`, every zero-false-alarm detector returns OK on it. (c) `(y, z₀) = (X(ω'), Z(ω')) ∈ Obs`, so (a) applies. A randomized detector with zero false alarms has `φ = 0` on `Obs`, and the same argument holds. ∎ `[reasoned]`

**Corollary 1.1 (common mode).** If the fault corrupts the side information consistently, for example a replica that computes the same wrong value, so that `(y, z') ∈ Obs`, the corruption is undetected. This is WP1-L02 and WP1-L35. `[reasoned]`

**Theorem 2 (false alarms allowed).** Put any prior on correct worlds and on corruptions. Let `Q₀` be the law of the observation `(Y, Z)` in correct runs and `Q₁` its law in corrupted runs. Then for every randomized detector `φ`,

  `Pr[ALARM | corrupted] − Pr[ALARM | correct] ≤ TV(Q₀, Q₁) = sup_A |Q₁(A) − Q₀(A)|`,

with equality for the likelihood-ratio test `φ = 1{q₁ > q₀}`. In particular:
- if `Q₁ = Q₀` (the corrupted observation is distributed like a correct one), no detector beats chance;
- conditioned on the observed state `Y = y`, with no side information, the detection rate equals the false-alarm rate;
- *but* with no side information, the advantage is `TV(law of Y | corrupted, law of Y | correct)`. It is positive when faults land on valid states that are rare in correct runs.

*Proof.* In the discrete case, `E_{Q₁}φ − E_{Q₀}φ = Σ_o φ(o)(q₁(o) − q₀(o)) ≤ Σ_{o: q₁>q₀} (q₁(o) − q₀(o)) = TV(Q₀, Q₁)`, since `0 ≤ φ ≤ 1`. The bound is attained at `φ = 1{q₁ > q₀}`. In general, use densities with respect to `Q₀ + Q₁`. Conditioning on `Y = y` with constant `Z` makes both conditional laws of `Z` the same point mass. ∎ `[reasoned]`

*Example* `[computed]`. Correct runs end in valid state `a` 99% of the time and in valid state `b` 1% of the time. A fault maps `a → b`. With no side information, "alarm on `b`" detects every such fault at a 1% false-alarm rate. Its advantage is 0.99, which equals the TV distance. A fault whose output is distributed like a correct state gives advantage 0.

**Theorem 3 (r protected bits against uniform valid-to-valid corruption).** Let `V` be the valid set, `|V| = N`. Let the side information be `g(X)` for some `g : V → {0,1}^r`, held where the fault cannot reach it. Corruptions are ordered pairs `(x, y)` of distinct valid states, uniformly distributed. Let `n_b = |g⁻¹(b)|`. Then:
(a) the optimal zero-false-alarm detector misses exactly the pairs with `g(x) = g(y)`, a fraction `Σ_b n_b(n_b − 1) / (N(N − 1))`;
(b) this fraction is at least `(N − 2^r) / (2^r (N − 1))`. Equality holds if and only if `g` is balanced and `2^r` divides `N`. The integer minimum is the balanced partition;
(c) if `N > 2^r`, every `g` misses some valid-to-valid corruption. At least `N − 2^r + 1` intended states have an undetectable corruption that an adversary who knows `g` can choose.

*Proof.* (a) Here `Obs = {(v, g(v))}`. So `(y, g(x)) ∈ Obs ⇔ g(y) = g(x)`, and Theorem 1 applies. (b) By Cauchy–Schwarz, `Σ_b n_b² ≥ N² / 2^r`. Hence `Σ_b n_b(n_b − 1) ≥ N²/2^r − N`. Divide by `N(N − 1)`. Equality holds if and only if all `n_b` are equal. (c) Pigeonhole: if `N > 2^r`, some class has two members. At most `2^r − 1` classes can be singletons, so at least `N − (2^r − 1)` states share their class with another state. ∎ `[reasoned]`

This confirms SC §3.3's "a b-bit digest misses a random corruption with probability about 2^-b". It is also the *best possible*, not just typical, for uniform corruption. For a dense 64-bit state the minimum over all `b`-bit digests is 3.906×10⁻³, 1.526×10⁻⁵ and 2.328×10⁻¹⁰ for b = 8, 16 and 32, each equal to 2^-b to the printed digits `[computed]`.

**Theorem 4 (what full coverage of a fault model costs).** Let `F` be a fault model: a set of ordered pairs `(x, y)` of distinct valid states that the faults can produce. Let `G_F` be the undirected graph on `V` with an edge for each pair in `F`. With protected side information `g : V → [m]`, every corruption in `F` is detected with zero false alarms if and only if `g` is a proper colouring of `G_F`. The least `m` is therefore the chromatic number `χ(G_F)`, which is `⌈log₂ χ(G_F)⌉` bits.

*Proof.* By Theorem 3(a), `(x, y)` is detected if and only if `g(x) ≠ g(y)`. Requiring this for every edge is the definition of a proper colouring. ∎ `[reasoned]`

Computed for a dense `n`-bit state, where every pattern is valid and `F_t` is "flip 1 to t bits" `[computed]`:

| n | single flips (t = 1) | up to 2 flips (t = 2) | arbitrary (t = n) |
|---|---|---|---|
| 2 | χ = 2 (1 bit) | χ = 4 (2 bits) | χ = 4 (2 bits) |
| 3 | 2 (1) | 4 (2) | 8 (3) |
| 4 | 2 (1) | 8 (3) | 16 (4) |
| 5 | 2 (1) | 8 (3) | 32 (5) |

One parity bit covers every single flip at any `n`, because the hypercube is bipartite. Arbitrary corruption needs `n` bits, a full copy.

**Corollary 4.1 (sparse encoding, unprotected check bits).** If the check bits are stored with the data and can be corrupted, there is no side information, and `V` is the code `C ⊆ {0,1}^n`. By Theorem 1, a corruption is detected if and only if the result is not a codeword. Every corruption of up to `t` bits is detected if and only if the minimum distance is at least `t + 1`. For Hamming(7,4), whose minimum distance is 3, the fraction of error patterns that go undetected is, by weight 1 to 7: 0/7, 0/21, 7/35, 7/35, 0/21, 0/7, 1/1 `[computed]`. The undetected patterns are exactly the corruptions that map a codeword to a codeword. That is L01 itself.

### L01.4 Verdict on wp1's wording

1. **True** for detection without false alarms: Theorem 1(c). No fault model, computational bound or determinism is needed. "No measurement can establish it" is right `[reasoned]`.
2. **Overstated** for detectors allowed false alarms. With a statistical model of correct states, flagging valid but atypical states beats chance with no second source (Theorem 2, example). The guarantee is statistical. It is zero against faults whose output mimics correct states. This is a third kind of redundancy that wp1 does not list: the non-uniformity of correct states `[computed]`.
3. **Misclassified mechanism.** SC §3.7 counts "analytical (invariants, verifiers)" as a second source of information. Invariants carry no information about the *intended* state. They shrink the valid set, so they detect only corruptions that leave it. Against corruptions that are valid-to-valid *relative to the checked invariants* they have zero coverage, by Theorem 1. A workload verifier that reads the problem's inputs (a residual `b − Ax̂` reads `A` and `b`) *is* side information and belongs with re-runs `[reasoned]`.
4. **"Coverage is bounded by the redundancy paid for"** is true in the exact form of Theorems 3 and 4. It is false if read as "proportional to the bits paid": the price depends on the fault model, from 1 bit for single flips to a full copy for arbitrary corruption `[computed]`.
5. **(Added in verification.) Also overstated where the fault event itself can be observed.** wp1's "no second source of information about what the state should be" does not imply undetectability. Let `Z` be an indicator that reads 0 in every correct run, so it carries no information about the intended state, and that the fault sets to 1. Then `(y, 1) ∉ Obs`, and `D*` detects the valid-to-valid corruption with zero false alarms by Theorem 1(a) applied to the post-fault pair [computed: `verify_adversarial.py` V1]. Theorem 1 is unaffected, because it is stated on the pair the detector actually sees. What fails is the gloss in L01.2 and the first wording of assumption (2). A sensor that fires on the physical fault event (an upset or glitch detector, for example) is of this kind [unverified: no specific design opened]. It shows *that* a fault happened, not what the state should be, so it gives detection without repair. Its coverage is the indicator's coverage of the fault mechanism, which Theorems 3 and 4 do not bound: they price side information computed from the intended state `[reasoned]`.

### L01.5 Assumptions, and the ways around

| # | Assumption | Way around (drops this assumption) | Bounded by |
|---|---|---|---|
| A1 | The corrupted state is valid relative to everything the detector knows | Make the valid set sparse relative to a stated fault model: ECC, invariants, range and type checks, control-flow checks. With false alarms tolerated, flag atypical valid states | Minimum distance (Cor. 4.1); TV distance (Thm 2) |
| A2 | No information about the intended state beyond the corrupted state, or that information is corrupted with it (common mode) | Side information held where the fault cannot reach: protected digests (SC S-1, S-4), reference copies (S-5), replicas, re-execution with recorded inputs (SC R-2), verifiers that read the problem's inputs, hash-named slabs | `⌈log₂ χ(G_F)⌉` bits (Thm 4); `(N − 2^r)/(2^r(N − 1))` (Thm 3). Fails again under common mode (Cor. 1.1) |
| A2′ | (Added in verification.) Nothing the detector observes registers the fault event itself: every input other than the state takes, after the fault, a value it takes in some correct run with that state | Fault-event indicators that correct runs never set (L01.4 item 5) | The indicator's coverage of the fault mechanism, which Theorems 3 and 4 do not bound. Detects; gives no repair |
| A3 | The verdict is a function of what the detector observes | None. An oracle is not a mechanism | — |

These are not assumptions: determinism, bounded computation, a particular fault model. Zero false alarms is part of the claim. Dropping it gives Theorem 2, not a way around.

Every way around through the state, or through side information computed from it, costs redundancy, and Theorem 4 gives the floor for the latter. A fault-event indicator (A2′) is priced by its coverage of the fault mechanism instead. That is rule 3's research objective here: the question is how cheaply a fault model of interest can be covered `[reasoned]`.

### L01.6 Category

**Mathematical impossibility.** Rule 2 separates "mathematical impossibility results" from engineering constraints, and the doc says mathematical results "cannot be overturned, only sidestepped by changing their assumptions" [source: doc, rule 2; Limits register]. Theorem 1(c) is a theorem that *forbids* something: zero-false-alarm detection of valid-to-valid corruption without side information. No engineering removes it. A1 and A2 are the sidesteps. wp1/SC filed it as "Mathematical result". Under the README's proposed fifth category (F-D5) a mathematical result is a theorem that "bounds what is achievable without forbidding it" [source: `../README.md`]. That fits Theorems 3 and 4, not the entry's core. The recommendation is one entry, categorized as a mathematical impossibility, with Theorems 3 and 4 under "stays open". That category is correct whether or not F-D5 is adopted. If F-D5 is adopted and the owner wants the price in its own entry, Theorems 3 and 4 can be split out as a mathematical result titled "Coverage costs redundancy".

### L01.7 Relation to other entries

- Formal's **L1** (rollback detection coverage; engineering constraint) lists non-trap detection as its way around. L01 says why that way around always has a price. Keep them separate and cross-reference: L1 is about the doc's mechanism, L01 about any detector `[reasoned]`.
- **WP1-L06** (baseline scrubbing is blind to mutable data) is A2 failing: a legitimate write voids the digest, so no side information remains about the new value. It is an instance of Theorem 1 `[reasoned]`.
- **WP1-L02 and WP1-L35** are Corollary 1.1 `[reasoned]`.

### L01.8 Executable checks — [`l01_redundancy.py`](2026-11-30-formal-wp1-proofs-L01-L20-L24/l01_redundancy.py), output [`l01_redundancy.out`](2026-11-30-formal-wp1-proofs-L01-L20-L24/l01_redundancy.out)

- **A.** Theorem 1, exhaustive. Every world set `Obs` on state alphabets of size 2 to 4 and side-information alphabets of size 1 to 2: 358 sets and 3,612 corruptions. Every deterministic detector is enumerated. Result: detectable = `{(y, z) ∉ Obs}` in every case, and `D*` attains it `[computed]`.
- **B.** Theorem 2. 400 random exact distributions, where the best test equals TV exactly and the likelihood-ratio test attains it, plus the anomaly and mimicry examples `[computed]`.
- **C.** Theorem 3. All `g` for N ≤ 7 and r ≤ 2. The minimum is the balanced partition, never below the bound, with equality exactly when `2^r | N`. Includes the 64-bit illustration `[computed]`.
- **D.** Theorem 4. Exact chromatic numbers by exhaustive backtracking, n ≤ 5 `[computed]`.
- **E.** Corollary 4.1. Hamming(7,4) weight distribution [1, 0, 0, 7, 7, 0, 0, 1] and the undetected fraction for each error weight `[computed]`.

### L01.9 Proposed register entry

```json
{
  "id": "L101",
  "title": "Detection needs redundancy",
  "category": "mathematical-impossibility",
  "rules_out": "Detecting, without false alarms, a corruption whose result is an observation that some correct run also produces: a valid-to-valid corruption seen by a detector that holds no side information, or whose side information after the fault is a value some correct run with the corrupted state also produces (no information about the intended state, and no sign of the fault event itself). This holds for every detector, deterministic or randomized, whatever its computing power. With false alarms allowed, detection rate minus false-alarm rate is at most the total-variation distance between what the detector observes after a corruption and after a correct run, which is zero when the corrupted observation is distributed like a correct one",
  "rests_on": "(1) The corrupted state is valid relative to everything the detector knows: some correct run yields the same observation. (2) The detector holds no information correlated with the intended state other than the corrupted state, or that information was corrupted consistently with it (common mode); and nothing it observes registers the fault event itself (an indicator that correct runs never set detects with no information about the intended state). (3) The verdict is a function of the detector's observation. No fault model, computational bound or determinism is assumed",
  "stays_open": "Every way around through the state, or through side information computed from it, pays for redundancy, and that price has a floor. Dropping (1): valid sets made sparse for a stated fault model (ECC with minimum distance t+1 detects every flip of up to t bits; invariants, range, type and control-flow checks), or, with false alarms tolerated, flagging valid but atypical states, a statistical guarantee that is void against faults that mimic correct states. Dropping (2): side information held where the fault cannot reach (digests, reference copies, replicas, re-execution with recorded inputs, verifiers that read the problem's inputs, hash-named slabs). With protected side information computed from the intended state, full zero-false-alarm coverage of a fault model F needs ceil(log2 chi(G_F)) bits, where chi is the chromatic number of the graph joining the states F confuses: 1 bit for single flips of a dense state, n bits (a full copy) for arbitrary corruption of n bits. Under uniform valid-to-valid corruption of N states every r-bit digest misses at least (N - 2^r)/(2^r (N - 1)). Dropping the last clause of (2): a fault-event indicator (a sensor that fires on the physical fault and never in a correct run) detects that a fault occurred with no information about the intended state; its price is its coverage of the fault mechanism, which the digest floor does not bound, and it does not say what the state should be. Coverage is a property of a mechanism and a fault model together",
  "evidence": [
    "Theorems 1-4 with complete proofs, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L01-L20-L24.md` section L01 `[reasoned]`",
    "Exhaustive and exact checks: the characterization over 358 world sets with every detector; the total-variation bound; the counting bound for N <= 7, r <= 2; chromatic numbers of the up-to-2-flip graphs for n = 2..5 (4, 4, 8, 8); Hamming(7,4) undetected error patterns by weight (0, 0, 7/35, 7/35, 0, 0, 1) `[computed: 2026-11-30-formal-wp1-proofs-L01-L20-L24/l01_redundancy.py]`",
    "wp1's argument, SC section 3.7 and section 8 row 1 `[source]`. SC section 3.3's 'a b-bit digest misses a random corruption with probability about 2^-b' is the exact minimum over all b-bit digests for uniform corruption of a dense 64-bit state `[computed]`",
    "Corrections to wp1's wording: invariants shrink the valid set and are not a second source; a detector allowed false alarms can beat chance on atypical valid states with no side information `[computed]`",
    "Instances: WP1-L06 is assumption (2) failing; WP1-L02 and WP1-L35 are common mode `[reasoned]`",
    "Verification: side information that is constant in every correct run, and so independent of the intended state, detects a valid-to-valid corruption with zero false alarms when the fault changes it; hence the last clause of (2) `[computed: 2026-11-30-formal-wp1-proofs-L01-L20-L24/verify_adversarial.py V1]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L01-L20-L24.md, from wp1 WP1-L01 (SC section 3.7, section 8 row 1)"
}
```

---

## L20. Lock state is not observable through a convention-free machine interface

### L20.1 What wp1 claims

"Rules out: deriving guest-level facts such as 'a lock is held' from outside an arbitrary guest, without guest cooperation or knowledge of its layout. In the stronger form: a sound, non-constant 'no lock held' predicate computed from machine state and trap history alone, for a guest whose lock acquisition is an ordinary memory write. Rests on: … two executions that differ only in what a word means are equivalent to the observer." wp1 asks for "a formal statement of the interface and the trace-equivalence proof" [source: wp1 §4, WP1-L20]. GT's version adds: "A sound predicate that reads no guest semantics must answer 'maybe held' after any guest store, which is the constant predicate. … This is a limit of the interface, not of effort" [source: GT §4, "Why no hypervisor-only lock predicate exists"; GT §8 row 1].

### L20.2 Model T (the convention-free interface)

- **Machine.** Words `W` (finite, `|W| ≥ 1`), values `B` (`|B| ≥ 2`), and a reference memory `m₀ ∈ B^W` that the observer knows to be lock-free, for example the boot image.
- **Run.** A finite trace over the events `st(w, v)` (store), `ld(w)` (load) and `trap(ρ)` (a trap with its architectural state: cause, pc, registers). Several harts can be modelled by tagging events with a hart id, and nothing below changes. `mem(τ)` is the memory after `τ`, starting from `m₀`.
- **Interface.** A view map `π`. The *full* view is `π = id`: the observer sees every event, which is more than any hypervisor sees. Any real interface, such as trap history and registers, or memory at the trap plus trap history, is a coarsening `π = f ∘ id`.
- **Lock convention** `λ`: the meaning of the bytes, which the interface does not carry. It defines `held_λ(τ) ∈ {0, 1}`. Two admissible classes:
  - *Event form* `Λ_E`, the literal reading of "acquisition is an ordinary memory write". Each word is either not a lock, or a lock with a nonempty set `Acq_w ⊆ B` of acquire values. A store to `w` of a value in `Acq_w` acquires; any other store to `w` releases. Locks start free. `held_λ(τ)` holds if some lock word's last store in `τ` is an acquire.
  - *State form* `Λ_S`, the most an observer could hope for with a known lock-free image. For a set `L ⊆ W` and a set `H ⊆ B^L` with `m₀|_L ∉ H`, `held_λ(τ) ⇔ mem(τ)|_L ∈ H`.
- **Predicate.** `P : views → {CLEAR, MAYBE}`. It is **sound** for `(π, Λ)` if `P(π(τ)) = CLEAR ⇒ ¬held_λ(τ)` for every trace `τ` and every `λ ∈ Λ`.

"Reads no guest semantics" is formalized as soundness for *every* convention in the class. The observer may see code bytes as bytes, but it may not take a convention from them. Model W below is the alternative in which it does.

### L20.3 Statement and proof

**Theorem 5 (lock state through a convention-free interface).** For every interface `π` and each class `Λ ∈ {Λ_E, Λ_S}`, the maximal sound predicate is

  `P*(v) = CLEAR ⇔ ¬held_λ(τ) for every τ with π(τ) = v and every λ ∈ Λ`,

and it has a closed form:
(a) for `Λ_E`, `P*(v) = CLEAR` if and only if no trace with view `v` contains a store;
(b) for `Λ_S`, `P*(v) = CLEAR` if and only if every trace with view `v` ends with memory equal to `m₀`.

On the full view, `P*` clears exactly the store-free runs in (a) and exactly the runs that end at `m₀` in (b). A coarser interface clears no more. For a randomized predicate that must be sound with probability at least `1 − ε`, the probability of CLEAR is at most `ε` on every view that `P*` marks MAYBE.

*Proof.* Maximality: a sound `P` with `P(v) = CLEAR` has `¬held_λ(τ)` for all `τ ∈ π⁻¹(v)` and all `λ`, so `P ≤ P*`. `P*` is sound by construction.
(a) Suppose some `τ ∈ π⁻¹(v)` contains a store. Take a word `w` that `τ` stores to, and let `u` be the value of the last store to `w`. The convention `λ` with `Acq_w = {u}` and no other lock word is in `Λ_E` and has `held_λ(τ) = 1`. So `P*(v) = MAYBE`. Conversely, if no trace in `π⁻¹(v)` stores, no lock word has a last store under any `λ`, so nothing is held.
(b) Suppose some `τ ∈ π⁻¹(v)` has `mem(τ)[w] = u ≠ m₀[w]`. Then `λ = (L = {w}, H = {u})` is in `Λ_S`, since `u ≠ m₀[w]`, and it holds a lock. Conversely, if every such `τ` ends at `m₀`, then `mem(τ)|_L = m₀|_L ∉ H` for every `λ`.
The randomized case: on a view that `P*` marks MAYBE, some `τ` and `λ` have a lock held, so `Pr[CLEAR] ≤ ε` there. ∎ `[reasoned]`

The trace equivalence wp1 asked for is the pair in step (a): the same trace `τ`, under the convention with no locks and under the convention `{w : Acq = {u}}`. The view is identical and the hazard differs. Trap history adds nothing, because traps are events in the same trace and carry no convention `[reasoned]`.

### L20.4 Verdict on wp1's and GT's wording

1. **"No sound, non-constant predicate" is false on some interfaces and true on the one wp1 names.** (Corrected in verification. The first version said "false as worded" without qualification.) On the full view `P*` is sound and non-constant: it clears every store-free run (a), or every run that ends at the reference image (b). But wp1 fixes the interface: "machine state and trap history alone". Under the event reading, which is wp1's literal one, every view of the form (final memory, trap history) with no instruction count is also produced by a run that contains a store, because a store of the value a word already holds can be inserted. So `P*` is the constant MAYBE there, and wp1's wording is exactly right. With an exact instruction count, `P*` clears only runs in which every executed instruction trapped [computed: `verify_adversarial.py` V3]. Under the state reading, the same interface clears the views whose memory equals the reference image [computed: V3]. The true statement is Theorem 5's closed form, for whatever interface is fixed. On a running guest, every state that matters to the gate is past its first store and away from its boot image, so the predicate is constant there, but only there `[computed: 40 of 820 traces cleared in the event form, none of them with a store; 224 of 820 cleared in the state form, 184 of them with stores that restored m₀]`.
2. **GT's "must answer 'maybe held' after any guest store"** is exactly right for the event form. For the state form it is slightly too strong: a store that restores the reference value can be cleared `[computed]`.
3. **The impossibility needs assumption (1) explicitly.** If the view includes the code and the observer may interpret it, the result changes (model W). GT's "machine state … alone" does not exclude this. The statement must say *convention-free* `[reasoned]`.
4. **AF's general form** ("for an arbitrary guest, without guest cooperation or layout knowledge" [source: AF §8 row 1]; "knowledge of its layout" is wp1's paraphrase) is, as worded, the same theorem: cooperation and layout knowledge are exactly the assumptions it drops. (Verification note: Theorem 5 is proved for lock state only. For another guest-level fact the same proof applies when that fact's admissible conventions are free in the sense of T2. Facts the hart latches, such as trap origin, are not of that kind and are not guest-level facts `[reasoned]`.) Under the doc's definitions it is therefore not an engineering constraint. Its engineering content is the cost and trust of the ways around, which wp1 already files as WP1-L26 (cost of exact trap history) and WP1-L27 (hardware fault-context register, an open question). The recommendation is not to file AF's row separately, and to carry its content in this entry's "stays open" `[reasoned]`.

### L20.5 Model W: what happens when the convention is visible

- **W1. A known guest with a fixed, documented convention.** If the view includes the code and the class is "guest `K` with its static convention `λ_K`, plus unknown guests", then `P_K(v) = CLEAR ⇔ (code = K) ∧ ¬held_{λ_K}(v)` is sound and clears runs that contain stores. On the toy, it is sound on all 53,300 (guest, trace) pairs and clears 593 store-carrying traces for `K` `[computed]`. This is the "weak semantic gap", which the VMI literature calls "the largely solved engineering challenge of generating VMI tools" [source: Jain, Baig, Zhang, Porter, Sion, "SoK: Introspections on Trust and the Semantic Gap", IEEE S&P 2014, §V.D]. For a real guest its cost is high. On wp1's example Linux build, GT found that a held mutex leaves the preemption count unchanged, so "no lock held" is a universal negative over all lock objects that no bounded read establishes [source: GT §3.1, citing the kernel and config lines; those lines were not re-opened here]. And the data read is written by the guest being repaired. That brings in L01 (a corrupted lock word is a valid-to-valid corruption) and, against a hostile kernel, L24.
- **W2. All programs, with the hazard defined by behaviour.** The hazard that matters for a patch is: "if the faulting context does not run its remaining code, some other context will wait forever on a word the faulting context last wrote". Deciding this exactly over all programs is undecidable. *Reduction from the halting problem:* for a Turing machine `M`, build the program `p_M`. Its context A stores 1 to `w` and then traps; its unrun remainder would store 0 to `w`. Its context B simulates `M` on a blank tape and, if `M` halts, spins while `mem[w] ≠ 0`. At the trap, the view (code, memory, trace) is computable from `M`. If A's remainder is skipped, B waits forever if and only if `M` halts. A total, exact decider for the hazard would decide halting `[reasoned]`. This is an instance of the register's D-6, "Rice's theorem and the halting problem" [source: doc, Limits register]. The primary source for the halting problem (Turing 1936) was not opened here `[unverified]`, and Rice 1953 could not be fetched (HTTP 403). Sound non-trivial predicates still exist in W2: `P_K`-style recognizers, and `MAYBE` everywhere else. So the white-box impossibility rules out *exactness*, not soundness with non-triviality. **Merge W2 as a note on D-6**, not as a new entry.
- **Against a hostile kernel, model T applies even when the layout is known.** The adversary picks its own convention. It can take a "lock" on any word, so assumption (2) holds whatever layout the owner believes. The VMI literature reports the same: "Under DKSM, a malicious OS actively misleads VMI tools in order to violate a security policy", and "The strong semantic gap problem is, to our knowledge, unsolved" [source: Jain et al. 2014, §V.D]. The SoK cites DKSM as Bahram et al., SRDS 2010, pp. 82–91 [source: Jain et al. 2014, ref. 23]. That settles the venue GT §11 left unconfirmed; DKSM itself was not opened `[unverified]`.

### L20.6 Assumptions, and the ways around

| # | Assumption | Way around (drops it) | What it costs or leaves |
|---|---|---|---|
| T1 | The interface carries no lock convention | Convention knowledge for a known, white-box or cooperating guest (W1) | A universal negative over all lock objects, and per-build layout. Guest-written data is trusted only at TL0 or TL1 (GT §6), and its corruption falls under L01. A hostile kernel defeats it (L24) |
| T2 | Convention freedom: any store can be an acquisition | An architecturally visible lock primitive, or a hardware-filled lock-state register (doc, Register map: "lock and interrupt state … Filled by hardware on a trap" [source: doc, Hardware → Register map]; how hardware learns this is WP1-L27, an open question) | Helps only guests that use the primitive. Plain-word locks remain under a hostile kernel |
| T2′ | The class contains conventions on every word | Restrict the class: the guest declares its lock words [computed: P* then clears 219 store-carrying traces in the toy] | The declaration is a guest claim (L24) |
| T3 | Soundness for every admissible guest | None acceptable for a safety gate. A predicate that is sound only on a distribution of guests gives no guarantee for the guest at hand | — |
| — | The *need* for the predicate | Grants that do not depend on lock state: owner-marked, entry-state-independent patch sites, sealed by the hypervisor [source: GT §5.2; doc open decision 2 as GT quotes it] | The marking is an unverifiable owner claim (WP1-L28) |

### L20.7 Category

**Mathematical impossibility (relative to the stated interface).** Theorem 5 is a theorem. It forbids a sound, non-trivial lock predicate under T1 to T3, and no engineering progress changes that under those assumptions. The rows above are the sidesteps, and each changes an assumption [source: doc, rule 2; Limits register: "only sidestepped by changing their assumptions"]. It is not a "mathematical result" in F-D5's sense, because it forbids rather than bounds. The engineering constraint the doc's rule 3 makes a research objective is the cost of the sidesteps (T1 via W1, T2 via hardware). Those are WP1-L26 and WP1-L27, and they should stay separate entries. The fact that the register's own D-6 (Rice) is also a mathematical impossibility that a restriction escapes is consistent with this: the category records what kind of statement it is, not how easy the sidestep is `[reasoned]`.

### L20.8 Executable checks — [`l20_lock_observation.py`](2026-11-30-formal-wp1-proofs-L01-L20-L24/l20_lock_observation.py), output [`l20_lock_observation.out`](2026-11-30-formal-wp1-proofs-L01-L20-L24/l20_lock_observation.out)

- **T1.** Theorem 5's closed forms, exhaustive. Configurations: 2 words × 3 values, at two reference images; and 3 words × 2 values. Traces up to length 3 (820 and 1,111 traces). Every convention: 64 in the event form, 271 or 15 in the state form, the latter including two-word conventions `[computed]`.
- **T2.** Coarser views: traps plus instruction counts; final memory plus trap count plus run length `[computed]`. (Verification: the run length is load-bearing. Without it, under the event reading, `P*` is constant: `verify_adversarial.py` V3.)
- **T3.** `P*` is non-constant, which refutes the literal wording `[computed]`.
- **W.** The known-guest counterexample `P_K` `[computed]`.
- **R.** The restricted class (T2′) `[computed]`.

The halting reduction (W2) is not computable and is `[reasoned]` only.

### L20.9 Proposed register entry

```json
{
  "id": "L120",
  "title": "Lock state is not observable through a convention-free machine interface",
  "category": "mathematical-impossibility",
  "rules_out": "A sound 'no lock held' predicate on a guest's machine-level view (every store, load, trap and register value, or any coarsening of it such as trap history and registers) that clears more than trivial views. When lock acquisition can be any ordinary store, the best sound predicate clears exactly the views that no store-carrying run produces; when lock state is any function of memory that is free at a known reference image, exactly the views all of whose runs end with memory equal to that image. On an interface that shows final memory and trap history but no instruction count, the first case clears nothing. A randomized predicate sound with probability 1 - eps clears every other view with probability at most eps",
  "rests_on": "(1) The interface carries no information about the guest's lock convention: which words are locks, which values mean held. (2) Convention freedom: for every word and value there is an admissible guest in which a store of that value to that word acquires a lock, i.e. acquisition is an ordinary memory write. (3) Soundness is required for every admissible guest. When the code is visible and fixes the convention, (1) fails: for one known guest with a static convention the predicate is computable from memory, while over all programs deciding the patch hazard exactly (another context will wait forever on a word the faulting context holds) is undecidable by reduction from the halting problem, an instance of D-6",
  "stays_open": "Convention knowledge for a known, white-box or cooperating guest (the weak semantic gap), which makes the fact derivable at an engineering cost (a universal negative over all lock objects; on wp1's example Linux build no bounded read establishes it for sleeping locks) and only at guest-data trust; a hostile kernel defeats it by choosing its own convention (L124). An architecturally visible lock primitive or a hardware-filled lock-state register (wp1 WP1-L27, open), useful only for guests that use it. A guest that declares its lock words, which is a claim (L124). Removing the need: grants that do not depend on lock state, such as owner-marked, entry-state-independent patch sites sealed by the hypervisor (wp1 GT section 5.2)",
  "evidence": [
    "Theorem 5 with complete proof; the white-box reduction from the halting problem; `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L01-L20-L24.md` section L20 `[reasoned]`",
    "Exhaustive check of both closed forms over every trace up to length 3 and every convention on 2-3 words, coarser views, the known-guest counterexample and the restricted class `[computed: 2026-11-30-formal-wp1-proofs-L01-L20-L24/l20_lock_observation.py]`",
    "wp1's 'no sound, non-constant predicate' holds on its own interface (machine state and trap history, no instruction count) under the event reading, and fails on interfaces that reveal a store-free run and under the state reading; the true statement is the closed form `[computed: l20_lock_observation.py T3; verify_adversarial.py V3]`",
    "Weak versus strong semantic gap; DKSM; the strong gap 'to our knowledge, unsolved': Jain, Baig, Zhang, Porter, Sion, SoK: Introspections on Trust and the Semantic Gap, IEEE S&P 2014, sections V.C-V.D `[source]`",
    "On wp1's example Linux build a held mutex leaves the preemption count unchanged: GT section 3.1 `[source: GT; its kernel line citations not re-opened here]`. [Details of an unresolved upstream issue are kept in the project's private repository.]",
    "Halting problem, primary source (Turing 1936) not opened `[unverified]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L01-L20-L24.md, from wp1 WP1-L20 (AF section 8 row 1; GT section 4 and section 8 row 1)"
}
```

---

## L24. Guest claims cannot ground a grant against a hostile guest

### L24.1 What wp1 claims

"Category: GT says 'Mathematical impossibility, as an instance of self-certification'. … Rules out: treating a hazard as absent, at the trust level needed to act, on the basis of data the adversary writes, however that data is checked. Rests on: the adversary controls every input to the check. … Open: sealed code paths that are the only writers [unverified detail]; even then the value shows that the primitives ran, not that the state is consistent." [source: wp1 §4, WP1-L24] GT's row reads: "Any `ABSENT` at or above TL2 derived from data the adversary writes, however checked" [source: GT §8 row 2]. GT's invariant G-1 is `Allowed(N, G) ⊆ Allowed(N, ⊥)`, with a proof sketch that a policy built from the two condition forms satisfies it [source: GT §3.2].

### L24.2 Model G

- **Realizable states.** `R`: everything the adversary can bring about at the decision point of one event. Under M-k (a malicious guest kernel, GT §2) that is any state of its partition.
- **Non-guest observation** `N : R → 𝒩`: hart-latched trap state, hypervisor-observed state and history, owner-signed sealed data, the policy (TL2 to TL4, GT §6). The adversary may choose these values, but it cannot make them misreport the machine.
- **Guest claim** `C : R → 𝒞`: guest memory read as data structures, hints, guest-written counters (TL0 and TL1).
- **Hazard** `H : R → {0, 1}`: the ground truth the gate needs, for example a lock held under the guest's actual discipline.
- **Rule** `V : 𝒩 × 𝒞 → [0, 1]`: the probability of granting, that is, of treating the hazard as absent. Its coins are private to the monitor. "However that data is checked" means `V` is *arbitrary*: consistency checks, cross-validation, a learned classifier, unbounded computation.
- **ε-sound:** `V(N(s), C(s)) ≤ ε` for every `s ∈ R` with `H(s) = 1`. Sound means ε = 0.
- **`n` certifies absence** if `n ∈ N(R)` and every `s ∈ R` with `N(s) = n` has `H(s) = 0`. The claim-free rule is `V_⊥(n, c) = [n certifies absence]`.
- **Detachability (D):** for every `s ∈ R` with `H(s) = 1` and every `c' ∈ 𝒞`, there is an `s' ∈ R` with `H(s') = 1`, `N(s') = N(s)` and `C(s') = c'`. This is the precise content of "the adversary writes the data": in a hazardous state it can present any claim without changing what the monitor observes directly.

### L24.3 Statement and proof

**Theorem 6 (claims cannot ground a sound grant).** Under (D), for every rule `V` and every `ε ∈ [0, 1)`: `V` is ε-sound if and only if `V(n, c) ≤ ε` for every realizable `n` that does not certify absence and every `c ∈ 𝒞`. Hence, for ε = 0:
(a) every sound rule grants only where `n` alone certifies absence: `V(n, c) = grant ⇒ V_⊥(n) = grant` on realizable `n`;
(b) `V_⊥` is sound;
(c) the union of the grant sets of all sound rules is the grant set of `V_⊥`. Reading guest claims can add vetoes and never a sound grant.

*Proof.* (⇐) A hazardous state `s` is a witness that `N(s)` does not certify absence, so `V(N(s), C(s)) ≤ ε`. (⇒) Let `n` be realizable and not certifying. Then some `s ∈ R` has `N(s) = n` and `H(s) = 1`. For any `c`, (D) gives a hazardous `s'` with `N(s') = n` and `C(s') = c`, and ε-soundness at `s'` gives `V(n, c) ≤ ε`. Claim (a) is the case ε = 0. Claim (b) holds because every hazardous state has a non-certifying `N`. Claim (c) follows from (a) and (b). ∎ `[reasoned]`

**Corollary 6.1 (the forced form of G-1).** Under (D), every sound policy satisfies `Allowed_P(n, c) ⊆ Allowed_{V⊥}(n)`. GT's G-1 compares a policy with *itself* at `⊥`, and soundness does not force that: a sound policy may deny at `⊥` for its own reasons. What soundness forces is domination by the best claim-free rule. GT's design invariant points the right way, and Theorem 6 shows that against M-k no sound policy can point the other way. It also widens the premise of GT question 8. GT observes that under its `strict` policy the restrict-only readers "cannot add a permitted action" [source: GT §9, question 8]. Theorem 6(c) shows the same holds for *every* policy sound against M-k. Whether to run the readers for their vetoes, which matter under F, remains the owner's question `[reasoned]`.

**Corollary 6.2 (with Theorem 5).** Against a hostile kernel, take the full machine-level view as the non-guest observation `N`. Raw bytes are N data in GT's split; only their meaning is G. The adversary chooses its own lock convention, so T1 and T2 hold whatever layout the owner believes. By Theorem 5, the only `n` that certify "no lock held" are views of store-free runs. (Corrected in verification. The first version added "or memory equal to the reference image". That certifies only if lock state is known to be a function of memory alone, the state reading. A hostile kernel may use an event-reading convention, and for the union of the two classes only store-free runs are cleared [computed: `verify_adversarial.py` V4].) By Theorem 6, no claim enlarges that set. So a rule sound against M-k never passes the lock gate on a running guest. This is the formal reason behind GT §5.2's replacement of the lock gate by an entry-state-independent owner marking. Under M-k the lock hazard is mostly self-harm, which is why GT's `strict` policy can drop it. Under F (a faulty guest), the relevant entries are W1 and L01, not L24 `[reasoned]`.

### L24.4 Verdict on wp1's wording

1. **True** in model G under (D): Theorem 6. "However that data is checked" is exact: `V` is arbitrary.
2. **"Rests on: the adversary controls every input to the check" is imprecise.** Read literally, it would make the non-guest observation adversarial too, and then only a world without hazards permits any grant. The adversary does *choose* N values, such as the faulting pc and registers. The operative assumption is detachability: the claim can be set independently of the hazard and of N. An input the adversary controls but cannot detach from the hazard can ground a grant. A counter written only by sealed code is one example (L24.5) `[computed: G3]`.
3. **"At the trust level needed to act" is circular as GT words it.** TL2 is *defined* by source class ("owner-signed data, verified and sealed" [source: GT §6]), so "no `ABSENT` at TL2 from adversary data" is true by definition. Theorem 6 gives the substantive content: ε-soundness against the adversary `[reasoned]`.
4. **"An instance of self-certification" (L6) is wrong.** L6 rests on Gödel's second incompleteness theorem and Löb's theorem. Gödel II: "Assume F is a consistent formalized system which contains elementary arithmetic. Then F ⊬ Cons(F)". A formal system's axiom set must be "finite or at least decidable", and "for the standard proofs of the second theorem, something like PRA, at a minimum, is needed" [source: Stanford Encyclopedia of Philosophy, "Gödel's Incompleteness Theorems", §3.1, §1.1, §1.2.1]. Löb's theorem: PA proves `Prov(⌜B⌝) → B` only if PA proves `B`. Its proof uses the derivability conditions and the diagonal lemma [source: SEP, "Provability Logic", §1, §4.1]. The primary papers (Gödel 1931; Löb, JSL 20, 1955, as the SEP cites it) were not opened `[unverified]`. Theorem 6 uses none of these hypotheses. There is no arithmetic, no provability predicate, no self-reference and no consistency. It holds for a monitor with one bit of output deciding about a two-state guest (G1's smallest cases). Nor is the monitor certifying *itself*: the guest is the one vouching for itself. The family resemblance, "the party under scrutiny cannot be the only source of the evidence", is an analogy. The proof is a one-step indistinguishability argument, and the ways around differ. L6 is sidestepped by an external or stronger trust base. L24 is sidestepped by any input outside the adversary's control, or by a weaker adversary `[reasoned]`.
5. **Consequence for wp1 §5.** wp1 lists L24 among the entries that "depend on entries not yet filed … lean on … the audit's … L6". Theorem 6 is self-contained, so L24 can be filed whether or not L6 is. The same reasoning makes **WP1-L37** (self-measurement: "an artefact vouching for its own identity") an instance of Theorem 6, not of L6, where the claim is the reported hash and the hazard is "not the artefact it claims to be". WP1-L23 is left to its owner `[reasoned]`.
6. **"Even then the value shows that the primitives ran, not that the state is consistent"** is right, and G3 makes it exact. A counter whose only writer is sealed code certifies the sub-hazard "no lock taken through the sealed primitives" (`h_s`). It never certifies `h_s ∨ h_p`, because the adversary can also lock a plain word (`h_p`) `[computed]`. (Added in verification. G3 assumes `c = h_s` exactly. That needs two more conditions: the sealed primitive is entered only at its entry points, and no decision falls between its lock store and its counter update. GT itself notes that "a corrupted kernel may jump into the region" [source: GT §5.2]. A hostile kernel that enters past the update, or a fault between the two steps under F, makes `(h_s = 1, c = 0)` reachable. Then no sound rule grants on the claim, even for `h_s` [computed: `verify_adversarial.py` V7].)

### L24.5 Assumptions, and the ways around

| # | Assumption | Way around (drops it) | What it gives |
|---|---|---|---|
| D | Detachability: in a hazardous state, any claim value without changing N | (i) Inputs the adversary cannot set: hart-latched and hypervisor-observed state, write tracking that the hypervisor records into its history, owner-signed sealed data, attestation keyed outside the partition (all of them N, TL2+). (ii) Claims bound by mechanism: a sealed sole writer certifies only the sub-hazard it maintains (G3), and only if it is entered at its entry points and is atomic with respect to the decision (verification, V7). (iii) Timing-based software attestation, in which the adversary cannot produce the claim fast enough from a hazardous state `[unverified: SWATT 2004, Pioneer 2005 and their critiques not opened]` | (i) the full N-based grant set `V_⊥`; (ii) grants about `h_s` only |
| Adv | The adversary is worst-case (M-k) | **F**, random faults: a checked claim grounds a grant with a stated error probability. With one claim bit and `b` check bits under uniform corruption, the probability is `1/(2^{1+b} − 1)`, against 1 under M-k [computed: G4; by enumeration for b = 1 to 6 in `verify_adversarial.py` V6]. General bounds are L01's Theorems 3 and 4. (Added in verification. That is the probability that a *corrupted* PRESENT claim is accepted. Suppose the claim is uncorrupted but stale, because the fault fell between the lock store and the claim update. It is then accepted whatever `b` is. So under F the grant's error probability is at least the probability of a stale claim at the fault, which no check bits reduce [reasoned; the reachable states are computed in V7].) **M-u**, malicious user space: kernel-written data is not adversary-written, except content the kernel forwards [source: GT §2] | Probabilistic grants under F; deterministic grants against M-u only |
| S | Soundness in the worst case | An owner-signed policy that accepts guest data (GT's `guest-ok`, with `guest_trusted` logged) [source: GT §6–7] | Not a sidestep: a logged choice to accept the risk |
| V | The verdict depends only on N, the claim and private coins | None; there is nothing else to read | — |
| — | The *need* to grant on a guest-semantic hazard | Grants from N alone: G-1 with owner marking and sealing (GT §5.2) | GT's confinement claim (GT §5.3), with GT's own residue R-1 to R-9 |

### L24.6 Category

**Mathematical impossibility.** Theorem 6 is a theorem that forbids something: a sound grant from detachable claims beyond what N certifies. Engineering cannot remove it under (D) and worst-case soundness. The rows above are the sidesteps [source: doc, rule 2; Limits register]. It is a logical consequence of the model in the same sense as formal's L10, which is categorized as a mathematical impossibility "(a logical consequence)" [source: `2026-11-30-formal-entries.md`, L10]. It is not filed *as an instance of L6* (L24.4 item 4), and its category does not depend on L6's. Under F-D5 it stays a mathematical impossibility, because it forbids rather than bounds.

### L24.7 Executable checks — [`l24_guest_claims.py`](2026-11-30-formal-wp1-proofs-L01-L20-L24/l24_guest_claims.py), output [`l24_guest_claims.out`](2026-11-30-formal-wp1-proofs-L01-L20-L24/l24_guest_claims.out)

- **G1.** Theorem 6, exhaustive in the product form of (D). The toy has 3 observation values × 2 hazard values, giving 63 nonempty realizable relations, and 3 × 3 (n, c) cells, giving 512 rules. That is 5,320 (relation, sound rule) pairs. Every sound rule is dominated by `V_⊥`, `V_⊥` is sound, and `V_⊥` is the union of all sound rules `[computed]`.
- **G2.** The randomized case: 2,000 random exact rules, 160 of them sound, none violating Theorem 6 `[computed]`.
- **G3.** The sealed sole writer. Some sound rule grants on the claim for `h_s`; no sound rule grants for `h_s ∨ h_p`. This is also the check that (D) is doing the work: without it, a claim *can* beat `V_⊥` `[computed]`.
- **G4.** F against M-k for a one-bit claim with 4, 8 and 16 check bits `[computed]`.

### L24.8 Proposed register entry

```json
{
  "id": "L124",
  "title": "Guest claims cannot ground a grant against a hostile guest",
  "category": "mathematical-impossibility",
  "rules_out": "A decision rule that treats a hazard as absent on the strength of data a hostile guest writes, however that data is checked, while staying sound (never granting in a hazardous state, or granting with probability at most eps). Every sound rule grants only where the non-guest observation alone excludes the hazard, so reading guest claims can add vetoes and never a sound grant",
  "rests_on": "(1) Detachability: in every hazardous state the adversary can present every claim value without changing the non-guest observation; this is what 'data the adversary writes' means, and it holds for guest memory read as data structures and for hints under a malicious guest kernel. (2) Soundness is required against every state the adversary can bring about. (3) The verdict depends only on the non-guest observation, the claim and coins private to the monitor. Nothing about arithmetic, provability or self-reference is assumed: the result holds in a two-state model and is not an instance of L6 (Goedel II, Loeb)",
  "stays_open": "Inputs the adversary cannot set: hart-latched and hypervisor-observed state, write tracking recorded by the hypervisor, owner-signed sealed data, attestation keyed outside the partition. Claims bound by mechanism: a counter whose only writer is sealed code certifies 'no lock taken through the sealed primitives', never 'no lock held', since the adversary can lock a plain word; and it does so only if the primitive is entered at its entry points and no decision falls between its lock store and its counter update. A weaker adversary: under random faults a checked claim grounds a grant whose error probability includes both the chance that a corrupted claim passes the check (priced as in L101) and the chance that an uncorrupted claim is stale at the fault, which no check removes; under a malicious user space, kernel-written data is not adversary-written except content the kernel forwards. Timing-based software attestation (unverified). Removing the need: grants from the non-guest observation alone (wp1 GT invariant G-1 with owner-marked, sealed patch sites, GT section 5.2)",
  "evidence": [
    "Theorem 6 and Corollaries 6.1-6.2 with complete proofs, `architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L01-L20-L24.md` section L24 `[reasoned]`",
    "Exhaustive check over 63 realizable relations and all 512 rules on a 3x3 toy; randomized rules; the sealed sole writer (a claim bound by mechanism beats the claim-free rule only for the sub-hazard it maintains); random faults against a hostile guest `[computed: 2026-11-30-formal-wp1-proofs-L01-L20-L24/l24_guest_claims.py]`",
    "Not an instance of L6: Goedel II needs a consistent, effectively axiomatized system containing elementary arithmetic (SEP, Goedel's Incompleteness Theorems, sections 1.1, 1.2.1, 3.1); Loeb's theorem is about PA with the derivability conditions and the diagonal lemma (SEP, Provability Logic, sections 1, 4.1) `[source]`; primary papers not opened `[unverified]`",
    "GT invariant G-1 and its proof sketch, GT section 3.2; trust levels, GT section 6 `[source]`. Theorem 6 shows the direction of G-1 is forced by soundness against a malicious kernel",
    "[Details of an unresolved upstream issue are kept in the project's private repository.]",
    "Verification: Theorem 6's iff on every relation over 2 x 2 x 2 states that satisfies (D) on its hazardous part, with the non-hazardous part arbitrary; a sealed counter certifies its sub-hazard only when entered at its entry points and atomic with respect to the decision `[computed: 2026-11-30-formal-wp1-proofs-L01-L20-L24/verify_adversarial.py V5, V7]`"
  ],
  "status": "proposed",
  "origin": "architecture/limits-register/proposals/2026-11-30-formal-wp1-proofs-L01-L20-L24.md, from wp1 WP1-L24 (GT section 8 row 2, section 3.2)"
}
```

---

## Cross-entry notes for the curator

- **L101, L120 and L124 compose.** Under F, guest data about a lock can be wrong in a valid-to-valid way, and L01 says only redundancy catches that. Under M-k, Theorem 6 says the data cannot help at all, and Theorem 5 says the machine view alone does not settle lock state. Both lead to GT's structural answer: no grant rests on a guest-semantic predicate `[reasoned]`.
- **Merges proposed.** Model W2 (exact white-box decision of the patch hazard) should be a note on D-6. AF's "Guest-semantic observation" row should be folded into L120. WP1-L06 should cross-reference L101 as an instance. WP1-L37 should cross-reference L124 as an instance. L124 should no longer be listed as depending on L6 `[reasoned]`.
- **Not done here.** The derivation of WP1-L23 from L6, which belongs to another file. Any reading of the primary logic papers, Turing 1936, Rice 1953 (fetch refused with HTTP 403), DKSM, or the software-attestation papers; each is tagged `[unverified]` where it is used.

## Sources opened in this session

| Source | Where | Used for |
|---|---|---|
| Jain, Baig, Zhang, Porter, Sion, "SoK: Introspections on Trust and the Semantic Gap", IEEE S&P 2014 | `ieee-security.org/TC/SP2014/papers/SoK_c_IntrospectionsonTrustandtheSemanticGap.pdf`, §V.C, §V.D, Table III, Table IV, §VI.A–B, ref. 23 | L20 W1 and the hostile-kernel case; DKSM's venue |
| Stanford Encyclopedia of Philosophy, "Gödel's Incompleteness Theorems" | `plato.stanford.edu/entries/goedel-incompleteness/`, §1.1, §1.2.1, §3.1–3.3; quoted phrases checked against the page's HTML | L24.4 item 4 |
| Stanford Encyclopedia of Philosophy, "Provability Logic" | `plato.stanford.edu/entries/logic-provability/`, §1, §4.1; quoted phrases checked against the page's HTML | L24.4 item 4 |
| wp1's limits file and SC, AF, GT on `origin/ws/wp1` | as cited by section | the claims checked |
| Design doc export | Engineering philosophy (rules 2 and 3, Limits register), Hardware → Register map | categories; the hardware fault-context register |

## Verification

Adversarial verification, 2026-11-30, `formal` session, by a reviewer other than the author. Script: [`verify_adversarial.py`](2026-11-30-formal-wp1-proofs-L01-L20-L24/verify_adversarial.py), output [`verify_adversarial.out`](2026-11-30-formal-wp1-proofs-L01-L20-L24/verify_adversarial.out). Standard library, exact arithmetic. All checks pass `[computed]`.

### What was checked

- **Scripts.** All three were re-run with `python3 -I`. Each exits 0, and each output is byte-identical to the committed `*.out` `[computed]`.
- **wp1 and its sources**, re-read on `origin/ws/wp1`: WP1-L01, L02, L06, L20, L23, L24, L26 to L28, L35, L37 and §5; SC §3.2, §3.3, §3.7, §8; AF §3.4, §8; GT §2, §3.1, §3.2, §4, §5.2, §6, §8, §9 question 8. The design doc export: Engineering philosophy, Limits register, Register map, open decision 2. Every quotation in this file matches its source, except one phrase attributed to AF that was wp1's paraphrase; change 9 corrects it `[source]`.
- **SoK (Jain et al., IEEE S&P 2014)**, PDF opened. Three phrases are in §V.D: "the largely solved engineering challenge of generating VMI tools", "Under DKSM, a malicious OS actively misleads VMI tools in order to violate a security policy", and "The strong semantic gap problem is, to our knowledge, unsolved". Ref. 23 is Bahram et al., "DKSM: Subverting virtual machine introspection for fun and profit", SRDS 2010, pp. 82–91 `[source]`.
- **SEP, "Gödel's Incompleteness Theorems"**, HTML opened. "finite or at least decidable" is in §1.1. "for the standard proofs of the second theorem, something like PRA, at a minimum, is needed" is in §1.2.1. The statement of the second theorem quoted in L24.4 is in §3.1 `[source]`.
- **SEP, "Provability Logic"**, HTML opened. Löb's theorem, as L24.4 states it, is in §1. Its proof from Löb's derivability conditions and Gödel's diagonalization lemma is in §4.1. Löb 1955, *JSL* 20: 115–118, is in the bibliography `[source]`.
- **Proofs re-derived.** Theorems 1 to 6 and their corollaries were worked through. Theorem 3(b): Cauchy–Schwarz counts the empty classes, and the bound is tight for balanced `g` with `2^r | N`. Theorem 3(c): the pigeonhole count is tight. Theorem 4's chromatic numbers were confirmed by a second method: the independence number gives a lower bound, and a parity-check syndrome colouring gives an upper bound (V2). They agree with the values for the square of the hypercube as recalled `[unverified: literature not opened]`. The W2 halting reduction is a valid many-one reduction, provided the hazard is "waits forever on `w`": a context B that simulates a non-halting `M` forever is not waiting on `w` `[reasoned]`. Theorem 6 was re-checked with (D) imposed only on the hazardous part and an arbitrary non-hazardous part, and without (D) a sound rule beats `V_⊥` (V5).
- **Register entries.** All three JSON blocks validate against `../schema.json` (V8). The provisional ids do not collide with the sibling proof files (L108–L114, L115–L140 and L219, L123–L136) `[computed]`.

### Changes made to this file

1. **L01.2 gloss.** The first version read "`Z` carries nothing about `X` beyond `y`". This was replaced by the exact condition: the post-fault side information is a value some correct world with state `y` also produces. Checked by V1. An indicator that is constant in every correct run, and so independent of `X`, detects a valid-to-valid corruption with zero false alarms when the fault changes it `[computed]`.
2. **L01.4 item 5** was added: wp1's "no second source of information about what the state should be" is overstated where the fault event itself can be observed. Theorem 1 is unchanged.
3. **L01.5** gained row A2′ (fault-event indicators), and the closing paragraph now says that the Theorem 4 floor prices side information computed from the intended state, not fault-event indicators.
4. **L101:** `rules_out`, `rests_on` (2), `stays_open` and a new evidence line say the same. The summary row for L01 was updated.
5. **L20 verdict.** "'No sound, non-constant predicate' is false as worded" was qualified in the summary row, in L20.4 item 1 and in L120's evidence. V3 checked all three cases. On wp1's own interface (final memory and trap history, no instruction count), under the event reading, `P*` is the constant MAYBE, so wp1's wording is exactly right. With an instruction count, `P*` clears only runs in which every executed instruction trapped. Under the state reading, it clears the views that end at `m₀`. The first version's refutation holds only for the full trace, for views that carry a run length, and for the state reading `[computed]`.
6. **L20.8 T2.** The second coarse view in `l20_lock_observation.py` is final memory, trap count *and run length*. The run length was missing from the description, and it is load-bearing (change 5).
7. **L120 `rules_out`.** "exactly the views whose memory equals that image" became "exactly the views all of whose runs end with memory equal to that image". That is the closed form for views that do not show memory. A sentence was added on the interface without an instruction count.
8. **Corollary 6.2.** "or memory equal to the reference image" was removed as a certifying case against a hostile kernel. For the union of the event and state classes, only store-free runs are cleared, and a store that restores `m₀` is not (V4) `[computed]`.
9. **L20.4 item 4.** The phrase quoted as AF's was wp1's paraphrase. It is now quoted from AF §8 row 1. A note was added that Theorem 5 proves the lock case only.
10. **L24.4 item 6, L24.5 row D (ii), L124 `stays_open` and evidence.** The sealed sole writer certifies `h_s` only if the primitive is entered at its entry points and the decision never falls between its lock store and its counter update. GT §5.2 itself says "a corrupted kernel may jump into the region". V7 shows that entry past the update (M-k), or a fault between the two steps (F), makes `(h_s = 1, c = 0)` reachable, and then no sound rule grants on the claim `[computed]`.
11. **L24.5 row Adv (F) and L124 `stays_open`.** `1/(2^{1+b} − 1)` is the acceptance probability of a *corrupted* claim. A stale but uncorrupted claim, where the fault fell between the lock store and the claim update, passes any check, so the error under F is at least the probability of a stale claim `[reasoned]`. V6 confirms the formula by enumeration for b = 1 to 6 `[computed]`.
12. **Header.** The scripts line mentions the verifier's script.

### Problems reported, not changed

- **`l01_redundancy.py` check B, mislabelled output.** The script prints "|Z| = 1 (no side information) gives 0", but the check is `k == 1`, a one-point observation alphabet. With no side information and two or more states the advantage can be positive, as in this file's own anomaly example. The proof text is right. The label should read "one-point observation alphabet". The script was not edited here.
- **`l01_redundancy.py` check C** prints the bound clamped at 0. For `N < 2^r` the theorem's bound is negative and is never attained, so the "equal? True" rows compare against the clamped value. This is harmless.
- **`l20_lock_observation.py` T2, state reading, "final memory+trap count+length".** The expected value restates `P*`'s definition, so this row is tautological. The event-reading row is a real check.
- **`l24_guest_claims.py`.** G4 evaluates the formula rather than computing it; V6 now enumerates it. G1 and G2 test only the product form of (D); V5 extends them.
- **Category of Theorems 3 and 4 (L01.6).** The doc files the source coding theorem (D-8), a lower bound of the same shape, as a mathematical impossibility. By the doc's own precedent, then, Theorems 3 and 4 fall in the same category as Theorem 1. The recommendation (one entry, mathematical impossibility) is consistent with that. The rationale for the optional F-D5 split, "bounds without forbidding", does not separate Theorem 4 from D-8 `[reasoned]`. The L20 and L24 categories follow the doc's definitions, with D-6 as precedent.
- **L01, Theorem 2.** The verdict "overstated for detectors allowed false alarms" counts a prior over correct states as part of the detector's fixed knowledge, not as a second source. That is a modelling choice, and L01.2 makes it implicitly. Under the opposite reading, wp1's wording is not overstated on this point `[reasoned]`.
- **L20.2, "Several harts … nothing below changes".** This holds for the hazard "some lock is held". If the gate's hazard is "the faulting context holds a lock", and acquisitions are attributed to the storing hart, the closed form becomes "no store by the faulting context". That is still degenerate on a running guest `[reasoned]`.
- **L24.4 item 4.** It says "L6 is sidestepped by an external or stronger trust base", while formal's L6 says "an external or strictly smaller trust base". Each is right in its own sense: a stronger system can prove `Con(F)`, and in practice a small trusted checker checks a larger system. The curator should reconcile the wording.
- **"Holds in a two-state model" (L24.4, L124).** A non-trivial instance of (D) with two claim values needs at least two hazardous states and one non-hazardous state. "Two-state" is true of the hazard, not of `R`. A nit.
- **Still unverified, as tagged:** Turing 1936, Rice 1953, DKSM itself, SWATT and Pioneer, and the GT kernel-line citations.
