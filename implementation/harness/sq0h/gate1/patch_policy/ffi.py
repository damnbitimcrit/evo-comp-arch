"""ctypes binding of the host shared object built by build.py.

The argument and verdict types are declared here from sq0_pp.h's prototype and
`struct sq0_pp_verdict` text [source: ws/wp1 @ fa33e47 include/sq0_pp.h]:

    int sq0_pp_check(const uint8_t *policy, size_t policy_len,
                     const uint8_t *req, size_t req_len, struct sq0_pp_verdict *out);
    struct { u16 type, version; u32 length; u8 decision; u8 reason; u16 rule_index; }  (12 bytes)

Fixed: the verdict buffer is pre-filled with 0xA5 before every call, so a field the
library leaves unwritten is visible; inputs are passed from private copies and
compared afterwards, so a write into the request or the policy is detected
(`InputModified`).
Free: `None` for policy or request passes a NULL pointer; `out=False` passes a NULL
verdict pointer.

Prototype limit: a host x86-64 build of the library (parity level S1). Buffers come
from ctypes, not exact-size mallocs, so an over-read by a few bytes is not caught here;
the AddressSanitizer stream driver (fuzz.run_driver) covers that.
"""
from __future__ import annotations

import ctypes

from sq0h.gate1.patch_policy.layout import Verdict, VERDICT_SIZE


class _VerdictC(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint16), ("version", ctypes.c_uint16), ("length", ctypes.c_uint32),
                ("decision", ctypes.c_uint8), ("reason", ctypes.c_uint8), ("rule_index", ctypes.c_uint16)]


assert ctypes.sizeof(_VerdictC) == VERDICT_SIZE


class InputModified(AssertionError):
    pass


class PatchPolicyLib:
    def __init__(self, so_path: str):
        self.path = so_path
        self._lib = ctypes.CDLL(so_path)
        f = self._lib.sq0_pp_check
        f.restype = ctypes.c_int
        f.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                      ctypes.POINTER(_VerdictC)]
        self._f = f
        self._out = _VerdictC()
        self.calls = 0

    def check(self, policy: bytes | None, req: bytes | None, policy_len: int | None = None,
              req_len: int | None = None, out: bool = True, fill: int = 0xA5) -> Verdict:
        """One call. Lengths default to the buffers' lengths; they can be overridden to
        pass a length shorter than the buffer (never longer: that would be our over-read)."""
        pbuf = rbuf = None
        if policy is not None:
            pbuf = ctypes.create_string_buffer(bytes(policy), max(len(policy), 1))
        if req is not None:
            rbuf = ctypes.create_string_buffer(bytes(req), max(len(req), 1))
        plen = len(policy) if policy is not None and policy_len is None else (policy_len or 0)
        rlen = len(req) if req is not None and req_len is None else (req_len or 0)
        if policy is not None and plen > len(policy) or req is not None and rlen > len(req):
            raise ValueError("length beyond the buffer")
        ctypes.memset(ctypes.byref(self._out), fill, VERDICT_SIZE)
        rc = self._f(pbuf, plen, rbuf, rlen, ctypes.byref(self._out) if out else None)
        self.calls += 1
        if policy is not None and pbuf.raw[:len(policy)] != bytes(policy):
            raise InputModified("sq0_pp_check wrote into the policy buffer")
        if req is not None and rbuf.raw[:len(req)] != bytes(req):
            raise InputModified("sq0_pp_check wrote into the request buffer")
        return Verdict.from_bytes(rc, ctypes.string_at(ctypes.byref(self._out), VERDICT_SIZE))
