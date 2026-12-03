"""Executable specification of eca.req 1.0.0-draft.1: document checks and the
satisfaction predicate (SPEC.md sections 1-5).

    check_document(doc) -> None | error code
    satisfies(req, outcome, stream_bytes) -> {"met": bool, "unmet": [fields]}

Depends only on the standard library, jsonschema (for the structural check),
the eca.xf reference codec and the BA64 functions of the uncertainty reference.
"""
from __future__ import annotations

import json
import math
import os
import struct
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "exchange-format", "ref"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "spec", "uncertainty"))
import xf  # noqa: E402
import reference as BA  # noqa: E402

SUPPORTED = [{"major": 1, "label": "draft.1"}]
DER = ["claimed", "modelled", "measured", "certified"]
DET = ["none", "replayable", "run-to-run", "portable"]
INTEG = ["none", "lineage", "verified", "redundant"]
ORDER = ["accuracy", "reliability", "min_precision", "deadline", "energy", "determinism",
         "integrity", "confidentiality", "memory", "admission", "min_versions"]
DEFAULT_KINDS = ["exact", "abs", "rel", "prob.abs", "prob.rel", "unknown"]

# ------------------------------------------------------------- documents --
KNOWN = {
    "eca.req": {
        "": {"contract", "version", "accuracy", "reliability", "min_precision", "deadline", "energy",
             "determinism", "integrity", "confidentiality", "memory", "acceptable_uncertainty",
             "on_unmet", "admission", "min_versions", "advisory"},
        "version": {"major", "label"},
        "accuracy": {"mode", "sense", "norm", "gran", "eps"},
        "min_precision": {"bits"}, "deadline": {"ns", "kind"}, "energy": {"joules"},
        "integrity": {"level", "independent", "k"}, "confidentiality": {"domains"},
        "memory": {"peak_bytes"}, "acceptable_uncertainty": {"min_derivation", "resource_min_derivation", "kinds"},
        "admission": {"guarantee", "p"},
    },
    "eca.req.outcome": {
        "": {"contract", "version", "status", "unmet", "result", "evidence"},
        "version": {"major", "label"},
        "evidence": {"delta_fault", "elapsed_ns", "energy_j", "peak_bytes", "determinism", "integrity",
                     "domains_used", "versions_used", "guarantee"},
        "evidence.delta_fault": {"hi", "derivation"}, "evidence.elapsed_ns": {"hi", "derivation"},
        "evidence.energy_j": {"hi", "derivation", "accounting"}, "evidence.peak_bytes": {"hi", "derivation"},
        "evidence.determinism": {"level", "derivation"}, "evidence.integrity": {"level", "independent", "k"},
        "evidence.guarantee": {"kind", "p"},
    },
}
_SCHEMA = None


def check_document(doc) -> str | None:
    """SPEC sec 1. Order: shape of contract/version, version support,
    unknown members (must-understand), then the structural schema."""
    global _SCHEMA
    if not isinstance(doc, dict) or doc.get("contract") not in KNOWN:
        return "E_SCHEMA"
    v = doc.get("version")
    if not (isinstance(v, dict) and set(v) == {"major", "label"} and isinstance(v["major"], int)
            and isinstance(v["label"], str)):
        return "E_SCHEMA"
    if v not in SUPPORTED:
        return "E_VERSION"
    known = KNOWN[doc["contract"]]
    for path, keys in known.items():
        obj = doc
        for p in [q for q in path.split(".") if q]:
            obj = obj.get(p) if isinstance(obj, dict) else None
        if isinstance(obj, dict) and set(obj) - keys:
            return "E_UNKNOWN_CRITICAL"
    if _SCHEMA is None:
        import jsonschema  # noqa: F401
        _SCHEMA = json.load(open(os.path.join(HERE, "..", "schema.json")))
    import jsonschema
    try:
        jsonschema.validate(doc, _SCHEMA, cls=jsonschema.Draft202012Validator)
    except jsonschema.ValidationError:
        return "E_SCHEMA"
    return None


# --------------------------------------------------------------- elements --
FLOAT_PARAMS = {"f64": (53, -1022), "f32": (24, -126), "f16": (11, -14), "bf16": (8, -126)}


def elements(val: dict, reprs: list[dict]):
    """Return (repr, list of element magnitudes as (lo, hi, finite), list of q or None)."""
    rep = val["repr"] if "repr" in val else reprs[val["repr_ref"]["index"]]
    raw = bytes.fromhex(val["data"])
    n = xf.elem_count(rep["dims"])
    et = rep["etype"]
    out, qs = [], None
    if et in ("f64", "f32", "f16"):
        fmt = {"f64": "<d", "f32": "<f", "f16": "<e"}[et]
        size = struct.calcsize(fmt)
        xs = [struct.unpack(fmt, raw[i * size:(i + 1) * size])[0] for i in range(n)]
        out = [(abs(x), abs(x), math.isfinite(x)) for x in xs]
        return rep, out, xs
    if et == "bf16":
        xs = [struct.unpack("<f", b"\x00\x00" + raw[2 * i:2 * i + 2])[0] for i in range(n)]
        return rep, [(abs(x), abs(x), math.isfinite(x)) for x in xs], xs
    if et == "trit5":
        qs = []
        for b in raw:
            qs += [d - 1 for d in xf.trit_digits(b)]
        qs = qs[:n]
    else:
        name, size, fmt, _ = xf.ETYPES[xf.ETYPE_CODE[et]]
        qs = [struct.unpack(fmt, raw[i * size:(i + 1) * size])[0] for i in range(n)]
    scales = [1.0] * n
    if "affine" in rep:
        a = rep["affine"]
        gid, _ = granules(rep["dims"], a["gran"], a.get("block"))
        scales = [a["scales"][g] for g in gid]
    for q, s in zip(qs, scales):
        qa = abs(q)
        qf = float(qa)
        q_lo = qf if Fraction(qf) <= qa else BA.down(qf)
        q_hi = qf if Fraction(qf) >= qa else BA.up(qf)
        if s == 1.0:
            out.append((q_lo, q_hi, True))
        else:
            out.append((BA.down(abs(s) * q_lo), BA.up(abs(s) * q_hi), True))
    return rep, out, qs


def granules(dims, gran, block):
    """Granule id of each element (row-major) and granule sizes."""
    n = xf.elem_count(dims)
    if gran == "tensor":
        return [0] * n, [n]
    if gran == "element":
        return list(range(n)), [1] * n
    tiles = [-(-d // b) for d, b in zip(dims, block)]
    ids = []
    for flat in range(n):
        idx, r = [], flat
        for d in reversed(dims):
            idx.append(r % d)
            r //= d
        idx.reverse()
        g = 0
        for k, (i, b) in enumerate(zip(idx, block)):
            g = g * tiles[k] + i // b
        ids.append(g)
    count = 1
    for t in tiles:
        count *= t
    sizes = [0] * count
    for g in ids:
        sizes[g] += 1
    return ids, sizes


def canon(dims, gran, block):
    if len(dims) == 0:
        return ("tensor", None)
    if gran == "block":
        if all(b == 1 for b in block):
            return ("element", None)
        if all(b >= d for b, d in zip(block, dims)):
            return ("tensor", None)
        return ("block", tuple(block))
    return (gran, None)


def gnorm(mags, ids, ng, norm, upper: bool):
    """Upper (or lower) bound of each granule's norm of the value."""
    pick = (lambda m: m[1]) if upper else (lambda m: m[0])
    acc = [0.0] * ng
    op_add = BA.add_up if upper else (lambda a, b: BA.down(a + b))
    op_mul = BA.mul_up if upper else (lambda a, b: BA.down(a * b))
    for m, g in zip(mags, ids):
        x = pick(m)
        if norm == "max":
            acc[g] = max(acc[g], x)
        elif norm == "l1":
            acc[g] = op_add(acc[g], x)
        else:
            acc[g] = op_add(acc[g], op_mul(x, x))
    if norm == "l2":
        acc = [BA.sqrt_up(a) if upper else BA.down(math.sqrt(a)) for a in acc]
    return acc


# -------------------------------------------------------------- SAT-ACC --


def sat_acc(req: dict, val: dict, reprs, dfault: dict | None):
    """Returns (accuracy_ok, reliability_ok)."""
    acc = req["accuracy"]
    if acc == "any":
        return True, True
    au = req.get("acceptable_uncertainty", {})
    kinds = au.get("kinds", DEFAULT_KINDS)
    B = val["bound"]
    mode, sense = acc["mode"], acc.get("sense", "forward")
    nu_R = acc.get("norm", "max")
    gR = acc.get("gran", "tensor")
    gR_name, gR_block = ("block", gR["block"]) if isinstance(gR, dict) else (gR, None)
    epsR = float(acc["eps"])
    rep, mags, _ = elements(val, reprs)
    dims = rep["dims"]
    if B["kind"] in ("unknown", "dist.moments") or B["kind"] not in kinds or B["sense"] != sense:
        return False, False
    if any(not f for _, _, f in mags):
        return False, False
    if dfault is None:
        return False, False
    # step 8 first evaluated last; compute delta along the way
    if sense == "backward":
        ok = B["norm"] == nu_R and all(float(e) <= epsR for e in B["eps"]) if B["kind"] != "exact" else True
        delta = B.get("delta", 0.0) if B["kind"].startswith("prob") else 0.0
        if not ok:
            return False, False
    elif B["kind"] == "exact":
        delta = 0.0
    else:
        eps = [math.inf if e == "inf" else float(e) for e in B["eps"]]
        gB_name, gB_block = B["gran"], B.get("block")
        if gB_name == "block" and len(gB_block) != len(dims):
            return False, False
        if gR_name == "block" and len(gR_block) != len(dims):
            return False, False
        idsB, sizesB = granules(dims, gB_name, gB_block)
        # step 3
        if B["kind"].startswith("prob"):
            delta = BA.mul_up(float(len(sizesB)), B["delta"]) if B["scope"] == "each" else B["delta"]
        else:
            delta = 0.0
        # step 4: to absolute at B's granules
        if B["kind"] in ("rel", "prob.rel"):
            nup = gnorm(mags, idsB, len(sizesB), B["norm"], True)
            alpha = []
            for e, nv in zip(eps, nup):
                if not e < 1:
                    return False, False
                alpha.append(BA.div_up(BA.mul_up(e, nv), BA.sub_down(1.0, e)))
        else:
            alpha = eps
        # step 5
        cB, cR = canon(dims, gB_name, gB_block), canon(dims, gR_name, gR_block)
        idsR, sizesR = granules(dims, cR[0], list(cR[1]) if cR[1] else None)
        if cB == cR and B["norm"] == nu_R:
            out = list(alpha)  # C2: no arithmetic
        elif cB == cR:
            out = []
            for a, m in zip(alpha, sizesR):
                c = conv_c(B["norm"], nu_R, m)
                out.append(BA.mul_up(c, a))
        else:
            out = [0.0] * len(sizesR)
            for i, gR_i in enumerate(idsR):
                a = alpha[idsB[i]]
                if nu_R == "max":
                    out[gR_i] = max(out[gR_i], a)
                elif nu_R == "l1":
                    out[gR_i] = BA.add_up(out[gR_i], a)
                else:
                    out[gR_i] = BA.add_up(out[gR_i], BA.mul_up(a, a))
            if nu_R == "l2":
                out = [BA.sqrt_up(x) for x in out]
        if mode == "rel":
            ndown = gnorm(mags, idsR, len(sizesR), nu_R, False)
            conv = []
            for e, nv in zip(out, ndown):
                if not nv > e:
                    return False, False
                conv.append(BA.div_up(e, BA.sub_down(nv, e)))
            out = conv
        # step 6
        if not all(e <= epsR for e in out):
            return False, False
    # step 8 (reported as accuracy)
    if min(DER.index(B["derivation"]), DER.index(dfault["derivation"])) < DER.index(au.get("min_derivation", "claimed")):
        return False, False
    # step 7
    rho = float(req.get("reliability", 1.0))
    if delta == 0 and float(dfault["hi"]) == 0:
        rel_ok = True
    else:
        rel_ok = BA.add_up(delta, float(dfault["hi"])) <= BA.sub_down(1.0, rho)
    return True, rel_ok


def conv_c(nu_from, nu_to, m):
    """C3 constant for converting an abs bound from norm nu_from to nu_to on a granule of size m."""
    rank = {"l1": 0, "l2": 1, "max": 2}
    if rank[nu_from] <= rank[nu_to]:  # to a smaller-or-equal norm
        return 1.0
    if (nu_from, nu_to) in (("max", "l2"), ("l2", "l1")):
        return BA.sqrt_up(float(m))
    return float(m)  # max -> l1


# ----------------------------------------------------------- min_precision --


def sat_prec(req, val, reprs):
    p = req["min_precision"]["bits"]
    rep, mags, xs = elements(val, reprs)
    et = rep["etype"]
    if et in FLOAT_PARAMS:
        t, emin = FLOAT_PARAMS[et]
        for x in xs:
            if x == 0:
                continue
            if not math.isfinite(x):
                return False
            _, e = math.frexp(abs(x))
            E = e - 1
            spacing = Fraction(2) ** ((E if E >= emin else emin) - t + 1)
            if spacing > Fraction(2) ** (1 - p) * abs(Fraction(x)):
                return False
        return True
    for q in xs:  # integer or trit q values
        if q != 0 and abs(q) < 2 ** (p - 1):
            return False
    return True


# ------------------------------------------------------------ satisfies --


def _res_ok(ev, key, limit, rmin):
    e = ev.get(key)
    if e is None or DER.index(e["derivation"]) < DER.index(rmin):
        return False
    return float(e["hi"]) <= limit


def satisfies(req: dict, outcome: dict, stream: bytes | None) -> dict:
    ev = outcome.get("evidence", {})
    au = req.get("acceptable_uncertainty", {})
    rmin = au.get("resource_min_derivation", "claimed")
    fail = set()
    val, reprs = None, []
    if stream is not None:
        msgs = xf.decode_stream(stream)
        for m in msgs:
            if m.get("t") == "DEFS":
                reprs += [d for d in m["defs"] if d.get("t") == "REPR"]
        vals = [m for m in msgs if m.get("t") == "VALUE"]
        val = vals[-1] if vals else None
    if req["accuracy"] != "any":
        if val is None:
            fail |= {"accuracy", "reliability"}
        else:
            a, r = sat_acc(req, val, reprs, ev.get("delta_fault"))
            if not a:
                fail.add("accuracy")
            if a and not r:
                fail.add("reliability")
    if "min_precision" in req and (val is None or not sat_prec(req, val, reprs)):
        fail.add("min_precision")
    if "deadline" in req and not _res_ok(ev, "elapsed_ns", req["deadline"]["ns"], rmin):
        fail.add("deadline")
    if "energy" in req and not _res_ok(ev, "energy_j", req["energy"]["joules"], rmin):
        fail.add("energy")
    if "memory" in req and not _res_ok(ev, "peak_bytes", req["memory"]["peak_bytes"], rmin):
        fail.add("memory")
    if "determinism" in req:
        d = ev.get("determinism")
        if d is None or DET.index(d["level"]) < DET.index(req["determinism"]):
            fail.add("determinism")
    if "integrity" in req:
        want = req["integrity"]
        got = ev.get("integrity")
        ok = got is not None and INTEG.index(got["level"]) >= INTEG.index(want["level"])
        if ok and want.get("independent") and not got.get("independent"):
            ok = False
        if ok and want["level"] == "redundant" and got.get("k", 1) < want.get("k", 2):
            ok = False
        if not ok:
            fail.add("integrity")
    if "confidentiality" in req:
        used = ev.get("domains_used")
        if used is None or not set(used) <= set(req["confidentiality"]["domains"]):
            fail.add("confidentiality")
    if "admission" in req:
        g = ev.get("guarantee")
        if g is None or g["kind"] != req["admission"]["guarantee"]:
            fail.add("admission")
    if "min_versions" in req:
        vu = ev.get("versions_used", {})
        for c, mn in req["min_versions"].items():
            if c not in vu or any(v["major"] < mn for v in vu[c]):
                fail.add("min_versions")
    unmet = [f for f in ORDER if f in fail]
    return {"met": not unmet, "unmet": unmet}
