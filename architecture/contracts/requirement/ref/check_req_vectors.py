"""Run eca.req conformance vectors against the executable predicate.

    python3 architecture/contracts/requirement/ref/check_req_vectors.py \
        architecture/contracts/requirement/vectors/vectors.json
"""
import json
import sys

import satisfies as S


def run(path):
    d = json.load(open(path))
    fails = 0
    for v in d["vectors"]:
        e = v["expect"]
        try:
            if v["category"] == "document":
                err = S.check_document(v["document"])
                ok = (err is None) == e["ok"] and (e["ok"] or err == e["error"])
            else:
                s = bytes.fromhex(v["stream"]) if v["stream"] else None
                got = S.satisfies(v["requirement"], v["outcome"], s)
                ok = got == e
        except Exception as ex:
            ok = False
            print(v["id"], "crash", repr(ex))
        if not ok:
            fails += 1
            print("FAIL", v["id"], v["description"])
    print(f"{len(d['vectors']) - fails}/{len(d['vectors'])} vectors pass")
    return fails


if __name__ == "__main__":
    sys.exit(1 if run(sys.argv[1]) else 0)
