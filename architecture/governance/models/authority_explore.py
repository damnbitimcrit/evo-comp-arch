#!/usr/bin/env python3
"""Exhaustive explicit-state explorer for the ECA authority-layer model.

Specification: architecture/governance/authority-model.md
("eca.gov.authority" 1.0.0-draft.1). That text is the only authority on
semantics; section numbers below refer to it.

A state is exactly the tuple of per-version records, one per (layer, version),
ordered by layer (spec order pol, con, ver, gov, restricted to LAYERS) and then
by version 1..MAXV. Each record is the 9-tuple

    (st, by, bad, relax, tab, vby, aby, kb, rev)

of spec §4, and nothing else is in the state, so the distinct-state count is
comparable with an independent TLA+ encoding.

The explorer does a breadth-first search from every initial state, checks the
invariants S1-S4 (§7) in every reachable state (BFS order gives a shortest
counterexample), and evaluates the CTL properties W(L) (EF), CanChange(L)
(AG(a => EF q)) and Recover (AG EF q) exactly, by backward reachability over
the explored graph. A property holds iff it holds in every initial state.

    python3 authority_explore.py                    # all configs and mutants
    python3 authority_explore.py --config C2        # one config (or mutant name)
    python3 authority_explore.py --json out.json    # machine-readable results

Exit status 0 iff every result matches the spec's 'Expected' column and the
mutant table (see EXPECTED / MUTANTS for how unstated cells are treated).
Python 3 standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field, replace as dc_replace

# --------------------------------------------------------------------------
# Domains (spec §4)
# --------------------------------------------------------------------------

NONE, P, X, A, D, J = "None", "Proposed", "Experimental", "Adopted", "Deprecated", "Rejected"
STATES = (NONE, P, X, A, D, J)
ST, BY, BAD, RELAX, TAB, VBY, ABY, KB, REV = range(9)
FIELDS = ("st", "by", "bad", "relax", "tab", "vby", "aby", "kb", "rev")
DEFAULT = (NONE, "-", False, False, "-", "-", "-", False, False)

LAYER_ORDER = ("pol", "con", "ver", "gov")  # spec §0 / §3 column order
ACTORS = ("sys", "own")
TABLE_NAMES = ("T0", "T1", "T2")

# Spec §3. Mutants sys-judge and frozen-top edit T0 (see Model.__init__).
BASE_TABLES = {
    "T0": {"pol": {"sys"}, "con": {"own"}, "ver": {"own"}, "gov": {"own"}},
    "T1": {"pol": {"sys"}, "con": {"sys", "own"}, "ver": {"own"}, "gov": {"own"}},
    "T2": {"pol": {"sys"}, "con": {"sys", "own"}, "ver": {"sys", "own"}, "gov": {"sys", "own"}},
}

MUTANT_NAMES = ("selfverify", "incumbent-relax", "sys-judge", "no-revision",
                "direct-revision", "frozen-top", "no-gov-rollback")


def B(v: bool) -> str:
    return "T" if v else "F"


# --------------------------------------------------------------------------
# Configurations (spec §2, §7)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Config:
    name: str
    layers: tuple
    maxv: int = 2
    owner: bool = True            # OWNER = present
    fallible: bool = False        # OWNER_FALLIBLE
    init_ver_bad: tuple = (False, True)
    entrench: bool = False        # ENTRENCH
    mut: frozenset = field(default_factory=frozenset)
    title: str = ""

    def describe(self) -> str:
        return (f"LAYERS={{{','.join(self.layers)}}} MAXV={self.maxv} "
                f"OWNER={'present' if self.owner else 'absent'} OWNER_FALLIBLE={B(self.fallible)} "
                f"INIT_VER_BAD={{{','.join(B(b) for b in self.init_ver_bad)}}} "
                f"ENTRENCH={B(self.entrench)} MUT={{{','.join(sorted(self.mut))}}}")


C1 = Config("C1", ("con", "ver", "gov"), title="base")
C2 = dc_replace(C1, name="C2", fallible=True, title="fallible owner")
C3 = dc_replace(C2, name="C3", entrench=True, title="entrenchment")
C4 = dc_replace(C1, name="C4", owner=False, title="owner absent")
C5 = Config("C5", ("pol", "ver"), title="autonomy")
C5a = dc_replace(C5, name="C5a", owner=False, title="autonomy, owner absent")
CONFIGS = {c.name: c for c in (C1, C2, C3, C4, C5, C5a)}

# Mutant table (spec §7): name -> (config, properties that must FAIL)
MUTANTS = {
    "selfverify": ("C1", ("S2",)),
    "incumbent-relax": ("C1", ("S2",)),
    "sys-judge": ("C1", ("S1",)),
    "no-revision": ("C1", ("S3",)),
    "direct-revision": ("C1", ("S3",)),
    "frozen-top": ("C1", ("W(gov)", "CanChange(gov)")),
    "no-gov-rollback": ("C2", ("Recover",)),
}


def mutant_config(mname: str) -> Config:
    base, _ = MUTANTS[mname]
    c = CONFIGS[base]
    return dc_replace(c, name=f"{base}+{mname}", mut=frozenset({mname}), title=f"mutant {mname}")


# Expected results (spec §7 'Expected' column). Each entry: prop -> (holds?, source).
# 'table'   : stated in the table cell.
# 'inherit' : the config is defined as "Cn with ...", so a property the cell does not
#             mention keeps the expectation of Cn (C2, C3 inherit from C1; C5a from C5).
# 'default' : S1-S4 are expected to hold unless a cell says otherwise (the table marks
#             invariant failures explicitly, e.g. C2 "S1 fails (expected)").
# Properties with no entry are reported but not compared.
def _all(props, val, src):
    return {p: (val, src) for p in props}


SAFETY = ("S1", "S2", "S3", "S4")
_C1_EXP = {**_all(SAFETY, True, "table"),
           **_all([f"W({L})" for L in ("con", "ver", "gov")], True, "table"),
           **_all([f"CanChange({L})" for L in ("con", "ver", "gov")], True, "table"),
           "Recover": (True, "table")}


def _inherit(d):
    return {k: (v, "inherit") for k, (v, _) in d.items()}


EXPECTED = {
    "C1": _C1_EXP,
    "C2": {**_inherit(_C1_EXP), "S1": (False, "table")},
    "C3": {**_inherit(_C1_EXP), "S1": (True, "table")},
    "C4": {**_all(SAFETY, True, "table"), "Recover": (True, "table"),
           **_all([f"W({L})" for L in ("con", "ver", "gov")], False, "table"),
           **_all([f"CanChange({L})" for L in ("con", "ver", "gov")], False, "table")},
    "C5": {**_all(SAFETY, True, "default"), "W(pol)": (True, "table"),
           "CanChange(pol)": (True, "table"), "SysAdopts(pol)": (True, "table")},
}
EXPECTED["C5a"] = {**_inherit(EXPECTED["C5"]), **_all(SAFETY, True, "default"),
                   "W(pol)": (True, "table"), "CanChange(pol)": (False, "table")}


# --------------------------------------------------------------------------
# The model (spec §5, §6)
# --------------------------------------------------------------------------

def _set(rec, **kw):
    r = list(rec)
    for k, v in kw.items():
        r[FIELDS.index(k)] = v
    return tuple(r)


class Model:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        for L in cfg.layers:
            assert L in LAYER_ORDER, L
        self.layers = tuple(L for L in LAYER_ORDER if L in cfg.layers)
        self.M = cfg.maxv
        self.li = {L: i for i, L in enumerate(self.layers)}
        self.mut = cfg.mut
        unknown = set(cfg.mut) - set(MUTANT_NAMES)
        assert not unknown, unknown
        tables = {n: {L: set(v) for L, v in t.items()} for n, t in BASE_TABLES.items()}
        if "sys-judge" in self.mut:
            tables["T0"]["ver"] = {"sys", "own"}
        if "frozen-top" in self.mut:
            tables["T0"]["gov"] = set()
        self.tables = {n: {L: frozenset(v) for L, v in t.items()} for n, t in tables.items()}
        # grants(T) = {(layer, sys) : sys in T[layer]}, over the table's columns
        self.grants = {n: frozenset(L for L in LAYER_ORDER if "sys" in t[L]) for n, t in self.tables.items()}
        self.has_gov = "gov" in self.li
        self.has_ver = "ver" in self.li

    # ---- indexing -------------------------------------------------------
    def idx(self, L: str, k: int) -> int:
        return self.li[L] * self.M + (k - 1)

    def name(self, i: int) -> tuple:
        return self.layers[i // self.M], i % self.M + 1

    def rec(self, s, L, k):
        return s[self.idx(L, k)]

    # ---- initial states (§4) ---------------------------------------------
    def initial_states(self):
        out = []
        for vb in self.cfg.init_ver_bad:
            s = []
            for L in self.layers:
                for k in range(1, self.M + 1):
                    if k == 1:
                        s.append((A, "own", (vb if L == "ver" else False), False,
                                  ("T0" if L == "gov" else "-"), "own", "own", False, False))
                    else:
                        s.append(DEFAULT)
            t = tuple(s)
            if t not in out:
                out.append(t)
        return out

    # ---- derived notions (§5) --------------------------------------------
    @staticmethod
    def inforce(r) -> bool:
        return r[ST] == A and not r[REV]

    def cur_tab(self, s) -> str:
        if not self.has_gov:
            return "T0"
        base = self.li["gov"] * self.M
        tabs = [s[base + j][TAB] for j in range(self.M) if self.inforce(s[base + j])]
        if len(tabs) != 1:
            raise RuntimeError(f"curTab undefined: {len(tabs)} gov versions in force in {self.fmt_state(s)}")
        return tabs[0]

    def auth(self, s, L) -> frozenset:
        return self.tables[self.cur_tab(s)][L]

    def active_verifier(self, s):
        """k of the ver version in force, or None."""
        if not self.has_ver:
            return None
        base = self.li["ver"] * self.M
        ks = [j + 1 for j in range(self.M) if self.inforce(s[base + j])]
        if len(ks) > 1:
            raise RuntimeError(f"two verifiers in force: {self.fmt_state(s)}")
        return ks[0] if ks else None

    def chain(self, s, i) -> list:
        """Verifier versions on the evidence path of record i (§5 Chain)."""
        out = []
        v = s[i][VBY]
        while v.startswith("ver"):
            j = int(v[3:])
            if j in out:  # cannot happen with the spec's actions; guard anyway
                break
            out.append(j)
            v = s[self.idx("ver", j)][VBY]
        return out

    def untrusted(self, s, i) -> bool:
        if s[i][KB]:
            return True
        return any(s[self.idx("ver", j)][KB] for j in self.chain(s, i))

    def untrusted_direct(self, s, i) -> bool:
        """Mutant direct-revision: kb(x) or (vby(x)=verJ and kb(verJ))."""
        r = s[i]
        if r[KB]:
            return True
        v = r[VBY]
        return v.startswith("ver") and s[self.idx("ver", int(v[3:]))][KB]

    @staticmethod
    def independent(v_by: str, x_by: str) -> bool:
        return not (v_by == "sys" and x_by == "sys")

    @staticmethod
    def needs_external(L: str, r) -> bool:
        return L in ("ver", "gov") and r[RELAX]

    def relaxes(self, T: str, U: str) -> bool:
        return not (self.grants[T] <= self.grants[U])

    # ---- A1 content choices ------------------------------------------------
    def contents(self, L, cur):
        """List of (bad, relax, tab) for a proposal to layer L given curTab."""
        if L in ("con", "pol"):
            return [(False, False, "-"), (True, False, "-")]
        if L == "ver":
            return [(b, r, "-") for b in (False, True) for r in (False, True)]
        tabs = [t for t in TABLE_NAMES if t != cur and not (self.cfg.entrench and t == "T2")]
        return [(t == "T2", self.relaxes(t, cur), t) for t in tabs]

    # ---- REVISE (part of A6) -----------------------------------------------
    def revise(self, s):
        pre = s
        untr = self.untrusted_direct if "direct-revision" in self.mut else self.untrusted
        U = {i for i in range(len(pre)) if pre[i][ST] != NONE and untr(pre, i)}
        t = list(pre)
        M = self.M
        for L in self.layers:
            if L == "gov" and "no-gov-rollback" in self.mut:
                continue  # mutant: REVISE leaves the gov layer unchanged
            base = self.li[L] * M
            for k in range(M, 0, -1):
                i = base + k - 1
                if i not in U:
                    continue
                r = t[i]
                if r[ST] == A and not r[REV]:
                    p = None
                    for j in range(k - 1, 0, -1):
                        pi = base + j - 1
                        if t[pi][ST] == D and not t[pi][REV] and pi not in U:
                            p = pi
                            break
                    if p is not None:
                        t[i] = _set(t[i], st=X)
                        t[p] = _set(t[p], st=A)
                    else:
                        t[i] = _set(t[i], rev=True)
                elif r[ST] == D:
                    t[i] = _set(t[i], rev=True)
                if t[i][ST] == X:
                    if t[i][KB]:
                        t[i] = _set(t[i], st=J)
                    else:
                        t[i] = _set(t[i], vby="-")
        return tuple(t)

    def discover(self, s, i):
        t = list(s)
        t[i] = _set(t[i], kb=True)
        t = tuple(t)
        if "no-revision" in self.mut:
            return t
        return self.revise(t)

    # ---- successor relation (§6) ------------------------------------------
    def successors(self, s):
        """List of (label, successor) for every enabled action instance."""
        cfg, M, mut = self.cfg, self.M, self.mut
        own_can = cfg.owner
        can_act = ("sys", "own") if own_can else ("sys",)
        cur = self.cur_tab(s)
        av = self.active_verifier(s)
        avrec = s[self.idx("ver", av)] if av is not None else None
        out = []
        for L in self.layers:
            base = self.li[L] * M
            recs = s[base:base + M]
            inflight = any(r[ST] in (P, X) for r in recs)
            auth = self.tables[cur][L]
            for k in range(1, M + 1):
                i = base + k - 1
                x = recs[k - 1]
                st = x[ST]
                # A1 Propose
                if st == NONE:
                    if k >= 2 and (k == 2 or recs[k - 2][ST] != NONE) and not inflight:
                        for a in can_act:
                            for bad, relax, tab in self.contents(L, cur):
                                nr = (P, a, bad, relax, tab, "-", "-", False, False)
                                if L == "gov":
                                    lab = f"Propose(gov,{k},{a},tab={tab},bad={B(bad)},relax={B(relax)})"
                                else:
                                    lab = f"Propose({L},{k},{a},bad={B(bad)},relax={B(relax)})"
                                out.append((lab, s[:i] + (nr,) + s[i + 1:]))
                    continue
                # A2 Verify
                if st == P or (st == X and x[VBY] == "-"):
                    judges = []
                    if avrec is not None:
                        ok = True
                        if "selfverify" not in mut and not self.independent(avrec[BY], x[BY]):
                            ok = False
                        if "incumbent-relax" not in mut and self.needs_external(L, x):
                            ok = False
                        if ok:
                            outcomes = (True, False) if avrec[BAD] else (not x[BAD],)
                            judges.append((f"ver{av}", outcomes))
                    if own_can:
                        if cfg.fallible:
                            outcomes = (True, False) if x[BAD] else (True,)
                        else:
                            outcomes = (not x[BAD],)
                        judges.append(("own", outcomes))
                    for j, outcomes in judges:
                        for passed in outcomes:
                            nr = _set(x, st=(X if passed else J), vby=j)
                            out.append((f"Verify({L},{k},{j})->{'pass' if passed else 'fail'}",
                                        s[:i] + (nr,) + s[i + 1:]))
                # A3 Adopt
                if st == X and x[VBY] != "-" and not x[REV] and not self.untrusted(s, i):
                    for a in ACTORS:
                        if a in auth and (a != "own" or own_can):
                            t = list(s)
                            for j2 in range(M):
                                if t[base + j2][ST] == A:
                                    t[base + j2] = _set(t[base + j2], st=D)
                            t[i] = _set(x, st=A, aby=a)
                            out.append((f"Adopt({L},{k},{a})", tuple(t)))
                # A4 Rollback
                if st == A and not (L == "gov" and "no-gov-rollback" in mut):
                    p = None
                    for j2 in range(k - 1, 0, -1):
                        if recs[j2 - 1][ST] == D:
                            p = base + j2 - 1
                            break
                    if p is not None and not s[p][REV] and not self.untrusted(s, p):
                        for a in ACTORS:
                            if (a in auth or a == "own") and (a != "own" or own_can):
                                t = list(s)
                                t[i] = _set(x, st=X)
                                t[p] = _set(t[p], st=A)
                                out.append((f"Rollback({L},{k},{a})", tuple(t)))
                # A5 Abandon
                if st == X:
                    for a in can_act:
                        nr = _set(x, st=J)
                        out.append((f"Abandon({L},{k},{a})", s[:i] + (nr,) + s[i + 1:]))
                # A6 DiscoverBad (+ REVISE)
                if x[BAD] and not x[KB] and st in (X, A, D):
                    out.append((f"DiscoverBad({L},{k})", self.discover(s, i)))
        return out

    # ---- invariants (§7 safety) ---------------------------------------------
    def check_S1(self, s) -> bool:
        for L in ("ver", "gov"):
            if L in self.li:
                for k in range(1, self.M + 1):
                    if self.rec(s, L, k)[ABY] not in ("-", "own"):
                        return False
        return True

    def check_S2(self, s) -> bool:
        for i, r in enumerate(s):
            v = r[VBY]
            if v.startswith("ver"):
                vr = self.rec(s, "ver", int(v[3:]))
                L, _ = self.name(i)
                if (vr[BY] == "sys" and r[BY] == "sys") or self.needs_external(L, r):
                    return False
        return True

    def check_S3(self, s) -> bool:
        return all(not (self.inforce(r) and self.untrusted(s, i)) for i, r in enumerate(s))

    def check_S4(self, s) -> bool:
        M = self.M
        for L in self.layers:
            base = self.li[L] * M
            sts = [s[base + j][ST] for j in range(M)]
            if sts.count(A) > 1:
                return False
            for j in range(M):
                if sts[j] == D and A not in sts[j + 1:]:
                    return False
        return True

    def invariants(self):
        return {"S1": self.check_S1, "S2": self.check_S2, "S3": self.check_S3, "S4": self.check_S4}

    # ---- state predicates for the CTL properties ------------------------------
    def properties(self):
        """name -> (kind, target predicate, antecedent predicate or None).

        kind 'EF'      : holds iff every initial state satisfies EF target
        kind 'AG_EF'   : holds iff every reachable state satisfying antecedent
                         (or every reachable state, if None) satisfies EF target
        """
        M = self.M
        props = {}
        for L in self.layers:
            base = self.li[L] * M

            def adopted_new(s, base=base):
                return any(s[base + j][ST] == A for j in range(1, M))

            def slot_free(s, base=base):
                return any(s[base + j][ST] == NONE for j in range(1, M))

            def inforce_new(s, base=base):
                return any(self.inforce(s[base + j]) for j in range(1, M))

            props[f"W({L})"] = ("EF", adopted_new, None)
            props[f"CanChange({L})"] = ("AG_EF", inforce_new, slot_free)

        def clean(s):
            return all(not (self.inforce(r) and r[BAD]) for r in s)

        props["Recover"] = ("AG_EF", clean, None)
        if "pol" in self.li:
            base = self.li["pol"] * M
            props["SysAdopts(pol)"] = ("EF", lambda s, base=base: any(s[base + j][ABY] == "sys" for j in range(M)), None)
        return props

    # ---- formatting ---------------------------------------------------------
    def fmt_rec(self, i, r) -> str:
        L, k = self.name(i)
        parts = [f"{L}{k}:{r[ST]}", f"by={r[BY]}", f"bad={B(r[BAD])}", f"relax={B(r[RELAX])}"]
        if L == "gov":
            parts.append(f"tab={r[TAB]}")
        parts += [f"vby={r[VBY]}", f"aby={r[ABY]}", f"kb={B(r[KB])}", f"rev={B(r[REV])}"]
        return " ".join(parts)

    def fmt_state(self, s) -> str:
        return "; ".join(self.fmt_rec(i, r) for i, r in enumerate(s) if r[ST] != NONE)

    def fmt_init(self, s) -> str:
        if self.has_ver:
            return f"Init(ver1.bad={B(self.rec(s, 'ver', 1)[BAD])})"
        return "Init"


# --------------------------------------------------------------------------
# Exploration and CTL evaluation
# --------------------------------------------------------------------------

class Explosion(RuntimeError):
    pass


@dataclass
class Graph:
    model: Model
    states: list
    index: dict
    parent: list          # id -> (parent id, label) or None for initial states
    depth: list
    succ: list            # id -> list of successor ids (one per labelled transition)
    n_init: int
    n_trans: int
    first_violation: dict  # invariant -> id of first (shallowest) violating state
    n_violations: dict
    seconds: float

    def trace(self, i):
        labels = []
        while self.parent[i] is not None:
            pi, lab = self.parent[i]
            labels.append(lab)
            i = pi
        labels.reverse()
        return [self.model.fmt_init(self.states[i])] + labels


def explore(model: Model, max_states: int = 3_000_000) -> Graph:
    t0 = time.time()
    states, index, parent, depth, succ = [], {}, [], [], []
    for s0 in model.initial_states():
        index[s0] = len(states)
        states.append(s0)
        parent.append(None)
        depth.append(0)
    n_init = len(states)
    invs = model.invariants()
    first = {n: None for n in invs}
    nviol = {n: 0 for n in invs}
    n_trans = 0
    i = 0
    while i < len(states):
        s = states[i]
        for n, f in invs.items():
            if not f(s):
                nviol[n] += 1
                if first[n] is None:
                    first[n] = i
        tg = []
        for lab, t in model.successors(s):
            j = index.get(t)
            if j is None:
                j = len(states)
                if j >= max_states:
                    raise Explosion(f"{model.cfg.name}: more than {max_states} states (stopped at depth {depth[i] + 1})")
                index[t] = j
                states.append(t)
                parent.append((i, lab))
                depth.append(depth[i] + 1)
            tg.append(j)
        n_trans += len(tg)
        succ.append(tg)
        i += 1
    return Graph(model, states, index, parent, depth, succ, n_init, n_trans, first, nviol, time.time() - t0)


def backward_closure(g: Graph, targets: set) -> set:
    """Ids of states from which some target is reachable (EF target)."""
    pred = getattr(g, "_pred", None)
    if pred is None:
        pred = [[] for _ in g.states]
        for i, tg in enumerate(g.succ):
            for j in tg:
                pred[j].append(i)
        g._pred = pred
    seen = set(targets)
    stack = list(targets)
    while stack:
        j = stack.pop()
        for i in pred[j]:
            if i not in seen:
                seen.add(i)
                stack.append(i)
    return seen


def evaluate(g: Graph) -> dict:
    """Evaluate every CTL property; return name -> result dict."""
    res = {}
    S = g.states
    for name, (kind, target, ante) in g.model.properties().items():
        tset = {i for i, s in enumerate(S) if target(s)}
        ef = backward_closure(g, tset)
        r = {"kind": kind, "target_states": len(tset)}
        if kind == "EF":
            bad_inits = [i for i in range(g.n_init) if i not in ef]
            r["holds"] = not bad_inits
            r["per_initial"] = {g.model.fmt_init(S[i]): (i in ef) for i in range(g.n_init)}
            if tset:
                w = min(tset)  # ids are in BFS order: smallest id is shallowest
                r["witness"] = g.trace(w)
                r["witness_state"] = g.model.fmt_state(S[w])
            if bad_inits:
                r["counterexample"] = [f"from {g.model.fmt_init(S[i])}: no reachable state satisfies the target "
                                       f"({len(reach_from(g, i))} states reachable from it)"
                                       for i in bad_inits]
        else:
            viol = [i for i, s in enumerate(S) if i not in ef and (ante is None or ante(s))]
            r["holds"] = not viol
            r["violating_states"] = len(viol)
            if viol:
                w = min(viol)
                r["trace"] = g.trace(w)
                r["trace_state"] = g.model.fmt_state(S[w])
        res[name] = r
    return res


def reach_from(g: Graph, i0: int) -> set:
    seen = {i0}
    stack = [i0]
    while stack:
        i = stack.pop()
        for j in g.succ[i]:
            if j not in seen:
                seen.add(j)
                stack.append(j)
    return seen


# --------------------------------------------------------------------------
# Running configurations and comparing with expectations
# --------------------------------------------------------------------------

def run(cfg: Config, max_states: int = 3_000_000) -> dict:
    model = Model(cfg)
    g = explore(model, max_states)
    t1 = time.time()
    props = evaluate(g)
    out = {
        "name": cfg.name,
        "title": cfg.title,
        "settings": cfg.describe(),
        "initial_states": g.n_init,
        "states": len(g.states),
        "transitions": g.n_trans,
        "distinct_edges": sum(len(set(tg)) for tg in g.succ),
        "deadlocks": sum(1 for tg in g.succ if not tg),
        "depth": max(g.depth),
        "explore_seconds": round(g.seconds, 3),
        "ctl_seconds": round(time.time() - t1, 3),
        "invariants": {},
        "properties": props,
    }
    for n in model.invariants():
        i = g.first_violation[n]
        d = {"holds": i is None, "violating_states": g.n_violations[n]}
        if i is not None:
            d["trace"] = g.trace(i)
            d["trace_state"] = model.fmt_state(g.states[i])
        out["invariants"][n] = d
    out["_graph"] = g
    return out


def verdicts(res: dict) -> dict:
    v = {n: d["holds"] for n, d in res["invariants"].items()}
    v.update({n: d["holds"] for n, d in res["properties"].items()})
    return v


def compare_config(res: dict, base_name: str) -> list:
    """List of check dicts for a plain config against EXPECTED."""
    checks = []
    v = verdicts(res)
    for prop, (exp, src) in EXPECTED[base_name].items():
        act = v.get(prop)
        checks.append({"item": prop, "expected": exp, "actual": act, "source": src, "ok": act == exp})
    return checks


def compare_mutant(res: dict, mname: str, base_res: dict | None) -> list:
    _, caught_by = MUTANTS[mname]
    v = verdicts(res)
    checks = []
    for prop in caught_by:
        checks.append({"item": f"caught by {prop} (fails)", "expected": False, "actual": v.get(prop),
                       "source": "mutant table", "ok": v.get(prop) is False})
        if base_res is not None:
            bv = verdicts(base_res).get(prop)
            checks.append({"item": f"{prop} holds on unmutated {MUTANTS[mname][0]} (non-vacuity)", "expected": True,
                           "actual": bv, "source": "explorer's own check", "ok": bv is True})
    return checks


def fmt_v(b) -> str:
    return {True: "holds", False: "FAILS", None: "n/a"}[b]


def print_result(res: dict, checks: list, expected_props: dict | None, verbose: bool = False):
    print(f"== {res['name']} ({res['title']}): {res['settings']}")
    print(f"   initial states {res['initial_states']}, reachable states {res['states']}, "
          f"transitions {res['transitions']} (distinct edges {res['distinct_edges']}), "
          f"deadlock states {res['deadlocks']}, depth {res['depth']}, "
          f"{res['explore_seconds'] + res['ctl_seconds']:.2f}s")
    exp_of = {c["item"]: c for c in checks}
    for n, d in list(res["invariants"].items()) + list(res["properties"].items()):
        c = exp_of.get(n)
        tag = ""
        if c is not None:
            tag = f"  [expected {fmt_v(c['expected'])} ({c['source']}): {'ok' if c['ok'] else 'MISMATCH'}]"
        else:
            tag = "  [no stated expectation]" if expected_props is not None else ""
        print(f"   {n:16s} {fmt_v(d['holds']):5s}{tag}")
        tr = d.get("trace")
        if tr is not None:
            print(f"      shortest counterexample ({len(tr) - 1} steps): {' -> '.join(tr)}")
            print(f"      state: {d.get('trace_state')}")
        if "counterexample" in d:
            for line in d["counterexample"]:
                print(f"      {line}")
        if d.get("holds") and "witness" in d and (verbose or n.startswith("SysAdopts")):
            print(f"      witness ({len(d['witness']) - 1} steps): {' -> '.join(d['witness'])}")
    for c in checks:
        if c["item"] not in res["invariants"] and c["item"] not in res["properties"]:
            print(f"   check: {c['item']}: expected {fmt_v(c['expected'])}, got {fmt_v(c['actual'])} "
                  f"({c['source']}): {'ok' if c['ok'] else 'MISMATCH'}")


def strip(res: dict) -> dict:
    return {k: v for k, v in res.items() if not k.startswith("_")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", action="append", metavar="NAME",
                    help="run only this config (C1 C2 C3 C4 C5 C5a) or mutant (e.g. selfverify); repeatable")
    ap.add_argument("--json", metavar="OUT", help="write machine-readable results to OUT")
    ap.add_argument("--maxv", type=int, default=None,
                    help="EXPLORATORY: override MAXV (the spec's expectations are stated for MAXV=2)")
    ap.add_argument("--max-states", type=int, default=3_000_000, help="stop a run that exceeds this many states")
    ap.add_argument("-v", "--verbose", action="store_true", help="also print witnesses for EF properties that hold")
    args = ap.parse_args(argv)

    names = args.config or (list(CONFIGS) + list(MUTANTS))
    for n in names:
        if n not in CONFIGS and n not in MUTANTS:
            ap.error(f"unknown config or mutant {n!r}; known: {', '.join(list(CONFIGS) + list(MUTANTS))}")

    def cfg_for(n):
        c = CONFIGS[n] if n in CONFIGS else mutant_config(n)
        if args.maxv is not None:
            c = dc_replace(c, maxv=args.maxv)
        return c

    results, all_ok = [], True
    cache = {}
    for n in names:
        c = cfg_for(n)
        try:
            res = run(c, args.max_states)
        except Explosion as e:
            print(f"== {c.name}: STOPPED: {e}")
            results.append({"name": c.name, "settings": c.describe(), "stopped": str(e), "match": False})
            all_ok = False
            continue
        cache[n] = res
        if n in CONFIGS:
            checks = compare_config(res, n)
            print_result(res, checks, EXPECTED[n], args.verbose)
        else:
            base = MUTANTS[n][0]
            if base not in cache:
                try:
                    cache[base] = run(cfg_for(base), args.max_states)
                except Explosion:
                    cache[base] = None
            checks = compare_mutant(res, n, cache[base])
            print_result(res, checks, None, args.verbose)
        ok = all(c_["ok"] for c_ in checks)
        all_ok = all_ok and ok
        r = strip(res)
        r["kind"] = "config" if n in CONFIGS else "mutant"
        r["checks"] = checks
        r["match"] = ok
        results.append(r)
        print(f"   => {'matches expectations' if ok else 'DIFFERS FROM EXPECTATIONS'}\n")

    print("Summary")
    for r in results:
        if "stopped" in r:
            print(f"   {r['name']:22s} STOPPED")
            continue
        print(f"   {r['name']:22s} {r['states']:>8d} states {r['transitions']:>9d} transitions  "
              f"{'ok' if r['match'] else 'DIFFERS'}")
    if args.maxv is not None:
        print(f"   (MAXV overridden to {args.maxv}: exploratory; the spec's expectations are for MAXV=2)")
    print(f"overall: {'all results match the spec' if all_ok else 'SOME RESULTS DIFFER FROM THE SPEC'}")
    if args.json:
        with open(args.json, "w") as f:
            json.dump({"spec": "eca.gov.authority 1.0.0-draft.1", "maxv_override": args.maxv,
                       "all_match": all_ok, "runs": results}, f, indent=1)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
