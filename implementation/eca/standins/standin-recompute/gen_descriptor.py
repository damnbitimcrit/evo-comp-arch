"""Writes descriptor.json from verifier.build_descriptor() (run from
implementation/eca: python3 standins/standin-recompute/gen_descriptor.py).
tests/test_standins.py checks that the file and the function agree."""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))      # implementation/eca, for `eca`
    spec = importlib.util.spec_from_file_location("standin_recompute_verifier", os.path.join(HERE, "verifier.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = os.path.join(HERE, "descriptor.json")
    with open(path, "w") as f:
        json.dump(mod.build_descriptor(), f, indent=1)
        f.write("\n")
    print(path)
