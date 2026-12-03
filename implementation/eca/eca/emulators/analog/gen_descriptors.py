"""Regenerate the analog descriptor and manifest from engine.build_descriptor.

    cd implementation/eca && python3 eca/emulators/analog/gen_descriptors.py

The descriptor is derived from the configuration (`AnalogEngine.describe`),
so the loader re-derives it on every load from the manifest's config plus
any overrides; the JSON file is the default instance's descriptor, written
so that a reader who opens it sees what the engine states (not a template
with placeholder zeros). tests/test_analog.py checks that the JSON equals
build_descriptor(), apart from implementation.version (set at load time).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))

from eca.emulators.analog.engine import MANIFEST_CONFIG, build_descriptor  # noqa: E402


def main() -> None:
    desc = build_descriptor()
    with open(os.path.join(HERE, "descriptor.json"), "w") as f:
        json.dump(desc, f, indent=1)
        f.write("\n")
    man = {"manifest": "eca.plugin", "version": "v0-prototype", "kind": "engine",
           "descriptor": "descriptor.json",
           "binding": {"kind": "python", "file": "engine.py", "class": "AnalogEngine"},
           "config": dict(MANIFEST_CONFIG)}
    with open(os.path.join(HERE, "analog.plugin.json"), "w") as f:
        json.dump(man, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
