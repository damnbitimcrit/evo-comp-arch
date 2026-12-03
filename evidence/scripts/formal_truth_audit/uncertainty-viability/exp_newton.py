"""E5: Newton iterations, every intermediate crossing the waist.

The spec's rule set has add, multiply, matrix-vector product and solve, and
no division or square root (section 0 and 6.2), so the iterations use only
multiply and add:
  reciprocal     x' = x (2 - a x)                  -> 1/a
  inverse sqrt   y' = y (1.5 - (0.5 a) (y y))      -> 1/sqrt(a)
Per-op bound (PO): R-MUL and R-ADD with the section 6.2 local errors, BA64,
reference = the exact iterate (Definition 1.2: the chain of operations applied
to exact inputs). To compare with the limit 1/a, the exact method error
|x_k* - 1/a| is added (PO+M).
Verifier (VER): one a posteriori check on x_k alone, against the limit:
  reciprocal: |x - 1/a| = |1 - a x| / a <= up(1/a) * (residual bound), the 1x1
  case of Theorem 6.1 (reference.residual_bound_inf, solve_forward_bound_inf).
  inverse sqrt: |y - a^-1/2| = |1 - a y^2| / (sqrt(a) (1 + sqrt(a) y)) <= |1 - a y^2| / sqrt(a)
  for y > 0, with |1 - a y^2| enclosed in BA64 by directed rounding.
True errors exact (Fractions; for 1/sqrt(a), vs a 200-bit-accurate rational).

Run: python3 exp_newton.py
"""
from __future__ import annotations

import json
import math
from fractions import Fraction

import numpy as np

import common as C

R = C.R


def rbits(q: Fraction, bits=3000) -> Fraction:
    """Round a rational to a multiple of 2^-bits (nearest). The exact Newton
    iterate doubles its size each step; rounding it keeps the reference within
    2^-bits per step, and the iteration contracts near its fixed point, so the
    deviation after 60 steps is below 60 * 2^-3000, far below any binary64 error."""
    return Fraction(round(q * (1 << bits)), 1 << bits)


def isqrt_frac(a: Fraction, bits=400):
    """Rational within 2^-bits relative of 1/sqrt(a) (a > 0)."""
    # 1/sqrt(a) = sqrt(1/a); integer sqrt of scaled 1/a
    s = Fraction(1) / a
    N = (s.numerator << (2 * bits)) // s.denominator
    return Fraction(math.isqrt(N), 1 << bits)


def run_recip(a, x0, eng_name, iters):
    eng = C.Engine(eng_name)
    fmt = eng.fmt
    u_up, eta = R.const_up(fmt.u), R.const_up(fmt.eta)
    f = lambda v: float(np.asarray(v))  # noqa: E731
    lam_mul = lambda y: R.add_up(R.mul_up(u_up, abs(y)), eta)  # noqa: E731
    lam_add = lambda y: R.mul_up(u_up, abs(y))  # noqa: E731
    x, beta = x0, 0.0
    xs = Fraction(x0)
    A = Fraction(a)
    inv = 1 / A
    rows = []
    for k in range(iters + 1):
        e_true = abs(Fraction(x) - xs)
        e_lim = abs(Fraction(x) - inv)
        method = abs(xs - inv)
        # verifier: |x - 1/a| <= up(1/a) * ||1 - a x|| bound (Theorem 6.1, 1x1, exact inputs)
        Kinv = R.up(1.0 / a)
        rb = R.residual_bound_inf([[a]], [1.0], [x])
        ver = R.mul_up(Kinv, rb)
        rows.append({"k": k, "x": x, "true_err_vs_iterate": float(e_true), "true_err_vs_limit": float(e_lim),
                     "PO": beta, "PO_plus_method": R.add_up(beta, R.const_up(method)), "VER": ver,
                     "sound": beta >= float(e_true) and ver >= float(e_lim)})
        if k == iters:
            break
        t = f(eng.mul(a, x))
        bt = R.r_mul(lam_mul(t), a, x, 0.0, beta)
        s = f(eng.add(2.0, -t))
        bs = R.r_add(lam_add(s), 0.0, bt)
        xn = f(eng.mul(x, s))
        beta = R.r_mul(lam_mul(xn), x, s, beta, bs)
        x = xn
        xs = rbits(xs * (2 - A * xs))
    return rows


def run_isqrt(a, y0, eng_name, iters):
    eng = C.Engine(eng_name)
    fmt = eng.fmt
    u_up, eta = R.const_up(fmt.u), R.const_up(fmt.eta)
    f = lambda v: float(np.asarray(v))  # noqa: E731
    lam_mul = lambda y: R.add_up(R.mul_up(u_up, abs(y)), eta)  # noqa: E731
    lam_add = lambda y: R.mul_up(u_up, abs(y))  # noqa: E731
    A = Fraction(a)
    lim = isqrt_frac(A, bits=3000)
    ha = f(eng.mul(0.5, a))  # exact: scaling by a power of two (no underflow here)
    y, beta = y0, 0.0
    ys = Fraction(y0)
    rows = []
    for k in range(iters + 1):
        e_true = abs(Fraction(y) - ys)
        e_lim = abs(Fraction(y) - lim)
        method = abs(ys - lim)
        # verifier: |1 - a y^2| enclosed by directed rounding, divided by a lower bound of sqrt(a)
        p_hi = R.mul_up(R.mul_up(a, y), y)
        p_lo = R.mul_down(R.mul_down(a, y), y)
        res = max(abs(R.sub_up(1.0, p_lo)), abs(R.sub_down(1.0, p_hi)))
        ver = R.div_up(res, R.sqrt_down(a))
        rows.append({"k": k, "x": y, "true_err_vs_iterate": float(e_true), "true_err_vs_limit": float(e_lim),
                     "PO": beta, "PO_plus_method": R.add_up(beta, R.const_up(method)), "VER": ver,
                     "sound": beta >= float(e_true) and ver >= float(e_lim)})
        if k == iters:
            break
        t1 = f(eng.mul(y, y))
        b1 = R.r_mul(lam_mul(t1), y, y, beta, beta)
        t2 = f(eng.mul(ha, t1))
        b2 = R.r_mul(lam_mul(t2), ha, t1, 0.0, b1)
        t3 = f(eng.add(1.5, -t2))
        b3 = R.r_add(lam_add(t3), 0.0, b2)
        yn = f(eng.mul(y, t3))
        beta = R.r_mul(lam_mul(yn), y, t3, beta, b3)
        y = yn
        ys = rbits(ys * (Fraction(3, 2) - Fraction(ha) * ys * ys))
    return rows


def first(rows, pred):
    for r in rows:
        if pred(r):
            return r["k"]
    return None


def main():
    rng = np.random.default_rng(41)
    out = []
    iters = 60
    for eng_name in ("binary64", "binary32", "binary16"):
        eng = C.Engine(eng_name)
        for trial in range(20):
            a = float(eng.rnd(rng.uniform(1.0, 2.0)))
            for start in ("crude", "8bit-table"):
                x0 = 0.5 if start == "crude" else float(eng.rnd(float(np.float64(round(256 / a) / 256))))
                y0 = 0.5 if start == "crude" else float(eng.rnd(float(round(256 / math.sqrt(a)) / 256)))
                for name, rows in (("recip", run_recip(a, x0, eng_name, iters)),
                                   ("isqrt", run_isqrt(a, y0, eng_name, iters))):
                    conv = first(rows, lambda r: r["true_err_vs_limit"] <= 4 * float(eng.fmt.u) * abs(r["x"]))
                    out.append({"engine": eng_name, "iteration": name, "a": a, "start": start,
                                "converged_at": conv,
                                "half_life_PO": first(rows, lambda r: r["PO"] >= abs(r["x"])),
                                "rows": rows})
    with open("results/newton.json", "w") as f:
        json.dump(out, f, indent=1, default=float)
    # summary
    for eng_name in ("binary64", "binary32", "binary16"):
        for it in ("recip", "isqrt"):
            for start in ("crude", "8bit-table"):
                rs = [r for r in out if r["engine"] == eng_name and r["iteration"] == it and r["start"] == start]
                conv = [r["converged_at"] for r in rs]
                hl = [r["half_life_PO"] for r in rs]
                at_conv = [r["rows"][r["converged_at"]] for r in rs if r["converged_at"] is not None]
                ratio_po = [x["PO_plus_method"] / x["true_err_vs_limit"] for x in at_conv if x["true_err_vs_limit"] > 0]
                ratio_ver = [x["VER"] / x["true_err_vs_limit"] for x in at_conv if x["true_err_vs_limit"] > 0]
                rel_po = [x["PO_plus_method"] / abs(x["x"]) for x in at_conv]
                rel_ver = [x["VER"] / abs(x["x"]) for x in at_conv]
                growth = []
                for r in rs:
                    c = r["converged_at"]
                    if c is not None and c + 10 <= iters and r["rows"][c]["PO"] > 0:
                        growth.append((r["rows"][c + 10]["PO"] / r["rows"][c]["PO"]) ** 0.1)
                print(f"{eng_name:8s} {it:5s} start={start:10s} converged at k: median {np.median([c for c in conv if c is not None]):.0f} "
                      f"(range {min(c for c in conv if c is not None)}-{max(c for c in conv if c is not None)}); "
                      f"at convergence: PO+M rel bound median {np.median(rel_po):.1e} (x{np.median(ratio_po):.1e} true), "
                      f"VER rel {np.median(rel_ver):.1e} (x{np.median(ratio_ver):.1e}); "
                      f"PO growth per extra iteration {np.median(growth):.3f}; PO half-life k median {np.median([h for h in hl if h is not None]) if any(h is not None for h in hl) else None} "
                      f"(none reached in {sum(h is None for h in hl)}/{len(hl)})")
    print("unsound rows:", sum(1 for r in out for x in r["rows"] if not x["sound"]))


if __name__ == "__main__":
    main()
