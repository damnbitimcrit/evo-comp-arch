# trit5

Five balanced trits per byte, with in-band control codes, plus exact conversion to and from the per-byte mapping of llama.cpp's TQ1_0 weight format.

Work package 1 (supervisor), Square 0. Spec: technical audit B2 and G3 (`evidence/reports/2026-11-30-technical-audit.md`).

Evidence tags: [source] read in a cited file, [computed] derived by running code here, [measured] timed here, [reasoned] argued, [unverified] not checked.

## Status

- `make test` passes on the host and on riscv64 under qemu-user: 39,463 C checks per architecture, 0 failed; C dump identical to the Python reference dump (1,885 lines) on both. [computed]
- `make test-upstream` links the unmodified llama.cpp `ggml-quants.c` and passes on both: 522,571 checks, 0 failed. [computed]
- riscv64 results come from QEMU user-mode emulation (TCG). That is a prototype limit: it shows the code is correct for the RV64GC instruction set as QEMU 8.2.2 models it, not on silicon, and not inside a hypervisor.
- The control-code table matches the design doc (243 to 246 assigned, 247 to 255 reserved). Code 246 was changed from reserved to `BIAS_DRIFT` after the independent verification; see [Open items](#open-items) for what is still open.

## Format

### Trits and trit order

A trit is -1, 0 or +1. Five trits `t[0]..t[4]` make one data value:

```
digit[i] = t[i] + 1                                   (-1, 0, +1 -> 0, 1, 2)
value    = digit[0]*81 + digit[1]*27 + digit[2]*9 + digit[3]*3 + digit[4]
```

**`t[0]` is the most significant base-3 digit.** The value range is 0..242. Examples: `-----` is 0, `00000` is 121, `+++++` is 242, `+----` is 162, `----+` is 2.

This order and the digit mapping are the ones TQ1_0 uses (`q *= 3; q += xi` over the elements in order, `xi = round(x) + 1`). [source: llama.cpp `quantize_row_tq1_0_ref`]

### trit5-raw

One byte:

| Byte | Meaning |
|---|---|
| 0..242 | data: the value above, five trits |
| 243..255 | control code, never data |

### Control codes

| Byte | Name | Status |
|---|---|---|
| 243 | `UNCERTAIN` | assigned [source: design doc, "Data encoding: trit5 and control codes"] |
| 244 | `POISON` | assigned [source: same] |
| 245 | `NOT_READY` | assigned [source: same] |
| 246 | `BIAS_DRIFT` | assigned [source: same] |
| 247..255 | `RESERVED_247` .. `RESERVED_255` | reserved by the doc |

The table was checked against the owner's Markdown export of the design doc (dated Nov 29, 2026) on 2026-11-30.

The table lives in one place, `TRIT5_CONTROL_CODES` in `include/trit5.h`. The Python reference has its own copy (`ASSIGNED` in `ref/trit5_ref.py`); the cross-check fails until both agree.

### TQ1_0 byte mapping

```
tq1 = ceil(raw * 256 / 243) = (raw * 256 + 242) / 243      raw in 0..242
raw = floor(tq1 * 243 / 256), valid only if it maps back to tq1
```

- The 243 images use the whole range 0..255; 13 of them are in 243..255. So a TQ1_0 byte stream has no room for control codes (audit B2). [computed]
- 13 byte values are not an image of anything: 1, 20, 40, 60, 79, 99, 119, 138, 158, 178, 197, 217, 237. This is the audit's list, confirmed by test. [computed]
- A control code has no TQ1_0 form: `raw -> tq1` returns `TRIT5_ERR_CONTROL` for 243..255.
- `tq1 -> raw` returns `TRIT5_ERR_TQ1_INVALID` for the 13 non-image bytes. This is stricter than llama.cpp, whose decoder has no check and reads them as some other value (byte 1 decodes as `-----`, the same as byte 0). [computed: `make test-upstream` prints all 13]

### TQ1_0 block layout: what is covered

llama.cpp's `block_tq1_0` holds 256 elements (`QK_K = 256`) in 54 bytes. [source: `ggml-common.h`]

| Field | Size | Content | Covered here |
|---|---|---|---|
| `qs` | 48 bytes | 5 trits per byte, 240 elements | yes |
| `qh` | 4 bytes | 4 trits per byte, 16 elements | yes |
| `d` | 2 bytes | fp16 scale | **no** |

Element order (element `i` is `x[i]` of the float row), digit `n` = 0 is the most significant:

```
qs[b],  b = 0..31 : elements  b + 32*n,              n = 0..4   (elements   0..159)
qs[b],  b = 32..47: elements 160 + (b-32) + 16*n,    n = 0..4   (elements 160..239)
qh[b],  b = 0..3  : elements 240 + b + 4*n,          n = 0..3   (elements 240..255)
```

The trailing 16 elements, which do not fill groups of five, go into `qh`: four digits are shifted up by one place, so the fifth (least significant) digit is 0, and the result goes through the same `ceil(v*256/243)` map. Digit 0 is trit -1, so this is **not** the same as trit5-raw padding, which uses trit 0. [source: `quantize_row_tq1_0_ref`, "shift the first value to the most significant trit"]

`trit5_tq1_block_unpack` refuses a `qh` byte whose fifth digit is not 0 (`TRIT5_ERR_TQ1_TAIL`). llama.cpp ignores that digit. 81 of the 256 byte values are valid in `qh`. [computed]

Not covered:

- The scale `d`, fp16 conversion, and the float quantization itself (`amax`, `lroundf`). The core has no floating point. A caller converting weights does the float step and hands this library trits.
- Rows that are not a multiple of 256 elements. llama.cpp asserts `k % QK_K == 0`, so TQ1_0 itself has no such case.
- SIMD paths in `ggml-cpu`. Only the reference functions were checked.

The row API (`trit5_raw_to_tq1_row`, `trit5_tq1_to_raw_row`) is the plain per-byte map over `n` bytes and does no reordering. The block API does the reordering.

### Trit arrays and padding

`n` trits pack into `ceil(n/5)` bytes, in order. If `n` is not a multiple of 5, the last byte is completed with trits of value 0 in its least significant positions.

The trit count is not stored. The receiver must know `n`, and `trit5_unpack` then checks that the byte count is exactly `ceil(n/5)` and that every padding trit is 0 (`TRIT5_ERR_PADDING` otherwise).

### Streams

A stream is a byte sequence in which each byte 0..242 is five trits and each byte 243..255 is a control code. Rules:

- A control code sits on a 5-trit boundary. The writer refuses one inside an unfinished group (`TRIT5_ERR_UNALIGNED`); call `trit5_writer_pad` first, which completes the group with 0 trits.
- Padding added in the middle of a stream is indistinguishable from data trits of value 0. Only the padding of the last data byte can be checked, and only when the decoder is given the exact trit count.
- There is no in-band length, framing or checksum.

Example: trits `+ - +`, then `POISON`: bytes `184 244` (`+-+00` = 2\*81 + 0 + 2\*9 + 3 + 1 = 184).

## API

Header `include/trit5.h`, implementation `src/trit5.c`. Freestanding C11: needs only `<stddef.h>` and `<stdint.h>`, calls nothing external, no floating point, no mutable globals, reentrant. The build checks that the object file has no undefined symbols on both architectures.

All functions return `TRIT5_OK` (0) or a negative `TRIT5_ERR_*`; `trit5_reader_next` also returns `TRIT5_END` (1). Functions that take `err_index` report the position of the first bad input. Every function validates all input before writing any output, except the incremental writer.

| Function | Purpose |
|---|---|
| `trit5_is_data`, `trit5_is_control` | classify a raw byte |
| `trit5_control_name`, `trit5_control_is_assigned` | name table lookup |
| `trit5_pack5`, `trit5_unpack5` | five trits <-> one raw byte |
| `trit5_raw_to_tq1`, `trit5_tq1_to_raw`, `trit5_tq1_is_valid` | one byte between encodings |
| `trit5_raw_to_tq1_row`, `trit5_tq1_to_raw_row` | `n` bytes between encodings, in place allowed |
| `trit5_tq1_block_pack`, `trit5_tq1_block_unpack` | 256 trits <-> `qs[48]` + `qh[4]` |
| `trit5_packed_size`, `trit5_pack`, `trit5_unpack` | trit array <-> raw bytes, with padding |
| `trit5_writer_init`, `_put_trits`, `_pad`, `_put_control`, `_finish` | incremental stream encoder |
| `trit5_reader_init`, `trit5_reader_next` | byte-by-byte stream decoder |
| `trit5_stream_decode` | one-shot: trits plus a list of control events |
| `trit5_status_name`, `trit5_strerror` | status text |

Errors:

| Status | When |
|---|---|
| `TRIT5_ERR_ARG` | null or inconsistent argument |
| `TRIT5_ERR_TRIT` | a trit is not -1, 0 or +1 |
| `TRIT5_ERR_CONTROL` | raw byte 243..255 where data is expected |
| `TRIT5_ERR_TQ1_INVALID` | byte is not a TQ1_0 image |
| `TRIT5_ERR_TQ1_TAIL` | `qh` byte with a non-zero fifth digit |
| `TRIT5_ERR_NOSPACE` | output buffer too small |
| `TRIT5_ERR_LENGTH` | byte count does not match the trit count |
| `TRIT5_ERR_PADDING` | a padding trit is not 0 |
| `TRIT5_ERR_UNALIGNED` | control code inside an unfinished group |
| `TRIT5_ERR_NOT_CONTROL` | `put_control` with a byte 0..242 |

Using it in a hypervisor: compile `src/trit5.c` with the hypervisor's own flags. The Makefile builds it with `-ffreestanding -fno-stack-protector` (and `-mcmodel=medany` on riscv64). It has not been linked into Xvisor or any hypervisor yet. [unverified]

## Build and test

Needs: `gcc`, `make`, `python3`, `gcc-riscv64-linux-gnu`, `qemu-user` (Ubuntu 24.04 package names).

```
cd implementation/trit5
make test             # python reference, host, riscv64 under qemu-riscv64
make test-host        # host only
make test-riscv64     # riscv64 only

sh scripts/fetch-upstream.sh     # pinned llama.cpp into /home/user/build/trit5/upstream
make test-upstream               # link the real ggml-quants.c, host + riscv64

make bench            # host throughput estimate
```

Build output goes to `build/` (ignored by git); override with `make BUILD=/some/dir`.

### What the tests cover

`tests/test_trit5.c` (39,463 checks):

- every one of the 3^5 trit tuples through `pack5` and back, with the order pinned by known values;
- all 256 byte inputs to every decoder: `unpack5`, `raw_to_tq1`, `tq1_to_raw`, `tq1_is_valid`, `unpack` with 1..5 trits, `reader_next`, `stream_decode`, `put_control`, and block `unpack` in `qs` and `qh` positions;
- round trips over all 243 data values in both encodings and both conversion directions; all 13 control codes classified, named, rejected by the TQ1_0 converter and carried through streams;
- the TQ1_0 table against the upstream formula, and the upstream decoder's digit extraction against the trits;
- the audit's list of 13 unused TQ1_0 bytes, exactly and in order, and its count of 13 images in 243..255;
- row API error position for a bad byte at every index, and no output on error;
- arrays of every length 0..64, the padding rule exhaustively for one byte, streams with all 13 codes interleaved between segments of every length mod 5;
- the block layout against a restatement of the upstream loops.

`ref/trit5_ref.py` is an independent Python reference written from this README. It builds its tables by enumeration and exact fractions instead of the C integer arithmetic. `selftest` runs 3,045 checks of its own.

### Cross-check dump

`tests/dump_trit5.c` and `trit5_ref.py dump` each print the same 1,885 lines, compared byte for byte:

```
STATUS <value> <name>
RAW <b> DATA <5 trits> TQ1 <q>          | RAW <b> CONTROL <name> assigned|reserved
TQ1 <q> VALID RAW <v> TRITS <5 trits> QH <4 trits or ->   | TQ1 <q> INVALID
UNPACK <byte> <n trits> <status> [<trits>]
PACK <n> <trits> <hex>
STREAM <id> <hex>
DECODE <id> <n trits> <trits> <NAME>@<byte pos>/<data bytes before> ...
BLOCK <seed> <qs hex> <qh hex>
```

Trits print as `-`, `0`, `+`.

### Test vectors

Pseudo-random trits come from `x = (x * 1103515245 + 12345) mod 2^31`, `trit = ((x >> 16) mod 3) - 1`, seeded as each test states. This generator is the one thing the C and Python sides share by definition.

### Results on this machine

Host: Intel Xeon 2.10 GHz, 4 vCPU, Ubuntu 24.04, gcc 13.3.0. Cross: riscv64-linux-gnu-gcc 13.3.0, qemu-riscv64 8.2.2. 2026-11-30.

| Check | Host | riscv64 (qemu-user, prototype limit) |
|---|---|---|
| C tests | 39,463 checks, 0 failed | 39,463 checks, 0 failed |
| C dump vs Python | 1,885 lines identical | 1,885 lines identical |
| Undefined symbols in `trit5.o` | 0 | 0 |
| Real upstream (`test-upstream`) | 522,571 checks, 0 failed | 522,571 checks, 0 failed |
| Python reference selftest | 3,045 checks, 0 failed | n/a |

Four deliberate faults in the library (wrong rounding constant, wrong padding digit, wrong `qs` stride, off-by-one data limit) each made `make test-host` fail, with 156 to 770 failed checks. [computed]

Throughput, host only, one core, `-O2`, 1 MiB of packed bytes, median of 15 runs, with other builds running on the machine at the same time [measured]:

| Operation | MiB/s of packed bytes |
|---|---|
| `trit5_pack` | about 200 (two runs: 165, 202) |
| `trit5_unpack` | about 150 (135, 159) |
| `trit5_raw_to_tq1_row` | about 1,000 (935, 1,147) |
| `trit5_tq1_to_raw_row` | about 740 (727, 745) |

These are rough: the machine was loaded and run-to-run spread was 20%. No throughput was measured on riscv64, where QEMU timing would not mean anything.

## Reuse and licence

- **Reused from llama.cpp (MIT, Copyright (c) 2023-2026 The ggml authors):** the TQ1_0 format itself, meaning the byte mapping `ceil(v*256/243)`, the digit order and the block element order. Read at commit `9a278b02b83d476d7c9758c8c91e32392f896e66` (2026-11-30) of `https://github.com/ggml-org/llama.cpp`, files `ggml/src/ggml-quants.c` (`quantize_row_tq1_0_ref` at line 2332, `dequantize_row_tq1_0` at line 2444) and `ggml/src/ggml-common.h` (`block_tq1_0`).
- **`src/trit5.c` and `include/trit5.h`** contain no copied upstream code.
- **`tests/test_trit5.c`** contains a restatement of the upstream integer expressions and loop structure, with floats removed, as the test oracle. It is derived from the MIT source and says so in its header. The upstream MIT notice accompanies the test oracle.
- **`tests/upstream_check.c`** compiles against the unmodified upstream source fetched outside the repo. No upstream file is stored here.
- The independently developed trit5 code is MIT under [D17](../../architecture/decisions/D17-licence.md). The [upstream MIT notice](third_party/llama.cpp-LICENSE) covers the llama.cpp-derived test oracle.

## Open items

1. *(closed 2026-11-30)* The control-code table now matches the design doc: 243-246 assigned, 247-255 reserved.
2. *(closed 2026-11-30)* 243..245 were checked against the design doc.
3. **Stream framing is not defined.** No in-band length, end marker or checksum. The trit count travels out of band. If the design doc defines framing, the stream layer changes; the byte-level format does not.
4. **Padding trit is a choice made here** (0, so an all-padding byte is 121). TQ1_0's `qh` tail uses digit 0 (trit -1) instead. The design doc may specify otherwise. [reasoned]
5. **Control codes only on 5-trit boundaries** is also a choice made here; it follows from one byte being either data or control.
6. **G3 mapping** (control codes as exchange-format `bound.kind` values) is not implemented. This library only carries the codes.
7. **Not yet linked into a hypervisor**, and not run on RISC-V hardware.
8. **No SIMD or table-driven fast path.** The byte functions are arithmetic. If stream throughput matters, a 256-entry table is the obvious next step, and the exhaustive tests already cover it.
9. **Upstream drift.** The check is pinned to one commit. `scripts/fetch-upstream.sh` holds the hash.
