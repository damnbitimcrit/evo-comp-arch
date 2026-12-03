"""Build wp1's patch-policy library from its read-only worktree, and record what was built.

Fixed:
  * the sources: `patch_policy.c` and `riscv/rv_decode.c` (with `include/sq0_pp.h`,
    `riscv/rv_decode.h`) at the commit checked out in the wp1 worktree. They are
    compiled in place, read only: nothing is written under the worktree (gcc runs
    with the worktree as its working directory so that object files carry the same
    relative file names as wp1's own `make`, and writes only to `-o` paths here).
  * the compile flags: wp1's `CORE_CFLAGS` as written in `core/Makefile`
    [source: ws/wp1 @ fa33e47, core/Makefile], minus `-fstack-usage`; the host
    shared object adds `-fPIC`.
  * the policy table is compiled by this module from `policy_v0.txt`, written from
    the header layout in `include/sq0_pp.h` and the grammar comment at the top of
    `policy_v0.txt`, not from wp1's `gen_ids.py`. `crosscheck_policy_hash()` runs
    wp1's generator from the read-only path with `--print` (which writes nothing)
    and compares the SHA-256.

Free: the source directory (env `SQ0_PP_SRC`), the build directory (env
`SQ0_PP_BUILD_DIR`, default a neutral temporary directory such as `/tmp/sq0-pp-build`), the compilers (`CC`,
`RV_CC`).

Products (all in the build directory):
  host/libsq0pp.so           host x86-64 shared object, loaded by ffi.py
  host/obj/*.o               its two objects
  host-san/pp_driver         host driver built with ASan+UBSan over the same sources
  riscv64/obj/*.o            the riscv64 objects with wp1's flags (+ -mcmodel=medany)
  riscv64/pp_driver          static riscv64 driver linking those objects (qemu-riscv64)
  provenance.json            commit, source hashes, flags, compiler versions, object hashes

Prototype limits: the host object is parity level S1 relative to the object inside
the hypervisor image (same source, different build; wp1 enforcement-parity
proposal section 3.4). The riscv64 objects are built with wp1's library flags, not
with Xvisor's (README: "the Xvisor build compiles its own copy with other flags"), so
they are also S1 relative to `vmm.bin`. SHA-256 over object files detects accidental
difference only; it authenticates nothing (an unkeyed hash).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys

DEFAULT_SRC = "/home/user/wt/wp1/implementation/supervisor/core"
DEFAULT_BUILD = "/tmp/sq0-pp-build"
#: the commit the conformance results were produced against (task brief; checked at build)
EXPECTED_COMMIT_PREFIX = "fa33e47"

SOURCES = ["patch_policy.c", "riscv/rv_decode.c"]
HEADERS = ["include/sq0_pp.h", "riscv/rv_decode.h"]
POLICY_TXT = "policy_v0.txt"
#: wp1's verifier_hash inputs [source: core/README.md "Hashes"; core/gen_ids.py docstring]
VERIFIER_SOURCES = ["include/sq0_pp.h", "patch_policy.c", "riscv/rv_decode.c", "riscv/rv_decode.h"]

#: wp1 core/Makefile CORE_CFLAGS, transcribed [source: ws/wp1 @ fa33e47 core/Makefile lines WARN, INC, CORE_CFLAGS]
CORE_CFLAGS = ["-std=c11", "-Wall", "-Wextra", "-Werror", "-Wshadow", "-Wstrict-prototypes",
               "-Wmissing-prototypes", "-O2", "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
               "-fno-tree-loop-distribute-patterns", "-Iinclude", "-Iriscv", "-I."]
HOST_EXTRA = ["-fPIC"]
RV_EXTRA = ["-mcmodel=medany"]
SAN_FLAGS = ["-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g", "-fsanitize=address,undefined",
             "-fno-sanitize-recover=all", "-fno-omit-frame-pointer", "-Iinclude", "-Iriscv", "-I."]

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER_C = os.path.join(HERE, "pp_driver.c")


class BuildUnavailable(RuntimeError):
    """The wp1 worktree or a compiler is absent; tests skip with this message."""


def src_dir() -> str:
    return os.environ.get("SQ0_PP_SRC", DEFAULT_SRC)


def build_dir() -> str:
    return os.environ.get("SQ0_PP_BUILD_DIR", DEFAULT_BUILD)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def git_blob_id(data: bytes) -> str:
    """Git's blob object id of `data` (SHA-1 over b'blob <len>\\0' + data), computed here so
    that comparing the worktree to its commit needs no git command that could write."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _git(src: str, *args: str) -> str:
    # GIT_OPTIONAL_LOCKS=0: no opportunistic index refresh, i.e. no write into the worktree's git dir
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", "-C", src, *args], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


def source_identity(src: str) -> dict:
    """Commit, per-file SHA-256, and whether each file equals its blob at that commit."""
    commit = _git(src, "rev-parse", "HEAD")
    prefix = _git(src, "rev-parse", "--show-prefix")          # path of src inside the repository
    files = {}
    for rel in sorted(set(SOURCES + HEADERS + [POLICY_TXT, "Makefile", "gen_ids.py"])):
        with open(os.path.join(src, rel), "rb") as f:
            data = f.read()
        try:
            at_commit = _git(src, "rev-parse", "%s:%s%s" % (commit, prefix, rel))
        except subprocess.CalledProcessError:
            at_commit = None
        files[rel] = {"sha256": hashlib.sha256(data).hexdigest(), "git_blob": git_blob_id(data),
                      "equals_commit": at_commit == git_blob_id(data)}
    return {"commit": commit, "repo_path": prefix, "files": files,
            "clean": all(v["equals_commit"] for v in files.values())}


def verifier_hash(src: str) -> str:
    """wp1's `verifier_hash`, recomputed here from its prose definition [source: core/README.md
    "Hashes"]: SHA-256 over the four sources in byte order of path, each as (u32le path length,
    path, u32le content length, content). A source hash; it says nothing about objects."""
    h = hashlib.sha256()
    for rel in sorted(VERIFIER_SOURCES, key=lambda p: p.encode()):
        with open(os.path.join(src, rel), "rb") as f:
            content = f.read()
        p = rel.encode()
        h.update(struct.pack("<I", len(p)) + p + struct.pack("<I", len(content)) + content)
    return h.hexdigest()


# ----------------------------------------------------------------------------
# Policy table: independent compiler for policy_v0.txt
# ----------------------------------------------------------------------------

_ISA_NAMES = {"rv64": 1}      # SQ0_PP_ISA_RV64 [source: sq0_pp.h]
_TGT_NAMES = {"ram": 1}       # SQ0_PP_TGT_RAM  [source: sq0_pp.h]


def compile_policy_text(text: str) -> bytes:
    """policy_v0.txt -> policy table bytes per sq0_pp.h's layout.

    Grammar, from the comment at the top of policy_v0.txt [source]: `#` starts a comment;
    `version <n>`; `row <rule> <isa> <target> <len> <fault_mask> <fault_value> <replacement>`
    where the hex fields are bytes in memory order, <len> bytes each. Row layout from the
    header: u16 rule_index, u8 isa, u8 target_class, u8 fault_len, u8 patch_len, u8 pad[2],
    u8 fault_mask[4], u8 fault_value[4], u8 patch[4], bytes past the length 0.
    """
    from sq0h.gate1.patch_policy.layout import Row, pack_policy
    version, rows = None, []
    for lineno, raw in enumerate(text.splitlines(), 1):
        toks = raw.partition("#")[0].split()
        if not toks:
            continue
        if toks[0] == "version" and len(toks) == 2:
            version = int(toks[1], 10)
        elif toks[0] == "row" and len(toks) == 8:
            n = int(toks[4], 10)
            mask, value, patch = (bytes.fromhex(t) for t in toks[5:8])
            if n not in (2, 4) or {len(mask), len(value), len(patch)} != {n}:
                raise ValueError("policy line %d: field lengths" % lineno)
            rows.append(Row(rule=int(toks[1], 10), isa=_ISA_NAMES[toks[2]], target=_TGT_NAMES[toks[3]],
                            fault_len=n, patch_len=n, mask=mask, value=value, patch=patch))
        else:
            raise ValueError("policy line %d: cannot parse %r" % (lineno, raw))
    if version is None:
        raise ValueError("policy: no version line")
    return pack_policy(rows, version=version)


def shipped_policy(src: str | None = None) -> bytes:
    with open(os.path.join(src or src_dir(), POLICY_TXT)) as f:
        return compile_policy_text(f.read())


def crosscheck_policy_hash(src: str | None = None) -> dict:
    """Run wp1's own generator, read only (`python3 -B -I gen_ids.py --print` writes nothing:
    its main() returns after printing when --print is given [source: gen_ids.py]), and compare
    its policy_hash and verifier_hash with this module's independent computations."""
    src = src or src_dir()
    out = subprocess.run([sys.executable, "-B", "-I", os.path.join(src, "gen_ids.py"), "--print"],
                         check=True, capture_output=True, text=True, cwd="/").stdout
    theirs = dict(re.findall(r"^(\w+)\s+([0-9a-f]{64})$", out, re.M))
    ours = {"policy_hash": hashlib.sha256(shipped_policy(src)).hexdigest(),
            "verifier_hash": verifier_hash(src)}
    return {"wp1_gen_ids_print": theirs, "independent": ours,
            "policy_hash_equal": theirs.get("policy_hash") == ours["policy_hash"],
            "verifier_hash_equal": theirs.get("verifier_hash") == ours["verifier_hash"]}


# ----------------------------------------------------------------------------
# Compilation
# ----------------------------------------------------------------------------

def _which(cc: str) -> str | None:
    return shutil.which(cc)


def _cc_version(cc: str) -> str:
    return subprocess.run([cc, "--version"], capture_output=True, text=True).stdout.splitlines()[0]


def _run(cmd: list[str], cwd: str) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("build failed: %s\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))


def check_available(src: str | None = None) -> None:
    src = src or src_dir()
    missing = [p for p in SOURCES + HEADERS + [POLICY_TXT] if not os.path.isfile(os.path.join(src, p))]
    if missing:
        raise BuildUnavailable("wp1 patch-policy sources not found under %s (missing %s); set SQ0_PP_SRC"
                               % (src, ", ".join(missing)))
    cc = os.environ.get("CC", "gcc")
    if not _which(cc):
        raise BuildUnavailable("host C compiler %r not found" % cc)


def _objects(cc: str, flags: list[str], src: str, outdir: str) -> dict:
    objs = {}
    for rel in SOURCES:
        o = os.path.join(outdir, "obj", rel[:-2] + ".o")
        os.makedirs(os.path.dirname(o), exist_ok=True)
        _run([cc, *flags, "-c", rel, "-o", o], cwd=src)        # relative source path, as wp1's make
        objs[rel[:-2] + ".o"] = o
    return objs


def build(src: str | None = None, out: str | None = None, riscv: bool = True, sanitize: bool = True) -> dict:
    """Compile everything, write provenance.json, return it. Raises BuildUnavailable."""
    src, out = os.path.abspath(src or src_dir()), os.path.abspath(out or build_dir())
    check_available(src)
    cc = os.environ.get("CC", "gcc")
    os.makedirs(out, exist_ok=True)
    prov: dict = {"src_dir": src, "build_dir": out, "source": source_identity(src),
                  "verifier_hash_independent": verifier_hash(src)}
    pol = shipped_policy(src)
    with open(os.path.join(out, "policy_v0.bin"), "wb") as f:
        f.write(pol)
    prov["policy"] = {"path": os.path.join(out, "policy_v0.bin"), "sha256": hashlib.sha256(pol).hexdigest(),
                      "length": len(pol), "produced_by": "sq0h.gate1.patch_policy.build.compile_policy_text "
                      "(independent of wp1's gen_ids.py)"}

    # host shared object
    hdir = os.path.join(out, "host")
    hflags = CORE_CFLAGS + HOST_EXTRA
    objs = _objects(cc, hflags, src, hdir)
    so = os.path.join(hdir, "libsq0pp.so")
    _run([cc, "-shared", "-o", so, *objs.values()], cwd=out)
    prov["host"] = {"cc": cc, "cc_version": _cc_version(cc), "cflags": hflags, "ldflags": ["-shared"],
                    "so": so, "so_sha256": sha256_file(so),
                    "objects": {k: sha256_file(v) for k, v in objs.items()},
                    "parity_level": "S1 relative to the hypervisor's object (different build)"}

    if sanitize:
        sdir = os.path.join(out, "host-san")
        sobjs = _objects(cc, SAN_FLAGS, src, sdir)
        drv = os.path.join(sdir, "pp_driver")
        try:
            _run([cc, *SAN_FLAGS[:-3], "-o", drv, DRIVER_C, *sobjs.values()], cwd=out)
            prov["host_san"] = {"cflags": SAN_FLAGS, "driver": drv, "driver_sha256": sha256_file(drv)}
        except RuntimeError as e:                                 # sanitizer runtime missing
            prov["host_san"] = {"unavailable": str(e)[:400]}

    rv_cc = os.environ.get("RV_CC", "riscv64-linux-gnu-gcc")
    if riscv and _which(rv_cc):
        rdir = os.path.join(out, "riscv64")
        rflags = CORE_CFLAGS + RV_EXTRA
        robjs = _objects(rv_cc, rflags, src, rdir)
        drv = os.path.join(rdir, "pp_driver")
        _run([rv_cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-static", "-o", drv, DRIVER_C,
              *robjs.values()], cwd=out)
        prov["riscv64"] = {"cc": rv_cc, "cc_version": _cc_version(rv_cc), "cflags": rflags,
                           "objects": {k: sha256_file(v) for k, v in robjs.items()},
                           "driver": drv, "driver_sha256": sha256_file(drv),
                           "runner": shutil.which("qemu-riscv64"),
                           "parity_level": "S1 relative to vmm.bin (wp1 library flags, not Xvisor's)"}
    else:
        prov["riscv64"] = {"unavailable": "%s not found or disabled" % rv_cc}

    with open(os.path.join(out, "provenance.json"), "w") as f:
        json.dump(prov, f, indent=1, sort_keys=True)
    return prov


def load_provenance(out: str | None = None) -> dict | None:
    p = os.path.join(out or build_dir(), "provenance.json")
    if not os.path.isfile(p):
        return None
    with open(p) as f:
        return json.load(f)


if __name__ == "__main__":
    print(json.dumps(build(), indent=1, sort_keys=True))
