/*
 * trit5 core. Freestanding C11: no libc, no libgcc calls, no floating point,
 * no mutable globals. See include/trit5.h and README.md.
 *
 * Reuse statement: the TQ1_0 byte mapping (ceil(v*256/243)) and the block
 * element order implemented here are those of llama.cpp's ggml-quants.c
 * (quantize_row_tq1_0_ref / dequantize_row_tq1_0, MIT licence, Copyright (c)
 * 2023-2026 The ggml authors). No upstream code is copied into this file;
 * the arithmetic was re-derived and is tested against the upstream formula
 * and, optionally, against the compiled upstream source (make test-upstream).
 */
#include "trit5.h"

/* ---- names -------------------------------------------------------------- */

const char *trit5_control_name(uint8_t b)
{
    switch (b) {
#define TRIT5_X_NAME(value, name, assigned) case (value): return #name;
        TRIT5_CONTROL_CODES(TRIT5_X_NAME)
#undef TRIT5_X_NAME
    default:
        return (const char *)0;
    }
}

int trit5_control_is_assigned(uint8_t b)
{
    switch (b) {
#define TRIT5_X_ASSIGNED(value, name, assigned) case (value): return (assigned);
        TRIT5_CONTROL_CODES(TRIT5_X_ASSIGNED)
#undef TRIT5_X_ASSIGNED
    default:
        return 0;
    }
}

const char *trit5_status_name(int status)
{
    switch (status) {
#define TRIT5_X_SNAME(name, value, text) case (value): return #name;
        TRIT5_STATUS_CODES(TRIT5_X_SNAME)
#undef TRIT5_X_SNAME
    default:
        return "TRIT5_?";
    }
}

const char *trit5_strerror(int status)
{
    switch (status) {
#define TRIT5_X_STEXT(name, value, text) case (value): return text;
        TRIT5_STATUS_CODES(TRIT5_X_STEXT)
#undef TRIT5_X_STEXT
    default:
        return "unknown trit5 status";
    }
}

/* ---- one byte ----------------------------------------------------------- */

static int trit_ok(int8_t t)
{
    return t >= -1 && t <= 1;
}

int trit5_pack5(const int8_t t[5], uint8_t *out)
{
    unsigned v = 0;
    int i;

    if (!t || !out)
        return TRIT5_ERR_ARG;
    for (i = 0; i < 5; i++) {
        if (!trit_ok(t[i]))
            return TRIT5_ERR_TRIT;
        v = v * 3u + (unsigned)(t[i] + 1);
    }
    *out = (uint8_t)v;
    return TRIT5_OK;
}

/* b must be <= 242 */
static void unpack5_unchecked(uint8_t b, int8_t t[5])
{
    unsigned v = b;
    int i;

    for (i = 4; i >= 0; i--) {
        t[i] = (int8_t)((int)(v % 3u) - 1);
        v /= 3u;
    }
}

int trit5_unpack5(uint8_t b, int8_t t[5])
{
    if (!t)
        return TRIT5_ERR_ARG;
    if (!trit5_is_data(b))
        return TRIT5_ERR_CONTROL;
    unpack5_unchecked(b, t);
    return TRIT5_OK;
}

/* ---- TQ1_0 per-byte mapping --------------------------------------------- */

/* v <= 242 */
static uint8_t tq1_image(unsigned v)
{
    return (uint8_t)((v * 256u + 242u) / 243u);
}

/* Candidate preimage: floor(q*243/256). It is the real preimage exactly
 * when tq1_image() maps it back to q. */
static unsigned tq1_candidate(uint8_t q)
{
    return ((unsigned)q * 243u) >> 8;
}

int trit5_tq1_is_valid(uint8_t tq1)
{
    return tq1_image(tq1_candidate(tq1)) == tq1;
}

int trit5_raw_to_tq1(uint8_t raw, uint8_t *tq1)
{
    if (!tq1)
        return TRIT5_ERR_ARG;
    if (!trit5_is_data(raw))
        return TRIT5_ERR_CONTROL;
    *tq1 = tq1_image(raw);
    return TRIT5_OK;
}

int trit5_tq1_to_raw(uint8_t tq1, uint8_t *raw)
{
    unsigned v;

    if (!raw)
        return TRIT5_ERR_ARG;
    v = tq1_candidate(tq1);
    if (tq1_image(v) != tq1)
        return TRIT5_ERR_TQ1_INVALID;
    *raw = (uint8_t)v;
    return TRIT5_OK;
}

int trit5_raw_to_tq1_row(const uint8_t *src, uint8_t *dst, size_t n,
                         size_t *err_index)
{
    size_t i;

    if (n && (!src || !dst))
        return TRIT5_ERR_ARG;
    for (i = 0; i < n; i++) {
        if (!trit5_is_data(src[i])) {
            if (err_index)
                *err_index = i;
            return TRIT5_ERR_CONTROL;
        }
    }
    for (i = 0; i < n; i++)
        dst[i] = tq1_image(src[i]);
    return TRIT5_OK;
}

int trit5_tq1_to_raw_row(const uint8_t *src, uint8_t *dst, size_t n,
                         size_t *err_index)
{
    size_t i;

    if (n && (!src || !dst))
        return TRIT5_ERR_ARG;
    for (i = 0; i < n; i++) {
        if (!trit5_tq1_is_valid(src[i])) {
            if (err_index)
                *err_index = i;
            return TRIT5_ERR_TQ1_INVALID;
        }
    }
    for (i = 0; i < n; i++)
        dst[i] = (uint8_t)tq1_candidate(src[i]);
    return TRIT5_OK;
}

/* ---- TQ1_0 block layout ------------------------------------------------- */

/*
 * Element index of digit n (0 = most significant) of block byte b.
 *   qs[0..31]   : element  b      + 32*n            (elements   0..159)
 *   qs[32..47]  : element 160 + (b-32) + 16*n       (elements 160..239)
 *   qh[0..3]    : element 240 + (b-48) + 4*n, n<4   (elements 240..255)
 */
static size_t tq1_elem(size_t b, size_t n)
{
    if (b < 32)
        return b + 32 * n;
    if (b < 48)
        return 160 + (b - 32) + 16 * n;
    return 240 + (b - 48) + 4 * n;
}

int trit5_tq1_block_pack(const int8_t trits[TRIT5_TQ1_BLOCK_TRITS],
                         uint8_t qs[TRIT5_TQ1_QS_BYTES],
                         uint8_t qh[TRIT5_TQ1_QH_BYTES], size_t *err_index)
{
    size_t i, b, n;

    if (!trits || !qs || !qh)
        return TRIT5_ERR_ARG;
    for (i = 0; i < TRIT5_TQ1_BLOCK_TRITS; i++) {
        if (!trit_ok(trits[i])) {
            if (err_index)
                *err_index = i;
            return TRIT5_ERR_TRIT;
        }
    }
    for (b = 0; b < TRIT5_TQ1_QS_BYTES + TRIT5_TQ1_QH_BYTES; b++) {
        size_t nd = b < TRIT5_TQ1_QS_BYTES ? 5 : 4;
        unsigned v = 0;

        for (n = 0; n < nd; n++)
            v = v * 3u + (unsigned)(trits[tq1_elem(b, n)] + 1);
        if (b < TRIT5_TQ1_QS_BYTES) {
            qs[b] = tq1_image(v);
        } else {
            /* four digits, shifted up; fifth digit is 0 */
            qh[b - TRIT5_TQ1_QS_BYTES] = tq1_image(v * 3u);
        }
    }
    return TRIT5_OK;
}

int trit5_tq1_block_unpack(const uint8_t qs[TRIT5_TQ1_QS_BYTES],
                           const uint8_t qh[TRIT5_TQ1_QH_BYTES],
                           int8_t trits[TRIT5_TQ1_BLOCK_TRITS],
                           size_t *err_index)
{
    size_t b, n;

    if (!trits || !qs || !qh)
        return TRIT5_ERR_ARG;
    for (b = 0; b < TRIT5_TQ1_QS_BYTES + TRIT5_TQ1_QH_BYTES; b++) {
        uint8_t q = b < TRIT5_TQ1_QS_BYTES ? qs[b] : qh[b - TRIT5_TQ1_QS_BYTES];
        int st = TRIT5_OK;

        if (!trit5_tq1_is_valid(q))
            st = TRIT5_ERR_TQ1_INVALID;
        else if (b >= TRIT5_TQ1_QS_BYTES && tq1_candidate(q) % 3u != 0)
            st = TRIT5_ERR_TQ1_TAIL;
        if (st != TRIT5_OK) {
            if (err_index)
                *err_index = b;
            return st;
        }
    }
    for (b = 0; b < TRIT5_TQ1_QS_BYTES + TRIT5_TQ1_QH_BYTES; b++) {
        uint8_t q = b < TRIT5_TQ1_QS_BYTES ? qs[b] : qh[b - TRIT5_TQ1_QS_BYTES];
        size_t nd = b < TRIT5_TQ1_QS_BYTES ? 5 : 4;
        int8_t t[5];

        unpack5_unchecked((uint8_t)tq1_candidate(q), t);
        for (n = 0; n < nd; n++)
            trits[tq1_elem(b, n)] = t[n];
    }
    return TRIT5_OK;
}

/* ---- trit arrays -------------------------------------------------------- */

int trit5_pack(const int8_t *trits, size_t n, uint8_t *dst, size_t cap,
               size_t *written, size_t *err_index)
{
    size_t nbytes = trit5_packed_size(n);
    size_t i, k;

    if (n && (!trits || !dst))
        return TRIT5_ERR_ARG;
    if (cap < nbytes)
        return TRIT5_ERR_NOSPACE;
    for (i = 0; i < n; i++) {
        if (!trit_ok(trits[i])) {
            if (err_index)
                *err_index = i;
            return TRIT5_ERR_TRIT;
        }
    }
    for (k = 0; k < nbytes; k++) {
        unsigned v = 0;
        size_t j;

        for (j = 0; j < 5; j++) {
            size_t idx = k * 5 + j;
            /* padding: trit 0, digit 1 */
            v = v * 3u + (idx < n ? (unsigned)(trits[idx] + 1) : 1u);
        }
        dst[k] = (uint8_t)v;
    }
    if (written)
        *written = nbytes;
    return TRIT5_OK;
}

/* 1 if the trits of data byte b beyond the first `used` are all 0. */
static int padding_ok(uint8_t b, size_t used)
{
    int8_t t[5];
    size_t j;

    unpack5_unchecked(b, t);
    for (j = used; j < 5; j++) {
        if (t[j] != 0)
            return 0;
    }
    return 1;
}

int trit5_unpack(const uint8_t *src, size_t n_bytes, int8_t *trits,
                 size_t n_trits, size_t *err_index)
{
    size_t k;

    if ((n_bytes && !src) || (n_trits && !trits))
        return TRIT5_ERR_ARG;
    if (n_bytes != trit5_packed_size(n_trits))
        return TRIT5_ERR_LENGTH;
    for (k = 0; k < n_bytes; k++) {
        if (!trit5_is_data(src[k])) {
            if (err_index)
                *err_index = k;
            return TRIT5_ERR_CONTROL;
        }
    }
    if (n_trits % 5 != 0 && !padding_ok(src[n_bytes - 1], n_trits % 5)) {
        if (err_index)
            *err_index = n_bytes - 1;
        return TRIT5_ERR_PADDING;
    }
    for (k = 0; k < n_bytes; k++) {
        int8_t t[5];
        size_t j;

        unpack5_unchecked(src[k], t);
        for (j = 0; j < 5 && k * 5 + j < n_trits; j++)
            trits[k * 5 + j] = t[j];
    }
    return TRIT5_OK;
}

/* ---- stream writer ------------------------------------------------------ */

void trit5_writer_init(trit5_writer *w, uint8_t *buf, size_t cap)
{
    if (!w)
        return;
    w->buf = buf;
    w->cap = buf ? cap : 0;
    w->pos = 0;
    w->acc = 0;
    w->nacc = 0;
    w->err = TRIT5_OK;
}

static int writer_fail(trit5_writer *w, int err)
{
    w->err = err;
    return err;
}

static int writer_emit(trit5_writer *w, uint8_t b)
{
    if (w->pos >= w->cap)
        return writer_fail(w, TRIT5_ERR_NOSPACE);
    w->buf[w->pos++] = b;
    return TRIT5_OK;
}

int trit5_writer_put_trits(trit5_writer *w, const int8_t *trits, size_t n)
{
    size_t i;

    if (!w)
        return TRIT5_ERR_ARG;
    if (w->err)
        return w->err;
    if (n && !trits)
        return writer_fail(w, TRIT5_ERR_ARG);
    for (i = 0; i < n; i++) {
        if (!trit_ok(trits[i]))
            return writer_fail(w, TRIT5_ERR_TRIT);
        w->acc = (uint8_t)(w->acc * 3u + (unsigned)(trits[i] + 1));
        if (++w->nacc == 5) {
            uint8_t b = w->acc;

            w->acc = 0;
            w->nacc = 0;
            if (writer_emit(w, b) != TRIT5_OK)
                return w->err;
        }
    }
    return TRIT5_OK;
}

int trit5_writer_pad(trit5_writer *w)
{
    static const int8_t zeros[4] = { 0, 0, 0, 0 };

    if (!w)
        return TRIT5_ERR_ARG;
    if (w->err)
        return w->err;
    if (w->nacc == 0)
        return TRIT5_OK;
    return trit5_writer_put_trits(w, zeros, (size_t)(5 - w->nacc));
}

int trit5_writer_put_control(trit5_writer *w, uint8_t code)
{
    if (!w)
        return TRIT5_ERR_ARG;
    if (w->err)
        return w->err;
    if (!trit5_is_control(code))
        return writer_fail(w, TRIT5_ERR_NOT_CONTROL);
    if (w->nacc != 0)
        return writer_fail(w, TRIT5_ERR_UNALIGNED);
    return writer_emit(w, code);
}

int trit5_writer_finish(trit5_writer *w, size_t *len)
{
    int st = trit5_writer_pad(w);

    if (st != TRIT5_OK)
        return st;
    if (len)
        *len = w->pos;
    return TRIT5_OK;
}

/* ---- stream reader ------------------------------------------------------ */

void trit5_reader_init(trit5_reader *r, const uint8_t *buf, size_t len)
{
    if (!r)
        return;
    r->buf = buf;
    r->len = buf ? len : 0;
    r->pos = 0;
}

int trit5_reader_next(trit5_reader *r, trit5_item *item)
{
    uint8_t b;
    int j;

    if (!r || !item)
        return TRIT5_ERR_ARG;
    if (r->pos >= r->len)
        return TRIT5_END;
    b = r->buf[r->pos];
    item->byte = b;
    item->pos = r->pos++;
    if (trit5_is_data(b)) {
        item->kind = TRIT5_ITEM_DATA;
        unpack5_unchecked(b, item->trits);
    } else {
        item->kind = TRIT5_ITEM_CONTROL;
        for (j = 0; j < 5; j++)
            item->trits[j] = 0;
    }
    return TRIT5_OK;
}

int trit5_stream_decode(const uint8_t *src, size_t len,
                        int8_t *trits, size_t trits_cap, size_t n_expected,
                        size_t *n_trits,
                        trit5_ctrl_event *ev, size_t ev_cap, size_t *n_ev,
                        size_t *err_index)
{
    size_t i, n_data = 0, n_ctrl = 0, last_data = 0, total, out = 0, e = 0;

    if (len && !src)
        return TRIT5_ERR_ARG;
    for (i = 0; i < len; i++) {
        if (trit5_is_data(src[i])) {
            n_data++;
            last_data = i;
        } else {
            n_ctrl++;
        }
    }
    if (n_expected == TRIT5_LEN_ANY) {
        if (n_data > ((size_t)-1) / 5)
            return TRIT5_ERR_LENGTH;
        total = n_data * 5;
    } else {
        if (n_data != trit5_packed_size(n_expected))
            return TRIT5_ERR_LENGTH;
        total = n_expected;
        if (total % 5 != 0 && !padding_ok(src[last_data], total % 5)) {
            if (err_index)
                *err_index = last_data;
            return TRIT5_ERR_PADDING;
        }
    }
    if (total > trits_cap || n_ctrl > ev_cap)
        return TRIT5_ERR_NOSPACE;
    if ((total && !trits) || (n_ctrl && !ev))
        return TRIT5_ERR_ARG;

    n_data = 0;
    for (i = 0; i < len; i++) {
        if (trit5_is_data(src[i])) {
            int8_t t[5];
            size_t j;

            unpack5_unchecked(src[i], t);
            for (j = 0; j < 5 && out < total; j++)
                trits[out++] = t[j];
            n_data++;
        } else {
            ev[e].code = src[i];
            ev[e].byte_pos = i;
            ev[e].data_before = n_data;
            e++;
        }
    }
    if (n_trits)
        *n_trits = total;
    if (n_ev)
        *n_ev = e;
    return TRIT5_OK;
}
