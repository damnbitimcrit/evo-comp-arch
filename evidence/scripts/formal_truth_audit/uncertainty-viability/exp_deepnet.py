"""E3: certified bounds through a deep linear network, against the exact error.

x_l = W_l x_{l-1}, l = 1..L, every layer's output crossing the waist. W_l is
n x n, random Gaussian N(0, 1/n) ("gauss", roughly norm preserving) or Haar
orthogonal ("orth", exactly norm preserving before rounding), rounded to the
engine format; x_0 ~ N(0, 1) rounded. Inputs are exact (bound `exact`), so the
reference (Definition 1.2) is the exact product W_L ... W_1 x_0, computed with
Python integers.

Engines: binary64, binary32, binary16, bfloat16 (sequential accumulation in
the format, no FMA), and bf16acc32 (bf16 data, fp32 accumulation, output
rounded to bf16; its local error model is derived here from the standard
model: gamma_n^(32)|W||x| + n eta32 (1 + gamma_n^(32)) + u_bf16 |y| + eta_bf16).

Propagation (each with the spec's local error, BA64):
  P1 componentwise R-MATVEC     beta' = Lambda + |W| beta         (element granularity)
  P1e8 the same, each crossing's magnitudes encoded as e8 (eca.xf; Rule 7.2)
  P2 normwise inf R-MATVEC      b' = ||Lambda||_inf + ||W||_inf b
  P3 normwise 2 R-MATVEC        b' = ||Lambda||_2 + ||W||_F b
  AFF (NOT in the spec; float64, not BA64-certified; shown only to locate the
      loss): the error is a linear form in the local errors,
      e_L = sum_l P_{L<-l} lambda_l with P_{L<-l} = W_L ... W_{l+1}, so
      |e_L| <= sum_l |P_{L<-l}| Lambda_l. It needs the products P (O(L n^3)).

Run: python3 exp_deepnet.py [--quick]
"""
from __future__ import annotations

import json
import math
import sys
import time

import numpy as np

import common as C

R = C.R


def fro_up(W):
    """reference.mat_fro_up, bit for bit: canonical sum of up(w*w), row-major, then up(sqrt)."""
    sq = C.mul_up(np.abs(W.ravel()), np.abs(W.ravel())).tolist()
    s = sq[0]
    for v in sq[1:]:
        s = math.nextafter(s + v, math.inf)
    return R.sqrt_up(s)


def make_weights(kind, n, L, eng, rng):
    Ws = []
    for _ in range(L):
        if kind == "gauss":
            W = rng.standard_normal((n, n)) / math.sqrt(n)
        else:
            Q, Rr = np.linalg.qr(rng.standard_normal((n, n)))
            W = Q * np.sign(np.diag(Rr))[None, :]
        Ws.append(eng.rnd(W))
    return Ws


def local_error(eng_name, W, x, y):
    if eng_name == "bf16acc32":
        lam = C.local_matvec(W, x, R.BINARY32)
        out = C.add_up(C.mul_up(R.const_up(R.BFLOAT16.u), np.abs(y)), R.const_up(R.BFLOAT16.eta))
        return C.add_up(lam, out)
    fmt = C.Engine(eng_name).fmt
    try:
        return C.local_matvec(W, x, fmt)
    except R.Inapplicable:
        return np.full(len(x), np.inf)  # n u >= 1: gamma_n undefined, bound unknown


def engine_matvec(eng_name, W, x):
    if eng_name == "bf16acc32":
        acc = C.Engine("binary32").matvec_seq(W, x)  # bf16*bf16 products are exact in fp32
        return C.Engine("bfloat16").rnd(acc)
    return C.Engine(eng_name).matvec_seq(W, x)


def run(kind, n, L, eng_name, seed, aff_checkpoints):
    store = "bfloat16" if eng_name == "bf16acc32" else eng_name
    eng = C.Engine(store)
    rng = np.random.default_rng(seed)
    Ws = make_weights(kind, n, L, eng, rng)
    x0 = eng.rnd(rng.standard_normal(n))

    # exact reference, layer by layer
    t0 = time.perf_counter()
    xi, Ex = C.to_dyadic(x0)
    Wint = [C.to_dyadic(W) for W in Ws]
    exact = []
    cur, Ec = xi, Ex
    for Wi, Ew in Wint:
        cur = Wi.dot(cur)
        Ec = Ec + Ew
        exact.append((cur, Ec))
    t_exact = time.perf_counter() - t0

    t0 = time.perf_counter()
    xs = [x0]
    for W in Ws:
        xs.append(engine_matvec(eng_name, W, xs[-1]))
    t_engine = time.perf_counter() - t0

    t0 = time.perf_counter()
    beta = np.zeros(n)
    beta8 = np.zeros(n)
    b_inf = 0.0
    b_2 = 0.0
    lams = []
    rows = []
    for l, W in enumerate(Ws, start=1):
        x, y = xs[l - 1], xs[l]
        lam = local_error(eng_name, W, x, y)
        lams.append(lam)
        beta = C.r_matvec(lam, W, x, None, beta)
        beta8 = C.e8_encode(C.r_matvec(lam, W, x, None, beta8))
        lam_inf = float(np.max(lam))
        b_inf = R.add_up(lam_inf, R.mul_up(C.mat_inf_up(W), b_inf))
        lam_2 = R.norm_up(lam.tolist(), "l2") if np.all(np.isfinite(lam)) else math.inf
        fro = fro_up(W)
        b_2 = R.add_up(lam_2, R.mul_up(fro, b_2))
        ints, E = exact[l - 1]
        err = C.exact_minus_float(ints, E, y)
        ay, ae = np.abs(y), np.abs(err)
        ninf_y, ninf_e = float(ay.max()), float(ae.max())
        n2_y, n2_e = float(np.linalg.norm(y)), float(np.linalg.norm(err))
        nz = ae > 0
        rows.append({
            "layer": l, "norm_inf_value": ninf_y, "true_rel_inf": ninf_e / ninf_y,
            "P1_rel_inf": float(beta.max()) / ninf_y,
            "P1_median_elem_rel": float(np.median(beta / np.maximum(ay, 1e-300))),
            "P1_frac_elem_informative": float(np.mean(beta < ay)),
            "P1_over_true_inf": float(beta.max()) / ninf_e if ninf_e else math.inf,
            "P1_median_elem_over_true": float(np.median(beta[nz] / ae[nz])) if nz.any() else math.inf,
            "P1e8_rel_inf": float(beta8.max()) / ninf_y,
            "P2_rel_inf": b_inf / ninf_y, "P2_over_true": b_inf / ninf_e if ninf_e else math.inf,
            "P3_rel_2": b_2 / n2_y, "P3_over_true": b_2 / n2_e if n2_e else math.inf,
            "sound_P1": bool(np.all(beta >= ae)), "sound_P1e8": bool(np.all(beta8 >= ae)),
            "sound_P2": b_inf >= ninf_e, "sound_P3": b_2 >= n2_e,
        })
    t_bounds = time.perf_counter() - t0

    # AFF (not in the spec): |e_L| <= sum_l |W_L...W_{l+1}| Lambda_l, at checkpoints
    for Lc in aff_checkpoints:
        if Lc > L or not all(np.all(np.isfinite(lm)) for lm in lams[:Lc]):
            continue
        P = np.eye(n)
        acc = lams[Lc - 1].copy()
        for l in range(Lc - 1, 0, -1):  # P = W_Lc ... W_{l+1}
            P = P @ Ws[l]
            acc = acc + np.abs(P) @ lams[l - 1]
        row = rows[Lc - 1]
        ninf_y = row["norm_inf_value"]
        ints, E = exact[Lc - 1]
        ae = np.abs(C.exact_minus_float(ints, E, xs[Lc]))
        row["AFF_rel_inf"] = float(acc.max()) / ninf_y
        row["AFF_over_true"] = float(acc.max()) / float(ae.max()) if ae.max() > 0 else math.inf
        row["sound_AFF"] = bool(np.all(acc * (1 + 1e-9) >= ae))

    # spectral data: Perron root of |W| (the componentwise growth) vs ||W||_2
    W0 = Ws[0]
    perron = float(max(abs(np.linalg.eigvals(np.abs(W0)))))
    spec = float(np.linalg.norm(W0, 2))

    def first(pred):
        for r in rows:
            if pred(r):
                return r["layer"]
        return None

    return {
        "kind": kind, "n": n, "L": L, "engine": eng_name, "seed": seed,
        "perron_absW": perron, "norm2_W": spec, "norm_inf_W": float(np.abs(W0).sum(1).max()),
        "half_life": {
            "P1_normwise": first(lambda r: r["P1_rel_inf"] >= 1),
            "P1_median_elem": first(lambda r: r["P1_median_elem_rel"] >= 1),
            "P1e8_normwise": first(lambda r: r["P1e8_rel_inf"] >= 1),
            "P2": first(lambda r: r["P2_rel_inf"] >= 1),
            "P3": first(lambda r: r["P3_rel_2"] >= 1),
            "true_error": first(lambda r: r["true_rel_inf"] >= 1),
            "P1_rel_1e-3": first(lambda r: r["P1_rel_inf"] >= 1e-3),
        },
        "rows": rows,
        "seconds": {"exact": t_exact, "engine": t_engine, "bounds": t_bounds},
    }


def arg(name, default):
    for a in sys.argv[1:]:
        if a.startswith(f"--{name}="):
            return a.split("=", 1)[1]
    return default


def main():
    quick = "--quick" in sys.argv
    L = 100 if not quick else 30
    kinds = arg("kinds", "orth,gauss").split(",")
    ns = [int(v) for v in arg("ns", "16,64,256" if not quick else "16,64").split(",")]
    configs = []
    for kind in kinds:
        for n in ns:
            for eng in ("binary64", "binary32", "binary16", "bfloat16", "bf16acc32"):
                configs.append((kind, n, eng))
    seeds = (21, 22, 23) if not quick else (21,)
    out = []
    for kind, n, eng in configs:
        for seed in seeds:
            Lrun = L if not (n == 256 and kind == "gauss") else L  # same depth everywhere
            r = run(kind, n, Lrun, eng, seed, aff_checkpoints=(1, 2, 5, 10, 20, 50, 100))
            out.append(r)
            hl = r["half_life"]
            last = r["rows"][-1]
            print(f"{kind:5s} n={n:3d} {eng:9s} seed={seed} |W|perron={r['perron_absW']:.2f} ||W||2={r['norm2_W']:.2f} "
                  f"half-life P1={hl['P1_normwise']} P1med={hl['P1_median_elem']} P1e8={hl['P1e8_normwise']} "
                  f"P2={hl['P2']} P3={hl['P3']} true={hl['true_error']} P1>=1e-3 at {hl['P1_rel_1e-3']} | "
                  f"L={last['layer']}: true_rel={last['true_rel_inf']:.1e} P1_rel={last['P1_rel_inf']:.1e} "
                  f"AFF_rel={last.get('AFF_rel_inf', float('nan')):.1e} "
                  f"sound={last['sound_P1'] and last['sound_P2'] and last['sound_P3']} "
                  f"t={r['seconds']}", flush=True)
            for lc in (1, 2, 5, 10, 20, 50):
                if lc <= len(r["rows"]):
                    rr = r["rows"][lc - 1]
                    print(f"      layer {lc:3d}: true_rel={rr['true_rel_inf']:.1e} P1_rel={rr['P1_rel_inf']:.1e} "
                          f"(x{rr['P1_over_true_inf']:.1e} true; median elem x{rr['P1_median_elem_over_true']:.1e}; "
                          f"informative elems {rr['P1_frac_elem_informative']:.2f}) P2_rel={rr['P2_rel_inf']:.1e} "
                          f"P3_rel={rr['P3_rel_2']:.1e} P1e8_rel={rr['P1e8_rel_inf']:.1e} "
                          f"AFF_rel={rr.get('AFF_rel_inf', float('nan')):.1e} (x{rr.get('AFF_over_true', float('nan')):.1e})",
                          flush=True)
    name = arg("out", "results/deepnet_quick.json" if quick else "results/deepnet.json")
    with open(name, "w") as f:
        json.dump(out, f, indent=1, default=float)
    unsound = [(r["kind"], r["n"], r["engine"], row["layer"], k) for r in out for row in r["rows"]
               for k in ("sound_P1", "sound_P1e8", "sound_P2", "sound_P3", "sound_AFF") if k in row and not row[k]]
    print("unsound (layer, rule):", unsound[:20], "count", len(unsound))


if __name__ == "__main__":
    main()
