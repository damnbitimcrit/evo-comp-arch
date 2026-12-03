#!/usr/bin/env python3
"""Executable checks for WP1-L20 "Guest-semantic observation, including lock state".

Companion to ../2026-11-30-formal-wp1-proofs-L01-L20-L24.md, section L20.
Standard library only. Run: python3 -I l20_lock_observation.py

Model T (convention-free interface). A guest run is a trace of machine events:
('st', w, v) store value v to word w; ('ld', w) load; ('trap',) a trap. The
observer sees the whole trace (every store and load: more than any hypervisor
sees), or a coarsening of it. A lock convention says which words are locks and
what the values mean; the observer is not told it.

  Event form  Lambda_E: per word, not a lock, or a lock whose acquire values are a
              nonempty set Acq_w; a store of v in Acq_w acquires, any other store
              to w releases; all locks start free.
  State form  Lambda_S: held iff the memory restricted to some lock word (or pair
              of words) lies in a held set that excludes the reference memory m0.

Checks:
  T1  (Theorem 5) The maximal sound "no lock held" predicate P*(view) = CLEAR iff no convention
      in the class holds a lock in any trace with that view.
      Closed forms: Lambda_E -> CLEAR iff the trace has no store;
                    Lambda_S -> CLEAR iff the final memory equals m0.
  T2  Coarser views (traps and instruction counts only; final memory and traps):
      P* clears only views that no store-containing trace can produce
      (Lambda_E) / only views all of whose traces end at m0 (Lambda_S).
  T3  The literal wp1/GT wording "no sound, non-constant predicate" is false:
      P* is sound and non-constant (it clears the store-free traces). The true
      statement is T1's closed form.
  W   Model W counterexample: the code is visible and one guest K has a fixed,
      documented convention. A predicate that recognises K and evaluates K's
      convention is sound over the class and clears traces with stores.
"""
from itertools import product, combinations

FAIL = []


def check(cond, msg):
    if not cond:
        FAIL.append(msg)
        print("FAIL:", msg)


def nonempty_subsets(xs):
    xs = list(xs)
    for r in range(1, len(xs) + 1):
        for c in combinations(xs, r):
            yield frozenset(c)


def events(k, q):
    ev = [("st", w, v) for w in range(k) for v in range(q)]
    ev += [("ld", w) for w in range(k)]
    ev += [("trap",)]
    return ev


def traces(k, q, T):
    ev = events(k, q)
    for n in range(T + 1):
        yield from product(ev, repeat=n)


def final_memory(tr, m0):
    m = list(m0)
    for e in tr:
        if e[0] == "st":
            m[e[1]] = e[2]
    return tuple(m)


def last_store(tr, w):
    v = None
    for e in tr:
        if e[0] == "st" and e[1] == w:
            v = e[2]
    return v


# ---- convention classes -------------------------------------------------
def lambda_E(k, q):
    per_word = [None] + list(nonempty_subsets(range(q)))
    for choice in product(per_word, repeat=k):
        yield ("E", choice)


def lambda_S(k, q, m0):
    per_word = [[None] + list(nonempty_subsets(set(range(q)) - {m0[w]})) for w in range(k)]
    for choice in product(*per_word):
        yield ("S1", choice)
    # two-word conventions on words (0, 1): held iff (m[0], m[1]) in H, H excludes (m0[0], m0[1])
    if k >= 2:
        cells = [c for c in product(range(q), repeat=2) if c != (m0[0], m0[1])]
        for H in nonempty_subsets(cells):
            yield ("S2", H)


def held(conv, tr, m0):
    kind, data = conv
    if kind == "E":
        for w, acq in enumerate(data):
            if acq is not None:
                v = last_store(tr, w)
                if v is not None and v in acq:
                    return True
        return False
    m = final_memory(tr, m0)
    if kind == "S1":
        return any(H is not None and m[w] in H for w, H in enumerate(data))
    if kind == "S2":
        return (m[0], m[1]) in data
    raise ValueError(kind)


def has_store(tr):
    return any(e[0] == "st" for e in tr)


def view_counts(tr):
    # traps exactly, every other event only as "something ran"
    return tuple("trap" if e[0] == "trap" else "x" for e in tr)


def view_memtrap(tr, m0):
    return (final_memory(tr, m0), sum(1 for e in tr if e[0] == "trap"), len(tr))


def run_model_T(k, q, T, m0):
    trs = list(traces(k, q, T))
    classes = {"Lambda_E": list(lambda_E(k, q)), "Lambda_S": list(lambda_S(k, q, m0))}
    print(f"  k={k} words, q={q} values, traces up to length {T} ({len(trs)} traces), m0={m0}")
    for name, cls in classes.items():
        pstar = {tr: not any(held(c, tr, m0) for c in cls) for tr in trs}
        if name == "Lambda_E":
            closed = {tr: not has_store(tr) for tr in trs}
        else:
            closed = {tr: final_memory(tr, m0) == tuple(m0) for tr in trs}
        check(pstar == closed, f"T1 {name} k={k} q={q} m0={m0}")
        n_clear = sum(pstar.values())
        n_clear_with_store = sum(1 for tr in trs if pstar[tr] and has_store(tr))
        print(f"   T1 {name}: {len(cls)} conventions; P* clears {n_clear} of {len(trs)} traces; "
              f"closed form holds: {pstar == closed}; cleared traces containing a store: {n_clear_with_store}")
        # T2: coarser views
        for vname, vf in (("traps+counts", view_counts), ("final memory+trap count+length", lambda t: view_memtrap(t, m0))):
            groups = {}
            for tr in trs:
                groups.setdefault(vf(tr), []).append(tr)
            p_view = {v: all(pstar[t] for t in ts) for v, ts in groups.items()}
            if vname == "traps+counts":
                expect = {v: all(x == "trap" for x in v) for v in groups}
            else:
                # cleared iff no trace with this view can contain a store (E) / end away from m0 (S)
                expect = {v: all(closed[t] for t in ts) for v, ts in groups.items()}
                if name == "Lambda_E":
                    # a view with final memory m0 and a non-trap slot admits a store of m0[w] to w
                    expect = {v: (v[2] - v[1] == 0) for v in groups}
            check(p_view == expect, f"T2 {name} {vname}")
            print(f"   T2 {name}, view = {vname}: {len(groups)} views, P* clears {sum(p_view.values())} "
                  f"(matches the closed form: {p_view == expect})")
        # T3: literal claim
        nonconstant = len(set(pstar.values())) > 1
        check(nonconstant, "T3 P* should be non-constant (clears store-free traces)")
    print("   T3: P* is sound and non-constant, so 'no sound non-constant predicate' is false as worded;")
    print("       what holds is that P* clears no trace containing a store (event form) / no trace that")
    print("       changed memory (state form)")


def run_model_W(k=2, q=3, T=3):
    m0 = tuple([0] * k)
    trs = list(traces(k, q, T))
    lamK = ("E", tuple([frozenset({1})] + [None] * (k - 1)))  # K documents: word 0 is a lock, 1 = acquire
    guests = [("K", lamK)] + [("U", c) for c in lambda_E(k, q)]
    # P_K: recognise K by its (visible) code; otherwise say MAYBE
    def P_K(code, tr):
        return code == "K" and not held(lamK, tr, m0)
    unsound = [(g, tr) for g in guests for tr in trs if P_K(g[0], tr) and held(g[1], tr, m0)]
    check(not unsound, "W: P_K unsound")
    cleared_with_store = sum(1 for tr in trs if P_K("K", tr) and has_store(tr))
    check(cleared_with_store > 0, "W: P_K should clear traces with stores")
    print(f"  W: class = guest K with its documented convention + unknown guests with all {len(guests) - 1} event conventions")
    print(f"     P_K is sound on all {len(guests) * len(trs)} (guest, trace) pairs; for K it clears "
          f"{cleared_with_store} traces that contain stores (e.g. st(0,1) st(0,0) st(1,2))")
    ex = (("st", 0, 1), ("st", 0, 0), ("st", 1, 2))
    check(P_K("K", ex), "W: example trace not cleared")


def run_restricted(k=2, q=3, T=3):
    """Way around by restricting the class: the guest declares that only word 0 can be a lock."""
    m0 = tuple([0] * k)
    trs = list(traces(k, q, T))
    cls = [c for c in lambda_E(k, q) if all(a is None for a in c[1][1:])]
    pstar = {tr: not any(held(c, tr, m0) for c in cls) for tr in trs}
    closed = {tr: last_store(tr, 0) is None for tr in trs}
    check(pstar == closed, "R: restricted class closed form")
    n = sum(1 for tr in trs if pstar[tr] and has_store(tr))
    check(n > 0, "R: restricted class should clear traces with stores")
    print(f"  R: conventions restricted to word 0 ({len(cls)} conventions): P* clears exactly the traces with no store "
          f"to word 0; {n} cleared traces contain stores")


if __name__ == "__main__":
    print("Model T (convention-free interface)")
    run_model_T(2, 3, 3, (0, 0))
    run_model_T(2, 3, 3, (2, 1))
    run_model_T(3, 2, 3, (0, 0, 0))
    print("Model W (code visible, one guest with a fixed documented convention)")
    run_model_W()
    print("Restricted class (guest declares its lock words; a claim, see L24)")
    run_restricted()
    print("ALL CHECKS PASSED" if not FAIL else f"{len(FAIL)} CHECK(S) FAILED")
    raise SystemExit(1 if FAIL else 0)
