"""Adapter: eca.xf draft.2 inline, the baseline (architecture/contracts/exchange-format/ref/xf.py).

Every value is one inline VALUE record. There are no encoding modes, so G2 (MODE) and G3 (SEEDS) writers write exactly
what G1 writes. Non-critical extensions are value or template children, kept by every reader under SPEC sec 3 rule 3.
A must-understand child (G6) is E_UNKNOWN_CRITICAL for its own record; an unknown etype or kind (G7, G8) is E_DOMAIN
for its own record. The reader salvages per record, as DESIGN.md sec 6.1 proposes for draft.3 (the draft.2 reference
reader itself stops at the first error; the salvage loop here is the harness's, over xf.parse_body).

This adapter shows which properties the uncompressed format already has. It says nothing about compression.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import api  # noqa: E402
import model  # noqa: E402
from model import xf, S  # noqa: E402

LABEL = "draft.2"


@contextlib.contextmanager
def generation(gen):
    orig = xf.is_ignorable
    try:
        if gen >= model.gen_of("CRIT"):
            xf.is_ignorable = lambda t, _o=orig: _o(t) or t == model.CRIT_T   # a G6 reader knows the type
        with model.registry_for(gen):
            yield
    finally:
        xf.is_ignorable = orig


def _records(b):
    out, pos = [], 0
    while pos < len(b):
        _, _, _, be, st = xf.read_header(b, pos, len(b))
        out.append(bytes(b[st:be]))
        pos = be
    return out


def _hello():
    return xf.enc_message({"t": "HELLO", "role": "file", "nonce": "00" * 16,
                           "offers": [{"contract": "eca.xf", "min": 1, "versions": [{"major": 1, "label": LABEL}]}]}, [])


def to_wire(v, gen):
    v = copy.deepcopy(v)
    if "x_crit" in v:
        assert gen >= model.gen_of("CRIT")
        v.setdefault("unknown", []).append({"t": model.CRIT_T, "v": 1, "body": v.pop("x_crit")})
    return v


def from_wire(rich, gen):
    if gen >= model.gen_of("CRIT"):
        keep = [r for r in rich.get("unknown") or [] if not (isinstance(r, dict) and r.get("t") == model.CRIT_T)]
        crit = [r for r in rich.get("unknown") or [] if isinstance(r, dict) and r.get("t") == model.CRIT_T]
        if crit:
            rich["x_crit"] = crit[0]["body"]
            if keep:
                rich["unknown"] = keep
            else:
                rich.pop("unknown", None)
    return rich


class Draft2(api.Adapter):
    name = "draft2-inline"
    description = "eca.xf draft.2 inline VALUE records (reference codec), per-record salvage; the uncompressed baseline"
    writer_policies = ("default",)
    session_policies = ("newest",)
    notes = {"P7": "draft.2 HELLO offers eca.xf version labels only; no element capability list",
             "P9": "no compact magnitude representation and no descriptor interpreter"}

    def encode(self, values, gen, policy="default"):
        with generation(gen):
            return _hello() + b"".join(xf.enc_value(S.to_xf_value(to_wire(v, gen)), []) for v in values)

    def _items(self, stream, gen, out):
        buf, end = memoryview(stream), len(stream)
        ctx, pos, first = xf.Ctx(), 0, True
        while pos < end:
            t, ver, bs, be, st = xf.read_header(buf, pos, end)
            pos = be
            if first:
                if t != xf.T["HELLO"]:
                    raise xf.XFError("E_FIRST", "", st)
                xf.parse_body(t, buf, bs, be, ctx, 1)
                first = False
                continue
            if t != xf.T["VALUE"]:
                if xf.is_ignorable(t):
                    continue
                out.items.append(api.Item("refused", count=None, code="E_UNKNOWN_CRITICAL"))
                continue
            try:
                if ver != 1:
                    raise xf.XFError("E_VERSION", "VALUE", st)
                obj = xf.parse_body(t, buf, bs, be, ctx, 1)
                rich = from_wire(S.from_xf_value(obj, ctx.reprs, ctx.provs), gen)
                out.items.append(api.Item("value", value=rich,
                                          ident=hashlib.sha256(b"\x00" + bytes(buf[st:be])).digest()))
            except xf.XFError as e:
                out.items.append(api.Item("refused", count=1, code=e.code, detail=e.detail))

    def decode(self, stream, gen):
        out = api.Outcome()
        with generation(gen):
            try:
                self._items(stream, gen, out)
            except xf.XFError as e:
                out.stream_error = e.code
            except Exception as e:  # noqa: BLE001
                out.stream_error = f"CRASH {type(e).__name__}: {e}"
        return out

    def relay(self, stream, gen, op, pred=None):
        if op == "forward":
            return stream
        recs = _records(stream)
        out = [recs[0]]
        for r in recs[1:]:
            o = self.decode(_hello() + r, gen)
            if o.items and o.items[0].kind == "value":
                v = o.items[0].value
                if op == "subset" and not pred(v):
                    continue
                with generation(gen):
                    out.append(xf.enc_value(S.to_xf_value(to_wire(v, gen)), []))
            else:
                out.append(r)                     # opaque
        return b"".join(out)

    def units(self, stream):
        return _records(stream)

    def identity_of(self, v):
        with generation(model.NEWEST):
            return hashlib.sha256(b"\x00" + xf.enc_value(S.to_xf_value(to_wire(v, model.NEWEST)), [])).digest()

    def advertise(self, gen):
        return _hello()

    def session_encode(self, values, gen, peer_advert, policy="newest"):
        return self.encode(values, gen)


ADAPTER = Draft2()
