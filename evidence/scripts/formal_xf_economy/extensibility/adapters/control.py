"""Adapter: a POSITIVE CONTROL for the harness. Not a candidate, not compact, not proposed for anything.

Purpose: to show that P1-P9 can be satisfied together (so a FAIL elsewhere is not an artefact of contradictory
properties), and to be the base that the mutants (mutants.py) break one property at a time (so a PASS is not vacuous).

Wire form: b"XCTL\\x01", then units, each uvarint(length) + canonical JSON {"v": value, "x": [extensions]}.
  - Each unit is one value. Each extension is {"id", "crit", ...}: an unknown critical one refuses its unit (only it);
    an unknown non-critical one is kept verbatim and forwarded (key "x_ext" on the delivered value).
  - Must-understand field values (etype, bound kind) are checked against the reader's known set: unknown refuses.
  - G2 "magx": the bound's magnitudes are replaced by a rule, either "pow2" (eps_k = 2^c |x_k| exactly) or "desc", a
    program over the exact value |x_k| (ops mul2, add2, muli, max2; at most 8 ops), rounded up into binary64. A reader
    of G2 or later has this descriptor interpreter (P9).
  - G3 "seedx": seed = start + index * stride (w bytes, big-endian, mod 2^(8w)), self-contained per value.
  - G6 "crit": the must-understand extension (x_crit).
  - The choice between writing magnitudes plainly and writing "magx" is a writer freedom: there is no canonical
    choice between modes. That is how this control satisfies P5, and it is a covert channel (one bit per value).
  - Identity: SHA-256 over the canonical JSON of the fully expanded value. It never depends on the encoding.
  - Capabilities: advertise(gen) lists capability names; handshake() binds both lists with HMAC-SHA256 under the
    endpoints' key (a STAND-IN for a D-formal-33 profile, not an admitted one).
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import math
import os
import struct
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import api  # noqa: E402
import model  # noqa: E402
from model import xf  # noqa: E402

MAGIC = b"XCTL\x01"
BASE_ETYPES = {v[0] for k, v in xf.ETYPES.items() if k != model.NEW_ETYPE_CODE}
BASE_KINDS = [k for k in xf.KINDS if k != model.NEW_KIND]
CAPS = {1: ["core"], 2: ["magx.pow2", "magx.desc"], 3: ["seedx"], 4: ["column"], 5: ["ign"], 6: ["crit"],
        7: ["etype." + model.NEW_ETYPE], 8: ["kind." + model.NEW_KIND]}
DESC_OPS = {"mul2", "add2", "muli", "max2"}
FUTURE = {0: ("desc", [["mul2", -50], ["add2", -60]]), 1: ("desc", [["muli", 3], ["mul2", -53]]),
          2: ("desc", [["mul2", -52], ["max2", -33]]), 3: ("blockmax", {"b": 4, "c": -52}),
          4: ("desc", [["sqrt"], ["mul2", -30]])}


def caps(gen):
    return sorted(c for g in range(1, gen + 1) for c in CAPS[g])


def gen_for_caps(cs, upto):
    cs = set(cs)
    g = 1
    while g < upto and set(caps(g + 1)) <= cs:
        g += 1
    return g


def _uv(n):
    return xf.enc_uv(n)


def jdump(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), allow_nan=True).encode()


def _j(x):
    if isinstance(x, (bytes, bytearray)):
        return {"$b": bytes(x).hex()}
    if isinstance(x, dict):
        return {k: _j(y) for k, y in x.items()}
    if isinstance(x, list):
        return [_j(y) for y in x]
    return x


def _p(x):
    if isinstance(x, dict):
        if set(x) == {"$b"}:
            return bytes.fromhex(x["$b"])
        return {k: _p(y) for k, y in x.items()}
    if isinstance(x, list):
        return [_p(y) for y in x]
    return x


def frame(units):
    return MAGIC + b"".join(_uv(len(u)) + u for u in units)


def unframe(b):
    if b[:len(MAGIC)] != MAGIC:
        raise ValueError("magic")
    pos, out = len(MAGIC), []
    while pos < len(b):
        n, pos = xf.dec_uv(b, pos, len(b))
        if pos + n > len(b):
            raise ValueError("truncated unit")
        out.append(bytes(b[pos:pos + n]))
        pos += n
    return out


def _f64s(data):
    return list(struct.unpack(f"<{len(data) // 8}d", data))


def _ru(q):
    """Least binary64 >= q >= 0 (the control's own rounding; it uses the same method as model._ru, so the control's
    exactness on the P9 catalog is not independent evidence about anything but this control)."""
    if q == 0:
        return 0.0
    try:
        f = q.numerator / q.denominator
    except OverflowError:
        return math.inf
    if not math.isinf(f) and Fraction(f) < q:
        f = math.nextafter(f, math.inf)
    return f


class Refuse(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


class Control(api.Adapter):
    name = "control"
    description = "POSITIVE CONTROL: per-value self-describing units, authenticated capability list, descriptor modes"
    writer_policies = ("default",)
    session_policies = ("default",)
    has_descriptor_interpreter = True
    notes = {"P5": "mode choice is a writer freedom (covert channel of about 1 bit per value)",
             "P7": "HMAC handshake is a stand-in for a D-formal-33 profile",
             "P9": "interpreter ops: mul2, add2, muli, max2 (FR1-FR3 within; FR4, FR5 outside)"}

    # ------------------------------------------------------------------ writer --
    def _pow2(self, v):
        b, r = v["bound"], v["repr"]
        if b.get("kind") not in ("abs", "rel") or b.get("mtype") != "f64" or r.get("etype") != "f64" or \
                b.get("gran") != "element" or b.get("unknown") or b.get("notes"):
            return None
        xs, eps = _f64s(bytes(v["data"])), b.get("eps") or []
        if not xs or len(xs) != len(eps) or not all(math.isfinite(x) and x != 0 for x in xs):
            return None
        if not all(isinstance(e, float) and e > 0 and math.isfinite(e) for e in eps):
            return None
        c = math.frexp(eps[0])[1] - math.frexp(abs(xs[0]))[1]
        if all(struct.pack("<d", math.ldexp(abs(x), c)) == struct.pack("<d", e) for x, e in zip(xs, eps)):
            return c
        return None

    def _units(self, values, gen, future=None):
        units = []
        seeds = [bytes.fromhex(v["prov"]["seed"]) if "seed" in v.get("prov", {}) else None for v in values]
        stride = [None] * len(values)
        if gen >= 3:   # runs of >= 2 consecutive same-width seeds with one stride >= 2
            i = 0
            while i < len(values):
                j = i
                if seeds[i] is not None and 1 <= len(seeds[i]) <= 32:
                    w, M = len(seeds[i]), 1 << (8 * len(seeds[i]))
                    if i + 1 < len(values) and seeds[i + 1] is not None and len(seeds[i + 1]) == w:
                        st = (int.from_bytes(seeds[i + 1], "big") - int.from_bytes(seeds[i], "big")) % M
                        if st >= 2:
                            j = i + 1
                            while j + 1 < len(values) and seeds[j + 1] is not None and len(seeds[j + 1]) == w and \
                                    int.from_bytes(seeds[j + 1], "big") == (int.from_bytes(seeds[j], "big") + st) % M:
                                j += 1
                            for k in range(i, j + 1):
                                stride[k] = (w, seeds[i].hex(), st, k - i)
                i = j + 1
        for i, v in enumerate(values):
            v = copy.deepcopy(v)
            ext = list(v.pop("x_ext", []))
            if "x_crit" in v:
                assert gen >= 6
                ext.append({"id": "crit", "crit": True, "body": v.pop("x_crit")})
            if v["repr"]["etype"] == model.NEW_ETYPE:
                assert gen >= 7
            if v["bound"]["kind"] == model.NEW_KIND:
                assert gen >= 8
            if future is not None:
                mode, arg = FUTURE[future]
                e = {"id": "magx", "crit": True, "mode": mode}
                e.update({"prog": arg} if mode == "desc" else arg)
                ext.append(e)
                v["bound"] = dict(v["bound"], eps=None)
            elif gen >= 2:
                c = self._pow2(v)
                if c is not None:
                    ext.append({"id": "magx", "crit": True, "mode": "pow2", "c": c})
                    v["bound"] = dict(v["bound"], eps=None)
            if stride[i] is not None:
                w, s0, st, k = stride[i]
                ext.append({"id": "seedx", "crit": True, "w": w, "start": s0, "stride": st, "index": k})
                v["prov"] = {kk: x for kk, x in v["prov"].items() if kk != "seed"}
            units.append(jdump({"v": _j(v), "x": ext}))
        return units

    def encode(self, values, gen, policy="default"):
        return frame(self._units(values, gen))

    # ------------------------------------------------------------------ reader --
    def knows(self, gen, ext):
        i = ext.get("id")
        if i == "magx":
            return gen >= 2 and ext.get("mode") in ("pow2", "desc")
        return {"seedx": 3, "crit": 6}.get(i, 99) <= gen

    def _desc(self, prog, xs):
        if not isinstance(prog, list) or len(prog) > 8:
            raise Refuse("E_DESCRIPTOR", "program length")
        for op in prog:
            if not isinstance(op, list) or not op or op[0] not in DESC_OPS:
                raise Refuse("E_DESCRIPTOR", f"op {op!r} is outside this interpreter")
            if len(op) != 2 or not isinstance(op[1], int) or isinstance(op[1], bool) or \
                    not (-1100 <= op[1] <= 1100 if op[0] != "muli" else 1 <= op[1] <= 65536):
                raise Refuse("E_DESCRIPTOR", f"argument {op!r}")
        out = []
        for x in xs:
            if not math.isfinite(x):
                raise Refuse("E_DESCRIPTOR", "non-finite element")
            q = abs(Fraction(x))
            for o, a in prog:
                if o == "mul2":
                    q = q * Fraction(2) ** a
                elif o == "add2":
                    q = q + Fraction(2) ** a
                elif o == "muli":
                    q = q * a
                else:
                    q = max(q, Fraction(2) ** a)
            out.append(_ru(q))
        return out

    def apply(self, v, ext, gen):
        i = ext["id"]
        if i == "magx":
            xs = _f64s(bytes(v["data"]))
            if ext["mode"] == "pow2":
                v["bound"]["eps"] = [math.ldexp(abs(x), int(ext["c"])) for x in xs]
            else:
                v["bound"]["eps"] = self._desc(ext.get("prog"), xs)
        elif i == "seedx":
            w, M = int(ext["w"]), 1 << (8 * int(ext["w"]))
            v["prov"]["seed"] = ((int(ext["start"], 16) + int(ext["index"]) * int(ext["stride"])) % M).to_bytes(w, "big").hex()
        elif i == "crit":
            v["x_crit"] = ext["body"]

    def validate(self, v, gen):
        et = v["repr"].get("etype")
        if et not in BASE_ETYPES and not (gen >= 7 and et == model.NEW_ETYPE):
            raise Refuse("E_DOMAIN", f"etype {et}")
        k = v["bound"].get("kind")
        if k not in BASE_KINDS and not (gen >= 8 and k == model.NEW_KIND):
            raise Refuse("E_DOMAIN", f"kind {k}")
        if v["bound"].get("eps", 0) is None:
            raise Refuse("E_MISSING", "magnitudes")

    def read_unit(self, u, gen):
        try:
            o = json.loads(u)
            v, exts = _p(o["v"]), o["x"]
        except (ValueError, KeyError, TypeError) as e:
            raise Refuse("E_FORMAT", str(e)) from None
        kept = []
        for e in exts:
            if not isinstance(e, dict) or "id" not in e:
                raise Refuse("E_FORMAT", "extension")
            if self.knows(gen, e):
                self.apply(v, e, gen)
            elif e.get("crit", True):
                raise Refuse("E_UNKNOWN_CRITICAL", str(e.get("id")))
            else:
                kept.append(e)
        if kept:
            v["x_ext"] = kept
        self.validate(v, gen)
        return v

    def ident(self, v, u):
        return hashlib.sha256(jdump(_j(v))).digest()

    def decode(self, stream, gen):
        out = api.Outcome()
        try:
            units = unframe(stream)
        except (ValueError, xf.XFError) as e:
            out.stream_error = f"E_FRAME {e}"
            return out
        for u in units:
            try:
                v = self.read_unit(u, gen)
                out.items.append(api.Item("value", value=v, ident=self.ident(v, u)))
            except Refuse as e:
                out.items.append(api.Item("refused", count=1, code=e.code, detail=e.detail))
            except Exception as e:  # noqa: BLE001
                out.items.append(api.Item("refused", count=1, code="CRASH", detail=f"{type(e).__name__}: {e}"))
        return out

    def identity_of(self, v):
        return hashlib.sha256(jdump(_j(v))).digest()

    # ------------------------------------------------------------------ relays --
    def keep_on_relay(self, v, gen):
        return v

    def relay(self, stream, gen, op, pred=None):
        if op == "forward":
            return stream
        out, run = [], []

        def flush():
            out.extend(self._units(run, gen))
            run.clear()

        for u in unframe(stream):
            try:
                v = self.read_unit(u, gen)
            except Refuse:
                flush()
                out.append(u)                       # opaque, in place
                continue
            if op == "subset" and not pred(v):
                continue
            run.append(self.keep_on_relay(v, gen))
        flush()
        return frame(out)

    def units(self, stream):
        return unframe(stream)

    # ------------------------------------------------------------------ sessions --
    def advertise(self, gen):
        return jdump({"caps": caps(gen)})

    def session_encode(self, values, gen, peer_advert, policy="default"):
        return self.encode(values, gen_for_caps(json.loads(peer_advert)["caps"], gen))

    def handshake(self, gen_i, gen_r, key, mitm=None):
        a_i, a_r = self.advertise(gen_i), self.advertise(gen_r)
        a_i_at_r = mitm("i->r", a_i) if mitm else a_i
        a_r_at_i = mitm("r->i", a_r) if mitm else a_r
        t_i = hashlib.sha256(_uv(len(a_i)) + a_i + a_r_at_i).digest()        # initiator's view of the transcript
        t_r = hashlib.sha256(_uv(len(a_i_at_r)) + a_i_at_r + a_r).digest()   # responder's view
        tag_r = hmac.new(key, b"R" + t_r, "sha256").digest()
        tag_i = hmac.new(key, b"I" + t_i, "sha256").digest()
        ok_i = hmac.compare_digest(tag_r, hmac.new(key, b"R" + t_i, "sha256").digest())
        ok_r = hmac.compare_digest(tag_i, hmac.new(key, b"I" + t_r, "sha256").digest())
        try:
            seen = json.loads(a_r_at_i)["caps"]
        except (ValueError, KeyError, TypeError):
            seen = []
        return {"agreed": sorted(set(caps(gen_i)) & set(seen)), "detected": not (ok_i and ok_r)}

    # ------------------------------------------------------------------ P9 --
    def encode_future(self, values, rep):
        return frame(self._units(values, model.NEWEST, future=list(model.FUTURE_REPS).index(rep)))

    def p9_claims(self, rep):
        return FUTURE[list(model.FUTURE_REPS).index(rep)][0] == "desc" and \
            all(op[0] in DESC_OPS for op in FUTURE[list(model.FUTURE_REPS).index(rep)][1])


ADAPTER = Control()
