"""Writes descriptor.json from engine.build_descriptor() (run from
implementation/eca: python3 -m eca.emulators.digital64.gen_descriptor).
tests/test_digital64.py checks that the file and the function agree."""
import json
import os

from eca.emulators.digital64 import engine

if __name__ == "__main__":
    path = os.path.join(os.path.dirname(os.path.abspath(engine.__file__)), "descriptor.json")
    with open(path, "w") as f:
        json.dump(engine.build_descriptor(), f, indent=1)
        f.write("\n")
    print(path)
