"""E6: a small quantized MLP (int8 weights, uint8 activations), with bounds
encoded as e8 at each waist crossing, against the exact float model.

Model: 64 -> 128 -> 128 -> 10, ReLU, trained here in binary32 on a synthetic
10-class Gaussian-mixture task (no dataset download is available in this
session; the task is a stand-in, see README). The REFERENCE is the float model
(binary32 weights and biases, exact arithmetic, exact input): Definition 1.2
with the float model as the operation. (If instead the int8 model were its own
designated reference emulation, Definition 1.7, an exact integer engine would
carry `exact` and the question would not arise.)

Engine: per-tensor symmetric int8 weights (q = round(W/s_W), s_W = max|W|/127),
uint8 activations (s_x calibrated on held-out data: "max" or the 99.9th
percentile, which clips), int32 accumulation (exact), dequantization
fl32(fl32(s_W s_x) acc), bias added in binary32.

Bounds (BA64, spec rules, element granularity):
  weight error E_A = |W - q s_W| and activation offsets |x - q_x s_x| are
  computed exactly by the converter (R-CONVERT.I: the converter holds both
  values); R-MATVEC with E_A; local error of the dequantization and bias add.
  Clipped activations: abs-kind R-CONVERT gives lambda = +inf (section 6.2,
  "Clipping makes lambda unbounded"); the interval reading (R-CONVERT.I) gives
  the exact clip offset. Both are run.
  ReLU has no rule in the spec. Two readings:
    SPEC  R-THRESHOLD then R-CHOOSE (section 6.8): a unit whose bound straddles
          0 has an undecided condition, so its output is `unknown`; by section
          6.6 every element of the next matvec that depends on it is unknown.
    LIP   (NOT in the spec) a 1-Lipschitz rule: |relu(v) - relu(v*)| <= beta,
          and 0 when the unit is certified negative.
  e8: every crossing's magnitudes are rounded up to a power of two (eca.xf).
Decision: argmax certified iff down(y_top - b_top) > up(y_j + b_j) for all j.
End-to-end verifier: the float model recomputed in binary64, with per-op
binary64 bounds (same rules, LIP ReLU, which never straddles here), giving
|y_engine - y*| <= |y_engine - y64| + beta64.

Run: python3 exp_mlp.py
"""
from __future__ import annotations

import json
import math
import time

import numpy as np

import common as C

R = C.R


def make_data(rng, n, means):
    c = rng.integers(0, 10, n)
    x = means[c] + 0.9 * rng.standard_normal((n, means.shape[1]))
    return x.astype(np.float32), c


def train(rng, dims=(64, 128, 128, 10), epochs=40):
    means = rng.standard_normal((10, dims[0])).astype(np.float32) * 0.6
    X, y = make_data(rng, 4000, means)
    Ws = [(rng.standard_normal((dims[i + 1], dims[i])) * math.sqrt(2.0 / dims[i])).astype(np.float32)
          for i in range(3)]
    bs = [np.zeros(dims[i + 1], np.float32) for i in range(3)]
    lr = np.float32(0.05)
    for ep in range(epochs):
        perm = rng.permutation(len(X))
        for i in range(0, len(X), 64):
            idx = perm[i:i + 64]
            a0 = X[idx]
            z1 = a0 @ Ws[0].T + bs[0]; a1 = np.maximum(z1, 0)
            z2 = a1 @ Ws[1].T + bs[1]; a2 = np.maximum(z2, 0)
            z3 = a2 @ Ws[2].T + bs[2]
            p = np.exp(z3 - z3.max(1, keepdims=True)); p /= p.sum(1, keepdims=True)
            g3 = p; g3[np.arange(len(idx)), y[idx]] -= 1; g3 /= len(idx)
            g2 = (g3 @ Ws[2]) * (z2 > 0)
            g1 = (g2 @ Ws[1]) * (z1 > 0)
            for W, b, g, a in ((Ws[2], bs[2], g3, a2), (Ws[1], bs[1], g2, a1), (Ws[0], bs[0], g1, a0)):
                W -= lr * (g.T @ a).astype(np.float32)
                b -= lr * g.sum(0).astype(np.float32)
    return Ws, bs, means


def float_forward(Ws, bs, X):
    a = X.astype(np.float64)
    for i in range(3):
        a = a @ Ws[i].astype(np.float64).T + bs[i]
        if i < 2:
            a = np.maximum(a, 0)
    return a


def exact_forward(Ws, bs, X):
    """Exact float-model logits (big integers with a common exponent per layer)."""
    Xi, Ex = C.to_dyadic(X.astype(np.float64))
    cur, Ec = Xi.T, Ex  # (features, batch)
    for i in range(3):
        Wi, Ew = C.to_dyadic(Ws[i].astype(np.float64))
        bi, Eb = C.to_dyadic(bs[i].astype(np.float64))
        z = Wi.dot(cur)
        Ez = Ew + Ec
        E = min(Ez, Eb)
        z = z * (1 << (Ez - E)) if Ez > E else z
        bb = bi * (1 << (Eb - E)) if Eb > E else bi
        z = z + bb[:, None]
        if i < 2:
            z = np.where(z > 0, z, 0)
        cur, Ec = z, E
    return cur.T, Ec  # (batch, 10)


def quant_weights(W):
    W64 = W.astype(np.float64)
    s = float(np.float32(np.abs(W).max() / np.float32(127)))
    q = np.clip(np.rint(W64 / s), -127, 127)
    EA = np.abs(W64 - q * s)  # exact: q*s and the difference are exact in binary64 here
    assert np.all(q * s - W64 == -(W64 - q * s))
    return q.astype(np.int64), s, EA


def quant_act(x, s, signed):
    lo, hi = (-127, 127) if signed else (0, 255)
    q = np.clip(np.rint(x / s), lo, hi)
    xq = q * s
    clipped = (np.rint(x / s) < lo) | (np.rint(x / s) > hi)
    off = np.abs(x - xq)  # exact offset (x, xq binary64; difference exact for these magnitudes)
    return q.astype(np.int64), xq, off, clipped


def run_variant(model, X, cal, relu_rule, clip_rule, e8, calib):
    Ws, bs, qW = model
    n_inputs = X.shape[0]
    results = []
    # activation scales from the calibration set (float forward)
    scales = []
    a = cal.astype(np.float64)
    for i in range(3):
        m = np.abs(a).max() if calib == "max" else np.percentile(np.abs(a), 99.9)
        scales.append(float(np.float32(m / (127 if i == 0 else 255))))
        a = np.maximum(a @ Ws[i].astype(np.float64).T + bs[i], 0) if i < 2 else a
    layer_rel = {0: [], 1: [], 2: []}
    layer_straddle = {0: [], 1: []}
    u32 = R.const_up(R.BINARY32.u)
    eta32 = R.const_up(R.BINARY32.eta)
    enc = C.e8_encode if e8 else (lambda v: v)
    for t in range(n_inputs):
        x = X[t].astype(np.float64)
        beta = np.zeros_like(x)          # input exact
        unknown = np.zeros(len(x), bool)
        for i in range(3):
            q, sW, EA = qW[i]
            sx = scales[i]
            qx, xq, off, clipped = quant_act(x, sx, signed=(i == 0))
            if clip_rule == "abs":
                off = np.where(clipped, np.inf, off)
            bx = C.add_up(beta, off)          # bound on xq vs the reference activation (inside the engine)
            acc = q @ qx                          # exact int32 accumulation
            S = float(np.float32(sW * sx))
            dS = abs(S - sW * sx)                 # exact here (sW*sx exact in binary64)
            z = (np.float32(S) * acc.astype(np.float32)).astype(np.float64)
            y = (z.astype(np.float32) + bs[i]).astype(np.float64)
            lam = C.add_up(C.add_up(C.mul_up(u32, np.abs(z)), eta32), C.mul_up(dS, np.abs(acc).astype(np.float64)))
            lam = C.add_up(lam, C.mul_up(u32, np.abs(y)))      # bias add (R-ADD, bias exact)
            What = q.astype(np.float64) * sW
            b = C.r_matvec(lam, What, xq, EA, bx)
            unk_next = np.zeros(len(y), bool)
            if unknown.any():                    # section 6.6: unknown input -> dependent outputs unknown
                unk_next[:] = True
            b = np.where(unk_next, np.inf, b)
            b = enc(b)                            # the layer's output crosses the waist: one e8 encoding
            layer_rel[i].append(float(b.max() / max(np.abs(y).max(), 1e-300)))
            if i < 2:
                with np.errstate(invalid="ignore"):
                    lo = np.where(np.isfinite(b), np.nextafter(y - b, -np.inf), -np.inf)  # sub_down(y, b)
                hi = C.add_up(y, b)
                pos, neg = lo >= 0, hi < 0
                straddle = ~(pos | neg)
                layer_straddle[i].append(int(straddle.sum()))
                yr = np.maximum(y, 0)
                if relu_rule == "spec":
                    beta = np.where(neg, 0.0, b)
                    unknown = straddle | unk_next
                    beta = np.where(unknown, np.inf, beta)
                else:
                    beta = np.where(neg, 0.0, b)
                    unknown = unk_next
                x = yr
            else:
                logits, bl = y, b
        top = int(np.argmax(logits))
        others = [j for j in range(10) if j != top]
        lo_top = R.sub_down(float(logits[top]), float(bl[top])) if np.isfinite(bl[top]) else -np.inf
        certified = all(lo_top > R.add_up(float(logits[j]), float(bl[j])) for j in others)
        results.append({"logits": logits, "bound": bl, "certified": certified, "top": top})
    diag = {"median_layer_rel_bound": {i: float(np.median(v)) for i, v in layer_rel.items()},
            "median_straddling_units": {i: float(np.median(v)) for i, v in layer_straddle.items()},
            "frac_inputs_with_straddle": {i: float(np.mean(np.array(v) > 0)) for i, v in layer_straddle.items()}}
    return results, scales, diag


def exactness_checks(model, X, cal):
    """Post-hoc: the converter's offsets used as exact (E_A = |W - q s_W|, dS = |S - s_W s_x|,
    activation offsets |x - q_x s_x|) are exact in binary64 (checked with Fractions)."""
    from fractions import Fraction as F
    Ws, bs, qW = model
    bad = 0
    total = 0
    for W, (q, sW, EA) in zip(Ws, qW):
        for w, qq, ea in zip(W.astype(np.float64).ravel(), q.ravel(), EA.ravel()):
            total += 1
            bad += abs(F(float(w)) - int(qq) * F(sW)) != F(float(ea))
    # activations along the max-calibrated engine path, every layer, for the given inputs
    scales = []
    a = cal.astype(np.float64)
    for i in range(3):
        scales.append(float(np.float32(np.abs(a).max() / (127 if i == 0 else 255))))
        a = np.maximum(a @ Ws[i].astype(np.float64).T + bs[i], 0) if i < 2 else a
    for i in range(3):
        sx = scales[i]
        bad += F(qW[i][1]) * F(sx) != F(qW[i][1] * sx)
        total += 1
    for t in range(X.shape[0]):
        x = X[t].astype(np.float64)
        for i in range(3):
            q, sW, EA = qW[i]
            qx, xq, off, clipped = quant_act(x, scales[i], signed=(i == 0))
            for xv, qv, ov in zip(x, qx, off):
                total += 1
                bad += abs(F(float(xv)) - int(qv) * F(scales[i])) != F(float(ov))
            acc = q @ qx
            S = float(np.float32(sW * scales[i]))
            y = ((np.float32(S) * acc.astype(np.float32)).astype(np.float32) + bs[i]).astype(np.float64)
            x = np.maximum(y, 0)
    return {"checked": total, "not_exact": int(bad)}


def engine_logits(model, X, cal, calib):
    out, _, _ = run_variant(model, X, cal, "lip", "interval", False, calib)
    return np.array([r["logits"] for r in out])


def verifier64(Ws, bs, X):
    """Binary64 recompute of the float model with per-op binary64 bounds (LIP ReLU)."""
    res = []
    for t in range(X.shape[0]):
        x = X[t].astype(np.float64)
        beta = np.zeros_like(x)
        for i in range(3):
            W = Ws[i].astype(np.float64)
            z = C.Engine("binary64").matvec_seq(W, x)
            lam = C.local_matvec(W, x)
            bz = C.r_matvec(lam, W, x, None, beta)
            y = z + bs[i].astype(np.float64)
            by = C.add_up(C.add_up(C.mul_up(R.U64, np.abs(y)), bz), 0.0)
            if i < 2:
                neg = C.add_up(y, by) < 0
                beta = np.where(neg, 0.0, by)
                x = np.maximum(y, 0)
            else:
                res.append((y, by))
    return res


def main():
    rng = np.random.default_rng(51)
    t0 = time.perf_counter()
    Ws, bs, means = train(rng)
    t_train = time.perf_counter() - t0
    Xte, yte = make_data(rng, 300, means)
    Xcal, _ = make_data(rng, 500, means)
    acc_float = float(np.mean(np.argmax(float_forward(Ws, bs, Xte), 1) == yte))
    qW = [quant_weights(W) for W in Ws]
    model = (Ws, bs, qW)

    t0 = time.perf_counter()
    exact_logits_int, E = exact_forward(Ws, bs, Xte)
    t_exact = time.perf_counter() - t0
    exact_top = np.array([int(np.argmax([int(v) for v in row])) for row in exact_logits_int])

    summary = {"train_seconds": t_train, "float_model_accuracy_vs_labels": acc_float, "variants": {}}
    for calib in ("max", "p99.9"):
        eng = engine_logits(model, Xte, Xcal, calib)
        err = np.vstack([np.abs(C.exact_minus_float(exact_logits_int[t], E, eng[t])) for t in range(len(eng))])
        agree = float(np.mean(np.argmax(eng, 1) == exact_top))
        summary[f"engine_{calib}"] = {
            "true_err_logits_median": float(np.median(err)), "true_err_logits_max": float(err.max()),
            "logit_scale_median": float(np.median(np.abs(eng))),
            "argmax_agrees_with_float_reference": agree,
            "int8_accuracy_vs_labels": float(np.mean(np.argmax(eng, 1) == yte)),
        }
        for relu_rule in ("spec", "lip"):
            for clip_rule in ("abs", "interval"):
                for e8 in (False, True):
                    t1 = time.perf_counter()
                    res, scales, diag = run_variant(model, Xte, Xcal, relu_rule, clip_rule, e8, calib)
                    dt = time.perf_counter() - t1
                    b = np.array([r["bound"] for r in res])
                    fin = np.isfinite(b).all(1)
                    rel = np.where(fin, b.max(1) / np.abs(eng).max(1), np.inf)
                    ratio = [float(np.median(b[t] / np.maximum(err[t], 1e-300))) for t in range(len(res)) if fin[t]]
                    sound = all(np.all(b[t] >= err[t]) for t in range(len(res)))
                    key = f"{calib}/{relu_rule}/{clip_rule}/{'e8' if e8 else 'f64'}"
                    ncert = int(np.sum([r["certified"] for r in res]))
                    summary["variants"][key] = {
                        "n_inputs": len(res),
                        "frac_inputs_bound_finite": float(fin.mean()),
                        "finite_CP95": C.cp_interval(int(fin.sum()), len(res)),
                        "frac_decisions_certified": ncert / len(res),
                        "certified_CP95": C.cp_interval(ncert, len(res)),
                        "diagnostics": diag,
                        "median_normwise_rel_bound": float(np.median(rel)),
                        "median_bound_over_true_err": float(np.median(ratio)) if ratio else math.inf,
                        "sound": sound, "seconds": dt,
                    }
                    v = summary["variants"][key]
                    print(f"{key:28s} finite={v['frac_inputs_bound_finite']:.3f} {tuple(round(c, 4) for c in v['finite_CP95'])} "
                          f"certified={v['frac_decisions_certified']:.3f} {tuple(round(c, 4) for c in v['certified_CP95'])} "
                          f"rel={v['median_normwise_rel_bound']:.2e} bound/true={v['median_bound_over_true_err']:.1e} sound={sound} "
                          f"layers: rel={diag['median_layer_rel_bound']} straddling={diag['median_straddling_units']} "
                          f"inputs-with-straddle={diag['frac_inputs_with_straddle']}", flush=True)
        print(f"engine {calib}: {summary[f'engine_{calib}']}", flush=True)

    # end-to-end verifier (binary64 recompute + bounds) against the max-calibrated engine
    eng = engine_logits(model, Xte, Xcal, "max")
    t1 = time.perf_counter()
    v64 = verifier64(Ws, bs, Xte)
    t_ver = time.perf_counter() - t1
    cert = 0
    rels = []
    sound = True
    for t, (y64, b64) in enumerate(v64):
        bnd = C.add_up(C.up(np.abs(eng[t] - y64)), b64)  # nextUp(RN|eng - y64|) >= |eng - y64|, then BA64 add
        err = np.abs(C.exact_minus_float(exact_logits_int[t], E, eng[t]))
        sound &= bool(np.all(bnd >= err))
        rels.append(float(bnd.max() / np.abs(eng[t]).max()))
        top = int(np.argmax(eng[t]))
        lo_top = float(np.nextafter(eng[t][top] - bnd[top], -np.inf))
        cert += all(lo_top > float(C.add_up(eng[t][j], bnd[j])) for j in range(10) if j != top)
    summary["verifier64"] = {"frac_decisions_certified": cert / len(v64), "certified_CP95": C.cp_interval(cert, len(v64)),
                             "median_normwise_rel_bound": float(np.median(rels)),
                             "sound": sound, "seconds": t_ver,
                             "flops_note": "one extra inference in binary64: 2*(64*128+128*128+128*10) = 51,200 multiply-adds per input, plus 3x that for the bound matvecs"}
    print("verifier64:", summary["verifier64"])
    summary["exact_reference_seconds"] = t_exact
    summary["exactness_checks"] = exactness_checks(model, Xte[:30], Xcal)
    print("exactness checks (E_A, dS, activation offsets exact in binary64):", summary["exactness_checks"])
    with open("results/mlp.json", "w") as f:
        json.dump(summary, f, indent=1, default=float)


if __name__ == "__main__":
    main()
