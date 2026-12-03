"""Regenerate the sampler descriptor and manifest from engine.build_descriptor.

    cd implementation/eca && python3 eca/emulators/sampler/gen_descriptors.py

The JSON files are what a reader (and the loader) sees; tests/test_sampler.py
checks that they equal build_descriptor's output, apart from
implementation.version, which `describe` sets at load.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))

from eca.emulators.sampler.engine import INSTANCE, build_descriptor  # noqa: E402


def main() -> None:
    desc = build_descriptor(INSTANCE)
    with open(os.path.join(HERE, "descriptor.json"), "w") as f:
        json.dump(desc, f, indent=1)
        f.write("\n")
    man = {"manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine",
           "descriptor": "descriptor.json",
           "binding": {"kind": "python", "file": "engine.py", "class": "SamplerEngine"},
           "config": {"instance": INSTANCE}}
    with open(os.path.join(HERE, f"{INSTANCE}.plugin.json"), "w") as f:
        json.dump(man, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
