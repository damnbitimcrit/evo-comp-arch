"""Adapter API of the forward-compatibility harness (candidate-agnostic).

A compact codec takes part by implementing `Adapter`. The harness never parses a candidate's bytes: it builds values
(semantics.py RichValues, plus the harness keys of model.py), asks the adapter to write them as some generation, to
read them as some generation, to relay them, and compares what comes back with what went in.

Generations form a chain (model.GENERATIONS): G1 is the baseline, and G(k+1) knows everything Gk knows plus one new
element (a magnitude mode, a seed form, a per-member column, a safe-to-ignore child, a must-understand child, an
etype, a bound kind). A reader or writer "of generation g" knows exactly the elements of G1..g.

Rules for adapter authors (the results are only as honest as the adapter):
  1. Implement the candidate as its normative text specifies. Where the text leaves something open (an encoder
     policy, a future element's wire form), implement what the text says a future element MUST or SHOULD be, and say
     so in `notes`. Where the candidate has no mechanism for something the harness asks (a capability list, a
     handshake, a descriptor interpreter), return None from that method: the harness reports NOT_PROVIDED. Do not
     add a mechanism the candidate does not have.
  2. A reader of generation g must not use knowledge of elements newer than g, and must not consult the writer.
  3. Every conforming writer policy the candidate permits that matters for a property goes in `writer_policies`.
     A property holds for the FORMAT only if it holds for every listed policy; the harness also reports the best one.
  4. Readers salvage: a refusal is per unit (record, group, value) and carries how many values the unit held, so the
     harness can tell which values were refused. A reader that cannot say how many values a refused unit held
     reports count=None; the harness then cannot attribute the refusal (P2 "reports which" fails from that point).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Item:
    """One thing a reader reports, in stream order."""
    kind: str                       # "value" | "refused"
    value: dict | None = None       # "value": the RichValue as delivered (harness keys included)
    ident: bytes | None = None      # "value": the candidate's per-value identity (what a signature covers), or None
    count: int | None = None        # "refused": values the refused unit held (None: the reader cannot say)
    code: str = ""                  # "refused": error code
    detail: str = ""


@dataclass
class Outcome:
    items: list = field(default_factory=list)
    stream_error: str | None = None   # a stream-level stop: everything after it is lost, without a count
    notes: list = field(default_factory=list)


class Adapter:
    """Base class. Methods that a candidate cannot support return None (reported NOT_PROVIDED)."""

    name = "abstract"
    description = ""
    writer_policies = ("default",)    # every conforming encoder policy that matters (rule 3); the first is the default
    session_policies = ("default",)   # how a session writer may use (or ignore) the peer's advertisement
    notes: dict = {}                  # property id or topic -> what the adapter had to assume or simulate

    # -- files ----------------------------------------------------------------------------------------------------
    def encode(self, values: list, gen: int, policy: str = "default") -> bytes:
        """A stream written by a generation-`gen` writer under `policy`. Values carry only elements gen knows."""
        raise NotImplementedError

    def decode(self, stream: bytes, gen: int) -> Outcome:
        """A salvaging generation-`gen` reader. Never raises for bad input: a refusal is an Item, a stop stream_error."""
        raise NotImplementedError

    # -- relays ---------------------------------------------------------------------------------------------------
    def relay(self, stream: bytes, gen: int, op: str, pred=None) -> bytes:
        """A generation-`gen` relay. op:
          "forward"  pass the stream on without changing it (it need not understand it);
          "reencode" decode what it can and write it again with its own writer; units it cannot decode go on
                     unchanged, in place (D-formal-28 refinement 1: unknown elements forwarded opaquely);
          "subset"   forward only the values for which pred(value) is true, re-encoding as needed; units it cannot
                     decode go on unchanged (it cannot evaluate pred on them).
        A relay changes no value."""
        raise NotImplementedError

    def units(self, stream: bytes) -> list | None:
        """The stream's forwarding units as byte strings (records), for record-level authentication. None: no units."""
        return None

    # -- sessions (P7) --------------------------------------------------------------------------------------------
    def advertise(self, gen: int) -> bytes | None:
        """The wire form of a generation-`gen` reader's capability advertisement (None: the candidate has none)."""
        return None

    def session_encode(self, values: list, gen: int, peer_advert: bytes, policy: str = "default") -> bytes | None:
        """A generation-`gen` session writer's stream for a peer that advertised `peer_advert`."""
        return None

    def handshake(self, gen_i: int, gen_r: int, key: bytes, mitm=None) -> dict | None:
        """Run the candidate's capability negotiation between an initiator of gen_i and a responder of gen_r that
        share `key` (a stand-in for a D-formal-33 profile's keys; the relay does not hold it). mitm(direction, bytes)
        -> bytes is applied to every message in transit. Returns {"agreed": [capability names], "detected": bool}
        (detected: an endpoint found the transcript altered), or None when the candidate has no negotiation."""
        return None

    # -- future representations (P9, D-formal-40 follow-up) -------------------------------------------------------
    def encode_future(self, values: list, rep: str) -> bytes | None:
        """A stream written by a writer LATER than the newest generation, using future magnitude representation
        `rep` (model.FUTURE_REPS) in the most compact form the candidate would give it. None: not expressible."""
        return None

    def p9_claims(self, rep: str) -> bool:
        """True if the adapter claims a newest-generation reader decodes `rep` without a software update."""
        return False

    # -- informational ---------------------------------------------------------------------------------------------
    def reader_state(self, gen: int) -> dict:
        """What a generation-gen reader must keep to read everything older (e.g. CANON variants). Informational."""
        return {}


def align(outcome: Outcome, n: int):
    """Attribute a reader's items to source positions 0..n-1 (encoders preserve order).
    Returns (slots, complete): slots[i] = ("value", value, ident) | ("refused", code) | ("lost", why);
    complete is False when a refusal had no count, the stream stopped, or the totals disagree."""
    slots, i, complete = [], 0, True
    for it in outcome.items:
        if it.kind == "value":
            if i < n:
                slots.append(("value", it.value, it.ident))
            i += 1
        else:
            if it.count is None:
                complete = False
                break
            for _ in range(it.count):
                if i < n:
                    slots.append(("refused", it.code))
                i += 1
    if outcome.stream_error is not None:
        complete = False
    if i != n:
        complete = False
    while len(slots) < n:
        slots.append(("lost", outcome.stream_error or "unattributed"))
    return slots[:n], complete
