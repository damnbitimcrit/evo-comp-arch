"""Appending to this session's measurement log,
`evidence/measurement-log/ref-impl.jsonl`.

The schema is owned by the Experimental framework session. New records are
**v1** (`append_v1`; schema `measurement-log/1`, ws/exp-framework @ 59bee8c,
`evidence/measurement-log/schema/v1.json`): dispersion goes in `stats`, the
bound in `uncertainty` with a named kind (`ci` names its estimand, method,
level, n and stopping rule), and `cost` places a record in the cost model.
`validate_with_expfw()` runs exp-framework's own validator on the file from its
read-only worktree. `append` (v0) is kept only for reading old code paths.

Records are append-only; IDs are `M-ref-impl-NNNN`, allocated under a file
lock so that parallel writers never collide. Statistics helpers return
intervals with their method named, so that no measurement is a bare number
(owner's reporting rule: intervals and justified sample sizes).
"""
from __future__ import annotations

import fcntl
import json
import math
import os
import platform
import re
import subprocess
from datetime import date

import numpy as np

TAG = "ref-impl"
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
LOG_PATH = os.environ.get("ECA_MLOG_PATH",
                          os.path.join(REPO_ROOT, "evidence", "measurement-log", f"{TAG}.jsonl"))
_ID_RE = re.compile(r"^M-ref-impl-(\d{4,})$")


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "-C", REPO_ROOT, "rev-parse", "HEAD"],
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


def git_dirty() -> bool:
    try:
        out = subprocess.check_output(["git", "-C", REPO_ROOT, "status", "--porcelain", "--", "implementation/eca"],
                                      text=True, stderr=subprocess.DEVNULL)
        return bool(out.strip())
    except Exception:
        return True


def environment(**extra) -> dict:
    cpu = "unknown"
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    env = {
        "host": f"{cpu}, {os.cpu_count()} vCPU, Linux container in a KVM VM",
        "python": platform.python_version(),
        "numpy": np.__version__,
        "sq0_commit": git_commit(),
        "worktree_dirty": git_dirty(),
        "OPENBLAS_NUM_THREADS": os.environ.get("OPENBLAS_NUM_THREADS", "unset"),
    }
    env.update(extra)
    return env


def append(subject: str, metric: str, value, unit: str, uncertainty: dict, cls: str,
           command: str, *, prototype_limit: str | None = None, notes: str | None = None,
           supersedes: str | None = None, env_extra: dict | None = None, path: str | None = None) -> str:
    """Append one record; returns its ID."""
    path = path or LOG_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            last = 0
            for line in f:
                line = line.strip()
                if not line:
                    continue
                m = _ID_RE.match(json.loads(line).get("id", ""))
                if m:
                    last = max(last, int(m.group(1)))
            rid = f"M-{TAG}-{last + 1:04d}"
            rec = {"schema": "measurement-log/0", "id": rid, "date": date.today().isoformat(),
                   "workstream": TAG, "subject": subject, "metric": metric, "value": value,
                   "unit": unit, "uncertainty": uncertainty, "class": cls, "command": command,
                   "environment": environment(**(env_extra or {}))}
            if prototype_limit:
                rec["prototype_limit"] = prototype_limit
            if supersedes:
                rec["supersedes"] = supersedes
            if notes:
                rec["notes"] = notes
            f.seek(0, os.SEEK_END)
            f.write(json.dumps(rec, sort_keys=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return rid


# ------------------------------------------------------------ statistics --
def _log_binom_pmf(i: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 0.0 if i == 0 else -math.inf
    if p >= 1.0:
        return 0.0 if i == n else -math.inf
    return (math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
            + i * math.log(p) + (n - i) * math.log1p(-p))


def _binom_cdf(k: int, n: int, p: float = 0.5) -> float:
    """P[B <= k] for B ~ Bin(n, p), summed in log space (no overflow for large n)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    logs = [_log_binom_pmf(i, n, p) for i in range(k + 1)]
    m = max(logs)
    if m == -math.inf:
        return 0.0
    return min(1.0, math.exp(m) * math.fsum(math.exp(x - m) for x in logs))


def median_ci(samples, conf: float = 0.95) -> dict:
    """Distribution-free confidence interval for the median from order
    statistics (binomial), valid for i.i.d. samples of any continuous
    distribution. Returns the uncertainty object for the log."""
    x = np.sort(np.asarray(samples, dtype=np.float64))
    n = len(x)
    if n < 6:
        raise ValueError("need at least 6 samples for a 95% median interval")
    alpha = 1 - conf
    # largest k with P[B <= k-1] <= alpha/2, B ~ Bin(n, 1/2): interval [x_(k), x_(n-k+1)]
    k = 0
    while _binom_cdf(k, n) <= alpha / 2:
        k += 1
    lo, hi = x[k - 1] if k >= 1 else x[0], x[n - k] if k >= 1 else x[-1]
    achieved = 1 - 2 * _binom_cdf(k - 1, n) if k >= 1 else 1.0
    return {"kind": "interval.abs", "lo": float(lo), "hi": float(hi),
            "method": f"order-statistic CI for the median, n={n}, nominal {conf:g}, achieved {achieved:.4f}",
            "n": n}


def proportion_ci(successes: int, n: int, conf: float = 0.95) -> dict:
    """Clopper-Pearson (exact) interval for a rate, by bisection on the
    binomial CDF (no SciPy)."""
    alpha = 1 - conf
    lo = 0.0 if successes == 0 else _cp_lower(successes, n, alpha)
    hi = 1.0 if successes == n else _cp_upper(successes, n, alpha)
    return {"kind": "interval.abs", "lo": lo, "hi": hi,
            "method": f"Clopper-Pearson {conf:g}, {successes}/{n}", "n": n}


def _cp_lower(k: int, n: int, alpha: float) -> float:
    # P[X >= k | p] = alpha/2 (bisection; 100 steps reach binary64 resolution)
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        tail = 1 - _binom_cdf(k - 1, n, mid)
        if tail < alpha / 2:
            lo = mid
        else:
            hi = mid
    return lo


def _cp_upper(k: int, n: int, alpha: float) -> float:
    # P[X <= k | p] = alpha/2
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _binom_cdf(k, n, mid) > alpha / 2:
            lo = mid
        else:
            hi = mid
    return hi


def samples_for_zero_failures(p_max: float, conf: float = 0.95) -> int:
    """Smallest n such that observing 0 failures in n trials bounds the
    failure rate below p_max with the given confidence ((1-p)^n <= 1-conf)."""
    return math.ceil(math.log(1 - conf) / math.log(1 - p_max))


# --------------------------------------------------------------- v1 --
SCHEMA_V1 = "measurement-log/1"
FIXED_N = "fixed in advance"


def ci_median(samples, level: float = 0.95) -> dict:
    """v1 `ci` for the median: distribution-free order-statistic interval."""
    u = median_ci(samples, level)
    return {"kind": "ci", "estimand": "median", "lo": u["lo"], "hi": u["hi"], "level": level,
            "method": u["method"], "n": u["n"], "stopping": FIXED_N, "derivation": "measured",
            "assumptions": "independent, identically distributed runs"}


def ci_proportion(successes: int, n: int, level: float = 0.95) -> dict:
    u = proportion_ci(successes, n, level)
    return {"kind": "ci", "estimand": "proportion", "lo": u["lo"], "hi": u["hi"], "level": level,
            "method": "Clopper-Pearson (exact binomial)", "n": n, "stopping": FIXED_N,
            "derivation": "measured", "assumptions": "independent trials"}


def stats_of(samples, warmup: int = 0, keep_samples: bool = False) -> dict:
    x = np.asarray(samples, dtype=np.float64)
    st = {"n": int(x.size), "warmup": int(warmup), "mean": float(x.mean()), "median": float(np.median(x)),
          "sd": float(x.std(ddof=1)) if x.size > 1 else 0.0, "min": float(x.min()), "max": float(x.max()),
          "q1": float(np.percentile(x, 25)), "q3": float(np.percentile(x, 75))}
    st["cv"] = st["sd"] / abs(st["mean"]) if st["mean"] else 0.0
    if keep_samples:
        st["samples"] = [float(v) for v in x]
    return st


def append_v1(subject: str, metric: str, value, unit: str, uncertainty: dict, cls: str, command,
              *, cost: dict | None = None, stats: dict | None = None, seeds: list | None = None,
              noise: dict | None = None, prototype_limit: str | None = None, notes: str | None = None,
              refs: list | None = None, detail: dict | None = None, supersedes: str | None = None,
              env_extra: dict | None = None, path: str | None = None) -> str:
    """Append one v1 record under the file lock; returns its ID."""
    from datetime import datetime, timezone
    from eca import __version__
    path = path or LOG_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    now = datetime.now(timezone.utc)
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            last = 0
            for line in f:
                line = line.strip()
                if line:
                    m = _ID_RE.match(json.loads(line).get("id", ""))
                    if m:
                        last = max(last, int(m.group(1)))
            rid = f"M-{TAG}-{last + 1:04d}"
            rec = {"schema": SCHEMA_V1, "id": rid, "date": now.date().isoformat(),
                   "time": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "workstream": TAG, "subject": subject,
                   "metric": metric, "value": value, "unit": unit, "uncertainty": uncertainty, "class": cls,
                   "command": command, "environment": environment(**(env_extra or {}))}
            for k, v in (("stats", stats), ("noise", noise), ("seeds", seeds), ("cost", cost),
                         ("prototype_limit", prototype_limit), ("supersedes", supersedes), ("notes", notes),
                         ("refs", refs), ("detail", detail)):
                if v is not None:
                    rec[k] = v
            rec["writer"] = {"tool": "eca.mlog", "version": __version__, "commit": git_commit()}
            f.seek(0, os.SEEK_END)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return rid


EXPFW_WORKTREE = os.environ.get("ECA_EXPFW_WORKTREE", os.path.join(os.path.dirname(REPO_ROOT), "sq0-expfw"))


def validate_with_expfw(path: str | None = None) -> tuple[int, str]:
    """Run exp-framework's v1 validator on a log file (needs a worktree of
    ws/exp-framework at EXPFW_WORKTREE). Returns (exit code, output)."""
    harness = os.path.join(EXPFW_WORKTREE, "implementation", "harness")
    p = subprocess.run(["python3", "-m", "sq0h.mlog", "validate", os.path.abspath(path or LOG_PATH)],
                       cwd=harness, env=dict(os.environ, PYTHONPATH="."), capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr
