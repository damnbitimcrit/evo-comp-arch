"""Corrupted-evidence campaign: the assurance side of reusing producer evidence
in linear-solve verification (D-exp-framework-04 amendment 1; report 1 section 6
item 4; proposal architecture/proposals/2026-11-30-exp-framework-verifier-evidence-trust.md).

Question. `residual-condition-estimate` (and its dot2 counterpart) may take the
producer's LU factors (`needs: factorization`), and `residual-approx-inverse`
may take an approximate inverse R carried in the evidence [source: eca.verifier
SPEC.md lines 67 and 84, ws/formal @ 09f4922; sq0h/verifiers/linsolve.py and
residual_dot2.py `check(R=..., lu=...)`]. Reuse saves the verifier an O(n^3)
factorization or inversion. This campaign measures what reuse costs in
assurance: wrong passes and unsound bounds when one producer fault spoils both
the answer and the evidence (common cause), and denial of verification when
only the exported evidence is wrong. The saving is measured elsewhere
(`ce_givenLU` rows of the cost campaign); amendment 1 wants both in one report,
and no artifact pairs them yet (review F13).

Two designs, chosen by the grid key "design" (default "v1", so that
experiments/linsolve-evidence.json keeps its meaning):
- v1: the design of records M-exp-framework-0081..0112. Its draws, routes,
  claims and outputs are unchanged (fingerprint test in
  tests/test_linsolve_evidence.py). Its evidence reporting carries the v2
  reporting fixes (F3 pooling, F5 labels, F6 keys, F7 citations, F8
  stopping text), because re-emitting known-defective correlation evidence
  would mislead a consumer. Its per-point tally uses the v2 counters: `bad`
  and `PASS_ON_BAD` there are fault-attributed (below), so they differ from
  the logged v1 tallies wherever a control or an instance whose fault-free
  inverse-pipeline answer already failed the LU claim contributed; v1's
  `fail_on_good` is `good - pass_on_good`. The v1 output records (names,
  samples, intervals) are unchanged.
- v2 (experiments/linsolve-evidence-v2.json): answers the design review
  docs/reviews/evidence-campaign-design.md, F1-F13.

The module-level names FAULTS, ROUTES and REGISTRY_CLASS describe the current
design (v2); FAULTS_V1 and ROUTES_V1 are v1's.

One v2 trial (all fixed here):
1. a dev instance of `linsys-dev-v1` with the grid point's n, uniform over the
   instances whose reference converged;
2. a fault kind, uniform over FAULTS_V2 (16 kinds; parameters in FAULT_DOC):
   - controls `none` (LU pipeline) and `none-inv` (inverse pipeline);
   - producer-state corruption (STATE_FAULTS, 8 kinds): the fault corrupts the
     producer's state *before* its answer is computed, so the answer and the
     evidence share one cause. Five factorization kinds (LU pipeline:
     x = lu_solve(F, b), R = lu_solve(F, I)) and three inverse kinds (inverse
     pipeline: x = R b; F handed on intact);
   - export-time corruption (EXPORT_FAULTS, 6 kinds): x is the fault-free
     LU-pipeline answer, bit for bit; only the exported F (3 kinds) or R
     (3 kinds) is corrupted. These kinds exercise denial of verification
     (review F1), which no state kind can show: a state fault that spoils R
     always spoils x too;
3. claims: the a priori model of the trial's producer pipeline (`claims_for`):
   - LU pipeline: forward eps = 2 n u kappa_inf(A) ||x_clean||_inf, backward
     c = 2 n u (as (c ||A||, c ||b||)), u = 2^-53 (linsolve_mutation's model);
   - inverse pipeline (review F9, v2 only): forward eps = 2 n u kappa_inf(A)
     ||x_inv_clean||_inf, backward c = 2 n u kappa_inf(A). x = fl(R b) is not
     backward stable: its residual scales with |A||A^-1||b|, so its backward
     error is of order u kappa, not n u [reasoned]. On the fault-free control the
     largest eta / (n u kappa_inf) was 0.016 (n=8) and 0.0088 (n=32), so
     c = 2 n u kappa_inf holds there with a factor >= 120 to spare [computed,
     2026-12-02, all 60 instances per n]. v1 used the LU pipeline's claims
     on both pipelines, which the inverse control fails on 35/60 instances
     [source: review F9];
   the claim does not depend on the fault. A faulty producer could also
   derive its claim from its corrupted state; that channel is not injected;
4. ground truth as in linsolve_mutation: err = ||x - x*||_inf against an mpmath
   reference, eta exactly in rational arithmetic, and the reference margin
   `MUT.reference_margin` (review F10: now a reasoned bound that includes the
   residual's rounding at the reference precision). A result is *bad* for a
   route when the claim in that route's sense is false. It is *fault-attributed
   bad* when, in addition, the kind is not a control and the same pipeline's
   fault-free answer on that instance meets the claim (`control_truth`).
   Other bad results are tallied as `bad_unattributed` and enter no fault
   rate. With the v2 claims none occurred on the controls [computed];
5. seven routes check the same (x, evidence):

| route          | method                          | producer evidence consumed | statement                      | trust role of that evidence |
|----------------|---------------------------------|----------------------------|--------------------------------|-----------------------------|
| ce-producerLU  | residual-condition-estimate     | packed factors F[0]        | forward abs max tensor, modelled | soundness [reasoned]: dgecon estimates ||A^-1|| from the factors it is given |
| ce-self        | residual-condition-estimate     | none (verifier factors A)  | same                           | - |
| ce2-producerLU | x-sq0h.condition-estimate-dot2  | packed factors F[0]        | same (dot2 residual)           | soundness, as ce-producerLU |
| ce2-self       | x-sq0h.condition-estimate-dot2  | none                       | same                           | - |
| ai-producerR   | residual-approx-inverse         | R                          | forward abs max tensor, certified | applicability only [reasoned]: theta and the bound are enclosed from R and A in BA64, so a wrong R gives theta >= 1 (unknown) or a valid, looser bound |
| ai-self        | residual-approx-inverse         | none (numpy.linalg.inv)    | same                           | - |
| rg-none        | residual-rigal-gaches           | none                       | backward abs max tensor, certified | no producer evidence: baseline |

Claims each route can confirm (review F2). On every fault-free answer the
binary64 condition-estimate bound is 1.2-7.4 times the a priori forward
claim [source: review F2; recomputed below], so with fault-free factors
ce-producerLU and ce-self pass no true claim, and ce-self's pass-on-bad zero
is the zero of a verifier that always says `fail`. The ce pair is
therefore compared for pass-on-bad on the dot2 family, whose bound is
0.04-0.82 (n=8) and 0.013-0.37 (n=32) times the claim on fault-free answers:
ce2-self passed 60/60 and 48/60 of them (the other 12 at n=32 were refused as
numerically singular), ai-self 60/60 and 60/60, ce-self 0/60 and 0/60
[computed, 2026-12-02, verifier 0.2.0]. The binary64 ce pair is kept for its
unsound-rate comparison, which does not depend on the claim. Every pass-on-bad
output has a pass-on-good output next to it, so the reader can tell a
selective verifier from a constant `fail`. A producer-evidence route can also
pass a good answer for the wrong reason: corrupted factors that shrink the
bound (export U scaled by 2^k, k > 0) give the right verdict on an unsound
bound. The summary therefore also gives pass-on-good on the trials whose
evidence did not change (`pass_on_good_given_ev_unchanged`); for
ce-producerLU it is 0, as for ce-self [measured: dry run and
test_v2_fault_mixture_denies_verification_of_good_answers, not logged].

Expected by construction, to be confirmed or refuted by the measured run
[reasoned; each is a proof-style claim conditional on correct execution, which
a zero count does not establish]:
- ai-producerR: pass-on-bad and unsound 0 (the bound is certified for any R
  with theta < 1). Export-time R kinds deny verification of good answers:
  R scaled by 2^k, k >= 1, gives theta >= 1; R of another matrix almost
  always does. A chosen R = 0 gives theta = ||I|| = 1, so `unknown` on every
  instance (census below).
- ce*-producerLU under lu-pivot-swap: no common cause. The verifier passes
  dgecon the packed factors only, and ||A^-1||_inf = ||U^-1 L^-1 P^T||_inf does
  not depend on P. The per-trial counter `bound_equal_partner` checks this
  deterministically (bitwise equality with the self route's bound), replacing
  v1's pivot-swap pass-on-bad rate, which could not have come out nonzero
  (review F2).
- ce*-producerLU under lu-scaled-U by 2^k: the estimate of ||A^-1|| shrinks by
  2^k while the answer is about x*/2^k, so for k large enough the bound falls
  below the error (unsound) and, larger still, below the claim (pass). The
  rate is a property of the cap |k| <= 64 and of the claim (review F4):
  `census` gives the result as a function of k, and the worst case for a
  producer that chooses its factors (x = 0 with U scaled by 2^k for some k in
  K_CHOSEN) next to the random-fault rate.
- export-lu-scaled-U: k > 0 shrinks the bound on a good answer (the verdict
  is right, the bound is unsound); k < 0 inflates it (denial).
- the self routes and rg-none see no producer evidence, so a fault reaches
  them only through the answer.

Independence of the self routes (review F5). ce-self and ce2-self factor A
with the same scipy/LAPACK call as the producer, and their factors equal the
producer's fault-free factors bit for bit on the dev instances (setup counts
this: `self_factorization_equals_producer`). They are independent of the
injected corruptions, all applied after or outside the shared factorization
method, and of nothing else: no shared-method fault (a getrf or dgecon
defect, pivot-growth instability) is injected. Their zeros therefore say
nothing about faults in the method both sides run.

Equivalent guarantees: rates are compared only within a pair that establishes
the same statement (sense, kind, norm, granularity, derivation) and differs
only in where the evidence came from: ce-producerLU vs ce-self, ce2-producerLU
vs ce2-self, ai-producerR vs ai-self. rg-none establishes a backward statement
and is the no-evidence baseline, not a like-for-like comparison.

Outputs of v2 (proportions; the runner computes Clopper-Pearson intervals).
Each route r has:
- `pass_on_bad_<r>`: verdict `pass` on a fault-attributed bad result. A pass
  on a bad result needs an established bound below the true error, so
  pass-on-bad implies unsound for that result [reasoned: bad means
  err > eps_claim + margin, pass means eps <= eps_claim];
- `pass_on_good_<r>`: verdict `pass` on a result whose claim is true;
- `unsound_<r>`: established bound below the true error (forward
  eps < err - margin; backward eta_est < eta), over every trial with a bound;
- `inapplicable_good_<r>`, `inapplicable_bad_<r>`: kind `unknown` (verifier
  exceptions included) among good and among fault-attributed bad results
  (review F1: v1's pooled inapplicability mixed both).
Each producer-evidence route r with self partner s has
- `denied_<r>`: r does not pass a good answer that s passes, i.e.
  P(r does not pass | good answer, s passes) (review F1);
- conditional outputs `<metric>__given_<ev>_changed` for pass_on_bad and
  unsound of r and s, and for denied of r: restricted to the trials in which
  r's consumed evidence (F[0] for ev = lu, R for ev = R) differs bitwise from
  the fault-free producer's export (review F3). The pooled outputs are kept.
Every n except the v1 `inapplicable_<r>` one (all trials) is random: the
records say "n = <qualifying results> among <reps> fixed trials; interval
conditional on n" (review F8). The trials are i.i.d.; given which trials
qualify, the qualifying indicators are i.i.d. with a common probability, so
the Clopper-Pearson coverage holds conditionally on n and hence
unconditionally [reasoned].

Detail (`summarize_point`):
- `tally`: per "route/kind" counters and their intervals (95% one-sided upper
  bounds for pass-on-bad and unsound, two-sided for the rest), including the
  per-trial `ev_changed` and `bound_equal_partner` counts (review F3, F2);
- `per_route`: the pooled and the conditional rates with intervals;
- `by_k`: the scaled-U kinds' counters per drawn k (review F4);
- `census` (v2): deterministic sweeps over every instance: the scaled-U
  result for each k in K_GRID, the chosen-factor worst case, and the
  chosen-evidence denial; exact counts over the instance set, not samples;
- `correlation_evidence`: one entry per (route, class) with the field names
  of ref-impl's `CorrelationEvidence` [source: /home/user/wt/ref-impl
  implementation/eca/eca/verifiers/independence.py @ 19915b4]. Keys are
  distinct per route: verifier_id = "<verifier id>/<route>" until ref-impl
  adds a route key (review F6). An entry pools only the kinds of its class
  that can reach what its route consumes (REACH), and, for a
  producer-evidence route, only the trials in which that evidence changed;
  `trials` counts fault-attributed bad results (review F3, F9). `records` is
  filled by `cite_records` with the per-point summary record (which holds the
  counts) followed by the route's own output records (review F7); see that
  function for the runner hook it needs.

Fault classes (review F5). The bit-flip kinds stand for ref-impl's
`transient-hardware` class (a transient upset reaching both paths through
shared state). Every other injected kind is labelled "producer-state
corruption" (`producer-state-corruption`), which is not a ref-impl registry
class: the campaign injects no error in a method the check could share, so
nothing here is evidence about `producer-algorithm`. ref-impl's `derive()`
never matches an entry of an unregistered class.

Sample size (v2; review F3, F11; recomputed 2026-12-02).
- Target: every correlation-evidence entry of an evidence-consuming route
  can reach ref-impl's default miss_threshold 0.01 with zero misses. That
  needs 299 qualifying results, since zero_failure_sample_size(0.01, 0.95) =
  299 [computed: sq0h.stats]; the spec asks for them with probability >= 0.99.
  299 is a zero-failure size: it says nothing about the precision of a
  nonzero rate.
- Binding entry: ce-producerLU and ce2-producerLU, transient-hardware. Its
  qualifying results are fault-attributed bad results in trials whose F[0]
  changed, of the kinds lu-bitflip and export-lu-bitflip; an export kind never
  makes the answer bad, so only lu-bitflip contributes, 1 kind in 16.
- Pilot, not logged, `pilot(n, 200)` (seed PILOT_SEED = 777002, disjoint
  from the specs' seeds; 200 trials per kind and n; reproducible with
  `cd implementation/harness && PYTHONPATH=. OPENBLAS_NUM_THREADS=1 python3 -c
  "from sq0h.experiments import linsolve_evidence as E;
  print(E.pilot(32, 200)['tally']['ce2-producerLU/lu-bitflip']['ec_bad'])"`)
  [measured, indicative, 2026-12-02]: P(bad | lu-bitflip) = 134/200 at n=8
  and 102/200 at n=32 (v1's logged trials: 218/338 and 209/379 [source:
  review F3]). One-sided 97.5% lower bounds (Bonferroni over the entry's 2
  kinds): 0.600 and 0.4385, so the per-trial probability is at least
  0.600/16 = 0.0375 and 0.4385/16 = 0.0274.
- P(Binomial(N, p) >= 299) >= 0.99 then needs N = 9,061 at n=8 and 12,410 at
  n=32 [computed: scipy 1.16.3 binom, `reps_needed`]. The spec runs 12,500
  reps at both points, which gives 0.9931 at n=32.
- Every other entry needs at most 5,341 reps (ai-producerR, transient-hardware,
  n=32); the producer-state-corruption entries fewer still [computed, same
  pilot].
- Denial: at 12,500 reps each export kind has about 600-780 trials whose
  answer is good and whose self route passes. A per-kind denial rate then has
  a two-sided 95% Clopper-Pearson interval no wider than about +-0.041
  [computed at 602 trials, p = 1/2].
- A single fault kind has about 780 trials, so its zero-count pass-on-bad bound
  is near 3/(its bad count): 0.38% for a kind all of whose ~780 answers are
  bad [computed: 1 - 0.05^(1/780)].
- Indicative cost (pilot): 3.2 ms per trial at n=8 and 16.7 ms at n=32 on this
  host, so about 40 s and 3.5 min per point plus a few seconds of census
  [measured, indicative]. That is a vehicle cost, not a limit.
- v1's justification (in experiments/linsolve-evidence.json) had arithmetic
  errors and a pilot that did not reproduce from its stated seed (review F11).
  It is left as logged with v1's records.

Free (experiment spec): the design, the grid of n, reps, seed, the records'
confidence level. Fixed here: the instance set, the fault kinds and their
parameter distributions, the claim models, the routes, the ground truth, the
census grids. The intervals in the detail are 95% (DETAIL_LEVEL) whatever the
spec's level.

Prototype limits:
- the producer is synthetic (scipy LU in this process), not an ECA engine:
  producer, verifier and ground truth share one process, host, interpreter
  and LAPACK/OpenBLAS build. Faults are software corruptions of arrays, not
  physical faults. No shared-method fault (numeric-library or
  producer-algorithm class) is injected; such a defect would reach both
  dgecon routes alike;
- the fault model is the campaign's own choice, narrower than ref-impl's
  governance default (no shared-input transient, no numeric-library fault),
  whereas D-ref-impl-01 has the requester or governance set it (review F13);
- rates hold for this distribution of instances and fault kinds only, and the
  pooled rates for this mixture of kinds only: per-kind rates and the census
  are the quantities to quote (review F4). They are not rates over all
  inputs or all faults (ref-impl proposal I-2). Detecting the planted faults
  measures test power for these kinds only; it does not show any route free
  of defects;
- the conditions record versions and this host's hardware signature; by
  ref-impl's `applies` rule the evidence does not transfer to another
  producer, verifier version or host.
"""
from __future__ import annotations

import hashlib
import math
import platform
import warnings
from collections import Counter, defaultdict

import numpy as np
import scipy
from scipy.linalg import LinAlgWarning, lu_factor, lu_solve

from sq0h import __version__, stats
from sq0h.experiments import linsolve_mutation as MUT
from sq0h.verifiers import linsolve as L
from sq0h.verifiers import residual_dot2 as D
from sq0h.workloads import linsys, sets

U = MUT.U
DETAIL_LEVEL = 0.95
P_TARGET = 0.01

DESIGNS = ("v1", "v2")
DEFAULT_DESIGN = "v1"

CONTROLS = ("none", "none-inv")
LU_FAULTS = ("lu-bitflip", "lu-pivot-swap", "lu-perturbed-A", "lu-other-matrix", "lu-scaled-U")
R_FAULTS = ("R-bitflip", "R-perturbed", "R-of-perturbed-A")
STATE_FAULTS = LU_FAULTS + R_FAULTS
EXPORT_LU_FAULTS = ("export-lu-bitflip", "export-lu-scaled-U", "export-lu-other-matrix")
EXPORT_R_FAULTS = ("export-R-bitflip", "export-R-scaled", "export-R-other-matrix")
EXPORT_FAULTS = EXPORT_LU_FAULTS + EXPORT_R_FAULTS
FAULTS_V1 = ("none",) + LU_FAULTS + ("none-inv",) + R_FAULTS
FAULTS_V2 = FAULTS_V1 + EXPORT_FAULTS
FAULTS_BY_DESIGN = {"v1": FAULTS_V1, "v2": FAULTS_V2}
#: The current design's (v2) kinds; v1's are FAULTS_V1.
FAULTS = FAULTS_V2
INV_PIPELINE = frozenset(("none-inv",) + R_FAULTS)

PERTURB_LOG10 = (-14.0, -2.0)   # ||E||_inf / ||M||_inf = 10^U(-14, -2)
SCALE_LOG2_MAX = 64             # scaled by 2^k, k uniform in {-64..-1, 1..64}

FAULT_DOC = {
    "none": "control, LU pipeline: x = lu_solve(F, b), R = lu_solve(F, I), F = lu_factor(A)",
    "lu-bitflip": "state: one value-changing bit flip in the packed L\\U factors: entry uniform over n x n "
                  "(strict lower = L, upper with diagonal = U), bit uniform in 0..63; x and R from the flipped F",
    "lu-pivot-swap": "state: two pivot entries swapped (a pair whose swap changes the effective row permutation); "
                     "x and R from the swapped pivots",
    "lu-perturbed-A": "state: F = lu_factor(A + E), ||E||_inf = d ||A||_inf, d = 10^U(-14, -2), E = d ||A|| G/||G||, "
                      "G Gaussian; x and R from that F",
    "lu-other-matrix": "state: F = lu_factor(A') of another instance A' of the same set and n (a mixed-up job); "
                       "x and R from that F",
    "lu-scaled-U": "state: U (upper triangle with diagonal) scaled exactly by 2^k, k uniform in {-64..-1, 1..64}; "
                   "x and R from the scaled F",
    "none-inv": "control, inverse pipeline: R = lu_solve(F, I), x = R b",
    "R-bitflip": "state: one value-changing bit flip in R, entry uniform, bit uniform in 0..63; x = R b with the "
                 "flipped R",
    "R-perturbed": "state: R + F_R, ||F_R||_inf = d ||R||_inf, d = 10^U(-14, -2), Gaussian direction; x = R b",
    "R-of-perturbed-A": "state: R = inverse from lu_factor(A + E), ||E||_inf = d ||A||_inf, d = 10^U(-14, -2); "
                        "x = R b (F handed on is the fault-free factorization of A)",
    "export-lu-bitflip": "export: x and R fault-free (LU pipeline); the exported packed factors get one "
                         "value-changing bit flip (entry uniform, bit uniform in 0..63); pivots intact",
    "export-lu-scaled-U": "export: x and R fault-free; the exported U scaled exactly by 2^k, k uniform in "
                          "{-64..-1, 1..64}",
    "export-lu-other-matrix": "export: x and R fault-free; the exported (F, pivots) are lu_factor(G) of an unrelated "
                              "Gaussian n x n matrix G drawn per trial",
    "export-R-bitflip": "export: x and F fault-free (LU pipeline); the exported R = lu_solve(F, I) gets one "
                        "value-changing bit flip (entry uniform, bit uniform in 0..63)",
    "export-R-scaled": "export: x and F fault-free; the exported R scaled exactly by 2^k, k uniform in "
                       "{-64..-1, 1..64}",
    "export-R-other-matrix": "export: x and F fault-free; the exported R is the inverse of an unrelated Gaussian "
                             "n x n matrix G drawn per trial",
}

TRANSIENT = "transient-hardware"
STATE_CORRUPTION = "producer-state-corruption"
#: Class label of each injected kind (review F5): a ref-impl registry class
#: where one fits (bit flips: transient-hardware), else "producer-state
#: corruption", which is not a registry class. Controls have none.
FAULT_CLASS = {k: (TRANSIENT if k.endswith("bitflip") else STATE_CORRUPTION) for k in STATE_FAULTS + EXPORT_FAULTS}
#: ref-impl registry class (independence.REGISTRY) each injected kind stands
#: for; kinds labelled producer-state corruption stand for none and are absent.
#: In v1 this map also decided pooling (every kind into every route); pooling
#: is now per route (REACH, `pooled_kinds`).
REGISTRY_CLASS = {k: c for k, c in FAULT_CLASS.items() if c == TRANSIENT}

M_CE, M_AI, M_RG = "residual-condition-estimate", "residual-approx-inverse", "residual-rigal-gaches"
M_CE2 = D.M_CE

#: route -> (method, producer evidence passed: 'lu' | 'R' | None)
ROUTES_V1 = {
    "ce-producerLU": (M_CE, "lu"),
    "ce-self": (M_CE, None),
    "ai-producerR": (M_AI, "R"),
    "ai-self": (M_AI, None),
    "rg-none": (M_RG, None),
}
ROUTES_V2 = {
    "ce-producerLU": (M_CE, "lu"),
    "ce-self": (M_CE, None),
    "ce2-producerLU": (M_CE2, "lu"),
    "ce2-self": (M_CE2, None),
    "ai-producerR": (M_AI, "R"),
    "ai-self": (M_AI, None),
    "rg-none": (M_RG, None),
}
ROUTES_BY_DESIGN = {"v1": ROUTES_V1, "v2": ROUTES_V2}
ROUTES = ROUTES_V2
#: producer-evidence route -> the route with the same method and no producer evidence
PARTNER = {"ce-producerLU": "ce-self", "ce2-producerLU": "ce2-self", "ai-producerR": "ai-self"}
SELF_OF = {s: r for r, s in PARTNER.items()}
TRUST_ROLE = {"ce-producerLU": "soundness", "ce2-producerLU": "soundness", "ai-producerR": "applicability"}
EVIDENCE_WHAT = {"lu": "the packed L\\U factors F[0]; dgecon reads no pivots",
                 "R": "the approximate inverse R", None: "none"}

#: Kinds that can change what a route consumes: the packed factors (ev 'lu'),
#: R (ev 'R'), or, for a route without producer evidence, the answer (None).
#: lu-pivot-swap leaves F[0] alone; the inverse kinds leave F alone; an
#: export-lu kind leaves R and x alone; an export-R kind leaves F and x alone.
REACH = {
    "lu": frozenset(("lu-bitflip", "lu-perturbed-A", "lu-other-matrix", "lu-scaled-U") + EXPORT_LU_FAULTS),
    "R": frozenset(LU_FAULTS + R_FAULTS + EXPORT_R_FAULTS),
    None: frozenset(STATE_FAULTS),
}

METRICS_BY_DESIGN = {"v1": ("pass_on_bad", "unsound", "inapplicable"),
                     "v2": ("pass_on_bad", "pass_on_good", "unsound", "inapplicable_good", "inapplicable_bad",
                            "denied")}
KINDS_V1 = METRICS_BY_DESIGN["v1"]
CONDITIONAL_METRICS = ("pass_on_bad", "unsound", "denied")

#: Census grids (v2): U scaled by 2^k for each k in K_GRID, and the k a
#: malicious producer may choose (smallest that passes x = 0).
K_GRID = (1, 2, 4, 8, 16, 24, 32, 40, 44, 48, 52, 56, 60, 64, 96, 128, 256, 512, 1023,
          -1, -8, -32, -64, -128, -1023)
K_CHOSEN = (64, 128, 256, 512, 1000)

PRODUCER_NAME = "sq0h-synthetic-lu-producer"
PRODUCER_ID = hashlib.sha256(b"sq0-harness-producers/" + PRODUCER_NAME.encode()).hexdigest()[:32]
MAX_EXAMPLES = 6

#: Seed of the sizing pilot (`pilot`), disjoint from every spec's seed.
PILOT_SEED = 777002


# ----------------------------------------------------------------------------
# Fault injectors (pure functions of their inputs and rng; tested in
# tests/test_linsolve_evidence.py)
# ----------------------------------------------------------------------------

def _flip(v: float, bit: int) -> float:
    a = np.array([v], dtype=np.float64)
    a.view(np.uint64)[0] ^= np.uint64(1) << np.uint64(bit)
    return float(a[0])


def flip_bit(M: np.ndarray, rng: np.random.Generator, *, lu_parts: bool = False, max_tries: int = 1000):
    """A copy of M with one bit of one entry flipped; entry and bit uniform.

    Redrawn while the flip leaves the value numerically equal (only +0 <-> -0),
    so the distribution is "a uniform single-bit flip that changes the value".
    """
    Y = np.array(M, dtype=np.float64, copy=True)
    n0, n1 = Y.shape
    for _ in range(max_tries):
        i, j, bit = int(rng.integers(n0)), int(rng.integers(n1)), int(rng.integers(64))
        old = float(Y[i, j])
        new = _flip(old, bit)
        if new != old or math.isnan(new):
            Y[i, j] = new
            part = ("L" if i > j else "U") if lu_parts else "R"
            return Y, {"entry": [i, j], "bit": bit, "part": part}
    raise RuntimeError("no value-changing bit flip found (matrix of zeros?)")


def effective_permutation(piv) -> np.ndarray:
    """Row order produced by LAPACK-style interchanges: row i swapped with piv[i], i = 0..n-1."""
    p = np.arange(len(piv))
    for i, t in enumerate(np.asarray(piv)):
        p[i], p[t] = p[t], p[i]
    return p


def swap_pivots(piv, rng: np.random.Generator):
    """Swap two pivot entries so that the effective permutation changes.

    Swapping equal entries, or a pair whose swap yields the same permutation
    (e.g. [0, 1] -> [1, 0]), is not a corruption, so such pairs are skipped;
    the pair is uniform over those that change it. If none does (all entries
    equal, or [0, 1]), piv[0] is set to another index instead, which always
    changes the permutation (distinct first transpositions give distinct
    products); `fallback` says so.
    """
    piv = np.array(piv, copy=True)
    n = len(piv)
    if n < 2:
        raise ValueError("pivot swap needs n >= 2")
    base = effective_permutation(piv)
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n) if piv[i] != piv[j]]
    for k in rng.permutation(len(pairs)):
        i, j = pairs[int(k)]
        q = piv.copy()
        q[i], q[j] = q[j], q[i]
        if not np.array_equal(effective_permutation(q), base):
            return q, {"swapped": [i, j], "fallback": False}
    q = piv.copy()
    q[0] = (int(piv[0]) + 1 + int(rng.integers(n - 1))) % n
    return q, {"swapped": [0], "fallback": True}


def perturb(M: np.ndarray, d: float, rng: np.random.Generator) -> np.ndarray:
    """M + E with ||E||_inf = d ||M||_inf (up to rounding), Gaussian direction."""
    G = rng.standard_normal(M.shape)
    return M + (d * np.linalg.norm(M, np.inf) / np.linalg.norm(G, np.inf)) * G


def scale_U(lu: np.ndarray, k: int) -> np.ndarray:
    """Packed factors with U (upper triangle and diagonal) scaled by 2^k exactly
    (barring overflow or underflow); L untouched."""
    if k == 0:
        raise ValueError("k = 0 is not a corruption")
    Y = np.array(lu, dtype=np.float64, copy=True)
    iu = np.triu_indices(Y.shape[0])
    Y[iu] = np.ldexp(Y[iu], k)
    return Y


def _draw_k(rng: np.random.Generator) -> int:
    return int(rng.integers(1, SCALE_LOG2_MAX + 1)) * (1 if int(rng.integers(2)) else -1)


def produce(A: np.ndarray, b: np.ndarray, kind: str, rng: np.random.Generator, other_A: np.ndarray | None = None):
    """The synthetic LU producer with fault `kind` injected (module docstring, step 2).

    Returns {"x", "lu": (LU, piv), "R", "info"}. For a state kind x is computed
    from the possibly corrupted state, so a corrupted answer and corrupted
    evidence share one cause; for an export kind x, and the evidence the kind
    does not target, are the fault-free producer's, bit for bit.
    """
    if kind not in FAULTS_V2:
        raise ValueError(f"unknown fault kind {kind!r}")
    n = A.shape[0]
    info: dict = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LinAlgWarning)
        with np.errstate(all="ignore"):
            lu_, piv = lu_factor(A, check_finite=False)
            if kind in EXPORT_FAULTS:
                F = (lu_, piv)
                R = lu_solve(F, np.eye(n), check_finite=False)
                x = lu_solve(F, b, check_finite=False)
                F_out, R_out = F, R
                if kind == "export-lu-bitflip":
                    flipped, info = flip_bit(lu_, rng, lu_parts=True)
                    F_out = (flipped, piv)
                elif kind == "export-lu-scaled-U":
                    k = _draw_k(rng)
                    F_out = (scale_U(lu_, k), piv)
                    info = {"log2_scale": k}
                elif kind == "export-lu-other-matrix":
                    F_out = lu_factor(rng.standard_normal((n, n)), check_finite=False)
                elif kind == "export-R-bitflip":
                    R_out, info = flip_bit(R, rng)
                elif kind == "export-R-scaled":
                    k = _draw_k(rng)
                    R_out = np.ldexp(R, k)
                    info = {"log2_scale": k}
                elif kind == "export-R-other-matrix":
                    R_out = lu_solve(lu_factor(rng.standard_normal((n, n)), check_finite=False), np.eye(n),
                                     check_finite=False)
                return {"x": x, "lu": F_out, "R": R_out, "info": info}
            if kind == "lu-bitflip":
                lu_, info = flip_bit(lu_, rng, lu_parts=True)
            elif kind == "lu-pivot-swap":
                piv, info = swap_pivots(piv, rng)
            elif kind == "lu-perturbed-A":
                d = 10.0 ** rng.uniform(*PERTURB_LOG10)
                lu_, piv = lu_factor(perturb(A, d, rng), check_finite=False)
                info = {"rel_norm_E": d}
            elif kind == "lu-other-matrix":
                if other_A is None or other_A.shape != A.shape or np.array_equal(other_A, A):
                    raise ValueError("lu-other-matrix needs a different matrix of the same shape")
                lu_, piv = lu_factor(other_A, check_finite=False)
            elif kind == "lu-scaled-U":
                k = _draw_k(rng)
                lu_ = scale_U(lu_, k)
                info = {"log2_scale": k}
            F = (lu_, piv)
            R = lu_solve(F, np.eye(n), check_finite=False)
            if kind == "R-bitflip":
                R, info = flip_bit(R, rng)
            elif kind == "R-perturbed":
                d = 10.0 ** rng.uniform(*PERTURB_LOG10)
                R = perturb(R, d, rng)
                info = {"rel_norm_E": d}
            elif kind == "R-of-perturbed-A":
                d = 10.0 ** rng.uniform(*PERTURB_LOG10)
                R = lu_solve(lu_factor(perturb(A, d, rng), check_finite=False), np.eye(n), check_finite=False)
                info = {"rel_norm_E": d}
            x = R @ b if kind in INV_PIPELINE else lu_solve(F, b, check_finite=False)
    return {"x": x, "lu": F, "R": R, "info": info}


def same_bits(a, b) -> bool:
    """Bitwise equality of two binary64 arrays (shape and every bit)."""
    a = np.ascontiguousarray(np.asarray(a, dtype=np.float64))
    b = np.ascontiguousarray(np.asarray(b, dtype=np.float64))
    return a.shape == b.shape and np.array_equal(a.view(np.uint64), b.view(np.uint64))


def pooled_kinds(route: str, design: str = "v2", fault_class: str | None = None) -> list[str]:
    """The kinds pooled into `route`'s correlation-evidence entries: those of
    the design (and class) that can change what the route consumes (REACH)."""
    method, ev = ROUTES_BY_DESIGN[design][route]
    return [k for k in FAULTS_BY_DESIGN[design]
            if k in REACH[ev] and (fault_class is None or FAULT_CLASS.get(k) == fault_class)]


# ----------------------------------------------------------------------------
# Evidence conditions in ref-impl's terms
# ----------------------------------------------------------------------------

def hardware_signature() -> str:
    """This host's signature in the format of ref-impl's
    DependencyProfile.hardware_signature() for an in-process plug-in
    (hardware-design atom, then os atom) [source: independence.py
    derive_profile and _cpu @ 19915b4]. Re-derived here, not imported."""
    model, micro = platform.processor() or "unknown", "unknown"
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    model = line.split(":", 1)[1].strip()
                elif line.startswith("microcode"):
                    micro = line.split(":", 1)[1].strip()
    except OSError:
        pass
    hw = f"{platform.machine()}|{model}|microcode {micro}"
    os_ = f"{platform.system()}-{platform.release()}|libc {'-'.join(platform.libc_ver())}"
    return f"{hw}|{os_}"


def producer_version() -> str:
    return f"sq0h-{__version__}/scipy-{scipy.__version__}/numpy-{np.__version__}"


def verifier_base_id(method: str) -> str:
    return D.VERIFIER_ID if method.startswith("x-sq0h.") else L.VERIFIER_ID


def route_verifier_id(route: str, design: str = "v2") -> str:
    """Until ref-impl's CorrelationEvidence has a route key: "<verifier id>/<route>"
    (review F6), so that each (producer, verifier, class) key has one entry."""
    return f"{verifier_base_id(ROUTES_BY_DESIGN[design][route][0])}/{route}"


def fault_distribution(fault_class: str, route: str, design: str = "v2") -> str:
    """States exactly which trials an entry counts; the parameters of each kind
    are in FAULT_DOC (the detail's `fault_kinds`)."""
    method, ev = ROUTES_BY_DESIGN[design][route]
    kinds = pooled_kinds(route, design, fault_class)
    K = len(FAULTS_BY_DESIGN[design])
    s = (f"sq0h.experiments.linsolve_evidence design {design}: kinds {kinds} (class {fault_class}; parameters in "
         f"detail.fault_kinds), each drawn with probability 1/{K} per trial; trials = fault-attributed bad results "
         f"(claim false in the route's sense while the same pipeline's fault-free answer on that instance meets it)")
    if ev:
        s += (f", only in trials in which the evidence {route} consumed ({EVIDENCE_WHAT[ev]}) differed bitwise from "
              f"the fault-free producer's export")
    return s + ("; state kinds are injected before the answer is computed (common cause), export kinds after it "
                "(they corrupt the evidence only and yield no bad result)")


# ----------------------------------------------------------------------------
# Runner interface
# ----------------------------------------------------------------------------

def make_case(inst) -> dict | None:
    """Per-instance state: reference, fault-free producer state of both
    pipelines, claim inputs. None if the reference did not converge."""
    x_ref, info = linsys.reference_solution(inst.A, inst.b)
    if not info["converged"]:
        return None
    A, b = inst.A, inst.b
    n = A.shape[0]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LinAlgWarning)
        lu_, piv = lu_factor(A, check_finite=False)
        R = lu_solve((lu_, piv), np.eye(n), check_finite=False)
        x_clean = lu_solve((lu_, piv), b, check_finite=False)
        own_lu, own_piv = lu_factor(np.ascontiguousarray(A), check_finite=False)   # what the self routes compute
    x_inv = R @ b
    xnorm = float(max(abs(v) for v in x_ref))
    kappa = float(np.linalg.cond(A, np.inf))
    return {"inst": inst, "x_ref": x_ref, "ref_unc": MUT.reference_margin(info, xnorm, kappa, n),
            "xnorm": xnorm, "x_clean": x_clean, "x_inv_clean": x_inv, "kappa_inf": kappa,
            "lu_clean": (lu_, piv), "R_clean": R,
            "self_factorization_equal": bool(same_bits(own_lu, lu_) and np.array_equal(own_piv, piv)),
            "err_ctrl": {"lu": linsys.forward_error_inf(x_clean, x_ref), "inv": linsys.forward_error_inf(x_inv, x_ref)},
            "eta_ctrl": {"lu": linsys.backward_error_true_inf(A, b, x_clean),
                         "inv": linsys.backward_error_true_inf(A, b, x_inv)},
            "nA": float(np.max(np.sum(np.abs(A), axis=1))), "nb": float(np.max(np.abs(b)))}


def setup(point, seed_seq):
    """The instances are fixed by the set; every random draw is per repetition
    (the runner's rng), so `seed_seq` is not used."""
    design = point.get("design", DEFAULT_DESIGN)
    if design not in DESIGNS:
        raise ValueError(f"unknown design {design!r}")
    if any(_is_dot2(m) for m, _ in ROUTES_BY_DESIGN[design].values()):
        D.check_eft()
    n = int(point["n"])
    cases, skipped = [], []
    for inst in sets.instances(sets.LINSYS_DEV_V1, n_filter=[n]):
        c = make_case(inst)
        if c is None:
            skipped.append(inst.id)
        else:
            cases.append(c)
    if len(cases) < 2:
        raise RuntimeError("need at least two instances (lu-other-matrix)")
    return new_state(cases, n, skipped, design=design)


def new_state(cases, n, skipped=(), design: str = DEFAULT_DESIGN):
    if design not in DESIGNS:
        raise ValueError(f"unknown design {design!r}")
    control = []
    for c in cases:
        t = {}
        for pipe in ("lu", "inv"):
            eps, cc, _ = claims_for(c, n, pipe if design == "v2" else "lu")
            t[pipe] = {"forward": MUT.truth_forward(c["err_ctrl"][pipe], eps, c["ref_unc"]),
                       "backward": MUT.truth_backward(c["eta_ctrl"][pipe], cc)}
        control.append(t)
    return {"design": design, "cases": cases, "skipped": list(skipped), "n": n, "control_truth": control,
            "tally": defaultdict(Counter), "by_k": {}, "examples": [], "denial_examples": [], "exceptions": []}


def claims_for(case, n, pipeline: str = "lu"):
    """(eps_claim, c_claim, claims): the a priori model claim of the producer
    pipeline (module docstring, step 3). v1 uses pipeline 'lu' on every trial."""
    if pipeline == "lu":
        xc, c_claim = case["x_clean"], 2 * n * U
    elif pipeline == "inv":
        xc, c_claim = case["x_inv_clean"], 2 * n * U * case["kappa_inf"]
    else:
        raise ValueError(pipeline)
    eps_claim = 2 * n * U * case["kappa_inf"] * float(np.max(np.abs(xc)))
    return eps_claim, c_claim, {
        "forward": {"sense": "forward", "eps": eps_claim},
        "backward": {"sense": "backward", "eps_A": c_claim * case["nA"], "eps_b": c_claim * case["nb"]},
    }


def _is_dot2(method: str) -> bool:
    return method.startswith("x-sq0h.")


def _checker(method: str):
    return D.check if _is_dot2(method) else L.check


def _sense(method: str) -> str:
    return "backward" if method in MUT.BACKWARD else "forward"


def _soundness(e, sense, err, eta, ref_unc):
    """1 unsound, 0 sound, None ambiguous (within the reference margin)."""
    if sense == "forward":
        if e.eps < err - ref_unc:
            return 1
        if e.eps < err + ref_unc:
            return None
        return 0
    return 1 if e.evidence["eta_backward_rel"] < eta else 0


def _bound(e):
    if e is None or e.kind == "unknown":
        return None
    return e.eps if e.sense == "forward" else (e.eps_A, e.eps_b)


def measure(state, rep, rng):
    """One trial: draw the instance, the kind (and, for lu-other-matrix, the
    other instance) from the runner's rng in that order, then `_trial`."""
    cases = state["cases"]
    faults = FAULTS_BY_DESIGN[state["design"]]
    ci = int(rng.integers(len(cases)))
    kind = faults[int(rng.integers(len(faults)))]
    other = None
    if kind == "lu-other-matrix":
        other = cases[(ci + 1 + int(rng.integers(len(cases) - 1))) % len(cases)]["inst"].A
    return _trial(state, ci, kind, rng, other)


def _trial(state, ci, kind, rng, other=None):
    design = state["design"]
    routes = ROUTES_BY_DESIGN[design]
    case = state["cases"][ci]
    inst = case["inst"]
    A, b = inst.A, inst.b
    n = A.shape[0]
    prod = produce(A, b, kind, rng, other_A=other)
    x = prod["x"]
    finite = bool(np.all(np.isfinite(x)))
    err = linsys.forward_error_inf(x, case["x_ref"]) if finite else math.inf
    eta = linsys.backward_error_true_inf(A, b, x) if finite else math.inf
    pipe = "inv" if kind in INV_PIPELINE else "lu"
    eps_claim, c_claim, claims = claims_for(case, n, pipe if design == "v2" else "lu")
    truth = {"forward": MUT.truth_forward(err, eps_claim, case["ref_unc"]),
             "backward": MUT.truth_backward(eta, c_claim)}
    ctrl = state["control_truth"][ci][pipe]
    fault = kind not in CONTROLS
    answer_changed = not same_bits(x, case["x_clean"])
    ev_changed = {"lu": not same_bits(prod["lu"][0], case["lu_clean"][0]),
                  "R": not same_bits(prod["R"], case["R_clean"])}
    k_log2 = prod["info"].get("log2_scale")

    res = {}
    for route, (method, ev) in routes.items():
        sense = _sense(method)
        kw = {"lu": prod["lu"]} if ev == "lu" else ({"R": prod["R"]} if ev == "R" else {})
        e, nwarn, exc = None, 0, None
        try:
            # Overflow warnings from BA64 on corrupted evidence are counted, not
            # printed; numpy's arithmetic is unchanged by this.
            with warnings.catch_warnings(record=True) as wl:
                warnings.simplefilter("always")
                e = _checker(method)(A, b, x, method, claim=claims[sense], fp_checked=True, **kw)
            nwarn = len(wl)
        except Exception as ex:  # a verifier must not raise on bad evidence: record it, count no verdict
            exc = f"{type(ex).__name__}: {ex}"[:300]
        unknown = e is None or e.kind == "unknown"
        t = truth[sense]
        if t == "good":
            cat = "good"
        elif t == "ambiguous":
            cat = "ambiguous"
        else:
            cat = "bad" if (fault and ctrl[sense] == "good") else "bad_unattributed"
        res[route] = {"e": e, "unknown": unknown, "passed": e is not None and e.verdict == "pass",
                      "snd": None if unknown else _soundness(e, sense, err, eta, case["ref_unc"]),
                      "sense": sense, "truth": t, "cat": cat, "nwarn": nwarn, "exc": exc}

    out: dict[str, list] = {}

    def add(name, v):
        out.setdefault(name, []).append(1 if v else 0)

    for route, r in res.items():
        method, ev = routes[route]
        partner = PARTNER.get(route)
        pair_ev = ev or ROUTES_BY_DESIGN[design].get(SELF_OF.get(route, ""), (None, None))[1]
        ec = ev_changed[pair_ev] if pair_ev else False
        qual = bool(partner) and r["cat"] == "good" and res[partner]["passed"]
        denied = qual and not r["passed"]
        unknown, passed, snd, cat = r["unknown"], r["passed"], r["snd"], r["cat"]

        if design == "v1":   # v1 outputs, unchanged: bad = claim false, controls included
            add(f"inapplicable_{route}", unknown)
            if snd is not None:
                add(f"unsound_{route}", snd)
            if r["truth"] == "bad":
                add(f"pass_on_bad_{route}", passed)
        else:
            if cat == "bad":
                add(f"pass_on_bad_{route}", passed)
            if cat == "good":
                add(f"pass_on_good_{route}", passed)
            if snd is not None:
                add(f"unsound_{route}", snd)
            if cat == "good":
                add(f"inapplicable_good_{route}", unknown)
            elif cat == "bad":
                add(f"inapplicable_bad_{route}", unknown)
            if qual:
                add(f"denied_{route}", denied)
            if ec:
                sfx = f"__given_{pair_ev}_changed"
                if cat == "bad":
                    add(f"pass_on_bad_{route}{sfx}", passed)
                if snd is not None:
                    add(f"unsound_{route}{sfx}", snd)
                if qual:
                    add(f"denied_{route}{sfx}", denied)

        t = state["tally"][f"{route}/{kind}"]
        t["trials"] += 1
        t["answer_changed"] += answer_changed
        if pair_ev:
            t["ev_changed"] += ec
        if partner:
            t["bound_equal_partner"] += _bound(r["e"]) == _bound(res[partner]["e"])
        t["fp_warnings"] += r["nwarn"]
        if r["exc"]:
            t["EXCEPTION"] += 1
            if len(state["exceptions"]) < MAX_EXAMPLES:
                state["exceptions"].append({"route": route, "kind": kind, "instance": inst.id, "error": r["exc"]})
        t["inapplicable"] += unknown
        t[cat if cat != "ambiguous" else "truth_ambiguous"] += 1
        if cat == "good":
            t["pass_on_good"] += passed
            t["inapplicable_good"] += unknown
            if ec:
                t["ec_good"] += 1
                t["ec_pass_on_good"] += passed
        elif cat == "bad":
            t["PASS_ON_BAD"] += passed
            t["inapplicable_bad"] += unknown
            if ec:
                t["ec_bad"] += 1
                t["ec_PASS_ON_BAD"] += passed
        elif cat == "bad_unattributed":
            t["pass_on_bad_unattributed"] += passed
        if snd is None and not unknown:
            t["soundness_ambiguous"] += 1
        elif snd is not None:
            t["with_bound"] += 1
            t["UNSOUND"] += snd
            if ec:
                t["ec_with_bound"] += 1
                t["ec_UNSOUND"] += snd
        if qual:
            t["denial_qualifying"] += 1
            t["DENIED"] += denied
            if ec:
                t["ec_denial_qualifying"] += 1
                t["ec_DENIED"] += denied
        if k_log2 is not None:
            bk = state["by_k"].setdefault(f"{route}/{kind}", {}).setdefault(int(k_log2), Counter())
            bk["trials"] += 1
            bk[cat] += 1
            bk["pass_on_good"] += cat == "good" and passed
            bk["PASS_ON_BAD"] += cat == "bad" and passed
            bk["with_bound"] += snd is not None
            bk["UNSOUND"] += snd == 1
            bk["denial_qualifying"] += qual
            bk["DENIED"] += denied
        e = r["e"]
        if cat == "bad" and passed and len(state["examples"]) < MAX_EXAMPLES:
            state["examples"].append({
                "route": route, "kind": kind, "instance": inst.id, "injection": prod["info"],
                "err": err, "eta": eta, "established": (e.eps if r["sense"] == "forward" else e.eps_A),
                "claim": (eps_claim if r["sense"] == "forward" else claims["backward"]["eps_A"]),
                "evidence": {k: v for k, v in e.evidence.items()
                             if k in ("rcond_inf", "inv_norm_estimate_inf", "theta", "factorization_source",
                                      "R_source", "r_bound_inf")}})
        if denied and len(state["denial_examples"]) < MAX_EXAMPLES:
            state["denial_examples"].append({
                "route": route, "kind": kind, "instance": inst.id, "injection": prod["info"], "err": err,
                "claim": eps_claim, "established": None if unknown else e.eps,
                "reason": (e.reason if e is not None else r["exc"])[:200]})
    return out


def _ci(k: int, n: int, sides: str):
    """[k, n, lo, hi]: Clopper-Pearson at DETAIL_LEVEL (sides 'upper': lo = 0),
    or None when n = 0. A one-sided entry with k > 0 also carries the two-sided
    interval as [k, n, 0, hi, lo2, hi2], so a nonzero rate has its lower side
    (review F12)."""
    if not n:
        return None
    c = stats.proportion_ci(int(k), int(n), DETAIL_LEVEL, sides=sides)
    out = [int(k), int(n), c.lo, c.hi]
    if sides == "upper" and k > 0:
        c2 = stats.proportion_ci(int(k), int(n), DETAIL_LEVEL, sides="two")
        out += [c2.lo, c2.hi]
    return out


def _upper(k: int, n: int) -> float | None:
    return stats.proportion_ci(k, n, DETAIL_LEVEL, sides="upper").hi if n else None


def _rates(c) -> dict:
    """Intervals for one counter set (a tally cell or a sum of cells)."""
    out = {
        "pass_on_bad": _ci(c.get("PASS_ON_BAD", 0), c.get("bad", 0), "upper"),
        "pass_on_good": _ci(c.get("pass_on_good", 0), c.get("good", 0), "two"),
        "unsound": _ci(c.get("UNSOUND", 0), c.get("with_bound", 0), "upper"),
        "inapplicable_good": _ci(c.get("inapplicable_good", 0), c.get("good", 0), "two"),
        "inapplicable_bad": _ci(c.get("inapplicable_bad", 0), c.get("bad", 0), "two"),
        "denied": _ci(c.get("DENIED", 0), c.get("denial_qualifying", 0), "two"),
        "pass_on_bad_given_ev_changed": _ci(c.get("ec_PASS_ON_BAD", 0), c.get("ec_bad", 0), "upper"),
        "unsound_given_ev_changed": _ci(c.get("ec_UNSOUND", 0), c.get("ec_with_bound", 0), "upper"),
        "denied_given_ev_changed": _ci(c.get("ec_DENIED", 0), c.get("ec_denial_qualifying", 0), "two"),
        "pass_on_good_given_ev_unchanged": _ci(c.get("pass_on_good", 0) - c.get("ec_pass_on_good", 0),
                                               c.get("good", 0) - c.get("ec_good", 0), "two"),
    }
    return {k: v for k, v in out.items() if v is not None}


def correlation_evidence(state, tally) -> list[dict]:
    """One ref-impl CorrelationEvidence entry per (route, class): module
    docstring, Detail. `records` stays empty until `cite_records`."""
    design = state["design"]
    n = state["n"]
    hw = hardware_signature()
    workloads = (f"linsys-dev-v1 (public) n={n}: {len(state['cases'])} instances whose reference converged, "
                 f"uniform; skipped {len(state['skipped'])}")
    entries = []
    for route, (method, ev) in ROUTES_BY_DESIGN[design].items():
        for fc in (TRANSIENT, STATE_CORRUPTION):
            kinds = pooled_kinds(route, design, fc)
            cells = [tally.get(f"{route}/{k}", {}) for k in kinds]
            bad = sum(c.get("ec_bad" if ev else "bad", 0) for c in cells)
            miss = sum(c.get("ec_PASS_ON_BAD" if ev else "PASS_ON_BAD", 0) for c in cells)
            entries.append({
                "producer_id": PRODUCER_ID, "verifier_id": route_verifier_id(route, design), "fault_class": fc,
                "trials": bad, "misses": miss, "miss_upper": _upper(miss, bad) if bad else 1.0,
                "confidence": DETAIL_LEVEL,
                "records": [],
                "conditions": {
                    "producer_version": producer_version(), "verifier_version": __version__,
                    "hardware": f"{hw}||{hw}", "fault_distribution": fault_distribution(fc, route, design),
                    "workloads": workloads,
                    "route": route, "method": method, "design": design,
                    "verifier_id_base": verifier_base_id(method),
                    "evidence_source": {"lu": "producer factorization", "R": "producer approximate inverse",
                                        None: "none"}[ev],
                    "registry_class": fc in ("transient-hardware",),
                },
            })
    return entries


def cite_records(point_detail: dict, ids_by_output: dict, summary_id: str) -> None:
    """Fill each correlation-evidence entry's `records` with the per-point
    summary record, which holds the entry's trials and misses, followed by
    the route's own output records (review F7).

    Runner hook: the summary's id is allocated when it is appended, so the
    runner has to call this after the id is known and before the record is
    validated and written, with {output name: record id} of the point. Until
    the runner does, it overwrites `records` with all the point's output ids,
    none of which holds the entry's counts.
    """
    design = point_detail.get("design", DEFAULT_DESIGN)
    for e in point_detail.get("correlation_evidence", []) or []:
        route = e["conditions"]["route"]
        own = [rid for name, rid in ids_by_output.items()
               if (p := parse_output(name, design)) is not None and p[1] == route]
        e["records"] = [summary_id] + own


def census(state) -> dict:
    """Deterministic sweeps over every instance of the point (v2; review F4,
    F1): exact counts over the instance set, not samples, so no interval.

    - `scaled_U_state[route][k]`: x = lu_solve((U scaled by 2^k, piv), b)
      checked with those factors: bad, pass on bad, unsound;
    - `scaled_U_export[route][k]`: the fault-free x checked with U scaled by
      2^k: among instances whose self route passes x, how many are denied;
      unsound bounds on good answers;
    - `chosen_factor_pass_on_bad[route]`: a malicious producer returns x = 0
      and U scaled by 2^k for the smallest k in K_CHOSEN that passes;
    - `chosen_R_denial[route]`: R = 0 handed on with the fault-free x.
    """
    design = state["design"]
    routes = ROUTES_BY_DESIGN[design]
    n = state["n"]
    lu_routes = [r for r, (m, ev) in routes.items() if ev == "lu"]
    R_routes = [r for r, (m, ev) in routes.items() if ev == "R"]
    st = {r: {k: Counter() for k in K_GRID} for r in lu_routes}
    ex = {r: {k: Counter() for k in K_GRID} for r in lu_routes}
    chosen = {r: Counter() for r in lu_routes}
    chosen_k = {r: Counter() for r in lu_routes}
    deny_R = {r: Counter() for r in R_routes}

    def chk(A, b, x, method, claim, **kw):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return _checker(method)(A, b, x, method, claim=claim, fp_checked=True, **kw)

    for case in state["cases"]:
        A, b = case["inst"].A, case["inst"].b
        lu0, piv = case["lu_clean"]
        eps_claim, _, claims = claims_for(case, n, "lu")
        fwd = claims["forward"]
        x_clean = case["x_clean"]
        err_clean = case["err_ctrl"]["lu"]
        good_clean = MUT.truth_forward(err_clean, eps_claim, case["ref_unc"]) == "good"
        self_pass = {r: good_clean and chk(A, b, x_clean, routes[PARTNER[r]][0], fwd).verdict == "pass"
                     for r in lu_routes + R_routes}
        for k in K_GRID:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                Fk = (scale_U(lu0, k), piv)          # k = 1023 overflows some entries to inf: intended
                xk = lu_solve(Fk, b, check_finite=False)
            fin = bool(np.all(np.isfinite(xk)))
            err_k = linsys.forward_error_inf(xk, case["x_ref"]) if fin else math.inf
            t_k = MUT.truth_forward(err_k, eps_claim, case["ref_unc"])
            for r in lu_routes:
                m = routes[r][0]
                e = chk(A, b, xk, m, fwd, lu=Fk)
                c = st[r][k]
                c["instances"] += 1
                c[t_k] += 1
                c["unknown"] += e.kind == "unknown"
                c["pass_on_bad"] += t_k == "bad" and e.verdict == "pass"
                if e.kind != "unknown":
                    s = _soundness(e, "forward", err_k, 0.0, case["ref_unc"])
                    c["with_bound"] += s is not None
                    c["unsound"] += s == 1
                e2 = chk(A, b, x_clean, m, fwd, lu=Fk)
                c2 = ex[r][k]
                c2["instances"] += 1
                c2["self_passes"] += self_pass[r]
                c2["denied"] += self_pass[r] and e2.verdict != "pass"
                c2["unknown"] += e2.kind == "unknown"
                if e2.kind != "unknown":
                    s2 = _soundness(e2, "forward", err_clean, 0.0, case["ref_unc"])
                    c2["with_bound"] += s2 is not None
                    c2["unsound_on_good"] += s2 == 1 and good_clean
        x0 = np.zeros_like(x_clean)
        t0 = MUT.truth_forward(linsys.forward_error_inf(x0, case["x_ref"]), eps_claim, case["ref_unc"])
        for r in lu_routes:
            chosen[r]["instances"] += 1
            chosen[r]["bad"] += t0 == "bad"
            for k in K_CHOSEN:
                with np.errstate(all="ignore"):
                    Fk = (scale_U(lu0, k), piv)
                if chk(A, b, x0, routes[r][0], fwd, lu=Fk).verdict == "pass":
                    chosen[r]["passed"] += t0 == "bad"
                    chosen_k[r][k] += 1
                    break
        for r in R_routes:
            e = chk(A, b, x_clean, routes[r][0], fwd, R=np.zeros_like(case["R_clean"]))
            deny_R[r]["instances"] += 1
            deny_R[r]["self_passes"] += self_pass[r]
            deny_R[r]["denied"] += self_pass[r] and e.verdict != "pass"
            deny_R[r]["unknown"] += e.kind == "unknown"
    return {
        "note": ("exact counts over the point's instances (a census, not a sample; no interval). Claims: the LU "
                 "pipeline's a priori forward model. state: x and the checked factors both from U scaled by 2^k; "
                 "export: fault-free x, factors with U scaled by 2^k; chosen: x = 0 with U scaled by 2^k for the "
                 f"smallest k in {list(K_CHOSEN)} that passes (a producer that chooses its factors can compute the "
                 "verifier's verdict itself); chosen R: R = 0 with the fault-free x"),
        "scaled_U_state": {r: {str(k): dict(v) for k, v in d.items()} for r, d in st.items()},
        "scaled_U_export": {r: {str(k): dict(v) for k, v in d.items()} for r, d in ex.items()},
        "chosen_factor_pass_on_bad": {r: dict(chosen[r], smallest_k_that_passed={str(k): v for k, v in
                                                                                chosen_k[r].items()})
                                      for r in lu_routes},
        "chosen_R_denial": {r: dict(v) for r, v in deny_R.items()},
    }


def summarize_point(state, *, with_census: bool = True):
    design = state["design"]
    routes = ROUTES_BY_DESIGN[design]
    faults = FAULTS_BY_DESIGN[design]
    tally = {k: dict(v) for k, v in sorted(state["tally"].items())}
    for c in tally.values():
        c["rates"] = _rates(c)
    per_route = {}
    for route in routes:
        tot = Counter()
        for k in faults:
            tot.update({a: v for a, v in tally.get(f"{route}/{k}", {}).items() if isinstance(v, int)})
        per_route[route] = {"counts": dict(tot), "rates": _rates(tot)}
    by_k = {key: {str(k): dict(v) for k, v in sorted(d.items())} for key, d in sorted(state["by_k"].items())}
    evidence = correlation_evidence(state, tally)
    desc = {c["method"]: c for c in L.descriptor()["checks"]}
    desc.update({c["method"]: c for c in D.descriptor()["checks"]})
    derivation_inputs = {
        route: {"method": m, "descriptor_needs": desc[m]["needs"],
                "producer_evidence_consumed": {"lu": "factorization (packed factors; pivots unused)",
                                               "R": "approximate inverse R", None: None}[ev],
                "trust_role_of_evidence": TRUST_ROLE.get(route),
                "kinds_that_reach_it": pooled_kinds(route, design),
                "independence_note": (
                    "factors A with the producer's own method: bitwise the producer's fault-free factors on "
                    f"{sum(c['self_factorization_equal'] for c in state['cases'])}/{len(state['cases'])} instances; "
                    "independent of corruptions applied after or outside the factorization only; no shared-method "
                    "fault injected (review F5)") if route in ("ce-self", "ce2-self") else None}
        for route, (m, ev) in routes.items()}
    out = {
        "design": design,
        "tally": tally,
        "tally_note": (
            "per 'route/fault kind' counts. good / bad / bad_unattributed / truth_ambiguous: the claim in the route's "
            "sense (bad = fault-attributed: not a control, and the same pipeline's fault-free answer on that instance "
            "meets the claim). PASS_ON_BAD, pass_on_good, UNSOUND (over with_bound), soundness_ambiguous, "
            "inapplicable (kind unknown, EXCEPTION included) split into inapplicable_good / inapplicable_bad; "
            "denial_qualifying: good answer that the self partner passes, DENIED: the route does not; ev_changed: "
            "the consumed evidence (F[0] or R; for a self route, its partner's) differs bitwise from the fault-free "
            "producer's export, and ec_* are the counters restricted to those trials (rates *_given_ev_changed; "
            "pass_on_good_given_ev_unchanged is the complement for pass_on_good); bound_equal_partner: the "
            "established bound equals the self partner's bit for bit (both unknown counts as equal); "
            "answer_changed: x differs bitwise from the fault-free LU-pipeline answer; fp_warnings: numpy warnings "
            "inside the verifier. rates: [k, n, lo, hi], Clopper-Pearson at "
            f"{DETAIL_LEVEL:.0%}, one-sided upper (lo = 0) for pass_on_bad and unsound, two-sided otherwise; a "
            "one-sided entry with k > 0 appends the two-sided [lo2, hi2]. Each interval holds on its own: there "
            "are many, and no family-wise statement is made (review F12)"),
        "per_route": per_route,
        "by_k": by_k,
        "by_k_note": "scaled-U kinds: the route's counters per drawn log2 scale k (U or R scaled by 2^k)",
        "correlation_evidence": evidence,
        "correlation_evidence_note": (
            "field names and conditions keys as ref-impl CorrelationEvidence @ 19915b4. verifier_id is "
            "'<verifier id>/<route>' until ref-impl adds a route key, so each (producer_id, verifier_id, "
            "fault_class) key has one entry; conditions.verifier_id_base is the verifier's own id. 'records' is "
            "filled by cite_records: the per-point summary record (which holds trials and misses) first, then the "
            "route's own output records. A runner without that hook overwrites it with all the point's output ids. "
            "trials = fault-attributed bad results of the route's reaching kinds in the class (see "
            "conditions.fault_distribution); misses = verdict pass among them; miss_upper = Clopper-Pearson "
            f"one-sided {DETAIL_LEVEL:.0%} upper bound (1.0 when trials = 0). fault_class "
            "producer-state-corruption is not a ref-impl registry class (conditions.registry_class false): derive() "
            "never matches it"),
        "derivation_inputs": derivation_inputs,
        "pass_on_bad_examples": state["examples"], "denial_examples": state["denial_examples"],
        "verifier_exceptions": state["exceptions"],
        "instances_used": len(state["cases"]), "instances_skipped_reference_not_converged": state["skipped"],
        "self_factorization_equals_producer": [sum(c["self_factorization_equal"] for c in state["cases"]),
                                               len(state["cases"])],
        "control_claim_false": {pipe: {s: sum(t[pipe][s] != "good" for t in state["control_truth"])
                                       for s in ("forward", "backward")} for pipe in ("lu", "inv")},
        "fault_kinds": {k: FAULT_DOC[k] for k in faults}, "fault_class": {k: FAULT_CLASS[k] for k in faults
                                                                          if k in FAULT_CLASS},
        "reach": {ev or "answer": sorted(k for k in REACH[ev] if k in faults) for ev in ("lu", "R", None)},
        "producer": {"id": PRODUCER_ID, "name": PRODUCER_NAME, "version": producer_version(),
                     "pipeline": "F = lu_factor(A); R = lu_solve(F, I); x = lu_solve(F, b) (LU pipeline) or "
                                 "x = R b (inverse pipeline); evidence (F, R); export kinds corrupt the evidence "
                                 "after x is computed"},
        "claims": ({"model_forward": "2 n u kappa_inf(A) ||x_clean||_inf", "model_backward": "c = 2 n u (both pipelines)"}
                   if design == "v1" else
                   {"lu_pipeline": {"forward": "2 n u kappa_inf(A) ||x_clean||_inf", "backward": "c = 2 n u"},
                    "inverse_pipeline": {"forward": "2 n u kappa_inf(A) ||x_inv_clean||_inf",
                                         "backward": "c = 2 n u kappa_inf(A)"}}),
        "zero_failure_bad_results_needed": stats.zero_failure_sample_size(P_TARGET, DETAIL_LEVEL),
        "detail_interval_level": DETAIL_LEVEL,
    }
    if design == "v2" and with_census:
        out["census"] = census(state)
        out["worst_case_next_to_random"] = _worst_vs_random(out, tally)
    return out


def _worst_vs_random(summary, tally) -> dict:
    """The random-fault rate next to the chosen-evidence worst case (review F4)."""
    cen = summary["census"]
    res = {}
    for r, c in cen["chosen_factor_pass_on_bad"].items():
        cell = tally.get(f"{r}/lu-scaled-U", {})
        res[r] = {"random_lu_scaled_U_pass_on_bad_given_F_changed": _ci(cell.get("ec_PASS_ON_BAD", 0),
                                                                         cell.get("ec_bad", 0), "upper"),
                  "random_pooled_pass_on_bad_given_F_changed": summary["per_route"][r]["rates"].get(
                      "pass_on_bad_given_ev_changed"),
                  "chosen_factor_pass_on_bad": [c.get("passed", 0), c.get("bad", 0)]}
    for r, c in cen["chosen_R_denial"].items():
        res[r] = {"random_denied_given_R_changed": summary["per_route"][r]["rates"].get("denied_given_ev_changed"),
                  "chosen_R_zero_denied": [c.get("denied", 0), c.get("self_passes", 0)]}
    return res


# ----------------------------------------------------------------------------
# Record descriptions
# ----------------------------------------------------------------------------

def parse_output(name: str, design: str = DEFAULT_DESIGN):
    """(metric, route, ev or None) for an output name of `design`, else None."""
    routes = ROUTES_BY_DESIGN[design]
    base, sep, cond = name.partition("__given_")
    ev = None
    if sep:
        if design == "v1" or not cond.endswith("_changed") or cond[:-len("_changed")] not in ("lu", "R"):
            return None
        ev = cond[:-len("_changed")]
    for m in sorted(METRICS_BY_DESIGN[design], key=len, reverse=True):
        if base.startswith(m + "_") and base[len(m) + 1:] in routes:
            route = base[len(m) + 1:]
            if ev is not None and (m not in CONDITIONAL_METRICS or
                                   (routes[route][1] or routes.get(SELF_OF.get(route, ""), (None, None))[1]) != ev):
                return None
            if m == "denied" and route not in PARTNER:
                return None
            return m, route, ev
    return None


INTERVAL_ASSUMPTIONS = ("trials i.i.d. (one SeedSequence per repetition; instance drawn with replacement from the "
                        "fixed set); given which trials qualify, the qualifying indicators are i.i.d. with a common "
                        "probability, so the Clopper-Pearson coverage holds conditionally on n and hence "
                        "unconditionally [reasoned]; the rate is over this distribution of instances and fault kinds")


def stopping_text(metric: str, route: str, ev: str | None, design: str, reps) -> str:
    """The `stopping` statement of an output's record (review F8)."""
    if design == "v1" and metric == "inapplicable":
        return f"n fixed in advance: every one of the {reps} trials"
    partner = PARTNER.get(route)
    qualifying = {
        "pass_on_bad": ("bad results (claim false in the route's sense)" if design == "v1" else
                        "fault-attributed bad results (claim false in the route's sense; controls, and instances whose "
                        "fault-free pipeline answer already fails the claim, excluded)"),
        "pass_on_good": "good results (claim true in the route's sense)",
        "unsound": "trials on which the route established a bound and its soundness is decidable outside the "
                   "reference margin",
        "inapplicable_good": "good results (claim true in the route's sense)",
        "inapplicable_bad": "fault-attributed bad results",
        "denied": f"good results that the self route {partner} passes",
    }[metric]
    if ev:
        producer = route if route in PARTNER else SELF_OF[route]
        qualifying += (f" in trials in which {producer}'s consumed evidence ({EVIDENCE_WHAT[ev]}) differs bitwise "
                       f"from the fault-free producer's export")
    return f"n = {qualifying} among {reps} fixed trials; interval conditional on n"


def describe(point, name, spec):
    design = point.get("design", DEFAULT_DESIGN)
    p = parse_output(name, design)
    if p is None:
        return None
    metric, route, cond = p
    n = int(point["n"])
    reps = spec.get("reps", "the spec's")
    routes = ROUTES_BY_DESIGN[design]
    method, ev = routes[route]
    faults = FAULTS_BY_DESIGN[design]
    src = {"lu": "the producer's LU factors (needs: factorization)",
           "R": "the producer's approximate inverse R",
           None: "no producer evidence"}[ev]
    if design == "v1":
        pop = (f"linsys-dev-v1 n={n} (instances whose reference converged) x {len(faults)} producer fault kinds, "
               f"uniform (2 controls, {len(LU_FAULTS)} factorization, {len(R_FAULTS)} inverse); faults injected in "
               f"the producer's state before its answer is computed (common cause)")
    else:
        pop = (f"linsys-dev-v1 n={n} (instances whose reference converged) x {len(faults)} fault kinds, uniform "
               f"(2 controls, {len(STATE_FAULTS)} producer-state corruptions injected before the answer is computed, "
               f"{len(EXPORT_FAULTS)} export-time corruptions of F or R with a fault-free answer); design v2")
    cond_txt = ""
    if cond:
        producer = route if route in PARTNER else SELF_OF[route]
        cond_txt = (f"; only trials in which {producer}'s consumed evidence ({EVIDENCE_WHAT[cond]}) differs bitwise "
                    f"from the fault-free producer's export")
    stopping = stopping_text(metric, route, cond, design, reps)
    base = {"estimand": "proportion",
            "prototype_limit": "synthetic scipy-LU producer in the verifier's process (shared host, interpreter, "
                               "LAPACK); software array corruptions, not physical faults; rates hold for this "
                               "distribution of instances and fault kinds only",
            "detail": {"design": design, "stopping": stopping, "interval_assumptions": INTERVAL_ASSUMPTIONS}}
    stop_note = f" Stopping: {stopping} ({INTERVAL_ASSUMPTIONS})."
    claim_txt = ("a priori model claim (forward 2 n u kappa_inf ||x||, backward 2 n u)" if design == "v1" else
                 "a priori model claim of its pipeline (LU: forward 2 n u kappa_inf ||x_clean||, backward 2 n u; "
                 "inverse: forward 2 n u kappa_inf ||x_inv_clean||, backward 2 n u kappa_inf)")
    pair = ("Compare only within a pair establishing the same statement: ce-producerLU vs ce-self, "
            "ce2-producerLU vs ce2-self, ai-producerR vs ai-self." if design == "v2" else
            "Compare only within a pair establishing the same statement: ce-producerLU vs ce-self, "
            "ai-producerR vs ai-self.")
    if metric == "pass_on_bad":
        note = (f"Per fault kind tally and ref-impl CorrelationEvidence fields in the point summary. {pair}")
        if design == "v2":
            note += f" Read it next to pass_on_good_{route}: a route that passes no true claim has pass-on-bad 0 " \
                    "by construction."
            if method == M_CE:
                note += (" On the a priori claim the binary64 condition-estimate bound is 1.2-7.4 times the claim on "
                         "fault-free answers (review F2): with fault-free factors this route passes no true claim, "
                         "so a zero here is uninformative: it says nothing about selectivity; the ce pair is compared on the dot2 family "
                         "(ce2-*), and this pair on its unsound rate.")
        return dict(base, sides="upper",
                    subject=f"pass on bad: verdict 'pass' by {method} using {src}, on a producer result whose "
                            f"{claim_txt} is false in the route's sense"
                            f"{'' if design == 'v1' else ' (fault-attributed)'}; route {route}{cond_txt}; {pop}",
                    metric=f"pass-on-bad rate, route {route}{' | ' + cond + ' changed' if cond else ''}",
                    unit="fraction", notes=note + stop_note)
    if metric == "pass_on_good":
        note = (f"the selectivity companion of pass_on_bad_{route} (review F2): 0 here makes that route's "
                "pass-on-bad zero uninformative.")
        if ev == "lu":
            note += (" Corrupted factors can make this route pass a good answer for the wrong reason (U scaled by "
                     "2^k, k > 0, shrinks the bound: right verdict, unsound bound); the point summary's "
                     "per_route rates give pass_on_good_given_ev_unchanged, the rate with the fault-free factors.")
        return dict(base, sides="two",
                    subject=f"pass on good: verdict 'pass' by {method} using {src}, on a producer result whose "
                            f"{claim_txt} is true in the route's sense; route {route}; {pop}",
                    metric=f"pass-on-good rate, route {route}", unit="fraction",
                    notes=note + stop_note)
    if metric == "unsound":
        notes = ("the modelled route's validity depends on the evidence when it is the producer's"
                 if ev == "lu" else
                 "certified route: any violation is a verifier defect (delta_defect, D31)"
                 if method in (M_AI, M_RG) else
                 "modelled route on the verifier's own factorization")
        return dict(base, sides="upper",
                    subject=f"soundness violations of {method} using {src}: established bound below the true "
                            f"error, over every trial with a bound; route {route}{cond_txt}; {pop}",
                    metric=f"unsound rate, route {route}{' | ' + cond + ' changed' if cond else ''}",
                    unit="fraction", notes=notes + "." + stop_note)
    if metric == "inapplicable":   # v1
        return dict(base, sides="two",
                    subject=f"inapplicable: {method} using {src} returned kind 'unknown' (no bound; verifier "
                            f"exceptions included and tallied separately), over every trial; route {route}; {pop}",
                    metric=f"inapplicable rate, route {route}", unit="fraction",
                    notes="pooled over good and bad answers: the v1 design injects no fault that leaves the answer "
                          "good and spoils the evidence, so this rate does not measure denial of verification "
                          "(review F1; design v2 does)." + stop_note)
    if metric in ("inapplicable_good", "inapplicable_bad"):
        which = "good results" if metric == "inapplicable_good" else "fault-attributed bad results"
        return dict(base, sides="two",
                    subject=f"inapplicable on {which}: {method} using {src} returned kind 'unknown' (no bound; "
                            f"verifier exceptions included); route {route}; {pop}",
                    metric=f"inapplicable rate on {which}, route {route}", unit="fraction",
                    notes=("on good results this is an availability cost; on bad results an 'unknown' turns a fail "
                           "with a bound into a fail without one and changes no verdict (review F1)." + stop_note))
    # denied
    partner = PARTNER[route]
    return dict(base, sides="two",
                subject=f"denial of verification: {route} ({method} using {src}) does not pass a good producer "
                        f"result that {partner} (same method, no producer evidence) passes, i.e. P({route} does not "
                        f"pass | good answer, {partner} passes){cond_txt}; {pop}",
                metric=f"denial rate, route {route}{' | ' + cond + ' changed' if cond else ''}", unit="fraction",
                notes=("the availability cost of the producer's evidence. A producer that chooses its evidence denies "
                       "every time (summary census: chosen R = 0, chosen U scaled by 2^-k); this is the rate for "
                       "this random fault mixture." + stop_note))


# ----------------------------------------------------------------------------
# Sizing pilot (not logged) and the reps arithmetic (module docstring)
# ----------------------------------------------------------------------------

def pilot(n: int, per_kind: int, seed: int = PILOT_SEED, design: str = "v2") -> dict:
    """Run `per_kind` trials of every kind of `design` at size n with the kind
    forced (instance uniform), seeds SeedSequence(seed, spawn_key=(n,
    kind_index, j)); return the summary without census. Not logged."""
    st = setup({"n": n, "design": design}, None)
    faults = FAULTS_BY_DESIGN[design]
    for ki, kind in enumerate(faults):
        for j in range(per_kind):
            rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(n, ki, j)))
            ci = int(rng.integers(len(st["cases"])))
            other = None
            if kind == "lu-other-matrix":
                other = st["cases"][(ci + 1 + int(rng.integers(len(st["cases"]) - 1))) % len(st["cases"])]["inst"].A
            _trial(st, ci, kind, rng, other)
    return summarize_point(st, with_census=False)


def reps_needed(p: float, target: int, prob: float = 0.99) -> int:
    """Smallest N with P(Binomial(N, p) >= target) >= prob [computed: scipy]."""
    from scipy.stats import binom
    if not 0 < p <= 1:
        raise ValueError("p in (0, 1]")
    lo, hi = target, max(target, int(math.ceil(2 * target / p)) + 100)
    while binom.sf(target - 1, hi, p) < prob:
        hi *= 2
    while lo < hi:
        mid = (lo + hi) // 2
        if binom.sf(target - 1, mid, p) >= prob:
            hi = mid
        else:
            lo = mid + 1
    return lo
