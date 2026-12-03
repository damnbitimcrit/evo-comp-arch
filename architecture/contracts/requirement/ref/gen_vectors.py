"""Generate eca.req conformance vectors (SPEC.md sec 6).

    python3 architecture/contracts/requirement/ref/gen_vectors.py > \
        architecture/contracts/requirement/vectors/vectors.json

Each vector's expected verdict is written by hand here and checked against
the executable predicate; the generator exits non-zero on any disagreement.
"""
import copy
import json
import struct
import sys

import satisfies as S
import xf

V1 = {"major": 1, "label": "draft.1"}
VECTORS = []


def req(**kw):
    d = {"contract": "eca.req", "version": dict(V1), "accuracy": "any", "on_unmet": "best_effort_with_bounds"}
    d.update(kw)
    return d


def outcome(status="met", unmet=(), **ev):
    base = {"delta_fault": {"hi": 0.0, "derivation": "certified"}}
    base.update(ev)
    return {"contract": "eca.req.outcome", "version": dict(V1), "status": status, "unmet": list(unmet), "evidence": base}


def doc(vid, desc, d, err):
    got = S.check_document(d)
    if got != err:
        sys.exit(f"{vid}: expected {err}, got {got}")
    VECTORS.append({"id": vid, "category": "document", "description": desc, "document": d,
                    "expect": {"ok": err is None, **({"error": err} if err else {})}})


FULL = req(accuracy={"mode": "rel", "sense": "forward", "norm": "l2", "gran": "tensor", "eps": 1e-10},
           reliability=0.999999, min_precision={"bits": 24}, deadline={"ns": 50000000, "kind": "hard"},
           energy={"joules": 2.5}, determinism="replayable", integrity={"level": "verified", "independent": True},
           confidentiality={"domains": ["local"]}, memory={"peak_bytes": 1 << 30},
           acceptable_uncertainty={"min_derivation": "measured", "resource_min_derivation": "modelled",
                                   "kinds": ["exact", "abs", "rel", "prob.abs", "prob.rel"]},
           admission={"guarantee": "reserved"}, min_versions={"eca.xf": 1}, advisory={"hint": "x"})
doc("D01", "Requirement with every field", FULL, None)
doc("D02", "Minimal requirement: accuracy any, on_unmet", req(), None)
doc("D03", "Unknown top-level member (must-understand)", req(colour="blue"), "E_UNKNOWN_CRITICAL")
doc("D04", "Unknown member inside advisory (safe-to-ignore)", req(advisory={"future_hint": 3}), None)
doc("D05", "Unknown member inside a field object", req(deadline={"ns": 5, "jitter": 1}), "E_UNKNOWN_CRITICAL")
d = req(); d["version"] = {"major": 2, "label": ""}
doc("D06", "Unsupported major version", d, "E_VERSION")
d = req(); d["version"] = {"major": 1, "label": "draft.2"}
doc("D07", "A different draft of the same major", d, "E_VERSION")
doc("D08", "Negative eps", req(accuracy={"mode": "abs", "eps": -1.0}), "E_SCHEMA")
doc("D09", "Reliability 0 (must be in (0, 1])", req(reliability=0), "E_SCHEMA")
d = req(); del d["on_unmet"]
doc("D10", "Missing on_unmet", d, "E_SCHEMA")
doc("D11", "Backward sense with relative mode (v1: abs only)", req(accuracy={"mode": "rel", "sense": "backward", "gran": "tensor", "eps": 1e-12}), "E_SCHEMA")
doc("D12", "min_precision bits not an integer", req(min_precision={"bits": 10.5}), "E_SCHEMA")
doc("D13", "Valid outcome document", outcome(elapsed_ns={"hi": 10, "derivation": "measured"}), None)
o = outcome(); o["evidence"]["temperature"] = {"hi": 300, "derivation": "measured"}
doc("D14", "Outcome with an unknown evidence member", o, "E_UNKNOWN_CRITICAL")
doc("D15", "Statistical admission without p", req(admission={"guarantee": "statistical"}), "E_SCHEMA")

# ------------------------------------------------------------ satisfaction --
HELLO = {"t": "HELLO", "role": "file", "nonce": "00" * 16,
         "offers": [{"contract": "eca.xf", "min": 1, "versions": [V1]}]}
PROV = {"t": "PROV", "origin": "engine-output", "producer": "11" * 16, "op": "linalg.matvec"}


def stream(etype, dims, data_hex, bound, op=None, affine=None):
    rep = {"t": "REPR", "etype": etype, "dims": dims}
    if affine:
        rep["affine"] = affine
    prov = dict(PROV)
    if op:
        prov["op"] = op
    return xf.encode_stream([HELLO, {"t": "VALUE", "repr": rep, "bound": bound, "prov": prov, "data": data_hex}])


def f64(*xs):
    return b"".join(struct.pack("<d", x) for x in xs).hex()


def f16(*xs):
    return b"".join(struct.pack("<e", x) for x in xs).hex()


def B(kind, der="certified", **kw):
    b = {"kind": kind, "sense": kw.pop("sense", "forward"), "derivation": der}
    b.update(kw)
    return b


def sat(vid, desc, r, o, s, met, unmet):
    assert S.check_document(r) is None, vid
    assert S.check_document(o) is None, vid
    got = S.satisfies(r, o, s)
    want = {"met": met, "unmet": unmet}
    if got != want:
        sys.exit(f"{vid}: expected {want}, got {got}")
    VECTORS.append({"id": vid, "category": "satisfaction", "description": desc, "requirement": r,
                    "outcome": o, "stream": s.hex() if s is not None else None, "expect": want})


X4 = f64(3.0, -4.0, 0.0, 12.0)  # l2 = 13, max = 12, l1 = 19
ABS = lambda eps, **kw: req(accuracy=dict(mode="abs", eps=eps, **kw))
REL = lambda eps, **kw: req(accuracy=dict(mode="rel", eps=eps, **kw))

sat("S01", "exact bound meets a tight relative requirement", REL(1e-15), outcome(),
    stream("f64", [4], X4, B("exact")), True, [])
sat("S02", "abs tensor max bound equal to the requirement: compared exactly, met", ABS(1e-10), outcome(),
    stream("f64", [4], X4, B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-10])), True, [])
sat("S03", "abs bound looser than the requirement", ABS(1e-13), outcome(),
    stream("f64", [4], X4, B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-12])), False, ["accuracy"])
sat("S04", "element bounds to tensor l2: sqrt(4*(1e-6)^2)=2e-6 <= 2.0001e-6", ABS(2.0001e-6, norm="l2"), outcome(),
    stream("f64", [4], X4, B("abs", norm="max", gran="element", mtype="f64", eps=[1e-6] * 4)), True, [])
sat("S05", "element bounds to tensor l2 just below the need: 2e-6 > 1.9999e-6", ABS(1.9999e-6, norm="l2"), outcome(),
    stream("f64", [4], X4, B("abs", norm="max", gran="element", mtype="f64", eps=[1e-6] * 4)), False, ["accuracy"])
sat("S06", "same partition, max -> l2 uses sqrt(m): 1e-6*2 = 2e-6 (+ulp) > 2e-6", ABS(2e-6, norm="l2"), outcome(),
    stream("f64", [4], X4, B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-6])), False, ["accuracy"])
sat("S07", "same partition, max -> l2 with headroom", ABS(2.000001e-6, norm="l2"), outcome(),
    stream("f64", [4], X4, B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-6])), True, [])
sat("S08", "rel bound (max, tensor) to abs requirement: 1e-8*12/(1-1e-8) ~ 1.2e-7", ABS(1.21e-7), outcome(),
    stream("f64", [4], X4, B("rel", norm="max", gran="tensor", mtype="f64", eps=[1e-8])), True, [])
sat("S09", "abs bound to rel requirement (l2): 1e-9/(13-1e-9) ~ 7.7e-11", REL(7.8e-11, norm="l2"), outcome(),
    stream("f64", [4], X4, B("abs", norm="l2", gran="tensor", mtype="f64", eps=[1e-9])), True, [])
sat("S10", "abs to rel fails when the norm of the value is not above the bound", REL(0.5),
    outcome(), stream("f64", [2], f64(1e-12, 0.0), B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-11])), False, ["accuracy"])
r = ABS(1e-6, norm="l2"); r["reliability"] = 0.999999
sat("S11", "prob.abs joint delta 1e-9 plus fault 1e-12 within 1-rho = 1e-6", r,
    outcome(delta_fault={"hi": 1e-12, "derivation": "modelled"}),
    stream("f64", [4], X4, B("prob.abs", "modelled", norm="l2", gran="tensor", mtype="f64", eps=[1e-7], delta=1e-9, scope="joint")), True, [])
r = ABS(1e-6); r["reliability"] = 0.999999
sat("S12", "prob.abs scope each over 1000 elements: joint delta = 1000*1e-9 = 1e-6, plus fault > 1-rho", r,
    outcome(delta_fault={"hi": 1e-12, "derivation": "modelled"}),
    stream("f64", [1000], f64(*[1.0] * 1000), B("prob.abs", "modelled", norm="max", gran="element", mtype="e8",
                                                eps=[2.0**-30] * 1000, delta=1e-9, scope="each")), False, ["reliability"])
sat("S13", "dist.moments is not accepted as evidence in v1", ABS(1.0), outcome(),
    stream("f64", [2], f64(1, 2), B("dist.moments", "modelled", norm="max", gran="element", mtype="f64",
                                    mu=[0.0, 0.0], sigma=[1e-9, 1e-9], family="gaussian", corr="independent")), False, ["accuracy"])
sat("S14", "unknown bound fails any real accuracy requirement", ABS(1e300), outcome(),
    stream("f64", [], f64(1.0), B("unknown", "claimed")), False, ["accuracy"])
r = ABS(1e-6); r["acceptable_uncertainty"] = {"min_derivation": "measured"}
sat("S15", "derivation modelled below min_derivation measured", r, outcome(),
    stream("f64", [], f64(1.0), B("abs", "modelled", norm="max", gran="tensor", mtype="f64", eps=[1e-9])), False, ["accuracy"])
sat("S16", "delta_fault derivation claimed drags accuracy evidence below measured", r,
    outcome(delta_fault={"hi": 0.0, "derivation": "claimed"}),
    stream("f64", [], f64(1.0), B("abs", "certified", norm="max", gran="tensor", mtype="f64", eps=[1e-9])), False, ["accuracy"])
r = req(deadline={"ns": 1000}, energy={"joules": 1.0}, memory={"peak_bytes": 4096},
        acceptable_uncertainty={"resource_min_derivation": "measured"})
sat("S17", "resources: deadline met, energy only modelled (below measured), memory over the limit", r,
    outcome(elapsed_ns={"hi": 1000, "derivation": "measured"},
            energy_j={"hi": 0.5, "derivation": "modelled", "accounting": "model-v0"},
            peak_bytes={"hi": 8192, "derivation": "measured"}), None, False, ["energy", "memory"])
sat("S18", "missing evidence fails its predicate", req(deadline={"ns": 10}), outcome(), None, False, ["deadline"])
sat("S19", "determinism: run-to-run required, replayable delivered", req(determinism="run-to-run"),
    outcome(determinism={"level": "replayable", "derivation": "claimed"}), None, False, ["determinism"])
sat("S20", "integrity: independent verifier required, verifier not independent",
    req(integrity={"level": "verified", "independent": True}),
    outcome(integrity={"level": "verified", "independent": False}), None, False, ["integrity"])
sat("S21", "confidentiality: a component outside the allowed domains", req(confidentiality={"domains": ["local"]}),
    outcome(domains_used=["local", "cloud"]), None, False, ["confidentiality"])
sat("S22", "min_versions: a link negotiated eca.xf below the floor", req(min_versions={"eca.xf": 2}),
    outcome(versions_used={"eca.xf": [{"major": 2, "label": ""}, {"major": 1, "label": ""}]}), None, False, ["min_versions"])
sat("S23", "min_precision 24 bits: f16 output fails", req(min_precision={"bits": 24}), outcome(),
    stream("f16", [2], f16(1.0, 3.0), B("exact")), False, ["min_precision"])
sat("S24", "min_precision 11 bits: f16 output passes", req(min_precision={"bits": 11}), outcome(),
    stream("f16", [2], f16(1.0, 3.0), B("exact")), True, [])
sat("S25", "min_precision 7 bits on affine i8: |q| = 3 < 2^6 fails (fixed-point resolution is absolute)",
    req(min_precision={"bits": 7}), outcome(),
    stream("i8", [2], bytes([100, 3]).hex(), B("exact"), affine={"stype": "f32", "gran": "tensor", "scales": [0.01]}),
    False, ["min_precision"])
sat("S26", "min_precision 2 bits on trit5: |q| = 1 < 2 fails", req(min_precision={"bits": 2}), outcome(),
    stream("trit5", [2], bytes([2 * 81 + 0 * 27 + 1 * 9 + 1 * 3 + 1]).hex(), B("exact")), False, ["min_precision"])
sat("S27", "accuracy any accepts an unknown bound", req(), outcome(), stream("f64", [], f64(1.0), B("unknown", "claimed")), True, [])
sat("S28", "granule canonicalization: block [1] equals element, no conversion", ABS(1e-9, gran={"block": [1]}), outcome(),
    stream("f64", [3], f64(1, 2, 3), B("abs", norm="max", gran="element", mtype="f64", eps=[1e-9] * 3)), True, [])
sat("S29", "a non-finite element fails accuracy whatever the bound", ABS(1.0), outcome(),
    stream("f64", [2], f64(1.0, float("inf")), B("abs", norm="max", gran="element", mtype="f64", eps=[1e-9, "inf"])), False, ["accuracy"])
sat("S30", "backward requirement met by a backward bound on a linalg.solve output",
    req(accuracy={"mode": "abs", "sense": "backward", "norm": "max", "gran": "tensor", "eps": 1e-12}), outcome(),
    stream("f64", [2], f64(1, -1), B("abs", sense="backward", norm="max", gran="tensor", mtype="f64", eps=[1e-14, 2e-14]),
           op="linalg.solve"), True, [])
sat("S31", "forward requirement is not met by a backward bound (needs a condition bound)", ABS(1.0), outcome(),
    stream("f64", [2], f64(1, -1), B("abs", sense="backward", norm="max", gran="tensor", mtype="f64", eps=[1e-14, 2e-14]),
           op="linalg.solve"), False, ["accuracy"])
r = req(accuracy="any", reliability=1.0)
sat("S32", "reliability 1 with accuracy any is vacuous", r, outcome(), None, True, [])
r = ABS(1e-6); r["reliability"] = 1.0
sat("S33", "reliability 1 with deterministic bound and zero fault probability", r, outcome(),
    stream("f64", [], f64(1.0), B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-9])), True, [])
sat("S34", "reliability 1 is not met with a non-zero fault probability", r,
    outcome(delta_fault={"hi": 1e-30, "derivation": "certified"}),
    stream("f64", [], f64(1.0), B("abs", norm="max", gran="tensor", mtype="f64", eps=[1e-9])), False, ["reliability"])
sat("S35", "block bound (2x2, l1) to element requirement: each element gets its block's bound",
    ABS(1e-8, gran="element"), outcome(),
    stream("f64", [3, 3], f64(*range(9)), B("abs", norm="l1", gran="block", block=[2, 2], mtype="f64", eps=[1e-8, 1e-9, 1e-9, 1e-9])), True, [])

out = {"contract": "eca.req", "revision": "1.0.0-draft.1",
       "generated_by": "architecture/contracts/requirement/ref/gen_vectors.py",
       "comparison": "document: compare ok and error code. satisfaction: compare met and the ordered unmet list. "
                     "'stream' is a hex eca.xf file stream whose last VALUE is the committed result (null when absent).",
       "vectors": VECTORS}
json.dump(out, sys.stdout, indent=1, allow_nan=False)
sys.stdout.write("\n")
