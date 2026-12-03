# Friction: eca.spec.uncertainty (BA64 and composition)

Component: `eca/core/ba64.py`, `eca/core/compose.py` (ref-impl, build phase).
Built against `eca.spec.uncertainty` 1.0.0-draft.3 (vendored reference
`formal_636a286`), `eca.engine` 1.0.0-draft.1, `eca.xf` 1.0.0-draft.2.

Each entry: contract and section, the issue, its consequence here, and the
change I would propose. Evidence tags as in the spec.

## F-U1. `max`/`min` on NaN are order-dependent in the reference

- **Contract:** uncertainty Rule 7.1 items 3 and 6; `reference.py`
  `norm_up/norm_down("max")`, `mat_inf_up/down`, `c4b(..., "max")`,
  `conjunction`.
- **Issue:** the reference takes these with Python's `max()`/`min()`. On a
  NaN the result depends on where it sits: `R.norm_up([nan, 1], "max")` is
  NaN, `R.norm_up([1, nan], "max")` is 1.0, `R.mat_inf_up([[1.0], [nan]])` is
  1.0, `R.conjunction("abs", [nan], [1.0])` keeps NaN `[computed: this
  session, in the tests and by hand]`. Silently dropping a NaN entry from an
  upper-bound norm is unsound (it hides an unbounded entry). Item 6 says a
  NaN in an upper bound is +inf, but the reference's `max` never reaches
  that rule.
- **Consequence here:** on NaN inputs only, these functions deviate from the
  reference: upper-bound maxima read NaN as +inf, lower-bound maxima raise
  `Inapplicable`, `c4b("max")` and `conjunction` read a NaN magnitude as +inf.
  Bit-identical to the reference everywhere else (tested, including signed
  zeros). `tests/test_ba64.py::test_max_norms_nan_conservative` pins the
  difference.
- **Proposal:** state in Rule 7.1 item 6 that `max` over upper bounds reads
  NaN as +inf, and that a NaN in a lower-bound `max` makes the rule
  inapplicable; change the reference accordingly and add a vector with a
  non-leading NaN.

## F-U2. The engine descriptor cannot state the subnormal mode

- **Contract:** eca.engine 1.0.0-draft.1 §5 (`ieee-rn` params `u`, `eta`)
  vs uncertainty §6.2 ("the engine's subnormal mode is a parameter of the
  `ieee-rn` error model in the engine descriptor").
- **Issue:** draft.1's `ieee-rn` has only `u` and `eta`, and its schema and
  reference have no `subnormals`. The FTZ/DAZ formulas also need `2^emin`,
  which is not a parameter. And `eta = 2^-1075` for binary64 is not a
  binary64 number, so it cannot be written exactly as a JSON number (it
  reads as 0 or as `2^-1074`).
- **Consequence here:** a flushing engine cannot announce it.
  `propagate` takes the mode at call time instead
  (`op_params={"subnormals": "ftz+daz", "format": ...}`), and the local-error
  functions take a format name rather than `(u, eta)`. Nothing on the wire
  records the mode, so a verifier cannot check it.
- **Proposal:** `ieee-rn` params `{format, subnormals}` with `format` a
  registry name (`binary64`, `binary32`, `binary16`, `bfloat16`, `e4m3`,
  `e5m2`) and `subnormals ∈ {gradual, ftz, ftz+daz}`. The verifier derives
  `u`, `eta` and `2^emin` from the format, as RU constants (Rule 7.1 item 5).

## F-U3. No end-to-end composition reference, so `propagate`'s bits are an implementation choice

- **Contract:** uncertainty §6.1 ("converted first with §5 (C5a, then C4a),
  composed, and converted back (C4b)"), §6.6, Rule 7.1 ("two conforming
  implementations … reach the same verdict").
- **Issue:** the reference has every rule but no function that chains them
  for a value. Two choices are left open that change bits:
  (a) whether an exact input in a mixed call enters a rule with zero
  magnitudes (each zero term still costs one `nextUp`) or is skipped
  ("exact inputs contribute nothing");
  (b) whether C4b at `element` granularity recomputes the magnitude
  (`sqrt_up(mul_up(e, e))` for `l2` is one or two ulps looser) or keeps it.
  Two coordinators can therefore compute different propagated bounds and
  reach different verdicts on a threshold.
- **Consequence here:** fixed by choice and pinned by tests: zero magnitudes
  enter the reference rule; all-exact inputs give the local error alone
  (unchanged from the first version); element granularity keeps the
  magnitudes. `test_propagate_matches_reference_pipeline` pins the chain bit
  for bit.
- **Proposal:** add `propagate` (or the chain) to `reference.py` with these
  two choices made normative, plus conformance vectors for whole
  propagations (one per op, mixed kinds and granularities).

## F-U4. `is_subnormal` and `daz_read` crash on non-finite inputs in the reference

- **Contract:** `reference.py` `is_subnormal`, `daz_read`.
- **Issue:** `abs(Fraction(x))` raises `OverflowError` for ±inf and
  `ValueError` for NaN, not `Inapplicable` `[computed]`.
- **Consequence here:** non-finite elements count as not subnormal and pass
  through unchanged. Rule 1.4 then gives their granules +inf. Tested on
  finite inputs bit for bit, and separately on inf/NaN.
- **Proposal:** in the reference, non-finite counts as not subnormal.

## F-U5. Local errors with scope `each` or `dist.moments` need a conversion before composition

- **Contract:** eca.engine §5 families `empirical` (`prob.abs`, scope
  `each`, per element) and `gaussian-noise` (`dist.moments`) vs
  uncertainty §6.5 R-PROB (inputs and local error in scope `joint`).
- **Issue:** a per-element local error must go through C7b (`|I|·δ`) to
  compose, and a moments local error through C9a/C9b, which costs `k σ` and
  `δ = 1/k²` or `E_k` per element. Neither contract says which conversion the
  engine applies, or with which `k`.
- **Consequence here:** `LocalError` is joint-only, as the API contract
  says. `LocalError.from_each` applies C7b, and `c9a`/`c9b` are provided. The
  analog engine converts its own model. The choice of `k` is engine policy
  and changes both `ε` and `δ`.
- **Proposal:** eca.engine §5 states, for each family, the composable
  local error it yields: for `empirical`, C7b over the output's elements;
  for `gaussian-noise`, C9b with a `k` given in the descriptor.

## F-U6. Composition rules and non-finite inputs

- **Contract:** uncertainty Rule 1.4 and §6.2, Rule 7.1 item 6
  (`0·(+∞) = 0`).
- **Issue:** with an infinite input entry `x̂_j` whose matrix column is
  exactly zero (`Â_ij = 0`, `E_A,ij = 0`), BA64's exact-zero rule makes the
  R-MATVEC terms `|Â|β` and `E_A|x̂|` vanish. The output bound is then just
  `Λ`, although the engine computed `0·∞ = NaN` or skipped the entry. Rule
  1.4 covers non-finite *outputs*, but not outputs that depend on
  non-finite *inputs*.
- **Consequence here:** `propagate` sets +inf on every output element that
  depends on a non-finite input element: the same element for add, mul and
  convert; the row of A and all of x for matvec; the row of A and the
  column of B for matmul. This is conservative.
- **Proposal:** §6.2: the composition rules assume finite inputs, and
  Rule 1.4 extends to every output element that depends on a non-finite
  input element.

## F-U7. ν(v̂) of an AFFINE value is not a binary64 number

- **Contract:** uncertainty C5a/C5b ("ν(v̂_g) as a BA64 upper/lower bound"),
  Rule 7.1 item 2 ("a value enters as itself: it is exact"), eca.xf §6.3
  AFFINE.
- **Issue:** an AFFINE value denotes `s·q`, a product that is generally
  not a binary64 number (`0.1·100` rounds to 10.0, below the exact
  10.000000000000000555), so "enters as itself" has no meaning for it.
- **Consequence here:** `value_abs_up` uses `mul_up(|s|, |q|)` and
  `value_abs_down` uses `mul_down`. These feed C5a/C5b and R-MUL/R-MATVEC's
  `|â|` terms. `Value.denote()` (RN) is never used as if it were exact.
  Tested exactly (`test_value_abs_bounds_affine_exact`).
- **Proposal:** Rule 7.1 item 2 adds: an AFFINE element enters as
  `up(|s|·|q|)` in an upper bound and `down(|s|·|q|)` in a lower bound.

## F-U8. Quantization local error only for a binary64 quotient

- **Contract:** uncertainty §6.2 R-CONVERT (uniform quantization),
  `reference.py` `quantize_local`.
- **Issue:** the text gives `λ = s/2 + u|x̂| + sη` for any floating-point
  quotient with unit roundoff `u`, but the reference hard-codes binary64
  (`U64`, `ETA64_UP`) and has no overflow check for a narrow quotient.
- **Consequence here:** `quantize_local` accepts only `exact` and
  `binary64`, as the reference does. An engine that divides in binary32 or
  binary16 has no conforming formula; it must divide in binary64 or report
  its bound as `claimed`.
- **Proposal:** add `fmt` to `quantize_local` (`u_t`, `η_t`, and `λ = +∞`
  when `|x̂/s|` reaches the format's overflow threshold).

## F-U9. Binary64-to-binary64 conversion of MAX gets +inf

- **Contract:** `reference.py` `convert_local` (threshold
  `const_down(max + ulp/2)` with a strict `<`).
- **Issue:** for binary64 the threshold `2^1024 − 2^970` is not
  representable. RD gives `MAX`, so `|x̂| = MAX` fails the strict check, and
  an exact identity conversion of `MAX` gets `λ = +∞`
  `[computed: R.convert_local(MAX, MAX, BINARY64) = inf]`.
- **Consequence here:** reproduced bit for bit. Sound, but loose at one
  point.
- **Proposal:** none needed for soundness. Optionally compare `|x̂| ≤ RD(thr)`
  when `thr` is not a binary64 number.

## F-U10. Exact boundaries are never provable (by design)

- **Contract:** uncertainty Rule 7.1, "one ULP looser than necessary, on
  purpose"; §5 C3.
- **Issue:** `abs_max(0.1)` on 4 elements implies `abs_l1(0.4)` exactly,
  since `4·0.1` is exact in binary64. BA64's `mul_up` returns
  `nextUp(0.4)`, so `implies` says False.
- **Consequence here:** a verifier whose claim sits exactly on a converted
  bound fails by one ulp. Tested as intended behaviour.
- **Proposal:** none. Document it in eca.verifier: claims should carry slack
  of at least one ulp per conversion step.

## F-U11. Implications not in §5's table

- **Contract:** uncertainty §5.
- **Issue:** sound implications into `dist.moments` are missing. For
  example, `abs(ε)` at element granularity implies `|E e_i| ≤ ε_i` and
  `Var e_i ≤ ε_i²`. Also, §5 has no row saying a single granule's magnitude
  may be raised to +∞ in mixed situations (C2 covers it for `abs`; I use
  it for `rel` granules where C5a does not apply, which is sound because
  `rel`'s statement is per granule).
- **Consequence here:** `implies` returns False for deterministic or
  probabilistic bounds that would imply moments, and for moments that would
  imply prob (C9 with a chosen `k`). `element_abs` gives +∞ to a `rel`
  granule with `ε ≥ 1`.
- **Proposal:** add the moments rows, and a row "any granule's magnitude
  may be raised to +∞ (all kinds except `exact`)".

## F-U12. FP8 E5M2 is not in the reference

- **Contract:** `reference.py` defines E4M3 only.
- **Issue:** E5M2 here is built with the reference's IEEE constructor
  (p = 3, emin = −14, emax = 15, max 57344, with infinities)
  `[unverified: the OCP FP8 specification was not read in this session]`.
  Its local errors are checked bit for bit against the reference's generic
  formulas given that `BinaryFormat`, and its R-CONVERT soundness against the
  reference's exact simulator. Both rest on these parameters.
- **Proposal:** add E5M2 (and its source) to the reference's formats.
