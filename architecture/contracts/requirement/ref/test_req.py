"""python3 -m pytest -q architecture/contracts/requirement/ref/test_req.py"""
import os
import subprocess
import sys

import check_req_vectors as check_vectors

HERE = os.path.dirname(os.path.abspath(__file__))
VEC = os.path.join(HERE, "..", "vectors", "vectors.json")


def test_vectors_pass():
    assert check_vectors.run(VEC) == 0


def test_vectors_regenerable():
    out = subprocess.run([sys.executable, os.path.join(HERE, "gen_vectors.py")], capture_output=True, check=True, cwd=HERE).stdout
    assert out == open(VEC, "rb").read()
