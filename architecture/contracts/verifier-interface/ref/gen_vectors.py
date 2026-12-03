"""Generate eca.verifier vectors.  python3 gen_vectors.py > ../vectors/vectors.json"""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "engine-descriptor", "ref"))
import descriptor as D  # noqa: E402

V1 = {"major": 1, "label": "draft.1"}
VEC = []
VER = {
    "contract": "eca.verifier", "version": dict(V1), "id": "22" * 16, "name": "solve-residual-f64",
    "implementation": {"lineage": "sq0-harness-verifiers", "version": "0.1"}, "trust_domain": "local",
    "checks": [
        {"op": "linalg.solve", "certifies": {"sense": "backward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "certified", "method": "residual-rigal-gaches", "precision": {"etype": "f64", "u": 2.0**-53},
         "needs": ["inputs"], "cost_model": {"time_ns": {"terms": [{"coef": 4, "pow": {"n": 2}}]}, "kind": "upper", "provenance": "claimed"}},
        {"op": "linalg.solve", "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "certified", "method": "residual-approx-inverse", "precision": {"etype": "f64", "u": 2.0**-53},
         "needs": ["inputs"], "cost_model": {"time_ns": {"terms": [{"coef": 3, "pow": {"n": 3}}]}, "kind": "upper", "provenance": "claimed"}},
        {"op": "linalg.solve", "certifies": {"sense": "forward", "kind": "abs", "norm": "max", "gran": "tensor"},
         "derivation": "modelled", "method": "residual-condition-estimate", "precision": {"etype": "f64", "u": 2.0**-53},
         "needs": ["inputs", "factorization"], "cost_model": {"time_ns": {"terms": [{"coef": 10, "pow": {"n": 2}}]}, "kind": "upper", "provenance": "claimed"}},
    ],
}


def doc(vid, desc, d, err):
    got = D.check_document(d)
    if got != err:
        sys.exit(f"{vid}: expected {err}, got {got}")
    VEC.append({"id": vid, "category": "document", "description": desc, "document": d, "expect": {"ok": err is None, **({"error": err} if err else {})}})


doc("F01", "Linear-solve verifier with three checks (backward certified O(n^2), forward certified O(n^3), forward modelled O(n^2))", VER, None)
d = copy.deepcopy(VER); del d["checks"][0]["precision"]
doc("F02", "Check without its precision (audit B4 makes it mandatory)", d, "E_SCHEMA")
d = copy.deepcopy(VER); d["checks"][0]["trusts_producer"] = True
doc("F03", "Unknown member in a check (must-understand)", d, "E_UNKNOWN_CRITICAL")
d = copy.deepcopy(VER); d["checks"][0]["method"] = "eyeball"
doc("F04", "Method neither registered nor x- prefixed", d, "E_SCHEMA")
d = copy.deepcopy(VER); d["checks"][0]["certifies"]["kind"] = "approximately"
doc("F05", "Unknown bound kind in certifies", d, "E_SCHEMA")

for vid, lv, lp, sc, desc in [
    ("I01", "sq0-harness-verifiers", "sq0-ref-impl-emulators", False, "different lineages: independent"),
    ("I02", "sq0-ref-impl-emulators", "sq0-ref-impl-emulators", False, "same lineage, different ids: not independent"),
    ("I03", "anything", "something-else", True, "a self-check is never independent (Rule 3.1)"),
]:
    VEC.append({"id": vid, "category": "independence", "description": desc, "verifier_lineage": lv,
                "producer_lineage": lp, "self_check": sc, "expect": D.independent(lv, lp, sc)})

json.dump({"contract": "eca.verifier", "revision": "1.0.0-draft.1", "generated_by": "architecture/contracts/verifier-interface/ref/gen_vectors.py",
           "vectors": VEC}, sys.stdout, indent=1, allow_nan=False)
sys.stdout.write("\n")
