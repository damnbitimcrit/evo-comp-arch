"""Shared helpers for the adversarial-producer reproducers.

Run every script from the harness directory, without bytecode, so nothing is
written into the read-only worktrees:

    cd /home/user/sq0/implementation/harness
    PYTHONPATH=. python3 -B docs/challenges/adversarial-producer/<script>.py

What this module gives:
- exact rational linear algebra (Fraction Gaussian elimination) for the true
  forward error of a candidate, independent of numpy and of the verifier;
- the formal workstream's normative satisfaction predicate
  (`architecture/contracts/requirement/ref/satisfies.py`) and its `eca.xf`
  reference codec, imported read-only from the ws/formal worktree;
- builders for `eca.req`, `eca.req.outcome` and `eca.xf` streams, following
  that contract's own vector generator (`requirement/ref/gen_vectors.py`).
"""
from __future__ import annotations

import hashlib
import os
import struct
import sys
from fractions import Fraction

sys.dont_write_bytecode = True

FORMAL = os.environ.get("SQ0_FORMAL", "/home/user/wt/formal")
REFIMPL_ECA = os.environ.get("SQ0_REFIMPL_ECA", "/home/user/wt/ref-impl/implementation/eca")
HARNESS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if HARNESS not in sys.path:
    sys.path.insert(0, HARNESS)

_REQ_REF = os.path.join(FORMAL, "architecture", "contracts", "requirement", "ref")
_XF_REF = os.path.join(FORMAL, "architecture", "contracts", "exchange-format", "ref")
_ED_REF = os.path.join(FORMAL, "architecture", "contracts", "engine-descriptor", "ref")
_UNC_REF = os.path.join(FORMAL, "architecture", "spec", "uncertainty")
_CONFLICT = ("satisfies", "xf", "reference", "descriptor")
_FORMAL = None


def formal():
    """formal's reference modules (ws/formal worktree), loaded in isolation.

    ref-impl vendors an older copy of the same modules under the same bare
    names (`xf`, `reference`, ...), so they are imported with formal's
    directories first and then removed from sys.modules again; the module
    objects keep their own imports. Returns a namespace with S (satisfies),
    xf, ED (engine descriptor reference) and UREF (uncertainty reference)."""
    global _FORMAL
    if _FORMAL is not None:
        return _FORMAL
    import importlib
    from types import SimpleNamespace
    stash = {k: sys.modules.pop(k) for k in _CONFLICT if k in sys.modules}
    saved_path = list(sys.path)
    sys.path[:0] = [_REQ_REF, _XF_REF, _ED_REF, _UNC_REF]
    try:
        mods = {k: importlib.import_module(k) for k in ("reference", "xf", "satisfies", "descriptor")}
    finally:
        sys.path[:] = saved_path
        for k in _CONFLICT:
            sys.modules.pop(k, None)
        sys.modules.update(stash)
    _FORMAL = SimpleNamespace(S=mods["satisfies"], xf=mods["xf"], ED=mods["descriptor"], UREF=mods["reference"])
    return _FORMAL


V1 = {"major": 1, "label": "draft.1"}
HELLO = {"t": "HELLO", "role": "file", "nonce": "00" * 16,
         "offers": [{"contract": "eca.xf", "min": 1, "versions": [V1]}]}


def sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def provenance() -> dict:
    """File hashes of what was tested, so a reader can tell which version ran."""
    files = {
        "sq0h/verifiers/linsolve.py": os.path.join(HARNESS, "sq0h", "verifiers", "linsolve.py"),
        "sq0h/verifiers/residual_dot2.py": os.path.join(HARNESS, "sq0h", "verifiers", "residual_dot2.py"),
        "sq0h/ba64.py": os.path.join(HARNESS, "sq0h", "ba64.py"),
        "plugins/sq0h-linsolve/verifier.py": os.path.join(HARNESS, "plugins", "sq0h-linsolve", "verifier.py"),
        "formal:requirement/ref/satisfies.py": os.path.join(_REQ_REF, "satisfies.py"),
        "formal:exchange-format/ref/xf.py": os.path.join(_XF_REF, "xf.py"),
    }
    import sq0h
    out = {"sq0h.__version__": sq0h.__version__}
    out.update({k: sha256_file(v)[:16] for k, v in files.items()})
    return out


# ----------------------------------------------------------- exact algebra --

def frac_vec(v) -> list[Fraction]:
    return [Fraction(float(t)) for t in v]


def frac_mat(M) -> list[list[Fraction]]:
    return [[Fraction(float(t)) for t in row] for row in M]


def exact_solve(A, b) -> list[Fraction]:
    """x* = A^-1 b exactly, for the binary64 data A, b (Gauss with exact pivots)."""
    return exact_solve_frac(frac_mat(A), frac_vec(b))


def exact_solve_frac(M, y) -> list[Fraction]:
    """x = M^-1 y exactly, for rational M, y (copied)."""
    M = [list(r) for r in M]
    y = list(y)
    n = len(M)
    for k in range(n):
        p = next(i for i in range(k, n) if M[i][k] != 0)
        if p != k:
            M[k], M[p] = M[p], M[k]
            y[k], y[p] = y[p], y[k]
        for i in range(k + 1, n):
            f = M[i][k] / M[k][k]
            if f:
                for j in range(k, n):
                    M[i][j] -= f * M[k][j]
                y[i] -= f * y[k]
    x = [Fraction(0)] * n
    for i in range(n - 1, -1, -1):
        s = y[i] - sum(M[i][j] * x[j] for j in range(i + 1, n))
        x[i] = s / M[i][i]
    return x


def exact_forward_error_inf(A, b, x) -> Fraction:
    xs = exact_solve(A, b)
    return max(abs(Fraction(float(xi)) - t) for xi, t in zip(x, xs))


def exact_inv_norm_inf(A) -> Fraction:
    """||A^-1||_inf exactly (columns of the inverse by exact solves)."""
    n = len(A)
    cols = []
    for j in range(n):
        e = [0.0] * n
        e[j] = 1.0
        cols.append(exact_solve(A, e))
    return max(sum(abs(cols[j][i]) for j in range(n)) for i in range(n))


# ------------------------------------------------------- contract documents --

def f64_hex(xs) -> str:
    return b"".join(struct.pack("<d", float(t)) for t in xs).hex()


def requirement(eps: float, *, sense="forward", mode="abs", min_derivation="claimed",
                reliability=None, integrity=None, kinds=None) -> dict:
    d = {"contract": "eca.req", "version": dict(V1),
         "accuracy": {"mode": mode, "sense": sense, "norm": "max", "gran": "tensor", "eps": eps},
         "on_unmet": "reject",
         "acceptable_uncertainty": {"min_derivation": min_derivation}}
    if kinds is not None:
        d["acceptable_uncertainty"]["kinds"] = kinds
    if reliability is not None:
        d["reliability"] = reliability
    if integrity is not None:
        d["integrity"] = integrity
    return d


def outcome(*, delta_fault=0.0, df_derivation="certified", integrity=None) -> dict:
    ev = {"delta_fault": {"hi": delta_fault, "derivation": df_derivation}}
    if integrity is not None:
        ev["integrity"] = integrity
    return {"contract": "eca.req.outcome", "version": dict(V1), "status": "met", "unmet": [], "evidence": ev}


def value_stream(x, bound: dict, *, op="linalg.solve", producer="11" * 16, origin="engine-output",
                 inputs=None, verified=None, digest: bool = False) -> bytes:
    """One eca.xf stream holding the result value, as the contract's own vectors build it."""
    rep = {"t": "REPR", "etype": "f64", "dims": [len(x)]}
    prov = {"t": "PROV", "origin": origin, "producer": producer, "op": op}
    if inputs is not None:
        prov["inputs"] = {"digests": list(inputs)}
    if verified is not None:
        prov["verified"] = verified
    val = {"t": "VALUE", "repr": rep, "bound": bound, "prov": prov, "data": f64_hex(x)}
    if digest:
        val["digest"] = {"hex": "auto"}
    return formal().xf.encode_stream([HELLO, val])


def decoded_value(stream: bytes) -> dict:
    return [m for m in formal().xf.decode_stream(stream) if m.get("t") == "VALUE"][-1]


def fwd_bound(eps: float, derivation: str, kind="abs", **kw) -> dict:
    b = {"kind": kind, "sense": "forward", "derivation": derivation}
    if kind not in ("exact", "unknown"):
        b.update(norm="max", gran="tensor", mtype="f64", eps=[eps])
    b.update(kw)
    return b


def bwd_bound(eps_A: float, eps_b: float, derivation: str) -> dict:
    return {"kind": "abs", "sense": "backward", "derivation": derivation, "norm": "max", "gran": "tensor",
            "mtype": "f64", "eps": [eps_A, eps_b]}


def check_docs(req: dict, out: dict) -> None:
    for d in (req, out):
        err = formal().S.check_document(d)
        if err is not None:
            raise AssertionError(f"document rejected: {err}: {d}")


def sat(req: dict, out: dict, stream: bytes) -> dict:
    check_docs(req, out)
    return formal().S.satisfies(req, out, stream)
