"""Regenerate the lowfloat descriptors and manifests from engine.build_descriptor.

    cd implementation/eca && python3 eca/emulators/lowfloat/gen_descriptors.py

The JSON files are what a reader (and the loader) sees; tests/test_lowfloat.py
checks that they equal build_descriptor's output, apart from
implementation.version, which `describe` sets at load time.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))

from eca.emulators.lowfloat.engine import INSTANCES, build_descriptor  # noqa: E402


def main() -> None:
    for inst in INSTANCES:
        desc = build_descriptor(inst)
        with open(os.path.join(HERE, f"{inst}.descriptor.json"), "w") as f:
            json.dump(desc, f, indent=1)
            f.write("\n")
        man = {"manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine",
               "descriptor": f"{inst}.descriptor.json",
               "binding": {"kind": "python", "file": "engine.py", "class": "LowFloatEngine"},
               "config": {"instance": inst}}
        with open(os.path.join(HERE, f"{inst}.plugin.json"), "w") as f:
            json.dump(man, f, indent=1)
            f.write("\n")


if __name__ == "__main__":
    main()
