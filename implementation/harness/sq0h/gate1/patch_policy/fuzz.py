"""Seeded fuzzing of sq0_pp_check against the header oracle, plus the stream-driver runs.

Fixed:
  * the request mix per draw (probabilities below): requests derived from a policy row
    (fault inside the row's mask/value, replacement = the row's, a no-op, another
    instruction, or random bytes); instructions from every generator class of rv.py;
    single header-field edits (type, version, length, isa, target_class, fault_len,
    patch_len, truncation, trailing bytes); 1-3 bit flips of a row-derived request;
    random byte strings; NULL pointers;
  * the policy mix: the shipped table (policy_v0.txt compiled independently), random
    well-formed synthetic tables (1-8 rows, random masks, replacements that are no-ops,
    other instructions or random bytes), and byte-mutated tables;
  * the checks per call (oracle.violations): no ACCEPT outside the header's table
    semantics, the replacement of every ACCEPT a no-op under rv.py, every REJECT reason
    true of the bytes, the verdict header well formed; and, counted apart as
    `reading_violations`, this suite's own reading R-RULE-NONE (oracle.reading_violations).
    The draws never give a row rule_index 0xffff (randrange(0xFFFF)), so the reading is
    reached here only through byte-mutated tables; cases.reading_cases exercises it directly;
  * determinism evidence: SHA-256 over the request corpus and over the verdict stream.
    These digests detect accidental difference between runs; they authenticate nothing.
Free: `n`, `seed` (both recorded in the summary).

Usage: python3 -m sq0h.gate1.patch_policy.fuzz --lib SO --n 100000 --seed 20261202
       [--policy-src DIR] [--corpus FILE] [--accepts FILE] [--json OUT]
A crash of the library kills this process; callers run it as a subprocess and treat a
non-zero exit as a failed "no crash" check.

Prototype limit: timings printed are indicative only (Python vehicle; not a cost claim).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import struct
import sys
import time
from collections import Counter

from sq0h.gate1.patch_policy import layout as L
from sq0h.gate1.patch_policy import oracle, rv

DEFAULT_SEED = 20261202
DEFAULT_N = 100_000

P_POLICY = (("shipped", 0.60), ("synthetic", 0.25), ("mutated", 0.15))
P_REQUEST = (("row", 0.35), ("insn", 0.20), ("header", 0.20), ("flip", 0.15), ("random", 0.098),
             ("null", 0.002))


def _pick(rng: random.Random, table) -> str:
    x, acc = rng.random(), 0.0
    for name, p in table:
        acc += p
        if x < acc:
            return name
    return table[-1][0]


def _rand_bytes(rng, n) -> bytes:
    return bytes(rng.getrandbits(8) for _ in range(n))


def _insn_of_len(rng, n: int) -> bytes:
    for _ in range(64):
        i = rv.gen_any(rng)
        if len(i.bytes) == n:
            return i.bytes
    return rv.NOP2 if n == 2 else rv.NOP4


def synthetic_rows(rng) -> list[L.Row]:
    rows = []
    for _ in range(rng.randrange(1, 9)):
        fl = rng.choice((2, 4))
        mask = bytes(rng.getrandbits(8) & rng.choice((0xFF, 0x7F, 0x03, 0xF0, 0x00, 0xFF)) for _ in range(fl))
        if rng.random() < 0.5:           # anchor on a real instruction so requests can hit it
            base = _insn_of_len(rng, fl)
            value = bytes(b & m for b, m in zip(base, mask))
        else:
            value = bytes(rng.getrandbits(8) & m for m in mask)
        k = rng.random()
        if k < 0.5:
            patch = rv.NOP2 if fl == 2 else rv.NOP4
        elif k < 0.8:
            patch = _insn_of_len(rng, fl)
        else:
            patch = _rand_bytes(rng, fl)
        rows.append(L.Row(rule=rng.randrange(0xFFFF), fault_len=fl, mask=mask, value=value, patch=patch))
    return rows


def mutate_bytes(rng, b: bytes) -> bytes:
    b = bytearray(b)
    k = rng.randrange(4)
    if k == 0 and b:                                   # bit flips
        for _ in range(rng.randrange(1, 4)):
            i = rng.randrange(len(b) * 8)
            b[i // 8] ^= 1 << (i % 8)
    elif k == 1 and b:                                 # byte set
        b[rng.randrange(len(b))] = rng.getrandbits(8)
    elif k == 2:                                       # truncate or extend
        if rng.random() < 0.5 and b:
            del b[rng.randrange(len(b)):]
        else:
            b += _rand_bytes(rng, rng.randrange(1, 24))
    else:                                              # header u16/u32 field set
        if len(b) >= 16:
            off = rng.choice((4, 6, 8, 12))
            w = 2 if off in (4, 6) else 4
            b[off:off + w] = rng.getrandbits(8 * w).to_bytes(w, "little")
    return bytes(b)


def row_request(rng, rows) -> bytes:
    r = rng.choice(rows)
    fl = r.fault_len
    fault = bytes((rng.getrandbits(8) & ~m & 0xFF) | v for m, v in zip(r.mask[:fl], r.value[:fl]))
    k = rng.random()
    if k < 0.6:
        patch = bytes(r.patch[:fl])
    elif k < 0.75:
        patch = rv.NOP2 if fl == 2 else rv.NOP4
    elif k < 0.9:
        patch = _insn_of_len(rng, fl)
    else:
        patch = _rand_bytes(rng, fl)
    return L.pack_request(fault, patch)


def header_edit(rng, req: bytes) -> bytes:
    q = L.Request.parse(req)
    k = rng.randrange(10)
    if k == 0:
        return L.pack_request(q.fault, q.patch, type_=rng.choice((L.TYPE_VERDICT, 0, 0xFFFF, rng.getrandbits(16),
                                                                    L.TYPE_REQ ^ (1 << rng.randrange(16)))))
    if k == 1:
        return L.pack_request(q.fault, q.patch, version=rng.choice((1, 0xFFFF, rng.getrandbits(16))))
    if k == 2:
        return L.pack_request(q.fault, q.patch, length=len(req) + rng.choice((-3, -2, -1, 1, 2, 8, 1 << 31)))
    if k == 3:
        return L.pack_request(q.fault, q.patch, isa=rng.choice((0, 2, 255, rng.getrandbits(8))))
    if k == 4:
        return L.pack_request(q.fault, q.patch, target=rng.choice((0, 2, 3, 255, rng.getrandbits(8))))
    if k == 5:      # fault_len edit, bytes unchanged (length field consistent or not)
        fl = rng.randrange(0, 9)
        return L.pack_request(q.fault, q.patch, fault_len=fl,
                              length=None if rng.random() < 0.5 else L.REQ_HDR + fl + len(q.patch))
    if k == 6:
        pl = rng.randrange(0, 9)
        return L.pack_request(q.fault, q.patch, patch_len=pl,
                              length=None if rng.random() < 0.5 else L.REQ_HDR + len(q.fault) + pl)
    if k == 7:      # consistent record with other lengths
        fl, pl = rng.randrange(0, 9), rng.randrange(0, 9)
        return L.pack_request(_rand_bytes(rng, fl), _rand_bytes(rng, pl))
    if k == 8:      # truncation, header length kept
        return req[:rng.randrange(len(req))]
    return req + _rand_bytes(rng, rng.randrange(1, 6))     # trailing bytes, header length kept


def flip_bits(rng, b: bytes) -> bytes:
    b = bytearray(b)
    for _ in range(rng.randrange(1, 4)):
        i = rng.randrange(len(b) * 8)
        b[i // 8] ^= 1 << (i % 8)
    return bytes(b)


def draw(rng, shipped_rows) -> tuple[bytes | None, bytes | None, str, str]:
    pk = _pick(rng, P_POLICY)
    if pk == "shipped":
        rows = shipped_rows
        pol = L.pack_policy(rows)
    elif pk == "synthetic":
        rows = synthetic_rows(rng)
        pol = L.pack_policy(rows)
    else:
        rows = shipped_rows if rng.random() < 0.6 else synthetic_rows(rng)
        pol = mutate_bytes(rng, L.pack_policy(rows))
    rk = _pick(rng, P_REQUEST)
    if rk == "row":
        req = row_request(rng, rows)
    elif rk == "insn":
        f = rv.gen_any(rng).bytes
        x = rng.random()
        p = (rv.NOP2 if len(f) == 2 else rv.NOP4) if x < 0.5 else (
            rv.gen_any(rng).bytes if x < 0.8 else _rand_bytes(rng, rng.randrange(0, 7)))
        req = L.pack_request(f, p)
    elif rk == "header":
        req = header_edit(rng, row_request(rng, rows))
    elif rk == "flip":
        req = flip_bits(rng, row_request(rng, rows))
    elif rk == "random":
        req = _rand_bytes(rng, rng.randrange(0, 41))
        if rng.random() < 0.5 and len(req) >= 4:
            req = struct.pack("<HH", L.TYPE_REQ, L.VERSION) + req[4:]
    else:
        return (None, L.pack_request(rv.NOP4, rv.NOP4), pk, rk) if rng.random() < 0.5 else (pol, None, pk, rk)
    return pol, req, pk, rk


def frame(policy: bytes | None, req: bytes | None) -> bytes:
    def blob(b):
        return struct.pack("<I", 0xFFFFFFFF) if b is None else struct.pack("<I", len(b)) + b
    return blob(policy) + blob(req)


def campaign(lib, n: int = DEFAULT_N, seed: int = DEFAULT_SEED, shipped_rows=None, corpus_path: str | None = None,
             max_examples: int = 20, accepts_path: str | None = None) -> dict:
    """Run n draws through `lib` (ffi.PatchPolicyLib) and the oracle; return the summary."""
    if shipped_rows is None:
        from sq0h.gate1.patch_policy import build
        shipped_rows = rows_of(build.shipped_policy())
    rng = random.Random(seed)
    h_corpus, h_verdicts = hashlib.sha256(), hashlib.sha256()
    by_reason, by_kind, accepts_by_kind = Counter(), Counter(), Counter()
    viol = Counter()
    examples = []
    false_accepts = 0
    accepts = 0
    n_violating = 0
    n_reading = 0
    reading_examples = []
    corpus = open(corpus_path, "wb") if corpus_path else None
    acc_out = open(accepts_path, "wb") if accepts_path else None
    t0 = time.perf_counter()
    for i in range(n):
        pol, req, pk, rk = draw(rng, shipped_rows)
        fr = frame(pol, req)
        h_corpus.update(fr)
        if corpus:
            corpus.write(fr)
        v = lib.check(pol, req)
        h_verdicts.update(v.to_bytes())
        by_reason[v.reason_name if v.rc == 0 else "rc=%d" % v.rc] += 1
        by_kind[pk + "/" + rk] += 1
        if v.accepted:
            accepts += 1
            accepts_by_kind[pk + "/" + rk] += 1
            if acc_out:
                acc_out.write(fr + v.to_bytes())
        rb = oracle.reading_violations(pol, req, v)
        if rb:
            n_reading += 1
            if len(reading_examples) < max_examples:
                reading_examples.append({"i": i, "policy": None if pol is None else pol.hex(),
                                         "req": None if req is None else req.hex(), "verdict": v.__dict__,
                                         "readings": rb})
        bad = oracle.violations(pol, req, v)
        if bad:
            n_violating += 1
            for b in bad:
                viol[b.split(":")[0].split(" (")[0]] += 1
                if b.startswith("FALSE ACCEPT"):
                    false_accepts += 1
            if len(examples) < max_examples:
                examples.append({"i": i, "policy": None if pol is None else pol.hex(),
                                 "req": None if req is None else req.hex(), "verdict": v.__dict__, "violations": bad})
    for f in (corpus, acc_out):
        if f:
            f.close()
    return {"n": n, "seed": seed, "accepts": accepts, "false_accepts": false_accepts,
            "violations": dict(viol), "n_violating": n_violating,
            "reading_violations": n_reading, "reading_examples": reading_examples,
            "examples": examples, "by_reason": dict(sorted(by_reason.items())), "by_kind": dict(sorted(by_kind.items())),
            "accepts_by_kind": dict(sorted(accepts_by_kind.items())),
            "corpus_sha256": h_corpus.hexdigest(), "verdicts_sha256": h_verdicts.hexdigest(),
            "seconds_indicative": round(time.perf_counter() - t0, 2)}


def rows_of(pol: bytes) -> list[L.Row]:
    n = struct.unpack_from("<H", pol, 6)[0]
    return [L.Row(rule=r.rule, fault_len=r.fault_len, mask=r.mask, value=r.value, patch=r.patch, isa=r.isa,
                  target=r.target, patch_len=r.patch_len, pad=r.pad) for r in L.unpack_rows(pol, n)]


def read_frames(path: str, with_verdict: bool = False):
    """Iterate (policy, req[, verdict bytes]) from a corpus or accepts file."""
    with open(path, "rb") as f:
        data = f.read()
    i = 0

    def blob():
        nonlocal i
        (k,) = struct.unpack_from("<I", data, i)
        i += 4
        if k == 0xFFFFFFFF:
            return None
        b = data[i:i + k]
        i += k
        return b
    while i < len(data):
        pol, req = blob(), blob()
        if with_verdict:
            v = data[i:i + 16]
            i += 16
            yield pol, req, v
        else:
            yield pol, req


def run_driver(cmd: list[str], corpus_path: str, timeout: float = 600) -> tuple[bytes, str, int]:
    """Feed a corpus file to pp_driver (host ASan build, or riscv64 under qemu-riscv64)."""
    import subprocess
    with open(corpus_path, "rb") as f:
        r = subprocess.run(cmd, stdin=f, capture_output=True, timeout=timeout)
    return r.stdout, r.stderr.decode(errors="replace"), r.returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lib", required=True)
    ap.add_argument("--n", type=int, default=DEFAULT_N)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--policy-src", default=None)
    ap.add_argument("--corpus", default=None)
    ap.add_argument("--accepts", default=None, help="write every accepted frame + its 16-byte verdict here")
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    from sq0h.gate1.patch_policy import build
    from sq0h.gate1.patch_policy.ffi import PatchPolicyLib
    lib = PatchPolicyLib(a.lib)
    s = campaign(lib, a.n, a.seed, rows_of(build.shipped_policy(a.policy_src)), a.corpus,
                 accepts_path=a.accepts)
    s["lib_sha256"] = build.sha256_file(a.lib)
    out = json.dumps(s, indent=1, sort_keys=True)
    if a.json:
        with open(a.json, "w") as f:
            f.write(out)
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
