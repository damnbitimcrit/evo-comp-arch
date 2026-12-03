"""The committed vectors are exactly what gen_vectors.py produces (which itself
asserts every hand-written expectation)."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def test_vectors_regenerable():
    out = subprocess.run([sys.executable, os.path.join(HERE, "gen_vectors.py")], capture_output=True, check=True, cwd=HERE).stdout
    assert out == open(os.path.join(HERE, "..", "vectors", "vectors.json"), "rb").read()
