"""Derived independence, relative to a fault model (owner decision
D-ref-impl-01 and its amendment 1).

Independence is not a property of two engines. It is a property of two
components **with respect to a fault model**: for each fault class, whether
one fault can both corrupt a result and make the check accept it.
`eca.verifier` 1.0.0-draft.1 §3 instead compares self-declared lineage
strings; this module replaces that test and is stricter wherever the two
differ in the direction of claiming independence.

Five rules:

1. **Profiles are derived by the runtime, never declared.** For an
   in-process Python plug-in: process and host, hardware design (ISA, CPU
   model, microcode), OS, interpreter, the external libraries its code
   imports (versions, BLAS build), every source module it can be shown to
   run (by content hash, rule 2), the specifications it rests on (vendored
   specification references in its code closure, its operations' or
   methods' specification sections, the contracts it speaks), the assumptions
   it relies on (IEEE binary64 semantics, the process's floating-point
   control state), and its authorship (git history). A remote or physical
   engine would get its host and hardware atoms from the transport.
   Declarations can only add atoms (monotone): a declared shared lineage or
   specification counts against independence; nothing a component declares
   can remove a shared cause. A verifier's method name and its declared
   `needs` are declarations too: they can add a common cause, and a verdict
   that rests on them stays at derivation `claimed` (rule 3) [reasoned].

2. **Relevance per fault class, direct and indirect.** Each registered fault
   class names the dependency categories through which one fault could reach
   both the production and the checking path (direct causes: shared state,
   hardware, toolchain, library, code) or influence both without being on
   either path (indirect causes: shared specifications, assumptions,
   environment, authorship). Transient hardware faults are *not* excluded on
   shared hardware: they propagate through shared state (one process, the
   same input buffers) and correlated environment (one host, overlapping in
   time). Path overlap is taken from each plug-in's **code closure**: its
   static import closure (import statements anywhere in the source, and
   attribute chains on imported packages), names resolved through the
   modules the process actually loaded, and the modules the loaded plug-in
   holds references to (load-time runtime atoms). That closure is a **lower
   bound** of the code a plug-in can execute, not an over-approximation
   [reasoned; review finding IND-3 showed a dynamic import hiding the
   producer's module]. Code reached through dynamic loading cannot be derived
   from source, so every dynamic-loading construct found in the closure
   (`importlib`, `__import__`, `exec`, `eval`, `compile`, `sys.modules`,
   `pickle`, `marshal`, `ctypes`, `runpy`, the plug-in loader, ...) is an
   *underivable* module atom, and an underivable atom counts as a common
   cause for every class that reads code (`shared-code`,
   `producer-algorithm`). The one exception is `eca/formalref.py`, whose
   loads of the vendored specification references the closure follows
   explicitly. Still invisible, and a known gap of this prototype
   [reasoned]: code reached only at call time through `getattr` chains, and
   code run through objects the check is handed (Value methods, the
   boundary's decoder).

3. **Two algorithms on one machine can be independent against algorithmic
   errors.** A check that tests a *defining property* of the result
   (residual, exact recompute) detects a wrong result whatever algorithm
   produced it, so for the class `producer-algorithm` it is independent of
   the producer, *if the check is what it declares*. The method name is a
   declaration, so the runtime first derives what it can: the verifier's
   code closure contains no module of the producer's own plug-in package
   (compared by content hash, so a renamed copy counts); the check consumes
   no artifact the producer computed (the declared `needs`, plus what the
   boundary actually delivered when the caller passes `delivered`); and
   neither closure is underivable. If all hold, the class is clear at
   derivation `claimed`, because it still rests on the declared method,
   until measured correlation evidence for this pair, op and method checks
   it (rule 5). Sub-computations the two share are covered by the code and
   library classes, separately [reasoned].

4. **The fault model is set by the requester or governance.** Components may
   propose additional classes (the model only widens); they cannot narrow the
   required coverage. A class name this registry does not know cannot be
   evaluated and counts as a common cause. An empty model is rejected:
   independence against no class is vacuous. The model also names, per
   class, the fault distribution measured evidence must have been taken
   under.

5. **Evidence: low correlation under tested conditions.** "No shared cause
   found" is *modelled* (or *claimed*, rule 3). *Measured* means a
   failure-correlation campaign for this pair and class (the verifier saw N
   faulty outputs of the producer and missed k) whose tested conditions match
   the present ones: the derived identity of both components (content hash
   of each code closure, their library and interpreter atoms), the declared
   versions, both hosts' hardware and OS, the op and method checked, the
   workload family, and the fault distribution the fault model names for the
   class. Evidence that does not state one of these is refused. The content
   hashes are unkeyed: they detect that the present code differs from the
   code an authentic evidence record names, and accidental corruption; they
   do not authenticate the record itself, which anyone able to rewrite it can
   restate [reasoned]. The miss-rate upper limit is recomputed here from
   trials and misses: the upper end of the two-sided Clopper-Pearson
   interval (`eca.mlog.proportion_ci`) at a governance-set level, default
   0.95 (one-sided coverage at least 0.975) [source: eca/mlog.py]. A
   supplied `miss_upper` is not used. A campaign too small to reach the
   threshold even with zero misses is refused with the size it would need
   (368 trials for 0.01 at 0.95 [computed: tests/test_review_independence.py]).
   The interval assumes independent trials; reused instances (clustering) are
   reported, not modelled. It is evidence of low correlation under those
   conditions, never universal independence.

Hardware diversity is an asset: `diversity()` counts the classes without a
common cause, so a policy can place a check on the most different host
available (another ISA, OS and numerical library beats an identical server).

Prototype consequence, stated rather than hidden: every component here runs
in one Python process on one host with one NumPy/OpenBLAS build, written by
one model family, so only classes such as `producer-algorithm` can come out
clear, and that one at derivation `claimed` without measured evidence; under
the governance default (every class) no pair is independent.
"""
from __future__ import annotations

import ast
import collections
import functools
import hashlib
import importlib.metadata
import json
import numbers
import os
import platform
import site
import socket
import subprocess
import sys
import sysconfig
import types
from dataclasses import dataclass, field

import numpy as np

from eca import mlog

DERIVATIONS = ("claimed", "modelled", "measured", "certified")

# Confidence level of the recomputed miss-rate interval of correlation
# evidence. Governance sets it (D-ref-impl-01 am. 1 item 6); `derive` takes
# another level only from its caller, never from the evidence.
EVIDENCE_CONFIDENCE = 0.95

# Every tested condition evidence must state, and derive compares with the
# present check (rule 5).
EVIDENCE_CONDITIONS = ("producer_version", "verifier_version", "hardware", "producer_code", "verifier_code",
                       "producer_stack", "verifier_stack", "producer_config", "verifier_config", "op", "method",
                       "workload_family", "fault_distribution")


# --------------------------------------------------------- fault classes --
@dataclass(frozen=True)
class FaultClass:
    name: str
    kind: str                         # 'direct' | 'indirect' | 'algorithmic'
    categories: tuple[str, ...]       # dependency categories that can carry a common cause
    description: str


REGISTRY: dict[str, FaultClass] = {f.name: f for f in (
    FaultClass("transient-hardware", "direct", ("process", "input-state", "environment"),
               "a transient upset (bit flip, timing glitch) reaching both paths through shared state "
               "or a correlated environment (same host and time window)"),
    FaultClass("systematic-hardware", "direct", ("hardware-design",),
               "a design or manufacturing defect of a processor or memory design (an FDIV-class bug)"),
    FaultClass("toolchain", "direct", ("os", "interpreter"),
               "a defect in the operating system, C library, interpreter or compiler both run on"),
    FaultClass("numeric-library", "direct", ("library",),
               "a defect in a numerical library or its build (NumPy, BLAS) on both paths"),
    FaultClass("shared-code", "direct", ("module",),
               "a defect in source code both paths execute (identified by content hash)"),
    FaultClass("producer-algorithm", "algorithmic", ("algorithm",),
               "an error in the producer's method or its implementation that the check might share"),
    FaultClass("specification", "indirect", ("specification",),
               "a defect or ambiguity in a specification both implement"),
    FaultClass("assumption", "indirect", ("assumption",),
               "a violated assumption both rely on (floating-point semantics or mode, input correctness)"),
    FaultClass("authorship", "indirect", ("author", "model-family", "lineage"),
               "the same people or model family reading the same text the same wrong way"),
)}

# Verifier methods that test a defining property of the result, so their
# verdict does not depend on how the producer computed it (eca.verifier §4).
# A method name is the verifier's declaration (rule 3).
PROPERTY_CHECKS = {"residual-rigal-gaches", "residual-approx-inverse", "residual-condition-estimate",
                   "exact-recompute", "patch-policy"}
# Needs that carry the producer's own computation into the check.
PRODUCER_ARTIFACT_NEEDS = {"factorization", "reexecution", "seed"}

# Specification sections an operation's semantics or a method's correctness rests on.
SPEC_OF = {
    "arith.add": ("eca.engine§4", "uncertainty§6.2"), "arith.mul": ("eca.engine§4", "uncertainty§6.2"),
    "linalg.matvec": ("eca.engine§4", "uncertainty§6.2"), "linalg.matmul": ("eca.engine§4", "uncertainty§6.2"),
    "linalg.solve": ("eca.engine§4", "uncertainty§6.3"), "convert": ("eca.engine§4", "uncertainty§6.2"),
    "residual-rigal-gaches": ("uncertainty§6.3", "uncertainty§7"),
    "residual-approx-inverse": ("uncertainty§6.3", "uncertainty§7"),
    "residual-condition-estimate": ("uncertainty§6.3", "uncertainty§7"),
    "exact-recompute": ("uncertainty§6.2", "uncertainty§7"),
}


@dataclass(frozen=True)
class FaultModel:
    """The classes independence must cover. `required` comes from the
    requester or governance; components may only add `proposed` classes.
    `distributions` names, per class, the fault distribution (an id) that
    measured evidence must have been taken under (rule 5); a class without
    one cannot be upgraded by evidence."""
    required: tuple[str, ...]
    source: str                                   # 'requester' | 'governance'
    proposed: tuple[tuple[str, str], ...] = ()    # (class, proposing component id)
    distributions: tuple[tuple[str, str], ...] = ()   # (class, fault-distribution id)

    def __post_init__(self):
        if self.source not in ("requester", "governance"):
            raise ValueError("only the requester or governance sets a fault model")
        if not self.required:
            raise ValueError("a fault model names at least one fault class: independence against none is vacuous")
        dist, seen = [], set()
        for item in self.distributions:
            if (not isinstance(item, (tuple, list)) or len(item) != 2
                    or not all(isinstance(x, str) and x.strip() for x in item)):
                raise ValueError("distributions: (fault class, non-empty fault-distribution id) pairs")
            if item[0] in seen:
                raise ValueError(f"fault distribution for {item[0]!r} stated twice")
            seen.add(item[0])
            dist.append((item[0], item[1]))
        object.__setattr__(self, "distributions", tuple(dist))

    def propose(self, classes, by: str) -> "FaultModel":
        """A component proposes classes: the model widens, never narrows."""
        add = tuple((c, by) for c in classes if c not in self.effective())
        return FaultModel(self.required, self.source, self.proposed + add, self.distributions)

    def effective(self) -> tuple[str, ...]:
        out = list(self.required)
        for c, _ in self.proposed:
            if c not in out:
                out.append(c)
        return tuple(out)

    def distribution(self, fault_class: str) -> str | None:
        return dict(self.distributions).get(fault_class)


GOVERNANCE_DEFAULT = FaultModel(tuple(REGISTRY), "governance")


# ------------------------------------------------------------- profiles --
@dataclass
class DependencyProfile:
    component_id: str
    kind: str = "engine"                                  # 'engine' | 'verifier'
    version: str = ""
    atoms: dict[str, set[str]] = field(default_factory=dict)
    derived_from: dict[str, str] = field(default_factory=dict)
    methods: dict[str, set[str]] = field(default_factory=dict)   # op -> verifier methods
    needs: dict[str, set[str]] = field(default_factory=dict)     # method -> needs
    # Module atoms of the component's own plug-in package (the directories of
    # its binding file and manifest): where its own algorithm lives (rule 3).
    own_modules: set[str] = field(default_factory=set)
    # category -> why it cannot be derived (a dynamic load in the code
    # closure). An underivable category counts as a common cause (rule 2).
    underivable: dict[str, list[str]] = field(default_factory=dict)

    def add(self, category: str, atom: str, how: str) -> None:
        self.atoms.setdefault(category, set()).add(atom)
        self.derived_from.setdefault(category, how)

    def mark_underivable(self, category: str, why: str) -> None:
        self.underivable.setdefault(category, []).append(why)

    def hardware_signature(self) -> str:
        return "|".join(sorted(self.atoms.get("hardware-design", set())) +
                        sorted(self.atoms.get("os", set())))

    def code_identity(self) -> str | None:
        """SHA-256 over the sorted module atoms (each a content hash), or None
        when the code closure is underivable or empty. Unkeyed: it detects a
        change of code, not a forged evidence record (rule 5)."""
        mods = self.atoms.get("module")
        if not mods or self.underivable.get("module"):
            return None
        return hashlib.sha256("\n".join(sorted(mods)).encode()).hexdigest()

    def config_identity(self) -> str | None:
        """SHA-256 over the sorted configuration atoms: the descriptor as
        loaded, the instance configuration, and the content of every file in
        the plug-in's own directories. None when not derivable or not stated
        (a hand-built profile must state it). Unkeyed, like code_identity."""
        conf = self.atoms.get("configuration")
        if not conf or self.underivable.get("configuration"):
            return None
        return hashlib.sha256("\n".join(sorted(conf)).encode()).hexdigest()

    def stack(self) -> list[str] | None:
        """Interpreter and library atoms (versions, BLAS build), or None when
        there are none or a library's version or BLAS build is not derivable
        (a library upgrade would then go unnoticed, rule 5)."""
        libs = self.atoms.get("library", ())
        if any(_unknown_library(a) for a in libs):
            return None
        out = (sorted(f"interpreter:{a}" for a in self.atoms.get("interpreter", ())) +
               sorted(f"library:{a}" for a in libs))
        return out or None


def _unknown_library(atom: str) -> bool:
    return atom.endswith("==unknown") or atom in ("blas:unknown", "blas:None-None")


_ECA_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # .../eca (the package)
_REPO_ROOT = os.path.abspath(os.path.join(_ECA_ROOT, "..", "..", ".."))
_FORMALREF = os.path.join(_ECA_ROOT, "formalref.py")

# Dynamic-loading constructs (rule 2). A static scan finds the common forms;
# it is itself a lower bound.
_DYN_NAMES = frozenset({"__import__", "exec", "eval", "compile", "__builtins__"})
_DYN_ATTRS = frozenset({"import_module", "spec_from_file_location", "spec_from_loader", "module_from_spec",
                        "exec_module", "load_module", "run_module", "run_path", "reload", "__import__",
                        "SourceFileLoader", "_load", "exec", "eval", "ProcessPoolExecutor",
                        # the process's module table, reached through any module that holds sys
                        "sys", "modules", "meta_path", "path_hooks", "path_importer_cache",
                        # introspection that reaches other modules' objects without importing them
                        "__subclasses__", "__globals__", "__builtins__", "__code__", "__closure__",
                        "cell_contents", "__dict__", "__self__", "__reduce__", "__reduce_ex__",
                        "_getframe", "_current_frames", "f_globals", "f_locals", "f_builtins", "f_back",
                        "gi_frame", "cr_frame", "ag_frame", "tb_frame"})
_DYN_SYS_ATTRS = frozenset({"modules", "meta_path", "path_hooks", "path_importer_cache"})
# Launching another process runs code no closure of this one shows.
_DYN_OS_ATTRS = frozenset({"system", "popen", "fork", "forkpty", "startfile", "posix_spawn", "posix_spawnp",
                           "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
                           "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe"})
_OS_MODULES = frozenset({"os", "posix", "nt"})
_DYN_MODULES = frozenset({"importlib", "imp", "runpy", "pkgutil", "zipimport", "builtins", "pickle", "_pickle",
                          "marshal", "ctypes", "cffi", "code", "codeop", "shelve", "dill", "cloudpickle",
                          "gc", "inspect", "subprocess", "_posixsubprocess", "multiprocessing", "pty"})
# A string constant naming one of these (getattr(f, "__globals__"), g["sys"]).
_DYN_STRINGS = _DYN_NAMES | _DYN_ATTRS


def _within(path: str, directory: str) -> bool:
    return path == directory or path.startswith(directory.rstrip(os.sep) + os.sep)


@dataclass(frozen=True)
class _Scan:
    imports: frozenset            # module names imported (with parent packages)
    candidates: frozenset         # dotted attribute chains on imported names (resolved to files only)
    dynamic: tuple                # (line, construct) dynamic-loading uses


_SCANS: dict[tuple[str, str], _Scan] = {}


def _scan_source(path: str, data: bytes) -> _Scan:
    try:
        tree = ast.parse(data.decode("utf-8"), filename=path)
    except (SyntaxError, UnicodeDecodeError, ValueError) as e:
        return _Scan(frozenset(), frozenset(), ((0, f"unparsable source ({type(e).__name__})"),))
    imports, dynamic, bound = set(), [], {}

    def prefixes(name):
        parts = name.split(".")
        return {".".join(parts[:i]) for i in range(1, len(parts) + 1)}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imports |= prefixes(a.name)
                bound[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
                if a.name.split(".")[0] in _DYN_MODULES:
                    dynamic.append((node.lineno, f"import {a.name}"))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imports |= prefixes(node.module)
            for a in node.names:
                imports.add(f"{node.module}.{a.name}")
                bound[a.asname or a.name] = f"{node.module}.{a.name}"
            if node.module.split(".")[0] in _DYN_MODULES:
                dynamic.append((node.lineno, f"from {node.module} import ..."))
            if node.module == "sys" and any(a.name in _DYN_SYS_ATTRS for a in node.names):
                dynamic.append((node.lineno, "from sys import modules/meta_path"))
            if any(a.name in _DYN_ATTRS or a.name in _DYN_NAMES for a in node.names):
                dynamic.append((node.lineno, f"from {node.module} import a loader"))
            if node.module in _OS_MODULES and any(a.name in _DYN_OS_ATTRS for a in node.names):
                dynamic.append((node.lineno, f"from {node.module} import a process launcher"))
        elif isinstance(node, ast.ImportFrom) and node.level > 0:
            dots = "." * node.level
            imports.add(dots + (node.module or ""))
            for a in node.names:
                imports.add(dots + (f"{node.module}." if node.module else "") + a.name)
        elif isinstance(node, ast.Name) and node.id in _DYN_NAMES:
            dynamic.append((node.lineno, node.id))
        elif isinstance(node, ast.Attribute):
            if node.attr in _DYN_ATTRS:
                dynamic.append((node.lineno, node.attr))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in _DYN_STRINGS:
            dynamic.append((node.lineno, f"string {node.value!r}"))
    candidates = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and node.attr in _DYN_OS_ATTRS and isinstance(node.value, ast.Name)
                and bound.get(node.value.id, node.value.id) in _OS_MODULES):
            dynamic.append((node.lineno, f"{node.value.id}.{node.attr} (another process)"))
        if isinstance(node, ast.Attribute):
            chain, cur = [], node
            while isinstance(cur, ast.Attribute):
                chain.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name) and cur.id in bound:
                base = bound[cur.id]
                for i in range(1, len(chain) + 1):
                    candidates.add(base + "." + ".".join(reversed(chain[-i:])))
    return _Scan(frozenset(imports), frozenset(candidates - imports), tuple(sorted(set(dynamic))))


def _read(path: str) -> tuple[bytes, str]:
    with open(path, "rb") as f:
        data = f.read()
    return data, hashlib.sha256(data).hexdigest()[:16]


def _scan(path: str) -> _Scan:
    data, digest = _read(path)
    key = (path, digest)
    sc = _SCANS.get(key)
    if sc is None:
        sc = _SCANS[key] = _scan_source(path, data)
    return sc


def _imports_of(path: str) -> set[str]:
    return set(_scan(path).imports)


def _module_file(base: str, parts: list[str]) -> str | None:
    for i in range(len(parts), 0, -1):
        cand = os.path.join(base, *parts[:i])
        for f in (cand + ".py", os.path.join(cand, "__init__.py")):
            if os.path.isfile(f):
                return f
    return None


def _eca_module_file(name: str) -> str | None:
    parts = name.split(".")
    if parts[0] != "eca":
        return None
    base = os.path.join(os.path.dirname(_ECA_ROOT), *parts)
    for cand in (base + ".py", os.path.join(base, "__init__.py")):
        if os.path.isfile(cand):
            return cand
    return None


_VENDOR = os.path.join(_ECA_ROOT, "vendor")


@functools.lru_cache(maxsize=None)
def _source_dirs(root: str) -> tuple[str, ...]:
    """Directories under a vendored snapshot that hold Python source, sorted."""
    out = []
    for d, subdirs, files in os.walk(root):
        subdirs[:] = sorted(x for x in subdirs if x != "__pycache__")
        if any(x.endswith(".py") for x in files) or subdirs:
            out.append(d)
    return tuple(sorted(out))


def _library_roots() -> tuple[str, ...]:
    roots = set()
    paths = sysconfig.get_paths()
    for k in ("stdlib", "platstdlib", "purelib", "platlib"):
        if paths.get(k):
            roots.add(os.path.abspath(paths[k]))
    try:
        roots.update(os.path.abspath(p) for p in site.getsitepackages())
        roots.add(os.path.abspath(site.getusersitepackages()))
    except Exception:
        pass
    return tuple(sorted(roots))


_LIB_ROOTS = _library_roots()


def _classify_file(f: str, top: str) -> tuple[str, str]:
    f = os.path.abspath(f)
    parts = f.split(os.sep)
    if any(_within(f, r) for r in _LIB_ROOTS) or "site-packages" in parts or "dist-packages" in parts:
        return "library", top
    if f.endswith(".py"):
        return "file", f
    return "native", f


def _loaded(name: str) -> tuple[str, str] | None:
    """Resolve through the modules this process actually loaded (runtime)."""
    parts = name.split(".")
    for i in range(len(parts), 0, -1):
        mod = sys.modules.get(".".join(parts[:i]))
        f = getattr(mod, "__file__", None) if mod is not None else None
        if isinstance(f, str):
            return _classify_file(f, parts[0])
    return None


def _resolve(name: str, importer: str, *, file_only: bool = False) -> tuple[str, str | None]:
    """('file', path) | ('library', top) | ('native', path) | ('none', None)."""
    if name.startswith("."):
        level = len(name) - len(name.lstrip("."))
        base = os.path.dirname(importer)
        for _ in range(level - 1):
            base = os.path.dirname(base)
        rel = name[level:]
        f = _module_file(base, rel.split(".")) if rel else None
        return ("file", f) if f else ("none", None)
    parts = name.split(".")
    top = parts[0]
    if top == "eca":
        f = _eca_module_file(name)
        return ("file", f) if f else ("none", None)
    local = _module_file(os.path.dirname(importer), parts)
    if local:
        return "file", local
    if top in sys.stdlib_module_names:
        return "none", None
    # Static resolution first, so that a profile does not depend on what the
    # process happened to load before: a package in an enclosing directory
    # of the repository, then a module of the same vendored snapshot (the
    # vendored references import each other by bare name via sys.path).
    if _within(importer, _REPO_ROOT):
        d = os.path.dirname(importer)
        while _within(d, _REPO_ROOT):
            f = _module_file(d, parts)
            if f:
                return "file", f
            if d == _REPO_ROOT:
                break
            d = os.path.dirname(d)
    if _within(importer, _VENDOR) and importer != _VENDOR:
        snapshot = os.path.join(_VENDOR, os.path.relpath(importer, _VENDOR).split(os.sep)[0])
        for d in _source_dirs(snapshot):
            f = _module_file(d, parts)
            if f:
                return "file", f
    # Then the module the process actually loaded under this name (runtime).
    hit = _loaded(name)
    if hit is not None and (hit[0] == "file" or not file_only):
        return hit
    return ("none", None) if file_only else ("library", top)


def _closure_scan(entry_files: list[str]) -> tuple[set[str], set[str], list[tuple[str, int, str]]]:
    """Transitive source files (this package, plug-in files, repository-local
    packages), external top-level packages, and dynamic-loading uses
    (file, line, construct). formalref's dynamic loads of the vendored
    specification references are followed explicitly, so they are not
    reported."""
    seen, external, dynamic, todo = set(), set(), [], list(entry_files)
    while todo:
        f = os.path.abspath(todo.pop())
        if f in seen or not os.path.isfile(f):
            continue
        seen.add(f)
        sc = _scan(f)
        if f == _FORMALREF:
            vend = os.path.join(_ECA_ROOT, "vendor")
            for root, _, files in os.walk(vend):
                todo.extend(os.path.join(root, x) for x in files if x.endswith(".py") and not x.startswith(("gen_", "test_", "check_")))
        else:
            dynamic.extend((f, line, what) for line, what in sc.dynamic)
        for name in sc.imports:
            kind, target = _resolve(name, f)
            if kind == "file":
                todo.append(target)
            elif kind == "library":
                external.add(target)
            elif kind == "native":
                dynamic.append((f, 0, f"native module {name} outside the library roots"))
        for name in sc.candidates:
            kind, target = _resolve(name, f, file_only=True)
            if kind == "file":
                todo.append(target)
    return seen, external, dynamic


def _closure(entry_files: list[str]) -> tuple[set[str], set[str]]:
    files, external, _ = _closure_scan(entry_files)
    return files, external


_SCALARS = (int, float, complex, str, bytes, bytearray, bool, type(None), range, slice, np.ndarray, np.generic)
_SKIP_NS = frozenset({"__builtins__", "__loader__", "__spec__"})
# Objects the load-time walk may visit before it gives up and reports the
# runtime references as underivable (a cost bound, not a sampling bound).
_WALK_BUDGET = 50_000


def _cell(c):
    try:
        return [c.cell_contents]
    except ValueError:              # an empty cell
        return []


def _children(o, own: str) -> list:
    """What `o` holds, without running its code (no properties, no
    __getattr__): container items, the closure cells and defaults of the
    plug-in's own functions, bound methods, partials, the namespaces of the
    plug-in's own classes, and any instance __dict__ or slots. Classes and
    functions of other modules are recorded by the caller, not entered."""
    if isinstance(o, dict):
        return [*o.keys(), *o.values()]
    if isinstance(o, (list, tuple, set, frozenset, collections.deque)):
        return list(o)
    if isinstance(o, types.MappingProxyType):
        return [*o.keys(), *o.values()]
    if isinstance(o, types.FunctionType):
        if getattr(o, "__module__", None) != own:
            return []
        return ([x for c in (o.__closure__ or ()) for x in _cell(c)] + list(o.__defaults__ or ()) +
                list((o.__kwdefaults__ or {}).values()))
    if isinstance(o, types.MethodType):
        return [o.__self__, o.__func__]
    if isinstance(o, functools.partial):
        return [o.func, *o.args, *o.keywords.values()]
    if isinstance(o, (staticmethod, classmethod)):
        return [o.__func__]
    if isinstance(o, property):
        return [o.fget, o.fset, o.fdel]
    if isinstance(o, type):
        return list(vars(o).values()) if getattr(o, "__module__", None) == own else []
    if isinstance(o, (types.BuiltinFunctionType, types.CodeType, types.ModuleType)):
        return []
    out = []
    try:
        d = object.__getattribute__(o, "__dict__")
    except Exception:
        d = None
    if isinstance(d, dict):
        out += list(d.values())
    for klass in type(o).__mro__:
        slots = vars(klass).get("__slots__", ())
        slots = (slots,) if isinstance(slots, str) else slots if isinstance(slots, (tuple, list)) else ()
        for slot in slots:
            try:
                out.append(object.__getattribute__(o, slot))
            except Exception:
                pass
    return out


def _runtime_refs(handle) -> tuple[set[str], set[str], list[str]]:
    """Runtime module atoms: modules the loaded plug-in holds references to,
    however it obtained them. The walk starts at its module namespace, its
    instance and its own classes, and follows containers, closure cells,
    defaults, bound methods, partials and instance attributes to any depth,
    within a budget; past the budget the references are underivable. Seen
    at load time only: a lower bound (rule 2)."""
    files, libs, native = set(), set(), []
    inst = handle.instance
    own = type(inst).__module__
    mod = sys.modules.get(own)
    roots = [v for k, v in vars(mod).items() if k not in _SKIP_NS] if mod is not None else []
    roots.append(inst)
    roots += [k for k in type(inst).__mro__ if getattr(k, "__module__", None) == own]
    found, seen, queue = {}, set(), list(roots)
    while queue:
        o = queue.pop()
        if id(o) in seen:
            continue
        seen.add(id(o))
        if len(seen) > _WALK_BUDGET:
            native.append(f"load-time reference graph larger than {_WALK_BUDGET} objects (walk incomplete)")
            break
        if isinstance(o, types.ModuleType):
            found[id(o)] = o
            continue
        for c in (o, type(o)):
            try:
                mn = getattr(c, "__module__", None)
            except Exception:
                mn = None
            if isinstance(mn, str) and mn in sys.modules:
                m = sys.modules[mn]
                found[id(m)] = m
        try:
            kids = _children(o, own)
        except Exception:
            kids = []
        queue.extend(x for x in kids if not isinstance(x, _SCALARS))
    for m in found.values():
        name = getattr(m, "__name__", "") or ""
        top = name.split(".")[0]
        f = getattr(m, "__file__", None)
        if not isinstance(f, str) or top in sys.stdlib_module_names:
            continue
        kind, target = _classify_file(f, top)
        if kind == "file":
            files.add(target)
        elif kind == "library":
            libs.add(target)
        else:
            native.append(f"native module {name} referenced at load time")
    return files, libs, native


def _blas_build() -> str:
    try:
        blas = np.show_config(mode="dicts")["Build Dependencies"]["blas"]
        return f"{blas.get('name')}-{blas.get('version')}"
    except Exception:
        return "unknown"


def _cpu() -> tuple[str, str]:
    model, micro = platform.processor() or "unknown", "unknown"
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    model = line.split(":", 1)[1].strip()
                elif line.startswith("microcode"):
                    micro = line.split(":", 1)[1].strip()
    except OSError:
        pass
    return model, micro


def _git_authorship(files: set[str]) -> tuple[set[str], set[str]]:
    authors, models = set(), set()
    rel = [os.path.relpath(f, _REPO_ROOT) for f in files if f.startswith(_REPO_ROOT)]
    if not rel:
        return authors, models
    try:
        out = subprocess.check_output(
            ["git", "-C", _REPO_ROOT, "log", "--format=%an%x1f%(trailers:key=Co-Authored-By,valueonly)%x1e", "--", *rel],
            text=True, stderr=subprocess.DEVNULL)
    except Exception:
        return authors, models
    for rec in out.split("\x1e"):
        if not rec.strip():
            continue
        an, _, trailers = rec.strip().partition("\x1f")
        authors.add(an.strip())
        for t in trailers.splitlines():
            t = t.strip()
            if t:
                models.add(t.split("<")[0].strip().split(" ")[0])
    return authors, models


@functools.lru_cache(maxsize=None)
def _distributions() -> dict[str, tuple[str, ...]]:
    try:
        return {k: tuple(sorted(set(v))) for k, v in importlib.metadata.packages_distributions().items()}
    except Exception:
        return {}


def _library_version(top: str) -> str:
    """The installed version of the distribution that provides the import
    name `top` (PIL from pillow), or 'unknown' (rule 5 then refuses to bind
    evidence to the stack)."""
    try:
        return importlib.metadata.version(top)
    except importlib.metadata.PackageNotFoundError:
        pass
    vs = []
    for dist in _distributions().get(top, ()):
        try:
            vs.append(f"{dist}-{importlib.metadata.version(dist)}")
        except importlib.metadata.PackageNotFoundError:
            pass
    return ",".join(vs) if vs else "unknown"


def _json_digest(obj) -> str | None:
    """Digest of canonical JSON, or None when `obj` is not JSON data."""
    try:
        text = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=True)
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# Bounds on hashing a plug-in's own directories (a cost bound; past it the
# configuration is underivable and evidence cannot bind).
_DIR_FILES_MAX, _DIR_BYTES_MAX = 2000, 256 * 2 ** 20


def _directory_atoms(role: str, root: str) -> tuple[list[str], str | None]:
    """'file:<role>/<relative path>@<content hash>' for every file under
    `root` except bytecode caches, or (atoms so far, why not derivable)."""
    atoms, total = [], 0
    for d, subdirs, names in os.walk(root):
        subdirs[:] = sorted(x for x in subdirs if x != "__pycache__")
        for n in sorted(names):
            if n.endswith((".pyc", ".pyo")):
                continue
            f = os.path.join(d, n)
            try:
                size = os.path.getsize(f)
                _, digest = _read(f)
            except OSError as e:
                return atoms, f"{role}/{os.path.relpath(f, root)} unreadable ({type(e).__name__})"
            total += size
            if len(atoms) >= _DIR_FILES_MAX or total > _DIR_BYTES_MAX:
                return atoms, f"{role} directory larger than {_DIR_FILES_MAX} files or {_DIR_BYTES_MAX} bytes"
            atoms.append(f"file:{role}/{os.path.relpath(f, root).replace(os.sep, '/')}@{digest}")
    return atoms, None


def _module_atom(f: str, digest: str) -> str:
    if _within(f, _ECA_ROOT):
        return f"{os.path.relpath(f, os.path.dirname(_ECA_ROOT))}@{digest}"
    return f"plugin:{os.path.basename(f)}@{digest}"


def derive_profile(handle) -> DependencyProfile:
    """Profile of a loaded plug-in (eca.engines.loader.PluginHandle), from
    where and what it runs. Descriptor fields only ever add atoms."""
    d = handle.descriptor
    p = DependencyProfile(handle.id, handle.kind, d["implementation"]["version"])
    host = socket.gethostname()
    model, micro = _cpu()
    # Same process: shared memory and floating-point control state (in-process binding).
    p.add("process", f"{host}|pid{os.getpid()}", "the process that loaded the plug-in")
    p.add("environment", f"host:{host}", "the host that runs the plug-in (power, thermal, radiation domain)")
    p.add("hardware-design", f"{platform.machine()}|{model}|microcode {micro}", "/proc/cpuinfo")
    p.add("os", f"{platform.system()}-{platform.release()}|libc {'-'.join(platform.libc_ver())}", "platform")
    p.add("interpreter", f"{platform.python_implementation()}-{platform.python_version()}", "sys.version")
    manifest_dir = os.path.dirname(os.path.abspath(handle.manifest_path))
    cls_file = os.path.abspath(sys.modules[type(handle.instance).__module__].__file__)
    rt_files, rt_libs, rt_native = _runtime_refs(handle)
    # The loader hands every in-process plug-in the boundary's objects
    # (requests, Values) and the plug-in runs their code, whatever it imports
    # itself: the binding API of its kind is part of its closure (rule 2).
    api = os.path.join(_ECA_ROOT, "verifiers" if handle.kind == "verifier" else "engines", "api.py")
    files, external, dynamic = _closure_scan([cls_file, *sorted(rt_files), *([api] if os.path.isfile(api) else [])])
    external |= rt_libs
    for top in sorted(external):
        p.add("library", f"{top}=={_library_version(top)}",
              "code closure of the binding (static imports, load-time references); version of the "
              "distribution that provides it")
        if top == "numpy":
            p.add("library", f"blas:{_blas_build()}", "numpy build configuration")
            p.add("assumption", "ieee754-binary64-semantics", "uses NumPy floating point")
    p.add("assumption", f"fp-control-state:{host}|pid{os.getpid()}",
          "rounding and subnormal mode of the process (BA64 rule 7.1 item 7)")
    # Configuration identity (rule 5): what decides behaviour besides code.
    dd = _json_digest(d)
    if dd is None:
        p.mark_underivable("configuration", "descriptor is not JSON data")
    else:
        p.add("configuration", f"descriptor@{dd}", "the descriptor as loaded (after describe(config))")
    cd = _json_digest(handle.config)
    if cd is None:
        p.mark_underivable("configuration", "instance configuration is not JSON data")
    else:
        p.add("configuration", f"config@{cd}", "the instance configuration (manifest config and overrides)")
    roles = ([("plugin", manifest_dir)] if os.path.dirname(cls_file) == manifest_dir
             else [("binding", os.path.dirname(cls_file)), ("manifest", manifest_dir)])
    for role, root in roles:
        atoms, why = _directory_atoms(role, root)
        for a in atoms:
            p.add("configuration", a, "every file in the plug-in's own directories, by content hash")
        if why:
            p.mark_underivable("configuration", why)
    own_dirs = {os.path.dirname(cls_file), manifest_dir}
    atom_of = {}
    for f in sorted(files):
        data, digest = _read(f)
        atom = atom_of[f] = _module_atom(f, digest)
        p.add("module", atom, "code closure (static imports, resolved names, load-time references), by content hash; "
                              "a lower bound of the code it can run")
        if any(_within(f, od) for od in own_dirs) and data.strip():
            p.own_modules.add(atom)
        if _within(f, _ECA_ROOT) and "vendor" + os.sep + "formal_" in os.path.relpath(f, _ECA_ROOT):
            p.add("specification", f"executable-reference:{os.path.basename(f)}@{digest}",
                  "vendored specification reference in the code closure")
    for f, line, what in dynamic:
        src = atom_of.get(f) or os.path.basename(f)
        p.add("module", f"underivable:{src}:L{line}:{what}", "dynamic loading in the code closure")
        p.mark_underivable("module", f"{src} line {line}: {what}")
    for why in rt_native:
        p.add("module", f"underivable:{why}", "load-time reference")
        p.mark_underivable("module", why)
    if handle.kind == "engine":
        for c, vs in d.get("contracts", {}).items():
            for v in vs:
                p.add("specification", f"{c}:{v['major']}.{v['label']}", "descriptor contracts (adds only)")
        for e in d["operations"]:
            for s in SPEC_OF.get(e["op"], ()):
                p.add("specification", s, "operation semantics")
            fam = e.get("error_model", {}).get("family")
            if fam in ("ieee-rn", "bounded"):
                p.add("specification", "uncertainty§6.2", "error-model family")
            p.add("algorithm", f"producer:{handle.id}:{e['op']}", "the producer's own method (internals not visible)")
    else:
        p.add("specification", "eca.verifier:1.draft.1", "verifier contract")
        for c in d["checks"]:
            p.methods.setdefault(c["op"], set()).add(c["method"])
            p.needs[c["method"]] = set(c.get("needs", []))
            for s in SPEC_OF.get(c["method"], ()):
                p.add("specification", s, "method correctness")
    authors, models = _git_authorship(files)
    for a in authors:
        p.add("author", a, "git log of the source files")
    for m in models:
        p.add("model-family", m, "Co-Authored-By trailers of those commits")
    p.add("lineage", d["implementation"]["lineage"], "declared (only ever counts against independence)")
    return p


# ------------------------------------------------------------- evidence --
def _present_conditions(producer: DependencyProfile, verifier: DependencyProfile, *, op, method,
                        workload_family, fault_distribution) -> dict:
    ps, vs = producer.hardware_signature(), verifier.hardware_signature()

    def stated(x):
        return x if isinstance(x, str) and x.strip() else None

    return {"producer_version": stated(producer.version), "verifier_version": stated(verifier.version),
            "hardware": f"{ps}||{vs}" if ps and vs else None,
            "producer_code": producer.code_identity(), "verifier_code": verifier.code_identity(),
            "producer_stack": producer.stack(), "verifier_stack": verifier.stack(),
            "producer_config": producer.config_identity(), "verifier_config": verifier.config_identity(),
            "op": stated(op), "method": stated(method), "workload_family": stated(workload_family),
            "fault_distribution": stated(fault_distribution)}


def evidence_conditions(producer: DependencyProfile, verifier: DependencyProfile, *, op: str, method: str,
                        workload_family: str, fault_distribution: str) -> dict:
    """The tested conditions a correlation campaign records, bound to the
    derived identity of both components (rule 5). Raises ValueError when one
    is not derivable (an underivable code closure) or not stated."""
    c = _present_conditions(producer, verifier, op=op, method=method, workload_family=workload_family,
                            fault_distribution=fault_distribution)
    missing = [k for k in EVIDENCE_CONDITIONS if c[k] is None]
    if missing:
        raise ValueError(f"cannot bind evidence: {', '.join(missing)} not derivable or not stated")
    return c


def _norm(x):
    return tuple(x) if isinstance(x, (list, tuple)) else x


def _short(x, n: int = 60) -> str:
    s = repr(list(x)) if isinstance(x, (list, tuple)) else str(x)
    return s if len(s) <= n else s[:n] + "..."


@dataclass
class CorrelationEvidence:
    """A campaign: the verifier saw `trials` faulty outputs of the producer in
    `fault_class` and missed `misses`. Valid only under `conditions`, which
    must state every key of EVIDENCE_CONDITIONS (build them with
    `evidence_conditions` when the campaign runs); an optional
    `conditions['instances']` states how many distinct problem instances the
    trials used. `miss_upper` and `confidence` are what the campaign reported:
    `derive` recomputes the upper limit from trials and misses at the
    governance level and does not use them (rule 5)."""
    producer_id: str
    verifier_id: str
    fault_class: str
    trials: int
    misses: int
    miss_upper: float
    confidence: float
    records: tuple[str, ...]
    conditions: dict = field(default_factory=dict)

    def applies(self, producer: DependencyProfile, verifier: DependencyProfile, *, op: str | None = None,
                method: str | None = None, workload_family: str | None = None,
                fault_distribution: str | None = None) -> tuple[bool, str]:
        """Do the tested conditions match the present check? Every condition
        is compared; one the evidence or the present check does not state
        fails the match."""
        now = _present_conditions(producer, verifier, op=op, method=method, workload_family=workload_family,
                                  fault_distribution=fault_distribution)
        c = self.conditions or {}
        for key in EVIDENCE_CONDITIONS:
            tested = c.get(key)
            if tested is None or tested == "" or (isinstance(tested, (list, tuple)) and not tested):
                if key == "fault_distribution":
                    return False, "evidence does not state the injected fault distribution"
                return False, f"evidence does not state {key}"
            if now[key] is None:
                return False, f"{key} of the present check is not derivable or not stated"
            if _norm(tested) != _norm(now[key]):
                if key == "hardware":
                    return False, "tested on other hardware or OS"
                return False, f"{key} {_short(tested)!r} tested, {_short(now[key])!r} now"
        return True, "conditions match"


def _count(x) -> int | None:
    """An integer count (Python or NumPy integer), never a bool or a float."""
    if isinstance(x, (bool, np.bool_)) or not isinstance(x, numbers.Integral):
        return None
    return int(x)


def _miss_upper(e: CorrelationEvidence, threshold: float, confidence: float) -> tuple[float | None, str]:
    """Recomputed upper limit of the miss rate, or (None, why not usable)."""
    t, k = _count(e.trials), _count(e.misses)
    if t is None or k is None or not (t >= 1 and 0 <= k <= t):
        return None, f"evidence counts invalid (trials={e.trials!r}, misses={e.misses!r})"
    n_min = mlog.samples_for_zero_failures(threshold, 1 - (1 - confidence) / 2)
    if t < n_min:
        return None, (f"{t} trials cannot reach a miss-rate upper limit <= {threshold} at confidence {confidence} "
                      f"even with 0 misses; at least {n_min} are needed")
    if k > threshold * t:       # the upper limit is at least the observed rate
        return None, f"observed miss rate {k}/{t} above {threshold}"
    hi = mlog.proportion_ci(k, t, confidence)["hi"]
    if hi > threshold:
        return None, (f"recomputed miss-rate upper limit {hi:.3g} ({k}/{t}, two-sided Clopper-Pearson {confidence}) "
                      f"> {threshold}")
    return hi, ""


# -------------------------------------------------------------- verdict --
@dataclass
class ClassVerdict:
    verdict: str          # 'common-cause' | 'no-shared-cause' | 'low-correlation-measured'
    derivation: str
    kind: str
    shared: list[str]
    evidence: list[str]
    note: str = ""


@dataclass
class IndependenceVerdict:
    independent: bool
    derivation: str
    fault_model: FaultModel
    per_class: dict[str, ClassVerdict]
    reasons: list[str]

    @property
    def diversity(self) -> tuple[int, int]:
        clear = sum(1 for v in self.per_class.values() if v.verdict != "common-cause")
        return clear, len(self.per_class)

    def as_dict(self) -> dict:
        return {"independent": self.independent, "derivation": self.derivation,
                "fault_model": {"required": list(self.fault_model.required), "source": self.fault_model.source,
                                "proposed": [list(x) for x in self.fault_model.proposed],
                                "distributions": [list(x) for x in self.fault_model.distributions]},
                "statement": self.statement(),
                "per_class": {k: vars(v) for k, v in self.per_class.items()},
                "reasons": self.reasons}

    def statement(self) -> str:
        fm = ", ".join(self.fault_model.effective())
        if self.independent:
            return f"independent evidence against [{fm}] at derivation {self.derivation}"
        return f"not shown independent against [{fm}]"


def _shared(p: DependencyProfile, v: DependencyProfile, cats) -> tuple[list[str], list[str]]:
    shared, missing = [], []
    for c in cats:
        if c == "lineage":
            shared += [f"lineage:{a}" for a in sorted(p.atoms.get(c, set()) & v.atoms.get(c, set()))]
            continue
        if c not in p.atoms or c not in v.atoms:
            missing.append(c)
            continue
        shared += [f"{c}:{a}" for a in sorted(p.atoms[c] & v.atoms[c])]
    return shared, missing


def _underivable(producer: DependencyProfile, verifier: DependencyProfile, cats) -> list[str]:
    return [f"{c}:underivable ({who}: {why})" for c in cats
            for who, prof in (("producer", producer), ("verifier", verifier))
            for why in prof.underivable.get(c, [])]


def _digest(atom: str) -> str:
    return atom.rsplit("@", 1)[-1]


def _producer_algorithm(producer: DependencyProfile, verifier: DependencyProfile, m: str | None,
                        delivered) -> tuple[list[str], list[str], str]:
    """(shared, underivable, note) for producer-algorithm (rule 3)."""
    under = _underivable(producer, verifier, ("module",))
    if "module" not in verifier.atoms:
        under.append("module:underivable (verifier: no code closure)")
    basis, mods = "the producer's plug-in", set(producer.own_modules)
    if not mods:
        # A remote or physical producer has no in-process plug-in modules:
        # check the verifier's closure against every module atom derived for
        # it. In one process that is no substitute (the producer's own code
        # could hide among shared modules), so there it stays underivable.
        derived = {a for a in producer.atoms.get("module", set()) if not a.startswith("underivable:")}
        if derived and not (producer.atoms.get("process", set()) & verifier.atoms.get("process", set())):
            basis, mods = "any module derived for the producer", derived
        else:
            under.append("module:underivable (producer: its own plug-in modules are not derivable)")
    shared = []
    own = {_digest(a): a for a in mods}
    for a in sorted(verifier.atoms.get("module", set())):
        if not a.startswith("underivable:") and _digest(a) in own:
            same = own[_digest(a)] == a
            shared.append(f"algorithm:verifier code contains the producer's module {own[_digest(a)]}"
                          + ("" if same else f" (as {a})"))
    needs = set(verifier.needs.get(m, set())) if m else set()
    if delivered is not None:
        needs |= set(delivered)          # declared needs and observed deliveries only add
    arts = sorted(needs & PRODUCER_ARTIFACT_NEEDS)
    if arts:
        shared.append(f"algorithm:check consumes producer artifacts {arts}")
    if m not in PROPERTY_CHECKS:
        shared.append(f"algorithm:check method {m or 'unknown'} not a property check")
    note = ""
    if not shared and not under:
        note = (f"{m} tests a defining property of the result (declared method; derived: the verifier's code "
                f"closure, a lower bound, contains no module of {basis}, "
                f"{'no producer artifact delivered' if delivered is not None else 'no producer artifact declared'}); "
                f"derivation claimed until measured")
    return shared, under, note


def derive(producer: DependencyProfile, verifier: DependencyProfile, *,
           fault_model: FaultModel = GOVERNANCE_DEFAULT, op: str | None = None, method: str | None = None,
           shared_inputs: tuple[str, ...] = (), concurrent: bool = True,
           evidence: list[CorrelationEvidence] | None = None,
           require: str = "measured", miss_threshold: float = 0.01,
           workload_family: str | None = None, delivered: tuple[str, ...] | None = None,
           confidence: float = EVIDENCE_CONFIDENCE) -> IndependenceVerdict:
    """Is `verifier`'s check of `producer`'s result independent evidence
    against every class of `fault_model`, at derivation `require` or above?

    `shared_inputs`: digests of input values both consumed (shared state for
    transient faults). `concurrent`: whether the two ran in one correlated
    time window. `op`/`method`: the operation checked and the check used.
    `workload_family`: the present workload, which measured evidence must
    match. `delivered`: the producer artifacts the boundary actually gave the
    check (any of PRODUCER_ARTIFACT_NEEDS); None when the caller does not
    observe it (the declared needs then stand alone). `confidence`: the
    governance level of the recomputed miss-rate interval."""
    if require not in DERIVATIONS:
        raise ValueError(f"require must be one of {DERIVATIONS}")
    if not 0.0 < confidence < 1.0 or not 0.0 < miss_threshold < 1.0:
        raise ValueError("confidence and miss_threshold must lie in (0, 1)")
    m = method
    if m is None and op is not None:
        ms = verifier.methods.get(op, set())
        m = next(iter(ms)) if len(ms) == 1 else None
    per_class: dict[str, ClassVerdict] = {}
    reasons: list[str] = []
    classes = fault_model.effective()
    if not classes:
        return IndependenceVerdict(False, "claimed", fault_model, {},
                                   ["empty fault model: independence against no class is not evidence"])
    for fc in classes:
        cls = REGISTRY.get(fc)
        if cls is None:
            per_class[fc] = ClassVerdict("common-cause", "claimed", "unknown", [f"unregistered class {fc}"], [])
            reasons.append(f"{fc}: not a registered fault class, cannot be evaluated")
            continue
        cap = "modelled"
        if fc == "producer-algorithm":
            shared, under, note = _producer_algorithm(producer, verifier, m, delivered)
            missing = []
            cap = "claimed"                  # rests on the declared method (rule 3)
        else:
            shared, missing = _shared(producer, verifier, cls.categories)
            under = _underivable(producer, verifier, cls.categories)
            note = ""
            if fc == "transient-hardware":
                shared = [s for s in shared if not s.startswith("environment:") or concurrent]
                shared += [f"input-state:{d}" for d in shared_inputs]
                missing = [c for c in missing if c != "input-state"]
        if missing or under:
            per_class[fc] = ClassVerdict("common-cause", "claimed", cls.kind,
                                         [f"{c}:underivable" for c in missing] + under + shared, [])
            reasons.append(f"{fc}: {', '.join(missing + under)[:300]} not derivable for both; counted as shared")
            continue
        if shared:
            per_class[fc] = ClassVerdict("common-cause", "certified", cls.kind, shared, [])
            reasons.append(f"{fc} ({cls.kind}): shared {', '.join(shared[:3])}{' ...' if len(shared) > 3 else ''}")
            continue
        usable, why_not = [], []
        for e in evidence or []:
            if (e.producer_id, e.verifier_id, e.fault_class) != (producer.component_id, verifier.component_id, fc):
                continue
            ok, why = e.applies(producer, verifier, op=op, method=m, workload_family=workload_family,
                                fault_distribution=fault_model.distribution(fc))
            if not ok:
                why_not.append(why)
                continue
            hi, why = _miss_upper(e, miss_threshold, confidence)
            if hi is None:
                why_not.append(why)
            else:
                usable.append((e, hi))
        if usable:
            parts = []
            for e, hi in usable:
                inst = e.conditions.get("instances", "not stated")
                stated = "" if e.miss_upper == hi else f"; stated miss_upper {e.miss_upper} not used"
                parts.append(f"miss rate <= {hi:.3g} (upper end of the two-sided Clopper-Pearson {confidence} "
                             f"interval, {e.misses}/{e.trials} misses; assumes independent trials; distinct "
                             f"instances: {inst}{stated})")
            per_class[fc] = ClassVerdict("low-correlation-measured", "measured", cls.kind, [],
                                         [r for e, _ in usable for r in e.records],
                                         "low failure correlation under the tested conditions only: " + "; ".join(parts))
        else:
            per_class[fc] = ClassVerdict("no-shared-cause", cap, cls.kind, [], [], note)
            reasons.append(f"{fc}: no shared cause found ({cap})" + (f"; evidence not usable: {'; '.join(why_not)}" if why_not else ""))
    clear = bool(per_class) and all(v.verdict != "common-cause" for v in per_class.values())
    weakest = min((v.derivation for v in per_class.values() if v.verdict != "common-cause"),
                  key=DERIVATIONS.index, default="claimed")
    ok = clear and DERIVATIONS.index(weakest) >= DERIVATIONS.index(require)
    return IndependenceVerdict(ok, weakest if ok else "claimed", fault_model, per_class, reasons)


def diversity(producer: DependencyProfile, verifier: DependencyProfile, fault_model: FaultModel, **kw) -> tuple[int, int]:
    """(classes without a common cause, classes in the model): what a policy
    maximizes when it chooses where to run a check."""
    return derive(producer, verifier, fault_model=fault_model, require="claimed", **kw).diversity
