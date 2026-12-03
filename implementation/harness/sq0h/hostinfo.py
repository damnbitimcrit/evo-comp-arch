"""Environment capture and version pins for measurement-log records."""
from __future__ import annotations

import os
import platform
import subprocess

from sq0h.mlog.core import repo_root

#: Versions the harness is pinned to (implementation/harness/requirements.txt).
PINS = {"numpy": "2.5.3", "scipy": "1.16.3", "jsonschema": "4.26.0", "mpmath": "1.4.1", "pytest": "9.1.1"}

#: Thread-count variables that change BLAS timing and summation order.
THREAD_VARS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def _git(*args) -> str:
    try:
        return subprocess.check_output(["git", "-C", repo_root(), *args], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def sq0_commit() -> str:
    return _git("rev-parse", "HEAD")


def worktree_dirty(paths=("implementation/harness", "evidence/workloads")) -> bool:
    out = _git("status", "--porcelain", "--", *paths)
    return out == "unknown" or bool(out)


def loaded_repo_files(extra=()) -> list[str]:
    """Repository files the current process has loaded (Python modules under the
    repo root), plus `extra` paths. Used to check that what a run executes is
    committed, rather than refusing on any untracked file anywhere."""
    import sys
    root = repo_root()
    out = set()
    for m in list(sys.modules.values()):
        f = getattr(m, "__file__", None)
        if f and os.path.abspath(f).startswith(root + os.sep) and "site-packages" not in f:
            out.add(os.path.relpath(os.path.abspath(f), root))
    for e in extra:
        out.add(os.path.relpath(os.path.abspath(e), root))
    return sorted(out)


def uncommitted(paths) -> list[str]:
    """Those of `paths` (repo-relative) that are untracked or differ from HEAD."""
    paths = list(paths)
    if not paths:
        return []
    out = _git("status", "--porcelain", "--untracked-files=all", "--", *paths)
    if out == "unknown":
        return paths
    return sorted({line[3:].strip() for line in out.splitlines() if line.strip()})


def cpu_model() -> str:
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def mem_gib() -> float:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1048576, 1)
    except OSError:
        pass
    return float("nan")


def host_string() -> str:
    kvm = "KVM device present" if os.path.exists("/dev/kvm") else "no /dev/kvm"
    return f"{cpu_model()}, {os.cpu_count()} vCPU, {mem_gib()} GiB RAM, Linux {platform.release()} container in a VM, {kvm}"


def versions() -> dict:
    v = {"python": platform.python_version()}
    for mod in ("numpy", "scipy", "jsonschema", "mpmath"):
        try:
            m = __import__(mod)
            v[mod] = m.__version__
        except Exception:
            v[mod] = "absent"
    return v


def pin_mismatches() -> dict:
    v = versions()
    return {k: {"pinned": p, "found": v.get(k)} for k, p in PINS.items() if k in v and v.get(k) != p}


def environment(**extra) -> dict:
    from sq0h import __version__
    env = {
        "host": host_string(),
        "sq0_commit": sq0_commit(),
        "worktree_dirty": worktree_dirty(),
        "harness": f"sq0h {__version__}",
        **versions(),
        "threads": {k: os.environ.get(k, "unset") for k in THREAD_VARS},
    }
    env.update(extra)
    return env
