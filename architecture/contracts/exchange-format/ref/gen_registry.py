"""Emit registry.json, the machine-readable schema of eca.xf, from xf.py's tables.

    python3 architecture/contracts/exchange-format/ref/gen_registry.py > \
        architecture/contracts/exchange-format/registry.json

test_xf.py asserts the committed registry.json equals this output, so the
codec and the schema cannot drift apart (audit A3: one policy artifact).
"""
import json
import sys

import xf

LAYOUT = {
    "HELLO": "role:uvarint nonce:bytes16",
    "SELECT": "transcript:bytes32",
    "VALUE": "",
    "DEFS": "",
    "ERROR": "code:uvarint detail:str",
    "OFFER": "contract:str min:uvarint n:uvarint (major:uvarint label:str){n}",
    "CHOICE": "contract:str major:uvarint label:str",
    "REPR": "etype:uvarint rank:uvarint dims:uvarint{rank}",
    "REPR_REF": "index:uvarint",
    "BOUND": ("kind:uvarint sense:uvarint derivation:uvarint "
              "[kind not in {exact,unknown}: norm:uvarint gran mtype:uvarint count:uvarint m:mtype{count} "
              "[kind in {prob.abs,prob.rel}: delta:f64 scope:uvarint] "
              "[kind = dist.moments: family:uvarint corr:uvarint s:mtype{count}]]"),
    "PROV": "origin:uvarint producer:bytes16 op:str",
    "PROV_REF": "index:uvarint",
    "DATA": "blob",
    "DIGEST": "alg:uvarint digest:bytes32",
    "NOTE": "blob:utf8",
    "AUTH": "alg:uvarint tag:bytes32",
    "AFFINE": "stype:uvarint gran count:uvarint scales:stype{count}",
    "INPUTS": "n:uvarint digests:bytes32{n}",
    "EVIDENCE": "blob:utf8",
    "SEED": "blob",
    "VERIFIED": "verifier:bytes16 verdict:uvarint",
}


def main():
    types = []
    for name, t in sorted(xf.T.items(), key=lambda kv: kv[1]):
        allowed, required, repeatable = xf.CHILDREN.get(t, (set(), [], set()))
        types.append({
            "type": t, "id": t >> 2, "name": name,
            "must_understand": not xf.is_ignorable(t),
            "copy_safe": xf.is_copy_safe(t),
            "versions": sorted(xf.KNOWN_VERSIONS[t]),
            "body": "blob" if t in xf.BLOBS else "struct",
            "layout": LAYOUT[name],
            "children": [xf.NAME[c] for c in sorted(allowed)],
            "repeatable": sorted([xf.NAME[c] for c in repeatable] + (["NOTE"] if t not in xf.BLOBS else [])),
            "required_groups": [[xf.NAME[c] for c in sorted(g)] for g in required],
        })
    out = {
        "contract": "eca.xf",
        "revision": xf.REVISION,
        "wire_version": {"major": 1, "label": "draft.1"},
        "type_flags": {"bit0": "1 = safe-to-ignore, 0 = must-understand",
                       "bit1": "1 = copy-safe (only meaningful when bit0 = 1)"},
        "top_level": [xf.NAME[c] for c in sorted(xf.CHILDREN["STREAM"][0])],
        "record_types": types,
        "codes": {
            "etype": {str(k): {"name": v[0], "size": v[1], "class": v[3]} for k, v in xf.ETYPES.items()},
            "mtype": {str(k): v[0] for k, v in xf.MTYPES.items()},
            "stype": {str(k): v[0] for k, v in xf.STYPES.items()},
            "kind": dict(enumerate(xf.KINDS)),
            "sense": dict(enumerate(xf.SENSES)),
            "derivation": dict(enumerate(xf.DERIVS)),
            "norm": dict(enumerate(xf.NORMS)),
            "granularity": {str(k): v for k, v in xf.GRANS.items()},
            "scope": dict(enumerate(xf.SCOPES)),
            "family": dict(enumerate(xf.FAMILIES)),
            "corr": dict(enumerate(xf.CORRS)),
            "role": dict(enumerate(xf.ROLES)),
            "origin": dict(enumerate(xf.ORIGINS)),
            "verdict": dict(enumerate(xf.VERDICTS)),
            "digest_alg": {"1": "sha256"},
            "auth_alg": {"1": "hmac-sha256"},
            "error": {str(v): k for k, v in xf.ERROR_CODES.items()},
        },
        "limits": {"rank": xf.LIMIT_RANK, "block_rank": xf.LIMIT_RANK, "elements": xf.LIMIT_ELEMS},
        "grease": {"rule": "type ids 31 + 64k (k >= 0) are never assigned; sent only with flags 01 or 11"},
    }
    json.dump(out, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
