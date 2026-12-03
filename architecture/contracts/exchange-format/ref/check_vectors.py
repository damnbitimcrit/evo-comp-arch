"""Check the reference codec against the eca.xf conformance vectors.

    python3 architecture/contracts/exchange-format/ref/check_vectors.py \
        architecture/contracts/exchange-format/vectors/vectors.json

This is the model for an independent implementation's runner (SPEC.md sec 10):
decode each 'hex'; for ok vectors compare the decoded form and re-encode;
for error vectors compare the error code only.
"""
import json
import math
import sys

import xf


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def run(path):
    d = json.load(open(path))
    fails = 0
    for v in d["vectors"]:
        e = v["expect"]
        try:
            if v["category"] == "relay":
                keep = [t for t in v["unknown_types"] if xf.is_copy_safe(t)]
                ok = keep == e["keep"]
            elif v["category"] == "negotiation":
                bi, br = bytes.fromhex(v["hello_i"]), bytes.fromhex(v["hello_r"])
                try:
                    ch = xf.negotiate(xf.decode_message(bi), xf.decode_message(br))
                    got = {"ok": True, "choices": ch, "transcript": xf.transcript_hash(bi, br)}
                except xf.XFError as ex:
                    got = {"ok": False, "error": ex.code}
                ok = all(same(got.get(k), e[k]) for k in got)
                if ok and e.get("ok"):
                    try:
                        xf.check_select(bi, br, xf.decode_message(bytes.fromhex(v["select"])))
                        sc = "ok"
                    except xf.XFError as ex:
                        sc = ex.code
                    ok = sc == e["select_check"]
            else:
                b = bytes.fromhex(v["hex"])
                try:
                    dec = xf.decode_stream(b)
                    err = None
                except xf.XFError as ex:
                    err, dec = ex.code, None
                if e["ok"]:
                    ok = err is None and same(dec, e["decoded"]) and xf.encode_stream(dec) == b
                else:
                    ok = err == e["error"]
        except Exception as ex:  # a crash is a failure, never a pass
            ok = False
            print(v["id"], "crash", repr(ex))
        if not ok:
            fails += 1
            print("FAIL", v["id"], v["description"])
    print(f"{len(d['vectors']) - fails}/{len(d['vectors'])} vectors pass")
    return fails


if __name__ == "__main__":
    sys.exit(1 if run(sys.argv[1]) else 0)
