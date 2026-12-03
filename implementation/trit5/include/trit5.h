/*
 * trit5 - five balanced trits per byte, with in-band control codes.
 *
 * Two encodings of the same 243 data values (see README.md):
 *
 *   trit5-raw  byte = plain base-3 value 0..242; bytes 243..255 are control
 *              codes and never data. Used for supervisor streams.
 *   TQ1_0      byte = ceil(value * 256 / 243), the per-byte mapping used by
 *              llama.cpp's GGML_TYPE_TQ1_0 weights. Uses the whole 0..255
 *              range (13 byte values are unused), so it has no room for
 *              control codes.
 *
 * Trit order (both encodings): trit[0] is the MOST significant base-3 digit.
 *
 *   digit[i] = trit[i] + 1                      (-1,0,+1 -> 0,1,2)
 *   value    = digit[0]*81 + digit[1]*27 + digit[2]*9 + digit[3]*3 + digit[4]
 *
 * Freestanding C11: this header needs only <stddef.h> and <stdint.h>, and
 * trit5.c references no external symbol (no libc, no libgcc, no floating
 * point, no static mutable state). All functions are reentrant.
 */
#ifndef TRIT5_H
#define TRIT5_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define TRIT5_TRITS_PER_BYTE 5
#define TRIT5_DATA_COUNT     243 /* 3^5: raw bytes 0..242 are data        */
#define TRIT5_DATA_MAX       242
#define TRIT5_CTRL_FIRST     243 /* raw bytes 243..255 are control codes  */
#define TRIT5_CTRL_COUNT     13
#define TRIT5_ZERO_BYTE      121 /* raw byte for five 0 trits             */

/*
 * Control-code name table. THIS IS THE ONE PLACE TO EDIT.
 *
 *   X(byte value, name, assigned)
 *
 * 243..245 are the assignments known from the design doc via the technical
 * design doc's control-code table ("Data encoding: trit5 and control codes"):
 * 243 UNCERTAIN, 244 POISON, 245 NOT_READY, 246 BIAS_DRIFT, 247-255 reserved.
 * To assign a code: change its name, set the last field to 1, and update the
 * same table in ref/trit5_ref.py (the cross-check fails until both agree).
 */
#define TRIT5_CONTROL_CODES(X)   \
    X(243, UNCERTAIN,    1)      \
    X(244, POISON,       1)      \
    X(245, NOT_READY,    1)      \
    X(246, BIAS_DRIFT,   1)      \
    X(247, RESERVED_247, 0)      \
    X(248, RESERVED_248, 0)      \
    X(249, RESERVED_249, 0)      \
    X(250, RESERVED_250, 0)      \
    X(251, RESERVED_251, 0)      \
    X(252, RESERVED_252, 0)      \
    X(253, RESERVED_253, 0)      \
    X(254, RESERVED_254, 0)      \
    X(255, RESERVED_255, 0)

enum trit5_control {
#define TRIT5_X_ENUM(value, name, assigned) TRIT5_CTRL_##name = (value),
    TRIT5_CONTROL_CODES(TRIT5_X_ENUM)
#undef TRIT5_X_ENUM
    TRIT5_CTRL_END_ = 256
};

/* Status codes. 0 is success, 1 is end-of-stream, negative is an error. */
#define TRIT5_STATUS_CODES(X)                                               \
    X(TRIT5_OK,               0, "ok")                                      \
    X(TRIT5_END,              1, "end of stream")                           \
    X(TRIT5_ERR_ARG,         -1, "null or inconsistent argument")           \
    X(TRIT5_ERR_TRIT,        -2, "trit value outside -1..+1")               \
    X(TRIT5_ERR_CONTROL,     -3, "control byte (243..255) where data expected") \
    X(TRIT5_ERR_TQ1_INVALID, -4, "byte is not a TQ1_0 image of any data value") \
    X(TRIT5_ERR_TQ1_TAIL,    -5, "TQ1_0 qh byte has a non-zero fifth digit") \
    X(TRIT5_ERR_NOSPACE,     -6, "output buffer too small")                 \
    X(TRIT5_ERR_LENGTH,      -7, "byte count does not match trit count")    \
    X(TRIT5_ERR_PADDING,     -8, "padding trit is not 0")                   \
    X(TRIT5_ERR_UNALIGNED,   -9, "control code inside an unfinished 5-trit group") \
    X(TRIT5_ERR_NOT_CONTROL, -10, "byte 0..242 is not a control code")

enum trit5_status {
#define TRIT5_X_ENUM(name, value, text) name = (value),
    TRIT5_STATUS_CODES(TRIT5_X_ENUM)
#undef TRIT5_X_ENUM
    TRIT5_STATUS_END_ = -128
};

/* Identifier of a status code ("TRIT5_ERR_CONTROL"); "TRIT5_?" if unknown. */
const char *trit5_status_name(int status);
/* Short description of a status code. */
const char *trit5_strerror(int status);

/* ---- classification of trit5-raw bytes ---------------------------------- */

static inline int trit5_is_data(uint8_t b)    { return b <= TRIT5_DATA_MAX; }
static inline int trit5_is_control(uint8_t b) { return b >= TRIT5_CTRL_FIRST; }

/* Name from the table above, without prefix ("POISON", "RESERVED_250").
 * NULL for data bytes 0..242. */
const char *trit5_control_name(uint8_t b);
/* 1 if b is a control code with a known assignment, 0 otherwise
 * (data bytes and RESERVED_n codes both give 0). */
int trit5_control_is_assigned(uint8_t b);

/* ---- one byte ----------------------------------------------------------- */

/* t[0] is the most significant digit. TRIT5_ERR_TRIT if any t[i] is not
 * -1, 0 or +1; *out is then left untouched. */
int trit5_pack5(const int8_t t[5], uint8_t *out);
/* TRIT5_ERR_CONTROL if b > 242; t is then left untouched. */
int trit5_unpack5(uint8_t b, int8_t t[5]);

/* ---- TQ1_0 per-byte mapping --------------------------------------------- */

/* raw 0..242 -> ceil(raw*256/243). TRIT5_ERR_CONTROL if raw > 242: a control
 * code has no TQ1_0 representation. */
int trit5_raw_to_tq1(uint8_t raw, uint8_t *tq1);
/* Inverse. TRIT5_ERR_TQ1_INVALID for the 13 bytes that are not an image
 * (1,20,40,60,79,99,119,138,158,178,197,217,237). */
int trit5_tq1_to_raw(uint8_t tq1, uint8_t *raw);
int trit5_tq1_is_valid(uint8_t tq1);

/*
 * Row API: convert n bytes, each holding five trits, between the encodings.
 * This is a per-byte map; it does not reorder anything (see the block API
 * below for the TQ1_0 block layout).
 *
 * The whole input is validated before anything is written: on error dst is
 * untouched and *err_index (if not NULL) is the index of the first bad byte.
 * src == dst is allowed; partial overlap is not.
 */
int trit5_raw_to_tq1_row(const uint8_t *src, uint8_t *dst, size_t n,
                         size_t *err_index);
int trit5_tq1_to_raw_row(const uint8_t *src, uint8_t *dst, size_t n,
                         size_t *err_index);

/*
 * TQ1_0 block trit layout (llama.cpp block_tq1_0, QK_K = 256):
 *   qs[48]  5 trits per byte, 240 elements, column-interleaved
 *   qh[4]   4 trits per byte, 16 elements, fifth (least significant) base-3
 *           digit is 0
 *   d       fp16 scale -- NOT handled by this library
 *
 * trits[i] is element i of the 256-element block, as in the float row that
 * llama.cpp quantizes. Element order matches quantize_row_tq1_0_ref /
 * dequantize_row_tq1_0.
 *
 * pack:   TRIT5_ERR_TRIT, *err_index = element index. Outputs untouched.
 * unpack: TRIT5_ERR_TQ1_INVALID or TRIT5_ERR_TQ1_TAIL; *err_index is the
 *         byte index, 0..47 for qs and 48..51 for qh. Output untouched.
 *         Stricter than llama.cpp, whose decoder accepts every byte.
 */
#define TRIT5_TQ1_BLOCK_TRITS 256
#define TRIT5_TQ1_QS_BYTES    48
#define TRIT5_TQ1_QH_BYTES    4

int trit5_tq1_block_pack(const int8_t trits[TRIT5_TQ1_BLOCK_TRITS],
                         uint8_t qs[TRIT5_TQ1_QS_BYTES],
                         uint8_t qh[TRIT5_TQ1_QH_BYTES], size_t *err_index);
int trit5_tq1_block_unpack(const uint8_t qs[TRIT5_TQ1_QS_BYTES],
                           const uint8_t qh[TRIT5_TQ1_QH_BYTES],
                           int8_t trits[TRIT5_TQ1_BLOCK_TRITS],
                           size_t *err_index);

/* ---- trit arrays, trit5-raw, no control codes --------------------------- */

/* ceil(n_trits / 5). */
static inline size_t trit5_packed_size(size_t n_trits)
{
    return n_trits / 5 + (n_trits % 5 != 0);
}

/*
 * Pack n trits into ceil(n/5) raw bytes. If n is not a multiple of 5 the
 * last byte is completed with trits of value 0 in its least significant
 * positions. The trit count is not stored: the receiver must know n.
 *
 * TRIT5_ERR_NOSPACE if cap is too small (nothing written).
 * TRIT5_ERR_TRIT with *err_index = index of the bad trit (nothing written).
 */
int trit5_pack(const int8_t *trits, size_t n, uint8_t *dst, size_t cap,
               size_t *written, size_t *err_index);

/*
 * Unpack exactly n_trits trits from n_bytes raw bytes. Strict:
 *   TRIT5_ERR_LENGTH   n_bytes != ceil(n_trits/5)
 *   TRIT5_ERR_CONTROL  a byte is > 242      (*err_index = byte index)
 *   TRIT5_ERR_PADDING  a padding trit != 0  (*err_index = last byte index)
 * On error the output is untouched.
 */
int trit5_unpack(const uint8_t *src, size_t n_bytes, int8_t *trits,
                 size_t n_trits, size_t *err_index);

/* ---- streams: data bytes with interleaved control codes ----------------- */

/*
 * A trit5 stream is a byte sequence. Each byte 0..242 carries five trits;
 * each byte 243..255 is a control code. A control code can only sit on a
 * 5-trit boundary. The stream has no in-band length or framing.
 */

typedef struct {
    uint8_t *buf;
    size_t   cap;
    size_t   pos;      /* bytes written so far                         */
    uint8_t  acc;      /* base-3 value of the pending partial group    */
    uint8_t  nacc;     /* trits in the pending partial group, 0..4     */
    int      err;      /* sticky: first error, 0 if none               */
} trit5_writer;

void trit5_writer_init(trit5_writer *w, uint8_t *buf, size_t cap);
/* Append trits. A full group of five is emitted as soon as it is complete. */
int trit5_writer_put_trits(trit5_writer *w, const int8_t *trits, size_t n);
/* Complete a pending partial group with 0 trits; no-op when aligned. */
int trit5_writer_pad(trit5_writer *w);
/* Append one control byte. TRIT5_ERR_NOT_CONTROL if code < 243,
 * TRIT5_ERR_UNALIGNED if a partial group is pending (call _pad first). */
int trit5_writer_put_control(trit5_writer *w, uint8_t code);
/* Pad, then report the stream length. */
int trit5_writer_finish(trit5_writer *w, size_t *len);
/* After any error the writer stays failed: every later call returns the
 * same error. Bytes already in buf are a valid stream prefix. */

enum { TRIT5_ITEM_DATA = 0, TRIT5_ITEM_CONTROL = 1 };

typedef struct {
    int     kind;      /* TRIT5_ITEM_DATA or TRIT5_ITEM_CONTROL        */
    uint8_t byte;      /* the raw byte                                 */
    int8_t  trits[5];  /* valid when kind == TRIT5_ITEM_DATA           */
    size_t  pos;       /* byte offset in the stream                    */
} trit5_item;

typedef struct {
    const uint8_t *buf;
    size_t         len;
    size_t         pos;
} trit5_reader;

void trit5_reader_init(trit5_reader *r, const uint8_t *buf, size_t len);
/* TRIT5_OK with *item filled, or TRIT5_END. Every byte value is either data
 * or control, so reading itself cannot hit an invalid byte. */
int trit5_reader_next(trit5_reader *r, trit5_item *item);

typedef struct {
    uint8_t code;        /* 243..255                                   */
    size_t  byte_pos;    /* offset of the control byte in the stream   */
    size_t  data_before; /* number of data bytes before it             */
} trit5_ctrl_event;

#define TRIT5_LEN_ANY ((size_t)-1)

/*
 * One-shot decode of a whole stream into trits plus a control-event list.
 *
 * n_expected: exact number of trits the stream carries, or TRIT5_LEN_ANY to
 *   take 5 trits from every data byte. With an exact count the stream must
 *   contain exactly ceil(n_expected/5) data bytes (TRIT5_ERR_LENGTH) and the
 *   padding trits of the last data byte must be 0 (TRIT5_ERR_PADDING,
 *   *err_index = that byte's offset).
 * trits/trits_cap, ev/ev_cap: output arrays; TRIT5_ERR_NOSPACE if too small.
 *   ev may be NULL with ev_cap 0 only if the stream has no control codes.
 * *n_trits, *n_ev: counts written (either pointer may be NULL).
 * Everything is validated first: on error nothing is written.
 */
int trit5_stream_decode(const uint8_t *src, size_t len,
                        int8_t *trits, size_t trits_cap, size_t n_expected,
                        size_t *n_trits,
                        trit5_ctrl_event *ev, size_t ev_cap, size_t *n_ev,
                        size_t *err_index);

#ifdef __cplusplus
}
#endif

#endif /* TRIT5_H */
