"""Generate eca.engine vectors.  python3 gen_vectors.py > ../vectors/vectors.json"""
import copy
import json
import sys

import descriptor as D

V1 = {"major": 1, "label": "draft.1"}
VEC = []

ENGINE = {
    "contract": "eca.engine", "version": dict(V1), "id": "11" * 16, "name": "emu-analog-matvec",
    "implementation": {"lineage": "sq0-ref-impl-emulators", "version": "0.1.0", "source": "sha256:0"},
    "substrate": "emulator:analog", "trust_domain": "local", "contracts": {"eca.xf": [dict(V1)]},
    "operations": [{
        "op": "linalg.matvec",
        "inputs": [{"name": "A", "reprs": ["f32"], "max_dims": [1024, 1024]}, {"name": "x", "reprs": ["f32"]}],
        "outputs": [{"name": "y", "reprs": ["f32"]}],
        "error_model": {"family": "gaussian-noise", "params": {"sigma_abs": 0.0, "sigma_rel": 0.01, "bias": 0.0, "corr": "independent"}, "provenance": "claimed"},
        "cost_model": {"time_ns": {"terms": [{"coef": 2000, "pow": {}}, {"coef": 0.05, "pow": {"m": 1, "n": 1}}]},
                       "energy_j": {"terms": [{"coef": 1e-12, "pow": {"m": 1, "n": 1}}]},
                       "kind": "upper", "provenance": "measured", "evidence": ["M-ref-impl-0001"]},
        "replay": "log-required", "verification_hooks": ["self-check"]}],
}


def doc(vid, desc, d, err):
    got = D.check_document(d)
    if got != err:
        sys.exit(f"{vid}: expected {err}, got {got}")
    VEC.append({"id": vid, "category": "document", "description": desc, "document": d, "expect": {"ok": err is None, **({"error": err} if err else {})}})


doc("E01", "Valid descriptor of an emulated analog matvec engine", ENGINE, None)
d = copy.deepcopy(ENGINE); d["operations"][0]["cost_model"]["provenance"] = "measured"; del d["operations"][0]["cost_model"]["evidence"]
doc("E02", "measured cost model without evidence", d, "E_SCHEMA")
d = copy.deepcopy(ENGINE); d["operations"][0]["must_be_symmetric"] = True
doc("E03", "Unknown restricting member in an operation (must-understand)", d, "E_UNKNOWN_CRITICAL")
d = copy.deepcopy(ENGINE); d["advisory"] = {"vendor_note": "x"}
doc("E04", "Unknown member inside advisory", d, None)
d = copy.deepcopy(ENGINE); d["version"] = {"major": 1, "label": ""}
doc("E05", "Adopted v1 is not this draft", d, "E_VERSION")
d = copy.deepcopy(ENGINE); d["operations"][0]["op"] = "linalg.eig"
doc("E06", "Operation not in the registry and not x- prefixed", d, "E_SCHEMA")
d = copy.deepcopy(ENGINE); d["operations"][0]["op"] = "x-acme.fft"
doc("E07", "Vendor operation with the x- prefix", d, None)
d = copy.deepcopy(ENGINE); d["operations"][0]["cost_model"]["time_ns"]["terms"][1]["coef"] = -1
doc("E08", "Negative cost coefficient", d, "E_SCHEMA")
d = copy.deepcopy(ENGINE); d["operations"][0]["replay"] = "maybe"
doc("E09", "Unknown replay value", d, "E_SCHEMA")
d = copy.deepcopy(ENGINE); d["operations"][0]["error_model"]["evidence"] = ["not-an-id"]
doc("E10", "Evidence entry that is not a measurement-log ID", d, "E_SCHEMA")


def cost(vid, desc, cm, sizes):
    VEC.append({"id": vid, "category": "cost", "description": desc, "cost_model": cm, "sizes": sizes,
                "expect": D.cost_bound(cm, sizes)})


cm = ENGINE["operations"][0]["cost_model"]
cost("C01", "matvec 1000x1000: time 2000 + 0.05*m*n, BA64", cm, {"m": 1000, "n": 1000})
cost("C02", "matvec 3x4", cm, {"m": 3, "n": 4})
cost("C03", "expected-kind model cannot size a reserve", {"time_ns": {"terms": [{"coef": 1, "pow": {"n": 3}}]}, "kind": "expected", "provenance": "claimed"}, {"n": 100})
cost("C04", "solve n^3 with two terms", {"time_ns": {"terms": [{"coef": 0.6667, "pow": {"n": 3}}, {"coef": 2, "pow": {"n": 2}}]}, "kind": "upper", "provenance": "claimed"}, {"n": 512})

for fam in ["ieee-rn", "bounded", "gaussian-noise", "empirical", "unknown"]:
    for prov in ["claimed", "measured"]:
        VEC.append({"id": f"P-{fam}-{prov}", "category": "cap", "description": f"derivation cap for {fam} with {prov} provenance",
                    "family": fam, "provenance": prov, "expect": D.cap(fam, prov)})

json.dump({"contract": "eca.engine", "revision": "1.0.0-draft.1", "generated_by": "architecture/contracts/engine-descriptor/ref/gen_vectors.py",
           "comparison": "document: ok and error code; cost: each resource compared as binary64, plus usable_for_reserve; cap: string",
           "vectors": VEC}, sys.stdout, indent=1, allow_nan=False)
sys.stdout.write("\n")
