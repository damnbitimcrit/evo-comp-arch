"""TLC runs for the audit copies in tla/ (CoordinatorProtocolAudit.tla, LifecycleAudit.tla).

    python3 evidence/scripts/formal_truth_audit/model-checking/run_tlc_audit.py /path/to/tla2tools.jar

The jar used: SHA-256 df7cef5d37bcca879817424c001696e07fd094d68a72690449af3045fd972469 (the one run_tlc.py
names). Each run prints TLC's outcome: distinct states, the violated invariant and the counterexample's actions.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TLA = os.path.join(HERE, "tla")
FULL = '{"verify-pass", "verify-fail", "abandon", "adopt", "rollback", "deprecate", "undeprecate", "retire", "revoke"}'
C7 = {"MaxB": "7", "MaxA": "2", "MaxCert": "1", "MaxDdef": "1"}

RUNS = [
    # (name, module, spec, constants, invariants, property, expectation)
    ("coord-baseline-MaxB7", "CoordinatorProtocolAudit", "Spec", {**C7, "Faults": "FALSE", "Mut": "{}"},
     ["Inv"], "Termination", "pass (92,628 states per coordinator-protocol.md sec 4.1)"),
] + [
    (f"coord-{m}", "CoordinatorProtocolAudit", "Spec", {**C7, "Faults": "FALSE", "Mut": f'{{"{m}"}}'},
     ["Inv"], "Termination", "a useless coordinator: does TLC flag it?")
    for m in ["reject-always", "never-commit-met", "never-engine", "false-unmet"]
] + [
    (f"coord-faults-{m}", "CoordinatorProtocolAudit", "Spec", {**C7, "Faults": "TRUE", "Mut": f'{{"{m}"}}'},
     ["InvFI"], "Termination", "a useless coordinator under faults: does TLC flag it?")
    for m in ["reject-always", "never-commit-met", "never-engine", "false-unmet"]
] + [
    ("life-baseline", "LifecycleAudit", "SpecA", {"Allowed": FULL, "Mut": "{}"}, ["Inv", "M2Text"], None,
     "pass"),
    ("life-unread-rejected-vs-model-M2", "LifecycleAudit", "SpecA", {"Allowed": FULL, "Mut": '{"unread-rejected"}'},
     ["Inv"], None, "mutant: a Rejected version stops being readable. Caught by the model's M2?"),
    ("life-unread-rejected-vs-text-M2", "LifecycleAudit", "SpecA", {"Allowed": FULL, "Mut": '{"unread-rejected"}'},
     ["M2Text"], None, "the same mutant against M2 as the text states it"),
    ("life-retired-without-adopted", "LifecycleAudit", "SpecA", {"Allowed": FULL, "Mut": "{}"},
     ["NoRetiredWithoutAdopted"], None, "is the end state M6 was added to prevent still reachable?"),
    ("life-default-unusable", "LifecycleAudit", "SpecA", {"Allowed": FULL, "Mut": "{}"},
     ["DefaultUsableIfAny"], None, "can the default be revoked while a usable adopted version exists?"),
]


def actions(out):
    steps = []
    for b in re.split(r"^State \d+: <", out, flags=re.M)[1:]:
        name = re.match(r"\w+", b).group(0)
        st = re.search(r"^/\\ st = (<<[^>]*>>)", b, re.M)
        df = re.search(r"^/\\ default = (\d+)", b, re.M)
        rv = re.search(r"^/\\ rev = (<<[^>]*>>)", b, re.M)
        if st:
            name += f"[st={st.group(1)} default={df.group(1) if df else '?'} rev={rv.group(1) if rv else '?'}]"
        steps.append(name)
    return steps


def main():
    jar = sys.argv[1]
    with tempfile.TemporaryDirectory() as wd:
        for name, mod, spec, consts, invs, prop, expect in RUNS:
            cfg = os.path.join(wd, name + ".cfg")
            with open(cfg, "w") as f:
                f.write(f"SPECIFICATION {spec}\nCONSTANTS\n" + "".join(f"  {k} = {v}\n" for k, v in consts.items()))
                for i in invs:
                    f.write(f"INVARIANT {i}\n")
                if prop:
                    f.write(f"PROPERTY {prop}\n")
            flags = ["-deadlock"] if mod == "LifecycleAudit" else []
            cmd = ["java", "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-workers", "1", "-nowarning",
                   "-noGenerateSpecTE", "-metadir", os.path.join(wd, name + ".st"), "-config", cfg] + flags + \
                  [os.path.join(TLA, mod + ".tla")]
            p = subprocess.run(cmd, capture_output=True, text=True, cwd=wd)
            out = p.stdout + p.stderr
            m = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left", out) or \
                re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
            viol = re.search(r"Invariant (\w+) is violated", out)
            tprop = re.search(r"Temporal properties were violated", out)
            dead = "Deadlock reached" in out
            ok = "Model checking completed. No error has been found." in out
            res = ("NO ERROR" if ok else f"VIOLATED {viol.group(1)}" if viol else
                   "TEMPORAL VIOLATION" if tprop else "DEADLOCK" if dead else "OTHER")
            print(f"{name:36s} {res:28s} distinct={m.group(2) if m else None:>9}  [{expect}]"
                  + (f"\n    trace: {' -> '.join(actions(out))}" if viol else ""), flush=True)
            if res == "OTHER":
                print(out[-2000:])


if __name__ == "__main__":
    main()
