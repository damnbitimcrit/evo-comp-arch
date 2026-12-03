"""The energy PROXY model. Not a measurement.

No energy counter is readable in this container (no RAPL access), and an
emulator's own energy says nothing about the engine it emulates. So every
energy number in this workstream is this proxy: a count of operations and
conversions times a per-event energy. The per-event constants are
**[unverified]**: recalled order-of-magnitude figures, not read in a source
in this session. They are handed to the Prior-art session for checking; a
corrected table changes every proxy number proportionally per event class,
which is why reports give the event counts as well.

Per-event constants (joules):
- Digital arithmetic, by format, multiply / add. Order of magnitude of the
  widely quoted 45 nm figures (Horowitz, ISSCC 2014) [unverified].
- Memory traffic per byte moved between engines (the waist's transfer cost).
- Analog crossbar: one multiply-accumulate in the array, plus one DAC
  conversion per input element and one ADC conversion per output element.
  ADC energy scales as FOM * 2**bits (Walden figure of merit) [unverified].
"""
from __future__ import annotations

PROXY_LABEL = "energy PROXY (ref-impl eca/energy.py; constants [unverified])"

# (multiply, add) joules per operation
DIGITAL = {
    "f64": (20e-12, 0.9e-12 * 2),
    "f32": (3.7e-12, 0.9e-12),
    "f16": (1.1e-12, 0.4e-12),
    "bf16": (1.1e-12, 0.4e-12),
    "f8": (0.4e-12, 0.2e-12),
    "i32": (3.1e-12, 0.1e-12),
    "i8": (0.2e-12, 0.03e-12),
    "i4": (0.1e-12, 0.015e-12),
    "trit": (0.0, 0.03e-12),          # ternary weights: add/subtract/skip, no multiply
}
BYTE_MOVED = 10e-12                    # per byte crossing an engine boundary (DRAM-class)
ANALOG_MAC = 10e-15                    # per cell per read
ADC_FOM = 5e-15                        # joules per conversion step
DAC_PER_BIT = 1e-15                    # joules per bit per conversion
ANALOG_PROGRAM_CELL = 1e-9              # joules per cell programmed (write-verify; a few pulses at nJ class)


def digital(fmt: str, mults: int, adds: int) -> float:
    m, a = DIGITAL[fmt]
    return mults * m + adds * a


def adc(bits: int, conversions: int) -> float:
    return conversions * ADC_FOM * (2 ** bits)


def dac(bits: int, conversions: int) -> float:
    return conversions * DAC_PER_BIT * bits


def analog_mvm(rows: int, cols: int, dac_bits: int, adc_bits: int) -> float:
    return rows * cols * ANALOG_MAC + dac(dac_bits, cols) + adc(adc_bits, rows)


def transfer(nbytes: int) -> float:
    return nbytes * BYTE_MOVED
