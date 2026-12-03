"""The rich (expanded) form of a value, which every candidate encoding must preserve.

A RichValue is a plain dict. These keys are required (unchanged since the first harness):

  {"repr":  {"etype": str, "dims": [int], "affine": {...}?},
   "bound": eca.xf diagnostic BOUND object (kind, sense, derivation, norm, gran, block?, mtype, eps|mu+sigma, delta?, scope?, family?, corr?, evidence?),
   "prov":  {"origin": str, "producer": hex32, "op": str, "inputs": [hex64]?, "seed": hex?, "verified": {...}?},
   "data":  bytes}

Strict form (2026-11-30). Everything else a draft.2 inline VALUE can carry is optional and,
when present, part of the value:

  value          "notes": [NOTE], "unknown": [REC], "digest": DIGEST
  repr, affine   "notes", "unknown"
  bound          "notes", "unknown"; "evidence" entries are str or REC (a skipped EVIDENCE record)
  prov           "notes", "unknown"; "inputs": [] is an INPUTS record with no digests (lineage
                 known, no inputs), which is NOT the same as no "inputs" (unverifiable lineage,
                 SPEC 6.5); "inputs_children": {"notes", "unknown"} holds the children of INPUTS
                 (the rich form keeps "inputs" a plain list of digests)
  prov.verified  "notes", "unknown"
  DIGEST         True | "auto" | hex64 | {"hex": hex64 | "auto", "notes"?, "unknown"?}: the value
                 carries a DIGEST record; True and "auto" stand for the digest of its REPR + DATA.
                 The harness checks only that the record survives. An unkeyed digest detects
                 accidental corruption, or lets a party that already holds an authenticated copy of
                 it check the content; anyone who can rewrite the value can recompute it. It is
                 not authentication (D-formal-33).
  NOTE           str (a decoded NOTE) or REC (a skipped record of the NOTE type: another
                 version, or not UTF-8)
  REC            {"t": int, "v": int, "body": hex}: a skipped safe-to-ignore record, kept byte
                 for byte (SPEC Appendix A, Rule 5.2)

Two encodings are equivalent iff decoding both yields equal lists of RichValues under
normalize(): same order, same fields, every child record. This is the 'no loss of richness'
criterion of the economy investigation: whatever a candidate shares, defaults or computes,
every value must expand to exactly its full inline VALUE.

normalize() canonicalizes only where the wire itself cannot tell two forms apart:
  1. Every floating field (magnitudes, delta, AFFINE scales) compares by its binary64 bit
     pattern, so -0.0 differs from +0.0. "inf" is the diagnostic spelling of +inf.
  2. An empty child list ("notes", "unknown", "evidence") is the same as an absent one: no
     child records have no encoding (Appendix A key presence). "eps": [] and "inputs": [] are
     not child lists and stay distinct from absence.
  3. "unknown" lists compare in wire order, which the encoder's canonical child order fixes
     (stable sort by type number). "notes" and "evidence" keep their list order (Rule 3.7).
  4. Integers in decimal-string form (above 2^53) equal their int value.
  5. A DIGEST given as True or "auto" resolves to the value's computed digest; a "digest" of
     None or False means no DIGEST.
Any key the harness does not know is compared verbatim, so a decoder that invents fields fails.

Not part of a value, so not compared: children of REPR_REF and PROV_REF (they belong to the
reference, not the referent), DEFS and top-level records that are not values.
"""
from __future__ import annotations

import copy
import hashlib
import math
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "architecture", "contracts", "exchange-format", "ref"))
import xf  # noqa: E402

CHILD_LISTS = ("notes", "unknown")
_ABSENT = "<absent>"


# ------------------------------------------------------------------ canonical pieces --

def _bits(x) -> str:
    """binary64 bit pattern of a floating field ("inf" is +inf)."""
    if isinstance(x, str):
        x = math.inf if x == "inf" else float(x)
    return struct.pack("<d", float(x)).hex()


def _plain(x):
    """Verbatim comparable form of anything the harness does not interpret: floats by bits."""
    if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
        return x
    if isinstance(x, float):
        return "f64:" + _bits(x)
    if isinstance(x, (bytes, bytearray, memoryview)):
        return "bytes:" + bytes(x).hex()
    if isinstance(x, (list, tuple)):
        return [_plain(y) for y in x]
    if isinstance(x, dict):
        return {str(k): _plain(y) for k, y in x.items()}
    return repr(x)


def _int(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return _plain(x)


def _rec(r):
    """A skipped record {t, v, body}; anything else is kept verbatim (and will not match)."""
    if isinstance(r, dict) and set(r) == {"t", "v", "body"}:
        try:
            return {"t": int(r["t"]), "v": int(r["v"]), "body": str(r["body"])}
        except (TypeError, ValueError):
            pass
    return _plain(r)


def _listed(xs):
    """NOTE or EVIDENCE list: decoded texts and skipped records, in wire order."""
    return [x if isinstance(x, str) else _rec(x) for x in xs]


def _unknown(xs):
    rs = [_rec(x) for x in xs]
    return sorted(rs, key=lambda r: r["t"] if isinstance(r, dict) and isinstance(r.get("t"), int) else -1)


def _put_children(src: dict, out: dict):
    if src.get("notes"):
        out["notes"] = _listed(src["notes"])
    if src.get("unknown"):
        out["unknown"] = _unknown(src["unknown"])


def _norm_affine(a):
    if not isinstance(a, dict):
        return _plain(a)
    out = {}
    for k, x in a.items():
        if k in CHILD_LISTS:
            continue
        if k == "block":
            out[k] = [_int(d) for d in x]
        elif k == "scales":
            out[k] = [_bits(s) for s in x]
        else:
            out[k] = _plain(x)
    _put_children(a, out)
    return out


def _norm_repr(r):
    if not isinstance(r, dict):
        return _plain(r)
    out = {}
    for k, x in r.items():
        if k == "t" or k in CHILD_LISTS:
            continue
        if k == "dims":
            out[k] = [_int(d) for d in x]
        elif k == "affine":
            out[k] = _norm_affine(x)
        else:
            out[k] = _plain(x)
    _put_children(r, out)
    return out


def _norm_bound(b):
    if not isinstance(b, dict):
        return _plain(b)
    out = {}
    for k, x in b.items():
        if k in CHILD_LISTS:
            continue
        if k in ("eps", "mu", "sigma"):
            out[k] = [_bits(m) for m in x]
        elif k == "delta":
            out[k] = _bits(x)
        elif k == "block":
            out[k] = [_int(d) for d in x]
        elif k == "evidence":
            if x:
                out[k] = _listed(x)
        else:
            out[k] = _plain(x)
    _put_children(b, out)
    return out


def _norm_verified(v):
    if not isinstance(v, dict):
        return _plain(v)
    out = {k: _plain(x) for k, x in v.items() if k not in CHILD_LISTS}
    _put_children(v, out)
    return out


def _norm_prov(p):
    if not isinstance(p, dict):
        return _plain(p)
    out = {}
    ich = p.get("inputs_children") or {}
    for k, x in p.items():
        if k in ("t", "inputs_children") or k in CHILD_LISTS:
            continue
        if k == "inputs":
            if isinstance(x, dict):  # the diagnostic form {"digests": [...], "notes"?, "unknown"?}
                d = {kk: _plain(xx) for kk, xx in x.items() if kk not in CHILD_LISTS}
                src = {c: list(x.get(c) or []) + list(ich.get(c) or []) for c in CHILD_LISTS} if isinstance(ich, dict) else x
            elif isinstance(x, (list, tuple)):
                d = {"digests": [_plain(h) for h in x]}
                src = ich if isinstance(ich, dict) else {}
            else:
                out[k] = _plain(x)
                continue
            if isinstance(ich, dict):  # a key other than notes/unknown is compared verbatim, never ignored
                d.update({"inputs_children." + str(kk): _plain(xx) for kk, xx in ich.items() if kk not in CHILD_LISTS})
            _put_children(src, d)
            out[k] = d
        elif k == "verified":
            out[k] = _norm_verified(x)
        else:
            out[k] = _plain(x)
    if not isinstance(ich, dict):  # malformed: kept verbatim, so it cannot match a well-formed value
        out["inputs_children"] = _plain(ich)
    elif "inputs" not in p and any(ich.get(c) for c in CHILD_LISTS):  # children of an INPUTS that does not exist
        out["inputs_children"] = _plain(ich)
    _put_children(p, out)
    return out


def _norm_digest(d, v):
    ch = {}
    if d is True or d == "auto":
        hx = "auto"
    elif isinstance(d, str):
        hx = d
    elif isinstance(d, dict):
        hx = d.get("hex", "auto")
        ch = d
        extra = {k: _plain(x) for k, x in d.items() if k not in ("hex", "alg") + CHILD_LISTS}
        if d.get("alg", "sha256") != "sha256":
            extra["alg"] = _plain(d["alg"])
    else:
        return _plain(d)
    if hx == "auto":
        try:
            hx = digest(v)
        except Exception as ex:  # noqa: BLE001  (a value whose REPR cannot be encoded)
            hx = f"uncomputable: {ex!r}"
    out = {"hex": hx}
    if isinstance(d, dict):
        out.update(extra)
    _put_children(ch, out)
    return out


def normalize(v: dict) -> dict:
    """Canonical comparable form of a RichValue (see the module docstring)."""
    if not isinstance(v, dict):
        return {"<not a dict>": _plain(v)}
    out = {}
    for k, x in v.items():
        if k in CHILD_LISTS:
            continue
        if k == "repr":
            out[k] = _norm_repr(x)
        elif k == "bound":
            out[k] = _norm_bound(x)
        elif k == "prov":
            out[k] = _norm_prov(x)
        elif k == "data":
            try:
                out[k] = bytes(x).hex()
            except TypeError:
                out[k] = _plain(x)
        elif k == "digest":
            if x is None or x is False:
                continue
            out[k] = _norm_digest(x, v)
        else:
            out[k] = _plain(x)
    _put_children(v, out)
    return out


# ------------------------------------------------------------------------ comparison --

def _short(x, n=160):
    s = _ABSENT if x is _ABSENT else repr(x)
    return s if len(s) <= n else s[:n] + "..."


def _diffs(x, y, path, out, limit):
    """Every leaf where x and y differ, as (path, x, y); stops after `limit` entries."""
    if len(out) >= limit or x == y:
        return
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y), key=str):
            p = f"{path}.{k}" if path else str(k)
            if k not in x:
                out.append((p, _ABSENT, y[k]))
            elif k not in y:
                out.append((p, x[k], _ABSENT))
            else:
                _diffs(x[k], y[k], p, out, limit)
            if len(out) >= limit:
                return
        return
    if isinstance(x, list) and isinstance(y, list):
        for i in range(max(len(x), len(y))):
            p = f"{path}[{i}]"
            if i >= len(x):
                out.append((p, _ABSENT, y[i]))
            elif i >= len(y):
                out.append((p, x[i], _ABSENT))
            else:
                _diffs(x[i], y[i], p, out, limit)
            if len(out) >= limit:
                return
        return
    out.append((path, x, y))


def general_path(p: str) -> str:
    """'prov.notes[3]' -> 'prov.notes': the field, whatever the position."""
    return re.sub(r"\[\d+\]", "", p)


def differences(a: list, b: list, limit_values=None, limit_paths=50):
    """Compare two RichValue lists value by value.
    Returns (count_mismatch, [(i, [(path, x, y), ...]), ...]) for up to limit_values differing values."""
    if len(a) != len(b):
        return (len(a), len(b)), []
    out = []
    for i, (x, y) in enumerate(zip(a, b)):
        nx, ny = normalize(x), normalize(y)
        if nx != ny:
            d = []
            _diffs(nx, ny, "", d, limit_paths)
            out.append((i, d))
            if limit_values is not None and len(out) >= limit_values:
                break
    return None, out


def same(a: list, b: list) -> tuple[bool, str]:
    cnt, diffs = differences(a, b, limit_values=1, limit_paths=1)
    if cnt is not None:
        return False, f"count {cnt[0]} != {cnt[1]}"
    if not diffs:
        return True, "ok"
    i, d = diffs[0]
    p, x, y = d[0] if d else ("?", "?", "?")
    return False, f"value {i}: {p or '<value>'}: {_short(x)} vs {_short(y)}"


def summarize(a: list, b: list, limit_values=None):
    """For a report: how many values differ, and which fields (positions folded) differ anywhere."""
    cnt, diffs = differences(a, b, limit_values=limit_values, limit_paths=50)
    if cnt is not None:
        return {"count_mismatch": list(cnt)}
    paths = {}
    for i, d in diffs:
        for p, _, _ in d:
            g = general_path(p) or "<value>"
            paths[g] = paths.get(g, 0) + 1
    return {"values_differing": len(diffs), "first": diffs[0][0] if diffs else None, "paths": paths}


# ---------------------------------------------------------------------------- digests --

def digest(v: dict) -> str:
    """eca.xf DIGEST of a value: SHA-256 over canonical REPR (critical-only) + DATA record."""
    rep = {"t": "REPR", **{k: v["repr"][k] for k in v["repr"] if k != "t"}}
    return hashlib.sha256(xf.canonical_repr_bytes(rep) + xf.enc_record(xf.T["DATA"], 1, bytes(v["data"]))).hexdigest()


def payload_bytes(values: list) -> int:
    return sum(len(v["data"]) for v in values)


# ------------------------------------------------------------- to and from draft.2 VALUE --

def _copy_children(src: dict, dst: dict):
    for c in CHILD_LISTS:
        if src.get(c):
            dst[c] = copy.deepcopy(list(src[c]))


def to_xf_value(v: dict) -> dict:
    """RichValue -> eca.xf diagnostic VALUE (inline form), every child record included."""
    pv = v["prov"]
    prov = {"t": "PROV", **{k: pv[k] for k in ("origin", "producer", "op")}}
    if "inputs" in pv:  # an explicit empty list is an INPUTS record with n = 0
        x = pv["inputs"]
        inp = {"digests": list(x["digests"] if isinstance(x, dict) else x)}
        if isinstance(x, dict):
            _copy_children(x, inp)
        for c in CHILD_LISTS:
            extra = (pv.get("inputs_children") or {}).get(c)
            if extra:
                inp[c] = inp.get(c, []) + copy.deepcopy(list(extra))
        prov["inputs"] = inp
    if "seed" in pv:
        prov["seed"] = pv["seed"]
    if "verified" in pv:
        prov["verified"] = copy.deepcopy(pv["verified"])
    _copy_children(pv, prov)
    out = {"t": "VALUE", "repr": {"t": "REPR", **copy.deepcopy(v["repr"])}, "bound": copy.deepcopy(v["bound"]), "prov": prov,
           "data": bytes(v["data"]).hex()}
    d = v.get("digest")
    if d is not None and d is not False:
        dg = {"alg": "sha256", "hex": "auto"}
        if isinstance(d, str) and d != "auto":
            dg["hex"] = d
        elif isinstance(d, dict):
            dg["hex"] = d.get("hex", "auto")
            _copy_children(d, dg)
        if dg["hex"] == "auto":
            dg["hex"] = digest(v)
        out["digest"] = dg
    _copy_children(v, out)
    return out


def from_xf_value(m: dict, reprs: list, provs: list) -> dict:
    """eca.xf diagnostic VALUE (references resolved against DEFS) -> RichValue, every child record included."""
    rep = m["repr"] if "repr" in m else reprs[int(m["repr_ref"]["index"])]
    prov = m["prov"] if "prov" in m else provs[int(m["prov_ref"]["index"])]
    p = {k: prov[k] for k in ("origin", "producer", "op")}
    if "inputs" in prov:
        p["inputs"] = list(prov["inputs"]["digests"])
        ich = {}
        _copy_children(prov["inputs"], ich)
        if ich:
            p["inputs_children"] = ich
    if "seed" in prov:
        p["seed"] = prov["seed"]
    if "verified" in prov:
        p["verified"] = copy.deepcopy(prov["verified"])
    _copy_children(prov, p)
    r = {k: copy.deepcopy(rep[k]) for k in rep if k != "t"}
    b = copy.deepcopy(m["bound"])
    out = {"repr": r, "bound": b, "prov": p, "data": bytes.fromhex(m["data"])}
    if "digest" in m:
        dg = {"hex": m["digest"]["hex"]}
        _copy_children(m["digest"], dg)
        out["digest"] = dg
    _copy_children(m, out)
    return out


# ------------------------------------------------------------------------- self-test --

def _selftest():
    """Show that same() sees every feature of the strict form: each mutation below must be
    reported as a difference, each canonical variant must not, and the draft.2 inline
    round trip must keep all of it."""
    import baselines as B
    import workloads as W
    vals = W.W9(60)
    fails = []

    def expect(name, mutate, equal):
        m = copy.deepcopy(vals)
        hit = mutate(m)
        if hit is False:
            fails.append(f"{name}: workload has no such feature")
            return
        ok, why = same(vals, m)
        if ok != equal:
            fails.append(f"{name}: same() = {ok} ({why})")
        else:
            print(f"   ok   {name}: {'equal' if equal else why}")

    def first(m, pred):
        for v in m:
            if pred(v):
                return v
        return None

    def drop(path_fn, key):
        def f(m):
            for v in m:
                d = path_fn(v)
                if isinstance(d, dict) and d.get(key):
                    del d[key]
                    return True
            return False
        return f

    def flip_scale(m):
        v = first(m, lambda v: any(struct.pack("<d", s) == struct.pack("<d", -0.0) for s in v["repr"].get("affine", {}).get("scales", [])))
        if not v:
            return False
        sc = v["repr"]["affine"]["scales"]
        sc[[struct.pack("<d", s) for s in sc].index(struct.pack("<d", -0.0))] = 0.0
        return True

    def empty_inputs_to_absent(m):
        v = first(m, lambda v: v["prov"].get("inputs") == [])
        if not v:
            return False
        del v["prov"]["inputs"]
        v["prov"].pop("inputs_children", None)
        return True

    def drop_skipped_evidence(m):
        v = first(m, lambda v: any(isinstance(e, dict) for e in v["bound"].get("evidence", [])))
        if not v:
            return False
        v["bound"]["evidence"] = [e for e in v["bound"]["evidence"] if not isinstance(e, dict)]
        return True

    def zero_mag_sign(m):
        v = first(m, lambda v: 0.0 in [x for x in v["bound"].get("eps", []) if x != "inf"])
        if not v:
            return False
        e = v["bound"]["eps"]
        e[e.index(0.0)] = -0.0
        return True

    def reorder_notes(m):
        v = first(m, lambda v: len(set(map(str, v.get("notes", [])))) >= 2)
        if not v:
            return False
        v["notes"] = v["notes"][::-1]
        return True

    def change_unknown_body(m):
        v = first(m, lambda v: v.get("unknown"))
        if not v:
            return False
        u = v["unknown"][0]
        u["body"] = (u["body"] + "00") if u["body"] else "00"
        return True

    def change_unknown_version(m):
        v = first(m, lambda v: v["bound"].get("unknown"))
        if not v:
            return False
        v["bound"]["unknown"][0]["v"] = int(v["bound"]["unknown"][0]["v"]) + 1
        return True

    def reorder_unknown_types(m):  # canonical: wire order is by type, so this is the same value
        v = first(m, lambda v: len({int(u["t"]) for u in v.get("unknown", [])}) >= 2 and
                  len({int(u["t"]) for u in v["unknown"]}) == len(v["unknown"]))
        if not v:
            return False
        v["unknown"] = v["unknown"][::-1]
        return True

    def empty_lists(m):  # canonical: no child records either way
        for v in m:
            for d in (v, v["repr"], v["bound"], v["prov"]):
                for c in CHILD_LISTS:
                    d.setdefault(c, [])
        return True

    def digest_spelling(m):  # canonical: True, "auto" and the computed hex are one DIGEST
        v = first(m, lambda v: isinstance(v.get("digest"), dict) and v["digest"].get("hex") == "auto")
        if not v:
            return False
        v["digest"]["hex"] = digest(v)
        return True

    def inf_spelling(m):
        v = first(m, lambda v: "inf" in v["bound"].get("eps", []))
        if not v:
            return False
        e = v["bound"]["eps"]
        e[e.index("inf")] = math.inf
        return True

    print("== semantics self-test on W9(60): mutations must differ, canonical variants must not")
    expect("value NOTE dropped", drop(lambda v: v, "notes"), False)
    expect("value unknown child dropped", drop(lambda v: v, "unknown"), False)
    expect("value DIGEST dropped", drop(lambda v: v, "digest"), False)
    expect("DIGEST NOTE dropped", drop(lambda v: v.get("digest") if isinstance(v.get("digest"), dict) else None, "notes"), False)
    expect("REPR NOTE dropped", drop(lambda v: v["repr"], "notes"), False)
    expect("REPR unknown child dropped", drop(lambda v: v["repr"], "unknown"), False)
    expect("AFFINE NOTE dropped", drop(lambda v: v["repr"].get("affine"), "notes"), False)
    expect("AFFINE unknown child dropped", drop(lambda v: v["repr"].get("affine"), "unknown"), False)
    expect("AFFINE scale -0.0 -> +0.0", flip_scale, False)
    expect("BOUND NOTE dropped", drop(lambda v: v["bound"], "notes"), False)
    expect("BOUND unknown child dropped", drop(lambda v: v["bound"], "unknown"), False)
    expect("skipped EVIDENCE record dropped", drop_skipped_evidence, False)
    expect("magnitude +0.0 -> -0.0", zero_mag_sign, False)
    expect("PROV NOTE dropped", drop(lambda v: v["prov"], "notes"), False)
    expect("PROV unknown child dropped", drop(lambda v: v["prov"], "unknown"), False)
    expect("INPUTS children dropped", drop(lambda v: v["prov"], "inputs_children"), False)
    expect("explicit empty INPUTS -> no INPUTS", empty_inputs_to_absent, False)
    expect("VERIFIED NOTE dropped", drop(lambda v: v["prov"].get("verified"), "notes"), False)
    expect("VERIFIED unknown child dropped", drop(lambda v: v["prov"].get("verified"), "unknown"), False)
    expect("NOTE order reversed", reorder_notes, False)
    expect("unknown body changed", change_unknown_body, False)
    expect("unknown version changed", change_unknown_version, False)
    expect("unknown children of different types listed in another order", reorder_unknown_types, True)
    expect("empty child lists added", empty_lists, True)
    expect("DIGEST 'auto' spelled as its hex", digest_spelling, True)
    expect("magnitude 'inf' spelled as float inf", inf_spelling, True)
    for enc in B.ALL:
        ok, why = same(vals, enc.decode(enc.encode(vals)))
        (print if ok else fails.append)(f"   {'ok  ' if ok else 'FAIL'} {enc.NAME} round trip of W9(60): {why}")
    ok, why = B.validate(vals)
    (print if ok else fails.append)(f"   {'ok  ' if ok else 'FAIL'} W9(60) is valid draft.2: {why}")
    if fails:
        print("\n".join("   FAIL " + f for f in fails))
        sys.exit(1)
    print("   all checks passed")


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    _selftest()
