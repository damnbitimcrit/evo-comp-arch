"""Write descriptor.json for the ref-impl plug-in from sq0h.verifiers.linsolve.descriptor().

    cd implementation/harness && PYTHONPATH=. python3 plugins/sq0h-linsolve/make_descriptor.py

Cost models stay `claimed` until measured ones are written from the runner's records.
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sq0h.verifiers import linsolve as L  # noqa: E402

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "descriptor.json")
with open(out, "w") as f:
    json.dump(L.descriptor(), f, indent=2)
    f.write("\n")
print(out)
