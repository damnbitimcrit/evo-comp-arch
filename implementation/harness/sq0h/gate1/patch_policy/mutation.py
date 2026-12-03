"""Mutation check of the conformance suite: does it detect faults seeded into wp1's patch_policy.c?

Positive control for test_patch_policy_conformance.py: a suite that passes says little
unless it fails on a library that departs from the header.

Fixed:
  * mutants are generated mechanically from `patch_policy.c` (read only; the file is never
    modified) by one operator at one site, outside comments, character literals and
    preprocessor lines: relational replacement (== != < <= > >=), logical connector
    replacement (&& ||), decimal integer literal +1, and deletion of a `return` statement
    that rejects (the check then falls through). No mutant text is stored in this
    repository; each mutant is a scratch copy under <build>/mutants/, compiled with
    wp1's CORE_CFLAGS minus -Werror (so warning-only mutants are kept) and linked with the
    unmutated host rv_decode.o.
  * `quick_check` is a reduced version of the module's tests, stopping at the first
    departure from the header, in this order: reason cases, boundary cases, row-content
    cases, rule-index cases, reading cases, the size_t/u32 length pair, every isa and every
    target_class value, purity (same buffers, bytes changed in place), 2-byte fault sweep,
    20,000 fuzz draws (seed 20261202), the 4-byte low-parcel sweep for upper halves 0 and
    0xc000, the 2-byte no-op-class sweep, the 4-byte no-op-class sweep over addi x0,rs1,imm,
    every 2-byte replacement for c.sw, the 4-byte replacement sweep. The size_t pair, the
    isa sweep, the purity stage, the 4-byte HINT sweep and the c.sw replacements were added
    after review patch-policy-suite (M1): the full test file had them, the reduced check did
    not, and planted defects P21, P34, P35 were killed only by the full file. A mutant that
    passes is then built with ASan+UBSan into pp_driver and fed a corpus (the cases, the
    2-byte fault sweep and the 20,000 fuzz draws as frames), mirroring
    test_asan_driver_same_verdicts. Outcomes: `killed` (the oracle finds a departure from
    the header), `killed-asan` (a sanitizer report: an out-of-bounds read or undefined
    behaviour that left the verdicts unchanged), `killed-reading` (the header is met, but
    this suite's own reading R-RULE-NONE, oracle.READINGS, is not: a finding about the
    header's text, counted apart from conformance), `characterisation` (the header is still
    met; only behaviour it leaves open changed: the order among several true reasons, the
    rule a REJECT names, or a "row contents" check), `crash` (the check process died),
    `timeout`, `survived`, `stillborn` (does not compile).
  * `full_check` (campaign --full): every mutant the reduced check and the sanitizer stage do
    not kill is run through the whole test file (tests/test_patch_policy_conformance.py with
    SQ0_PP_LIB_UNDER_TEST pointing at the mutant, and SQ0_PP_SAN_DRIVER_UNDER_TEST at the
    mutant's ASan+UBSan driver from the sanitizer stage). Failures are separated by test-name
    prefix: `test_char_*` characterisation, `test_reach_*` reachability, `test_reading_*` the
    suite's reading, the build-identity tests are skipped, every other test is conformance.
    Only a conformance failure is a kill (`killed-full`). Review M1: a survivor is argued
    equivalent or characterised only after this run.
Free: --src, --build, --limit, --full.

The kill rate is reported with a Clopper-Pearson interval over the mutants generated
here; mutants are not a random sample of real defects, so the interval describes this
mutant population only. Survivors are listed by line and operator for equivalence review.
Indicative cost: about 1-10 s per mutant on the 4-vCPU host (Python vehicle; not a cost claim).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys

from sq0h.gate1.patch_policy import build

TARGET = "patch_policy.c"


def _masked(src: str) -> str:
    """`src` with comments, character/string literals and preprocessor lines blanked
    (same length), so operator positions found in it are code positions."""
    out = list(src)
    i, n = 0, len(src)
    while i < n:
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
        elif src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif src[i] in "'\"":
            q = src[i]
            j = i + 1
            while j < n and src[j] != q:
                j += 2 if src[j] == "\\" else 1
            for k in range(i, min(j + 1, n)):
                out[k] = " "
            i = j + 1
        else:
            i += 1
    lines = "".join(out).split("\n")
    lines = [(" " * len(ln)) if ln.lstrip().startswith("#") else ln for ln in lines]
    return "\n".join(lines)


_OPS = [
    (r"(?<![=!<>])==(?!=)", ["!="]),
    (r"!=", ["=="]),
    (r"<=", ["<"]),
    (r">=", [">"]),
    (r"(?<![<-])<(?![<=])", ["<="]),
    (r"(?<![->])>(?![>=])", [">="]),
    (r"&&", ["||"]),
    (r"\|\|", ["&&"]),
]


def mutants(src: str) -> list[dict]:
    """[{id, line, op, start, end, repl}] for every site of every operator."""
    m = _masked(src)
    out = []
    for pat, repls in _OPS:
        for x in re.finditer(pat, m):
            for r in repls:
                out.append({"op": "%s->%s" % (x.group(0), r), "start": x.start(), "end": x.end(), "repl": r})
    for x in re.finditer(r"(?<![\w.])(\d+)(u?)(?![\w.])", m):
        out.append({"op": "lit %s->%d" % (x.group(1), int(x.group(1)) + 1), "start": x.start(1), "end": x.end(1),
                    "repl": str(int(x.group(1)) + 1)})
    for x in re.finditer(r"\breturn\b[^;]*(?:REJECT|POLICY_MALFORMED|POLICY_VERSION)[^;]*;", m):
        out.append({"op": "delete reject-return", "start": x.start(), "end": x.end(), "repl": ";"})
    out.sort(key=lambda d: (d["start"], d["op"]))
    for i, d in enumerate(out):
        d["id"] = "M%03d" % i
        d["line"] = src.count("\n", 0, d["start"]) + 1
    return out


def apply(src: str, d: dict) -> str:
    return src[:d["start"]] + d["repl"] + src[d["end"]:]


def compile_mutant(src_dir: str, text: str, outdir: str, rv_obj: str) -> str | None:
    os.makedirs(outdir, exist_ok=True)
    c = os.path.join(outdir, TARGET)
    with open(c, "w") as f:
        f.write(text)
    flags = [f for f in build.CORE_CFLAGS if f != "-Werror" and not f.startswith("-I")]
    inc = ["-I" + os.path.join(src_dir, p) for p in ("include", "riscv", ".")]
    so = os.path.join(outdir, "libmut.so")
    r = subprocess.run(["gcc", *flags, *inc, "-fPIC", "-shared", "-o", so, c, rv_obj], capture_output=True, text=True)
    return so if r.returncode == 0 else None


# ----------------------------------------------------------------------------
# The reduced suite, run in a child process per mutant
# ----------------------------------------------------------------------------

class _Kill(Exception):
    def __init__(self, kind, detail):
        super().__init__(detail)
        self.kind, self.detail = kind, detail


def size_t_pair(lib, shipped: bytes, good: bytes):
    """The two calls of test_u32_length_fields_against_size_t: request and table passed with a
    size_t length of 2^32 + their real length (the buffers are the real records). Returns the
    two verdicts. A library that reads up to the stated length crashes the process."""
    import ctypes
    from sq0h.gate1.patch_policy import layout as L
    f = lib._f
    out = type(lib._out)()
    rb = ctypes.create_string_buffer(good, len(good))
    pb = ctypes.create_string_buffer(shipped, len(shipped))
    res = []
    for args in ((pb, len(shipped), rb, (1 << 32) + len(good)), (pb, (1 << 32) + len(shipped), rb, len(good))):
        ctypes.memset(ctypes.byref(out), 0xA5, L.VERDICT_SIZE)
        rc = f(*args, ctypes.byref(out))
        res.append(L.Verdict.from_bytes(rc, ctypes.string_at(ctypes.byref(out), L.VERDICT_SIZE)))
    return res


def purity_pairs(shipped: bytes, good: bytes) -> tuple[list, list]:
    """Tables of one length and requests of one length whose verdicts differ, for the purity
    check: the header's "the verdict is a pure function of the policy bytes and the request
    bytes" with the SAME buffers, bytes changed in place between calls (review 2.3, P37)."""
    from sq0h.gate1.patch_policy import cases, rv
    from sq0h.gate1.patch_policy import layout as L
    v1 = bytearray(shipped)
    v1[4] = 1                                            # version 1
    magic = b"SQ0Q" + shipped[4:]
    row0 = bytearray(shipped)
    row0[16 + 8] ^= 0x01                                 # row 0: a mask bit, value bit now outside
    pols = [shipped, bytes(v1), shipped, magic, bytes(row0), shipped]
    reqs = [good, L.pack_request(cases.LW, rv.NOP4), L.pack_request(cases.STORE_SW, cases.ADDI_X1), good]
    return pols, reqs


def purity_check(lib, pols, reqs):
    """Yield (pol, req, in-place verdict, fresh verdict) for every pair, calling the library with
    one policy buffer and one request buffer whose bytes are overwritten between calls."""
    import ctypes
    from sq0h.gate1.patch_policy import layout as L
    f = lib._f
    out = type(lib._out)()
    pb = ctypes.create_string_buffer(len(pols[0]))
    rb = ctypes.create_string_buffer(len(reqs[0]))
    for pol in pols:
        ctypes.memmove(pb, pol, len(pol))
        for req in reqs:
            ctypes.memmove(rb, req, len(req))
            ctypes.memset(ctypes.byref(out), 0xA5, L.VERDICT_SIZE)
            rc = f(pb, len(pol), rb, len(req), ctypes.byref(out))
            v = L.Verdict.from_bytes(rc, ctypes.string_at(ctypes.byref(out), L.VERDICT_SIZE))
            yield pol, req, v, lib.check(pol, req)


def quick_check(so: str, src_dir: str) -> dict:
    from sq0h.gate1.patch_policy import cases, fuzz, oracle, rv
    from sq0h.gate1.patch_policy import layout as L
    from sq0h.gate1.patch_policy.ffi import PatchPolicyLib, InputModified
    lib = PatchPolicyLib(so)
    shipped = build.shipped_policy(src_dir)
    precedence = []
    reading = []

    def hx(b):
        return None if b is None else b.hex()

    def chk(pol, req, stage):
        try:
            v = lib.check(pol, req)
        except InputModified as e:
            raise _Kill("killed", "%s: %s" % (stage, e))
        bad = oracle.violations(pol, req, v)
        if bad:
            raise _Kill("killed", "%s: %s | policy=%s req=%s" % (stage, bad[0], hx(pol), hx(req)))
        rb = oracle.reading_violations(pol, req, v)
        if rb and not reading:
            reading.append("%s: %s | policy=%s req=%s" % (stage, rb[0], hx(pol), hx(req)))
        return v
    try:
        for cid, pol, req, want, pure in cases.reason_cases(shipped):
            v = chk(pol, req, "reason case " + cid)
            if v.reason != L.R[want]:
                if pure:
                    raise _Kill("killed", "reason case %s returned %s" % (cid, v.reason_name))
                precedence.append("%s returned %s" % (cid, v.reason_name))
        for cid, pol, req, must in cases.boundary_cases(shipped):
            v = chk(pol, req, "boundary " + cid)
            if v.accepted != must:
                raise _Kill("killed", "boundary %s: %s" % (cid, v.reason_name))
        for name, pol in cases.row_content_cases(shipped).items():
            v = chk(pol, cases.GOOD, "row content " + name)
            if v.reason != L.R["POLICY_MALFORMED"]:
                precedence.append("row content %s returned %s" % (name, v.reason_name))
        for cid, pol, req, rule in cases.rule_index_cases():
            v = chk(pol, req, "rule-index case " + cid)
            if v.rule_index != rule:
                precedence.append("rule-index case %s named rule %d (wp1: %d)" % (cid, v.rule_index, rule))
        for cid, pol, req in cases.reading_cases():
            chk(pol, req, "reading case " + cid)
        vr, vp = size_t_pair(lib, shipped, cases.GOOD)
        if vr.rc != 0 or vr.accepted or vr.reason != L.R["REQ_LENGTH"]:
            raise _Kill("killed", "size_t req_len = 2^32 + 20, hdr.length 20: %s (only REQ_LENGTH is true)" % (vr,))
        if vp.rc != 0 or vp.accepted or vp.reason != L.R["POLICY_MALFORMED"]:
            raise _Kill("killed", "size_t policy_len = 2^32 + 116: %s (only POLICY_MALFORMED is true)" % (vp,))
        for x in range(256):
            chk(shipped, L.pack_request(cases.STORE_SW, rv.NOP4, isa=x), "every isa")
            chk(shipped, L.pack_request(cases.STORE_SW, rv.NOP4, target=x), "every target_class")
        for pol, req, v, fresh in purity_check(lib, *purity_pairs(shipped, cases.GOOD)):
            chk(pol, req, "purity")
            if v != fresh:
                raise _Kill("killed", "purity: same bytes, verdict %s in reused buffers, %s in fresh ones | "
                                      "policy=%s req=%s" % (v, fresh, pol.hex(), req.hex()))
        for h in range(1 << 16):
            chk(shipped, L.pack_request(h.to_bytes(2, "little"), rv.NOP2), "2-byte fault sweep")
        rng = random.Random(fuzz.DEFAULT_SEED)
        srows = fuzz.rows_of(shipped)
        for i in range(20_000):
            pol, req, _, _ = fuzz.draw(rng, srows)
            chk(pol, req, "fuzz draw %d" % i)
        for hi in (0x0000, 0xC000):
            for lo in range(1 << 16):
                chk(shipped, L.pack_request((lo | hi << 16).to_bytes(4, "little"), rv.NOP4), "4-byte fault sweep")
        for h in range(1 << 16):
            p = h.to_bytes(2, "little")
            chk(L.pack_policy([L.Row(3, 2, b"\0\0", b"\0\0", p)]), L.pack_request(cases.C_SW, p), "no-op class")
        for hi in range(1 << 16):
            p = (0x0013 | hi << 16).to_bytes(4, "little")            # addi x0, rs1, imm (HINTs but one)
            chk(L.pack_policy([L.Row(3, 4, bytes(4), bytes(4), p)]), L.pack_request(cases.STORE_SW, p),
                "no-op class, addi x0,rs1,imm")
        for h in range(1 << 16):
            chk(shipped, L.pack_request(cases.C_SW, h.to_bytes(2, "little")), "2-byte replacements for c.sw")
        for lo in range(1 << 16):
            chk(shipped, L.pack_request(cases.STORE_SW, lo.to_bytes(4, "little")), "4-byte replacement sweep")
    except _Kill as k:
        return {"status": k.kind, "detail": k.detail[:600]}
    if reading:
        return {"status": "killed-reading", "detail": "; ".join(reading + precedence)[:600]}
    if precedence:
        return {"status": "characterisation", "detail": "; ".join(precedence)[:600]}
    return {"status": "survived", "detail": ""}


def san_corpus(src_dir: str, out: str) -> str:
    """Frames for the sanitizer stage (fuzz.frame format), written once per build directory."""
    from sq0h.gate1.patch_policy import cases, fuzz, rv
    from sq0h.gate1.patch_policy import layout as L
    path = os.path.join(out, "mutants", "san-corpus.bin")
    os.makedirs(os.path.dirname(path), exist_ok=True)       # regenerated per campaign: cases change
    shipped = build.shipped_policy(src_dir)
    with open(path + ".tmp", "wb") as f:
        for _, pol, req, _, _ in cases.reason_cases(shipped):
            f.write(fuzz.frame(pol, req))
        for pol in cases.row_content_cases(shipped).values():
            f.write(fuzz.frame(pol, cases.GOOD))
        for _, pol, req, _ in cases.boundary_cases(shipped):
            f.write(fuzz.frame(pol, req))
        for _, pol, req, _ in cases.rule_index_cases():
            f.write(fuzz.frame(pol, req))
        for _, pol, req in cases.reading_cases():
            f.write(fuzz.frame(pol, req))
        for h in range(1 << 16):
            f.write(fuzz.frame(shipped, L.pack_request(h.to_bytes(2, "little"), rv.NOP2)))
        rng = random.Random(fuzz.DEFAULT_SEED)
        srows = fuzz.rows_of(shipped)
        for _ in range(20_000):
            pol, req, _, _ = fuzz.draw(rng, srows)
            f.write(fuzz.frame(pol, req))
    os.replace(path + ".tmp", path)
    return path


def san_stage(src_dir: str, out: str, mdir: str, corpus: str, timeout: float) -> dict | None:
    """Build the mutant with ASan+UBSan into pp_driver and run the corpus; None if clean."""
    rv_san = os.path.join(out, "host-san", "obj", "riscv", "rv_decode.o")
    if not os.path.isfile(rv_san):
        return {"status": "survived", "detail": "sanitizer stage unavailable (no host-san build)"}
    flags = [f for f in build.SAN_FLAGS if f != "-Werror" and not f.startswith("-I")]
    inc = ["-I" + os.path.join(src_dir, p) for p in ("include", "riscv", ".")]
    drv = os.path.join(mdir, "pp_driver_san")
    r = subprocess.run(["gcc", *flags, *inc, "-o", drv, build.DRIVER_C, os.path.join(mdir, TARGET), rv_san],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {"status": "survived", "detail": "sanitizer build failed: " + r.stderr[-200:]}
    try:
        with open(corpus, "rb") as f:
            p = subprocess.run([drv], stdin=f, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "detail": "sanitizer stage"}
    err = p.stderr.decode(errors="replace")
    if p.returncode != 0 or "AddressSanitizer" in err or "runtime error" in err:
        first = next((ln for ln in err.splitlines() if "ERROR" in ln or "runtime error" in ln), err[-200:])
        return {"status": "killed-asan", "detail": first[:300]}
    return None


HARNESS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TEST_FILE = os.path.join("tests", "test_patch_policy_conformance.py")


def test_kind(name: str) -> str:
    """Which property a test of the conformance file checks, by its name (see module doc)."""
    base = name.split("[")[0]
    if base.startswith("test_char_"):
        return "characterisation"
    if base.startswith("test_reach_"):
        return "reachability"
    if base.startswith("test_reading_"):
        return "reading"
    return "conformance"


def full_check(so: str, src_dir: str, outdir: str, timeout: float = 1800) -> dict:
    """Run the whole conformance test file against `so`; classify the failures (review M1)."""
    import xml.etree.ElementTree as ET
    os.makedirs(outdir, exist_ok=True)
    junit = os.path.join(outdir, "full-file.xml")
    if os.path.exists(junit):
        os.remove(junit)
    env = dict(os.environ, PYTHONPATH=HARNESS, SQ0_PP_LIB_UNDER_TEST=os.path.abspath(so),
               SQ0_PP_LIB_ARTEFACTS=os.path.abspath(outdir), SQ0_PP_SRC=src_dir)
    san = os.path.join(os.path.dirname(os.path.abspath(so)), "pp_driver_san")     # built by san_stage
    if os.path.isfile(san):
        env["SQ0_PP_SAN_DRIVER_UNDER_TEST"] = san
    else:
        env.pop("SQ0_PP_SAN_DRIVER_UNDER_TEST", None)
    try:
        r = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-o", "addopts=", "-p", "no:cacheprovider",
                            TEST_FILE, "--junitxml", junit], cwd=HARNESS, env=env, capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "detail": "full file"}
    if not os.path.isfile(junit):
        return {"status": "crash", "detail": "pytest died (rc=%d): %s" % (r.returncode, r.stdout[-300:])}
    failed: dict = {}
    skipped = []
    for tc in ET.parse(junit).getroot().iter("testcase"):
        name = tc.get("name")
        bad = tc.find("failure")
        if bad is None:
            bad = tc.find("error")
        if bad is not None:
            failed.setdefault(test_kind(name), []).append(
                {"test": name, "message": (bad.get("message") or "")[:300]})
        elif tc.find("skipped") is not None:
            skipped.append(name)
    if "conformance" in failed:
        status = "killed-full"
    elif "reading" in failed:
        status = "killed-reading"
    elif failed:
        status = "characterisation"
    else:
        status = "survived"
    return {"status": status, "failed": failed, "skipped": skipped}


def campaign(src_dir: str | None = None, out: str | None = None, limit: int | None = None,
             timeout: float = 300, full: bool = False) -> dict:
    src_dir = os.path.abspath(src_dir or build.src_dir())
    out = os.path.abspath(out or build.build_dir())
    prov = build.load_provenance(out) or build.build(src_dir, out, riscv=False, sanitize=True)
    corpus = san_corpus(src_dir, out)
    rv_obj = os.path.join(out, "host", "obj", "riscv", "rv_decode.o")
    with open(os.path.join(src_dir, TARGET)) as f:
        src = f.read()
    ms = mutants(src)
    if limit:
        ms = ms[:limit]
    env = dict(os.environ, PYTHONPATH=HARNESS)
    results = []
    for d in ms:
        mdir = os.path.join(out, "mutants", d["id"])
        so = compile_mutant(src_dir, apply(src, d), mdir, rv_obj)
        rec = {k: d[k] for k in ("id", "line", "op")}
        if so is None:
            rec["status"] = "stillborn"
        else:
            try:
                r = subprocess.run([sys.executable, "-B", "-m", "sq0h.gate1.patch_policy.mutation", "--check", so,
                                    "--src", src_dir], env=env, capture_output=True, text=True, timeout=timeout)
                if r.returncode != 0:
                    rec.update(status="crash", detail="rc=%d %s" % (r.returncode, r.stderr[-300:]))
                else:
                    rec.update(json.loads(r.stdout))
                    if rec["status"] in ("survived", "characterisation", "killed-reading"):
                        san = san_stage(src_dir, out, mdir, corpus, timeout)
                        if san:
                            rec.update(san)
            except subprocess.TimeoutExpired:
                rec["status"] = "timeout"
            if full and rec.get("status") in ("survived", "characterisation", "killed-reading"):
                rec["full"] = full_check(so, src_dir, os.path.join(mdir, "full"))
                print("%s full file: %s %s" % (rec["id"], rec["full"]["status"],
                                               {k: [t["test"] for t in v] for k, v in rec["full"].get("failed", {}).items()}),
                      file=sys.stderr)
        results.append(rec)
        print("%s line %3d %-24s %s" % (rec["id"], rec["line"], rec["op"], rec["status"]), file=sys.stderr)
    counts, counts_final = {}, {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        final = r.get("full", {}).get("status", r["status"])
        counts_final[final] = counts_final.get(final, 0) + 1
    return {"source_commit": prov["source"]["commit"], "target": TARGET, "n_mutants": len(results),
            "counts": counts, "counts_after_full_file": counts_final if full else None, "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", help="(child) run quick_check against this shared object")
    ap.add_argument("--src", default=None)
    ap.add_argument("--build", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--full", action="store_true", help="run every unkilled mutant through the whole test file")
    ap.add_argument("--full-check", default=None, help="(child) run the whole test file against this shared object")
    a = ap.parse_args(argv)
    if a.full_check:
        print(json.dumps(full_check(a.full_check, a.src or build.src_dir(),
                                    os.path.join(os.path.dirname(os.path.abspath(a.full_check)), "full"))))
        return 0
    if a.check:
        print(json.dumps(quick_check(a.check, a.src or build.src_dir())))
        return 0
    res = campaign(a.src, a.build, a.limit, full=a.full)
    txt = json.dumps(res, indent=1)
    if a.json:
        with open(a.json, "w") as f:
            f.write(txt)
    print(json.dumps({"counts": res["counts"], "counts_after_full_file": res["counts_after_full_file"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
