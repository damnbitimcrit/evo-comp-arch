"""Baseline encodings for the economy investigation.

  xf-inline   eca.xf draft.2, every value carries REPR, BOUND, PROV inline
  xf-defs     eca.xf draft.2 with DEFS: distinct REPRs and PROVs defined once, values refer to them
  inline+zlib generic compression of xf-inline (zlib level 9): what 'just compress it' buys
  inline+lzma generic compression of xf-inline (lzma preset 9)

Every baseline carries the strict rich form (semantics.py) in full: NOTE and unknown
safe-to-ignore children at every level, skipped EVIDENCE and NOTE records, explicit empty
INPUTS, DIGEST with its children, and value-level NOTE and unknown children. xf-defs shares
a REPR or PROV only when it is identical, children included, so sharing never drops one.

validate(values) checks that a list of rich values is valid eca.xf draft.2: its inline stream
decodes under the reference reader (ref/xf.py) back to exactly the same rich values.
"""
import lzma
import zlib

import semantics as S
from semantics import xf

V2 = {"major": 1, "label": "draft.2"}
HELLO = {"t": "HELLO", "role": "file", "nonce": "00" * 16, "offers": [{"contract": "eca.xf", "min": 1, "versions": [V2]}]}


def _decode_xf(b):
    msgs = xf.decode_stream(b)
    reprs, provs, out = [], [], []
    for m in msgs:
        if m.get("t") == "DEFS":
            for d in m["defs"]:
                (reprs if d.get("t") == "REPR" else provs).append(d)
        elif m.get("t") == "VALUE":
            out.append(S.from_xf_value(m, reprs, provs))
    return out


class Inline:
    NAME = "xf-inline"

    @staticmethod
    def encode(values):
        return xf.encode_stream([HELLO] + [S.to_xf_value(v) for v in values])

    decode = staticmethod(_decode_xf)


class Defs:
    NAME = "xf-defs"

    @staticmethod
    def encode(values):
        rkeys, pkeys, rlist, plist, msgs = {}, {}, [], [], []
        for v in values:
            xv = S.to_xf_value(v)
            # keys over the exact encoded records, so -0.0 and +0.0 scales or two NOTE spellings never merge
            rk = xf.enc_repr(xv["repr"])
            pk = xf.enc_prov(xv["prov"])
            new = []
            if rk not in rkeys:
                rkeys[rk] = len(rlist); rlist.append(xv["repr"]); new.append(xv["repr"])
            if pk not in pkeys:
                pkeys[pk] = len(plist); plist.append(xv["prov"]); new.append(xv["prov"])
            if new:
                msgs.append({"t": "DEFS", "defs": new})
            m = {"t": "VALUE", "repr_ref": {"index": rkeys[rk]}, "bound": xv["bound"],
                 "prov_ref": {"index": pkeys[pk]}, "data": xv["data"]}
            for k in ("digest", "notes", "unknown"):  # value-level children stay with the value
                if k in xv:
                    m[k] = xv[k]
            msgs.append(m)
        return xf.encode_stream([HELLO] + msgs)

    decode = staticmethod(_decode_xf)


class Zlib:
    NAME = "inline+zlib9"
    COMPRESSOR = "zlib"

    @staticmethod
    def encode(values):
        return zlib.compress(Inline.encode(values), 9)

    @staticmethod
    def decode(b):
        return _decode_xf(zlib.decompress(b))


class Lzma:
    NAME = "inline+lzma"
    COMPRESSOR = "lzma"

    @staticmethod
    def encode(values):
        return lzma.compress(Inline.encode(values), preset=9)

    @staticmethod
    def decode(b):
        return _decode_xf(lzma.decompress(b))


ALL = [Inline, Defs, Zlib, Lzma]


def validate(values):
    """(ok, why): the values are valid draft.2 and survive the reference reader exactly."""
    try:
        b = Inline.encode(values)
    except Exception as ex:  # noqa: BLE001  (the reference encoder refuses it, e.g. a -0.0 magnitude)
        return False, f"reference encoder refuses: {ex!r}"[:300]
    try:
        msgs = xf.decode_stream(b)
    except xf.XFError as ex:
        return False, f"reference reader rejects: {ex.code} {ex.detail}"
    if xf.encode_stream(msgs) != b:
        return False, "decode then re-encode is not the identity"
    return S.same(values, _decode_xf(b))


if __name__ == "__main__":  # quick check that each baseline keeps W9 and W10 exactly
    import workloads as W
    for name in ("W9", "W10"):
        vals = W.ALL[name]()
        print(name, "valid draft.2:", validate(vals))
        for enc in ALL:
            print("  ", enc.NAME, S.same(vals, enc.decode(enc.encode(vals))))
