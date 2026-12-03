"""Mutants of the positive control, each seeded with one defect a forward-compatibility property must catch.

They measure the harness's power: a property that passes every mutant aimed at it has shown nothing. Each mutant names
the property it targets (`target`). A detected mutant is evidence that the check can fail for that defect class, not
that it catches every defect of the class.
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import api  # noqa: E402
import model  # noqa: E402
from adapters.control import Control, Refuse, unframe, frame, jdump, _j  # noqa: E402


class M1Misread(Control):
    """Skips unknown critical extensions and unknown etypes/kinds instead of refusing: returns a different value."""
    name, target = "M1-misread", "P1"

    def read_unit(self, u, gen):
        o = json.loads(u)
        from adapters.control import _p
        v = _p(o["v"])
        for e in o["x"]:
            if self.knows(gen, e):
                self.apply(v, e, gen)
        if v["bound"].get("eps", 0) is None:
            v["bound"]["eps"] = []
        return v


class M2OverRefuse(Control):
    """Stops at the first unit it cannot read: everything after it is lost (refusal scope = the rest of the stream)."""
    name, target = "M2-over-refuse", "P2"

    def decode(self, stream, gen):
        out = super().decode(stream, gen)
        for i, it in enumerate(out.items):
            if it.kind == "refused":
                out.items = out.items[:i]
                out.stream_error = it.code
                break
        return out


class M3RelayDrops(Control):
    """A re-encoding relay that drops what it cannot decode instead of forwarding it."""
    name, target = "M3-relay-drops-unknown", "P3"

    def relay(self, stream, gen, op, pred=None):
        if op == "forward":
            return stream
        vals = []
        for u in unframe(stream):
            try:
                v = self.read_unit(u, gen)
            except Refuse:
                continue
            if op == "reencode" or pred(v):
                vals.append(v)
        return frame(self._units(vals, gen))


class M4BytesIdentity(Control):
    """Identity is a hash of the encoded unit, so it changes with the encoding."""
    name, target = "M4-identity-over-bytes", "P4"

    def ident(self, v, u):
        import hashlib
        return hashlib.sha256(u).digest()


class M5CanonByKnownModes(Control):
    """A reader that knows "pow2" rejects plain magnitudes where pow2 would apply ("not the shortest known mode"): the
    first synthesis draft's rule, before sec 4.4."""
    name, target = "M5-canonical-by-known-modes", "P5"

    def read_unit(self, u, gen):
        v = super().read_unit(u, gen)
        if gen >= 2 and not any(e.get("id") == "magx" for e in json.loads(u)["x"]) and self._pow2(v) is not None:
            raise Refuse("E_NONCANONICAL", "pow2 would be shorter")
        return v


class M5bLabelGate(Control):
    """Every unit carries its writer's generation and a reader refuses a newer one, used or not: the synthesis
    GROUP-version gate in another design."""
    name, target = "M5b-generation-label-gate", "P5"

    def _units(self, values, gen, future=None):
        units = super()._units(values, gen, future)
        out = []
        for u in units:
            o = json.loads(u)
            o["x"].append({"id": "gen", "crit": True, "g": gen})
            out.append(jdump(o))
        return out

    def knows(self, gen, ext):
        return True if ext.get("id") == "gen" else super().knows(gen, ext)

    def apply(self, v, ext, gen):
        if ext["id"] == "gen":
            if ext["g"] > gen:
                raise Refuse("E_VERSION", f"written by G{ext['g']}")
            return
        super().apply(v, ext, gen)


class M6DropsOldMode(Control):
    """From G5 on, the reader no longer implements the G2 "pow2" mode (replaced by "desc"): archives break."""
    name, target = "M6-drops-old-mode", "P6"

    def knows(self, gen, ext):
        if gen >= 5 and ext.get("id") == "magx" and ext.get("mode") == "pow2":
            return False
        return super().knows(gen, ext)


class M7IgnoresAdvert(Control):
    """The session writer ignores the peer's advertisement, and the handshake does not bind capability lists."""
    name, target = "M7-ignores-advertisement", "P7"

    def session_encode(self, values, gen, peer_advert, policy="default"):
        return self.encode(values, gen)

    def handshake(self, gen_i, gen_r, key, mitm=None):
        h = super().handshake(gen_i, gen_r, key, mitm)
        return {"agreed": h["agreed"], "detected": False}


class M8StripsIgnorable(Control):
    """A re-encoding relay drops the unknown safe-to-ignore children it does not know (Rule 5.3 applied to a relay that
    changes no value)."""
    name, target = "M8-relay-strips-unknown-noncritical", "P8"

    def keep_on_relay(self, v, gen):
        return model.core(v, gen)


class M9NoInterpreter(Control):
    """The newest reader has no descriptor interpreter: only "pow2" is known."""
    name, target = "M9-no-descriptor-interpreter", "P9"
    has_descriptor_interpreter = True       # it still claims one: the harness must catch the broken claim

    def knows(self, gen, ext):
        if ext.get("id") == "magx" and ext.get("mode") == "desc":
            return False
        return super().knows(gen, ext)


MUTANTS = [M1Misread(), M2OverRefuse(), M3RelayDrops(), M4BytesIdentity(), M5CanonByKnownModes(), M5bLabelGate(),
           M6DropsOldMode(), M7IgnoresAdvert(), M8StripsIgnorable(), M9NoInterpreter()]
