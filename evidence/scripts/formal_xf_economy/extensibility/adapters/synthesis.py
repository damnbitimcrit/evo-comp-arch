"""Adapter: the economy synthesis candidate (candidates/synthesis/codec.py; DESIGN.md is its normative text).

The real codec does all reading and writing. Later generations are simulated by the rule DESIGN.md gives for each kind
of element, using only the codec's own extension points (module-level functions and tables), restored after each call:

  G1  GROUP v240 only (the ablation's "no POW2" version) is the baseline mode set: PLAIN, CONST, DICT, E8PACK; SEEDS
      forms 0-2.
  G2  MODE: POW2, i.e. GROUP v1 exactly as the codec implements it. Sec 4.4: a new mode is a new GROUP version.
  G3  SEEDS: a new SEEDS form 3, "stride counter" (w, start, stride >= 2; canonical order 2, 1, 3, 0), simulated as
      GROUP version 2 = v1 + form 3. Sec 4.4: a new SEEDS form is a new GROUP version.
  G4  COLUMN: a new safe-to-ignore, copy-safe GROUP child (type COLG_T) carrying one entry per member, plus the
      binding sec 9 makes a MUST for a column that contributes content ("its own integrity check binding that content
      to the root": here SHA-256 over a domain tag, the root and the entries). No GROUP version (sec 4.4: a new
      safe-to-ignore child type is not a new version). G4+ readers attribute entries to members; older readers retain
      the record at group level (codec.groups() "retained") and deliver members without it.
  G5  IGN: nothing to simulate: a value-level or template-level safe-to-ignore child is carried in VEXT or in the
      template byte for byte (sec 9), by every generation.
  G6  CRIT: a must-understand value-level child (model.CRIT_T) in VEXT. Older readers: E_UNKNOWN_CRITICAL for the
      whole group (sec 1). A G6 reader knows the type: the codec is made to retain it (xf.is_ignorable is extended to it
      for that reader only), and the adapter returns it as "x_crit".
  G7  ETYPE, G8 KIND: the reference registry gains the etype / bound kind (model.registry). Older readers: E_DOMAIN in
      the template, so the group is refused.

Writer policies (both conforming to DESIGN.md):
  default  codec.encode() as built: one partition by stream order (F1), the generation's newest GROUP version (F3),
           a G4+ attribute written as the compact GROUP-level column.
  iso      the encoder freedoms used for extensibility: runs of values with the same set of possibly-unknown elements
           go in separate groups (sec 6.1/sec 8 "SHOULD isolate"), each group is labelled with the OLDEST version whose
           CANON gives the same body (F3), and the G4 attribute is written in VEXT (sec 9's durable path, inline cost).

The codec's template cache is cleared whenever a simulated generation starts or ends: it is keyed by template bytes, not
by the reader's registry, so templates parsed by a newer simulated reader would otherwise be reused by an older one.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import api  # noqa: E402
import model  # noqa: E402
from model import xf, S  # noqa: E402

for _k in ("SYN_POW2", "SYN_READ"):
    os.environ.pop(_k, None)
_spec = importlib.util.spec_from_file_location("synthesis_codec_xh", os.path.join(model.ROOT, "candidates", "synthesis",
                                                                                  "codec.py"))
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)

enc_uv, dec_uv, enc_record, read_header, XFError = xf.enc_uv, xf.dec_uv, xf.enc_record, xf.read_header, xf.XFError

COLG_T = 4100 * 4 + 3          # 0x4013: the simulated G4 GROUP-level column (safe-to-ignore, copy-safe)
COLG_DOMAIN = b"eca.xf/COLG/1\x00"
SEEDS3_VERSIONS = {2}
V_G1, V_G2, V_G3 = 240, 1, 2   # oldest first
_GV = [None]                   # the GROUP version being written or read (for the simulated SEEDS form 3)


def versions(gen):
    return [V_G1] + ([V_G2] if gen >= 2 else []) + ([V_G3] if gen >= 3 else [])


def _clear_cache():
    C._TCACHE.clear()
    C._TCACHE_SIZE[0] = 0


def _seeds3(seeds):
    if len(seeds) < 2 or any(s is None for s in seeds):
        return None
    w = len(seeds[0])
    if not 1 <= w <= 32 or any(len(s) != w for s in seeds):
        return None
    M, s0 = 1 << (8 * w), int.from_bytes(seeds[0], "big")
    st = (int.from_bytes(seeds[1], "big") - s0) % M
    if st < 2 or any(int.from_bytes(s, "big") != (s0 + j * st) % M for j, s in enumerate(seeds)):
        return None
    return enc_uv(3) + enc_uv(w) + seeds[0] + enc_uv(st)


def _wrap(orig):
    def canon_w(mems, retained=(), root=None, gv=None):
        prev, _GV[0] = _GV[0], (C.writer_version() if gv is None else gv)
        try:
            return orig["canon"](mems, retained, root, gv)
        finally:
            _GV[0] = prev

    def parse_group_w(buf, bs, be, start, gv=1):
        prev, _GV[0] = _GV[0], gv
        try:
            return orig["parse_group"](buf, bs, be, start, gv)
        finally:
            _GV[0] = prev

    def seeds_body_w(seeds):
        b = orig["seeds_body"](seeds)
        if b is not None and _GV[0] in SEEDS3_VERSIONS and b[:1] == b"\x00":   # form 0 chosen: form 3 comes first
            b3 = _seeds3(seeds)
            if b3 is not None:
                return b3
        return b

    def derive_seeds_w(buf, cbs, cbe, n, cst):
        form, p = dec_uv(buf, cbs, cbe)
        if form != 3 or _GV[0] not in SEEDS3_VERSIONS:
            return orig["derive_seeds"](buf, cbs, cbe, n, cst)
        w, p = dec_uv(buf, p, cbe)
        if not 1 <= w <= 32:
            raise XFError("E_DOMAIN", "SEEDS width", cst)
        s0, p = xf.take(buf, p, cbe, w, "seed")
        st, p = dec_uv(buf, p, cbe)
        if p != cbe:
            raise XFError("E_LENGTH", "SEEDS trailing bytes", cst)
        M, v0 = 1 << (8 * w), int.from_bytes(s0, "big")
        return [((v0 + j * st) % M).to_bytes(w, "big") for j in range(n)]

    return {"canon": canon_w, "parse_group": parse_group_w, "seeds_body": seeds_body_w, "derive_seeds": derive_seeds_w}


@contextlib.contextmanager
def generation(gen):
    names = ("canon", "parse_group", "seeds_body", "derive_seeds", "writer_version")
    orig = {k: getattr(C, k) for k in names}
    orig_rv, orig_gvs, orig_ign = C.READ_VERSIONS, dict(C.GROUP_VERSIONS), xf.is_ignorable
    _clear_cache()
    try:
        vs = versions(gen)
        C.READ_VERSIONS = set(vs)
        C.writer_version = lambda: vs[-1]
        C.GROUP_VERSIONS[V_G3] = "all"                       # v2 = v1's POW2 admissibility + SEEDS form 3
        for k, f in _wrap(orig).items():
            setattr(C, k, f)
        if gen >= model.gen_of("CRIT"):
            xf.is_ignorable = lambda t, _o=orig_ign: _o(t) or t == model.CRIT_T
        with model.registry_for(gen):
            yield vs
    finally:
        for k, f in orig.items():
            setattr(C, k, f)
        C.READ_VERSIONS = orig_rv
        C.GROUP_VERSIONS.clear()
        C.GROUP_VERSIONS.update(orig_gvs)
        xf.is_ignorable = orig_ign
        _GV[0] = None
        _clear_cache()


def _records(b):
    out, pos = [], 0
    while pos < len(b):
        _, _, _, be, st = read_header(b, pos, len(b))
        out.append(bytes(b[st:be]))
        pos = be
    return out


def _has(v, t):
    def walk(x):
        if isinstance(x, dict):
            if any(isinstance(r, dict) and r.get("t") == t for r in x.get("unknown") or []):
                return True
            return any(walk(y) for y in x.values())
        if isinstance(x, list):
            return any(walk(y) for y in x)
        return False
    return walk(v)


def _strip(v, t):
    v = copy.deepcopy(v)
    body = None
    keep = []
    for r in v.get("unknown") or []:
        if isinstance(r, dict) and r.get("t") == t and body is None:
            body = bytes.fromhex(r["body"])
        else:
            keep.append(r)
    if keep:
        v["unknown"] = keep
    else:
        v.pop("unknown", None)
    return v, body


class Synthesis(api.Adapter):
    name = "synthesis"
    description = ("economy synthesis candidate, codec as built (DESIGN.md sec 4.4 GROUP versions); later generations "
                   "simulated by DESIGN.md's own rules")
    writer_policies = ("default", "iso")
    session_policies = ("newest", "conservative")
    notes = {
        "G3": "SEEDS form 3 is simulated as GROUP v2 (v1 + form 3), per sec 4.4",
        "G4": "the per-member column is simulated per sec 9 (safe-to-ignore GROUP child with a root binding)",
        "G6": "the G6 reader is the codec with the new type made retainable; the adapter maps it to x_crit",
        "P7": "the HELLO carries eca.xf version labels only: no GROUP version or mode list exists to advertise",
        "P9": "no descriptor interpreter: a future representation is a new GROUP version (sec 4.4), simulated as 900+k",
        "iso": "writer policy using the freedoms DESIGN.md allows (F1 isolation SHOULD, F3 oldest version, VEXT)",
    }

    # -------------------------------------------------------------------- writing --
    @staticmethod
    def _to_wire(v, gen):
        v = copy.deepcopy(v)
        if "x_crit" in v:
            assert gen >= model.gen_of("CRIT"), "x_crit needs a G6 writer"
            v.setdefault("unknown", []).append({"t": model.CRIT_T, "v": 1, "body": v.pop("x_crit")})
        return v

    @staticmethod
    def _codec_records(vals):
        return _records(C.encode(vals))[1:] if vals else []          # drop codec's HELLO; the stream gets one LABEL3 HELLO

    @staticmethod
    def _column_group(vals, extra_retained=()):
        stripped, bodies = zip(*[_strip(v, model.COL_T) for v in vals])
        stripped = list(stripped)
        staged = {}
        mems = [C.member_of(v, staged)[0] for v in stripped]
        root = C.group_root(mems)
        entries = b"".join(enc_uv(0) if b is None else enc_uv(len(b) + 1) + b for b in bodies)
        colg = enc_record(COLG_T, 1, enc_uv(len(vals)) + entries + hashlib.sha256(COLG_DOMAIN + root + entries).digest())
        return _records(C.encode_group(stripped, retained=[colg, *extra_retained], gv=C.writer_version()))[1]

    @staticmethod
    def _signature(v):
        b, r = v.get("bound", {}), v.get("repr", {})
        return (b.get("kind") in C.MAG_KINDS and r.get("etype") in C.FLOAT_ET and b.get("sense") == "forward",
                "seed" in v.get("prov", {}), _has(v, model.COL_T), _has(v, model.IGN_T), _has(v, model.CRIT_T),
                r.get("etype") == model.NEW_ETYPE, b.get("kind") == model.NEW_KIND)

    @staticmethod
    def _oldest_version(rec, vs):
        t, v, bs, be, _ = read_header(rec, 0, len(rec))
        if t != C.GROUP:
            return rec
        mems, info = C.parse_group(memoryview(rec), bs, be, 0, v)
        retained = []
        for h in info["retained"]:
            r = bytes.fromhex(h)
            retained.append((read_header(r, 0, len(r))[0], r))
        body = rec[bs:be]
        for older in vs:
            if older == v:
                break
            r2, _ = C.canon(mems, retained, None, older)
            _, _, b2s, b2e, _ = read_header(r2, 0, len(r2))
            if r2[b2s:b2e] == body:
                return r2
        return rec

    def _write(self, wire, gen, policy, vs):
        recs = []
        if policy == "iso":
            runs, cur, sig = [], [], None
            for v in wire:
                s = self._signature(v)
                if cur and s != sig:
                    runs.append(cur)
                    cur = []
                cur.append(v)
                sig = s
            if cur:
                runs.append(cur)
            for run in runs:
                recs += [self._oldest_version(r, vs) for r in self._codec_records(run)]
            return recs
        if gen < model.gen_of("COLUMN"):
            return self._codec_records(wire)
        seg, col = [], None
        for v in wire + [None]:
            c = v is not None and _has(v, model.COL_T)
            if v is None or (seg and c != col):
                if seg:
                    recs += [self._column_group(seg)] if col else self._codec_records(seg)
                seg = []
            if v is not None:
                seg.append(v)
                col = c
        return recs

    def encode(self, values, gen, policy="default"):
        with generation(gen) as vs:
            wire = [self._to_wire(v, gen) for v in values]
            return C._hello(C.LABEL3) + b"".join(self._write(wire, gen, policy, vs))

    # -------------------------------------------------------------------- reading --
    @staticmethod
    def _column(info, gen, notes):
        if gen < model.gen_of("COLUMN"):
            return None
        for h in info.get("retained", []):
            r = bytes.fromhex(h)
            t, _, bs, be, _ = read_header(r, 0, len(r))
            if t != COLG_T:
                continue
            try:
                n, p = dec_uv(r, bs, be)
                if n != info["n"] or be - 32 < p:
                    raise ValueError("member count")
                p0, bodies = p, []
                for _ in range(n):
                    k, p = dec_uv(r, p, be - 32)
                    bodies.append(None if k == 0 else bytes(r[p:p + k - 1]))
                    p += max(k - 1, 0)
                if p != be - 32:
                    raise ValueError("length")
                if hashlib.sha256(COLG_DOMAIN + bytes.fromhex(info["root"]) + r[p0:p]).digest() != r[be - 32:be]:
                    raise ValueError("binding to the root does not match")
                return bodies
            except (ValueError, XFError) as e:
                notes.append(f"G{gen} reader: column ignored ({e})")
                return None
        return None

    def _events(self, stream, gen, notes):
        """walk(salvage=True) with this adapter's per-generation post-processing. Yields
        ("value", rich, ident, raw|None), ("group", info), ("refused", report)."""
        col, left = None, 0
        for kind, x, raw in C.walk(stream, salvage=True):
            if kind == "group":
                col, left = self._column(x, gen, notes), x["n"]
                yield "group", x
                continue
            if kind == "refused":
                yield "refused", x
                continue
            rich = C._rich(x)
            ident = hashlib.sha256(b"\x00" + (x.value_record() if isinstance(x, C.Mem) else raw)).digest()
            if isinstance(x, C.Mem) and left:
                j = x  # noqa: F841
                if col is not None:
                    b = col[len(col) - left]
                    if b is not None:
                        rich.setdefault("unknown", []).append({"t": model.COL_T, "v": 1, "body": b.hex()})
                left -= 1
            if gen >= model.gen_of("CRIT"):
                rich, body = _strip(rich, model.CRIT_T)
                if body is not None:
                    rich["x_crit"] = body.hex()
            yield "value", rich, ident, (None if isinstance(x, C.Mem) else raw)

    def decode(self, stream, gen):
        out = api.Outcome()
        with generation(gen):
            try:
                for ev in self._events(stream, gen, out.notes):
                    if ev[0] == "value":
                        out.items.append(api.Item("value", value=ev[1], ident=ev[2]))
                    elif ev[0] == "refused":
                        r = ev[1]
                        out.items.append(api.Item("refused", count=r.get("n"), code=r["code"], detail=r.get("detail", "")))
            except XFError as e:
                out.stream_error = e.code
            except Exception as e:  # noqa: BLE001  (a crash is a result, not a harness error)
                out.stream_error = f"CRASH {type(e).__name__}: {e}"
        return out

    # -------------------------------------------------------------------- relays --
    def _group_record(self, vals, gen, retained):
        wire = [self._to_wire(v, gen) for v in vals]
        if gen >= model.gen_of("COLUMN") and any(_has(v, model.COL_T) for v in wire):
            return self._column_group(wire, retained)
        return _records(C.encode_group(wire, retained=retained, gv=C.writer_version()))[1]

    def relay(self, stream, gen, op, pred=None):
        if op == "forward":
            return stream
        notes = []
        with generation(gen):
            out = [C._hello(C.LABEL3)]
            info, vals = None, []

            def flush():
                kept = vals if op == "reencode" else [v for v in vals if pred(v)]
                retained = [bytes.fromhex(h) for h in info.get("retained", [])]
                if gen >= model.gen_of("COLUMN"):
                    retained = [r for r in retained if read_header(r, 0, len(r))[0] != COLG_T]  # regenerated
                if len(kept) != len(vals):
                    retained = []       # Rule 5.3: not the same group, so its unknown GROUP children cannot follow
                if kept:
                    out.append(self._group_record(kept, gen, retained))

            for ev in self._events(stream, gen, notes):
                if ev[0] == "group":
                    info, vals = ev[1], []
                    if info["n"] == 0:
                        flush()
                elif ev[0] == "refused":
                    r = ev[1]
                    out.append(stream[r["offset"]:r["offset"] + r["length"]])     # opaque, in place
                else:
                    _, rich, _, raw = ev
                    if raw is not None:                                           # an inline draft.2 VALUE
                        if op == "reencode" or pred(rich):
                            out.append(raw)
                        continue
                    vals.append(rich)
                    if len(vals) == info["n"]:
                        flush()
                        info, vals = None, []
            return b"".join(out)

    def units(self, stream):
        return _records(stream)

    # -------------------------------------------------------------------- sessions --
    def advertise(self, gen):
        return xf.enc_message({"t": "HELLO", "role": "responder", "nonce": "00" * 16,
                               "offers": [{"contract": "eca.xf", "min": 1, "versions": list(C.READS)}]}, [])

    def session_encode(self, values, gen, peer_advert, policy="newest"):
        hello = xf.decode_message(peer_advert)
        labels = {v["label"] for o in hello["offers"] if o["contract"] == "eca.xf" for v in o["versions"]}
        assert C.LABEL3 in labels, "peer cannot read GROUPs at all"
        # The advertisement says only "draft.3": which GROUP versions (mode sets) the peer reads is not on the wire.
        return self.encode(values, gen if policy == "newest" else 1)

    # -------------------------------------------------------------------- P9 --
    def encode_future(self, values, rep):
        k = list(model.FUTURE_REPS).index(rep)
        b = self.encode(values, model.NEWEST)
        out = [_records(b)[0]]
        for r in _records(b)[1:]:
            t, v, bs, be, _ = read_header(r, 0, len(r))
            out.append(enc_record(t, 900 + k, r[bs:be]) if t == C.GROUP else r)   # sec 4.4: a new mode = a new version
        return b"".join(out)

    def reader_state(self, gen):
        return {"GROUP versions (CANON variants) a reader must keep": len(versions(gen))}

    # -------------------------------------------------------------------- diagnostics (candidate-specific) --
    def identity_of(self, v):
        """The identity DESIGN.md gives a value, computed from the value alone: the leaf hash over its draft.2 inline
        record (sec 5.1 leaf_j = SHA-256(0x00 || X_j); sec 2.2: X_j is the reference encoder's inline record)."""
        with generation(model.NEWEST):
            return hashlib.sha256(b"\x00" + xf.enc_value(S.to_xf_value(self._to_wire(v, model.NEWEST)), [])).digest()

    def unit_identities(self, stream, gen):
        """The group roots (sec 5.1), which sec 5.4(b) says a profile signs, in stream order."""
        with generation(gen):
            return [bytes.fromhex(x["root"]) for k, x, _ in C.walk(stream, salvage=True) if k == "group"]

    def diagnose(self, stream, gen):
        """How many GROUP records carry a newer version than their content needs (the same body is canonical under
        an older version): the groups an older reader refuses only because of the label."""
        n = k = 0
        with generation(gen) as vs:
            for r in _records(stream)[1:]:
                t, v, _, _, _ = read_header(r, 0, len(r))
                if t != C.GROUP:
                    continue
                n += 1
                try:
                    if self._oldest_version(r, vs) != r:
                        k += 1
                except XFError:
                    pass
        return {"GROUP records": n, "labelled newer than their content needs": k}


ADAPTER = Synthesis()
