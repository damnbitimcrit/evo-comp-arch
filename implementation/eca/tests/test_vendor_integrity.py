"""The vendored Formal references must stay byte-identical to ws/formal @ 636a286."""
import hashlib
import os

from eca import formalref


def test_vendored_files_unchanged():
    sums = os.path.join(formalref.ROOT, "SHA256SUMS")
    with open(sums) as f:
        lines = [l.split() for l in f if l.strip()]
    assert len(lines) == 14
    for digest, rel in lines:
        with open(os.path.join(formalref.ROOT, rel), "rb") as g:
            assert hashlib.sha256(g.read()).hexdigest() == digest, rel


def test_vendored_modules_load():
    assert formalref.uncertainty().BOUND_ARITH == "ba64"
    assert hasattr(formalref.xf(), "decode_stream")
    assert hasattr(formalref.satisfies(), "satisfies")
    assert hasattr(formalref.descriptor(), "cost_bound")


def test_vendored_expfw_files_unchanged():
    """The exp-framework verifier must stay byte-identical to ws/exp-framework @ 59bee8c."""
    from eca.verifiers.external import EXPFW_ROOT
    with open(os.path.join(EXPFW_ROOT, "SHA256SUMS")) as f:
        lines = [l.split() for l in f if l.strip()]
    assert len(lines) == 7
    for digest, rel in lines:
        with open(os.path.join(EXPFW_ROOT, rel), "rb") as g:
            assert hashlib.sha256(g.read()).hexdigest() == digest, rel
