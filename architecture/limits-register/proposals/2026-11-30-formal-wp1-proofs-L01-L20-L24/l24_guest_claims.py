#!/usr/bin/env python3
"""Executable checks for WP1-L24 "Guest claims cannot grant against a hostile guest".

Companion to ../2026-11-30-formal-wp1-proofs-L01-L20-L24.md, section L24.
Standard library only; exact arithmetic. Run: python3 -I l24_guest_claims.py

Model. At a decision the realizable states are triples (n, h, c): n the non-guest
observation (hart-latched, hypervisor-observed, owner-sealed), h in {0, 1} the
hazard, c the guest claim. A decision rule V(n, c) in {deny, grant} may check c in
any way at all (V ranges over every function). Sound: V denies on every realizable
state with h = 1. n certifies absence when every realizable state with that n has
h = 0. V_bot(n, c) = [n certifies absence] reads no claim.

Detachability (the adversary writes the claim): every (n, h) that is realizable
is realizable with every claim value.

Checks:
  G1  Theorem 6: under detachability every sound V satisfies V <= V_bot on
      realizable n, V_bot is sound, and V_bot is the union of all sound rules.
      Exhaustive: all 64 relations R_NH on 3 observation values x 2 hazard values,
      all 512 rules on 3 x 3 (n, c) cells.
  G2  Randomized rules: soundness with grant probability <= eps forces grant
      probability <= eps wherever n does not certify absence (random rational rules).
  G3  Way around, sealed sole writer: if the claim is bound by mechanism to a
      sub-hazard h_s (c = h_s), a sound rule can grant on c for the hazard h_s,
      but for the hazard h_s OR h_p (the adversary also holds plain-word locks)
      no sound rule grants. Exhaustive.
  G4  Contrast with random faults (model F): a claim carrying b check bits is
      falsely accepted with probability 1 / (2^(1+b) - 1) under a uniform random
      corruption, and with probability 1 under the hostile guest.
"""
from fractions import Fraction
from itertools import product
import random

FAIL = []


def check(cond, msg):
    if not cond:
        FAIL.append(msg)
        print("FAIL:", msg)


def g1(a=3, b=3):
    print("G1. Sound rules are dominated by the claim-free rule (Theorem 6), exhaustive")
    NH = [(n, h) for n in range(a) for h in (0, 1)]
    cells = [(n, c) for n in range(a) for c in range(b)]
    rules = list(product((0, 1), repeat=len(cells)))
    n_rel = n_sound = 0
    for mask in range(1, 1 << len(NH)):
        R_NH = {NH[i] for i in range(len(NH)) if mask >> i & 1}
        R = {(n, h, c) for (n, h) in R_NH for c in range(b)}  # detachability
        realizable_n = {n for (n, _) in R_NH}
        cert = {n: all(h == 0 for (m, h) in R_NH if m == n) for n in realizable_n}
        vbot = {(n, c): int(cert.get(n, False)) for (n, c) in cells}
        union = {cell: 0 for cell in cells}
        for V in rules:
            Vd = dict(zip(cells, V))
            sound = all(Vd[(n, c)] == 0 for (n, h, c) in R if h == 1)
            if not sound:
                continue
            n_sound += 1
            for (n, c) in cells:
                if n in realizable_n:
                    check(Vd[(n, c)] <= vbot[(n, c)], f"G1 domination R_NH={sorted(R_NH)} V={V}")
                    union[(n, c)] |= Vd[(n, c)]
        check(all(vbot[(n, c)] == 0 for (n, h, c) in R if h == 1), "G1 V_bot unsound")
        check(all(union[(n, c)] == vbot[(n, c)] for (n, c) in cells if n in realizable_n),
              "G1 V_bot is not the union of sound rules")
        n_rel += 1
    print(f"   {n_rel} realizable relations x {len(rules)} rules; {n_sound} (relation, sound rule) pairs;")
    print("   every sound rule grants only where n alone certifies absence; V_bot attains the union")


def g2(trials=2000):
    print("G2. Randomized rules (probabilistic soundness)")
    rng = random.Random(7)
    n_sound = 0
    for _ in range(trials):
        a, b = 3, 3
        R_NH = {(n, h) for n in range(a) for h in (0, 1) if rng.random() < 0.6} or {(0, 0)}
        eps = Fraction(rng.randint(0, 4), 10)
        V = {(n, c): Fraction(rng.randint(0, 10), 10) for n in range(a) for c in range(b)}
        sound = all(V[(n, c)] <= eps for (n, h) in R_NH if h == 1 for c in range(b))
        if sound:
            n_sound += 1
            for n in {n for (n, _) in R_NH}:
                if not all(h == 0 for (m, h) in R_NH if m == n):
                    check(all(V[(n, c)] <= eps for c in range(b)), "G2")
    check(n_sound > 50, "G2: too few sound samples")
    print(f"   {trials} random rules, {n_sound} of them sound: grant probability <= eps at every non-certifying n")


def g3():
    print("G3. Way around: a claim bound by mechanism (sealed sole writer)")
    # one observation value (n = 0: the observation decides nothing); claim c = h_s by mechanism
    states = [(0, hs, hp, hs) for hs in (0, 1) for hp in (0, 1)]
    cells = [(0, 0), (0, 1)]
    for target, name in ((lambda hs, hp: hs, "h_s (locks taken through the sealed primitives)"),
                         (lambda hs, hp: hs | hp, "h_s OR h_p (any lock, including plain words)")):
        sound_rules = []
        for V in product((0, 1), repeat=2):
            Vd = dict(zip(cells, V))
            if all(Vd[(n, c)] == 0 for (n, hs, hp, c) in states if target(hs, hp)):
                sound_rules.append(Vd)
        best = max(sum(Vd.values()) for Vd in sound_rules)
        vbot_grants = 0  # n = 0 never certifies absence for either target
        print(f"   target {name}: max cells granted by a sound rule = {best}; claim-free rule grants {vbot_grants}")
        if "OR" in name:
            check(best == 0, "G3: plain-word locks should defeat the sealed counter")
        else:
            check(best == 1, "G3: sealed counter should ground a grant for h_s")


def g4():
    print("G4. Random faults (F) against a hostile guest (M-k), one-bit claim with b check bits")
    for b in (4, 8, 16):
        total = 1 << (1 + b)  # encodings of (payload bit, b check bits); 2 valid encodings
        # honest claim says PRESENT; a uniform corruption to one of the other encodings is
        # accepted as ABSENT only if it hits the single valid ABSENT encoding
        pF = Fraction(1, total - 1)
        print(f"   b={b:2d}: P(false ABSENT accepted) under F = 1/{total - 1} = {float(pF):.2e}; under M-k = 1")
        check(pF < Fraction(1, 1 << b), "G4")


if __name__ == "__main__":
    g1()
    g2()
    g3()
    g4()
    print("ALL CHECKS PASSED" if not FAIL else f"{len(FAIL)} CHECK(S) FAILED")
    raise SystemExit(1 if FAIL else 0)
