/*
 * Exhaustive tests for trit5. Hosted program (uses stdio); the library under
 * test is the freestanding object.
 *
 * The functions upstream_tq1_byte(), upstream_tq1_digit() and the loops in
 * upstream_block_pack()/upstream_block_unpack() restate, with floats removed,
 * the integer arithmetic and loop structure of llama.cpp ggml-quants.c
 * quantize_row_tq1_0_ref / dequantize_row_tq1_0 (commit
 * 9a278b02b83d476d7c9758c8c91e32392f896e66). llama.cpp is MIT licensed,
 * Copyright (c) 2023-2026 The ggml authors. They are the oracle here and are
 * deliberately not shared with src/trit5.c.
 */
#include <stdio.h>
#include <string.h>

#include "trit5.h"

static unsigned long n_checks, n_failed;
static unsigned long group_checks, group_failed;
static const char *group_name;

#define CHECK(cond)                                                        \
    do {                                                                   \
        n_checks++;                                                        \
        if (!(cond)) {                                                     \
            n_failed++;                                                    \
            if (n_failed <= 40)                                            \
                printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);     \
        }                                                                  \
    } while (0)

static void begin(const char *name)
{
    group_name = name;
    group_checks = n_checks;
    group_failed = n_failed;
}

static void end(void)
{
    printf("%-34s %8lu checks %4lu failed\n", group_name,
           n_checks - group_checks, n_failed - group_failed);
}

/* ---- oracle: upstream integer arithmetic -------------------------------- */

static uint8_t upstream_tq1_byte(uint8_t q)
{
    /* ceiling division (243 == pow(3, 5)) */
    q = ((uint16_t)q * 256 + (243 - 1)) / 243;
    return q;
}

/* digit n (0 = first element) as dequantize_row_tq1_0 extracts it; 0..2 */
static int upstream_tq1_digit(uint8_t stored, int n)
{
    static const uint8_t pow3[6] = { 1, 3, 9, 27, 81, 243 };
    uint8_t q = (uint8_t)(stored * pow3[n]);
    int16_t xi = (int16_t)(((uint16_t)q * 3) >> 8);
    return xi;
}

static void upstream_block_pack(const int8_t *x, uint8_t qs[48], uint8_t qh[4])
{
    size_t j, m, n;

    for (j = 0; j < 48 - 48 % 32; j += 32) {
        for (m = 0; m < 32; ++m) {
            uint8_t q = 0;
            for (n = 0; n < 5; ++n) {
                int xi = x[m + n * 32] + 1;
                q *= 3;
                q += xi;
            }
            qs[j + m] = upstream_tq1_byte(q);
        }
        x += 5 * 32;
    }
    for (j = 48 - 48 % 32; j < 48; j += 16) {
        for (m = 0; m < 16; ++m) {
            uint8_t q = 0;
            for (n = 0; n < 5; ++n) {
                int xi = x[m + n * 16] + 1;
                q *= 3;
                q += xi;
            }
            qs[j + m] = upstream_tq1_byte(q);
        }
        x += 5 * 16;
    }
    for (j = 0; j < 4; ++j) {
        uint8_t q = 0;
        for (m = 0; m < 4; ++m) {
            int xi = x[j + m * 4] + 1;
            q *= 3;
            q += xi;
        }
        q *= 3;
        qh[j] = upstream_tq1_byte(q);
    }
}

static void upstream_block_unpack(const uint8_t qs[48], const uint8_t qh[4],
                                  int8_t *y)
{
    size_t j, m, n;

    for (j = 0; j < 48 - 48 % 32; j += 32)
        for (n = 0; n < 5; ++n)
            for (m = 0; m < 32; ++m)
                *y++ = (int8_t)(upstream_tq1_digit(qs[j + m], (int)n) - 1);
    for (j = 48 - 48 % 32; j < 48; j += 16)
        for (n = 0; n < 5; ++n)
            for (m = 0; m < 16; ++m)
                *y++ = (int8_t)(upstream_tq1_digit(qs[j + m], (int)n) - 1);
    for (n = 0; n < 4; ++n)
        for (j = 0; j < 4; ++j)
            *y++ = (int8_t)(upstream_tq1_digit(qh[j], (int)n) - 1);
}

/* ---- helpers ------------------------------------------------------------ */

/* Test-vector generator, defined in README.md ("Test vectors"). */
static uint32_t lcg_state;

static int8_t lcg_trit(void)
{
    lcg_state = (lcg_state * 1103515245u + 12345u) & 0x7fffffffu;
    return (int8_t)((int)((lcg_state >> 16) % 3u) - 1);
}

static const uint8_t audit_unused[13] = { 1,  20,  40,  60,  79,  99, 119,
                                          138, 158, 178, 197, 217, 237 };

static int in_audit_unused(int q)
{
    int i;
    for (i = 0; i < 13; i++)
        if (audit_unused[i] == q)
            return 1;
    return 0;
}

/* ---- tests -------------------------------------------------------------- */

static void test_pack5(void)
{
    int8_t t[5], u[5];
    uint8_t b, seen[256];
    int a, c, d, e, f, i, st, count = 0;
    static const int8_t bad[] = { 2, -2, 3, 127, -128, 100 };
    static const struct { int8_t t[5]; uint8_t v; } known[] = {
        { { -1, -1, -1, -1, -1 }, 0 },   { { 0, 0, 0, 0, 0 }, 121 },
        { { 1, 1, 1, 1, 1 }, 242 },      { { 1, -1, -1, -1, -1 }, 162 },
        { { -1, -1, -1, -1, 1 }, 2 },    { { 0, -1, -1, -1, -1 }, 81 },
        { { -1, 0, -1, -1, -1 }, 27 },   { { -1, -1, 0, -1, -1 }, 9 },
        { { -1, -1, -1, 0, -1 }, 3 },    { { -1, -1, -1, -1, 0 }, 1 },
        { { 1, 0, -1, 0, 1 }, 2 * 81 + 27 + 0 + 3 + 2 },
    };

    begin("pack5/unpack5 (trit order)");
    memset(seen, 0, sizeof seen);
    /* all 3^5 trit tuples, first trit most significant */
    for (a = -1; a <= 1; a++)
    for (c = -1; c <= 1; c++)
    for (d = -1; d <= 1; d++)
    for (e = -1; e <= 1; e++)
    for (f = -1; f <= 1; f++) {
        t[0] = (int8_t)a; t[1] = (int8_t)c; t[2] = (int8_t)d;
        t[3] = (int8_t)e; t[4] = (int8_t)f;
        b = 255;
        CHECK(trit5_pack5(t, &b) == TRIT5_OK);
        CHECK(b == (a + 1) * 81 + (c + 1) * 27 + (d + 1) * 9 + (e + 1) * 3 + (f + 1));
        CHECK(b == count); /* lexicographic order == numeric order */
        CHECK(b <= 242 && !seen[b]);
        seen[b] = 1;
        memset(u, 9, sizeof u);
        CHECK(trit5_unpack5(b, u) == TRIT5_OK);
        CHECK(memcmp(t, u, 5) == 0);
        count++;
    }
    CHECK(count == 243);
    for (i = 0; i < 243; i++)
        CHECK(seen[i]);

    for (i = 0; i < (int)(sizeof known / sizeof known[0]); i++) {
        CHECK(trit5_pack5(known[i].t, &b) == TRIT5_OK && b == known[i].v);
        CHECK(trit5_unpack5(known[i].v, u) == TRIT5_OK &&
              memcmp(u, known[i].t, 5) == 0);
    }
    CHECK(TRIT5_ZERO_BYTE == 121);

    /* every byte value through the decoder */
    for (i = 0; i < 256; i++) {
        memset(u, 9, sizeof u);
        st = trit5_unpack5((uint8_t)i, u);
        if (i <= 242) {
            CHECK(st == TRIT5_OK);
            b = 255;
            CHECK(trit5_pack5(u, &b) == TRIT5_OK && b == i);
        } else {
            CHECK(st == TRIT5_ERR_CONTROL);
            CHECK(u[0] == 9 && u[1] == 9 && u[2] == 9 && u[3] == 9 && u[4] == 9);
        }
    }

    /* invalid trits in each position */
    for (i = 0; i < 5; i++) {
        size_t k;
        for (k = 0; k < sizeof bad; k++) {
            memset(t, 0, sizeof t);
            t[i] = bad[k];
            b = 77;
            CHECK(trit5_pack5(t, &b) == TRIT5_ERR_TRIT);
            CHECK(b == 77);
        }
    }
    CHECK(trit5_pack5(NULL, &b) == TRIT5_ERR_ARG);
    CHECK(trit5_pack5(t, NULL) == TRIT5_ERR_ARG);
    CHECK(trit5_unpack5(0, NULL) == TRIT5_ERR_ARG);
    end();
}

static void test_classify(void)
{
    int i, j, n_data = 0, n_ctrl = 0, n_assigned = 0;
    char expect[32];

    begin("classification + control names");
    for (i = 0; i < 256; i++) {
        const char *name = trit5_control_name((uint8_t)i);

        CHECK(trit5_is_data((uint8_t)i) == (i <= 242));
        CHECK(trit5_is_control((uint8_t)i) == (i >= 243));
        CHECK(trit5_is_data((uint8_t)i) != trit5_is_control((uint8_t)i));
        n_data += trit5_is_data((uint8_t)i);
        n_ctrl += trit5_is_control((uint8_t)i);
        n_assigned += trit5_control_is_assigned((uint8_t)i);
        if (i <= 242) {
            CHECK(name == NULL);
            CHECK(trit5_control_is_assigned((uint8_t)i) == 0);
        } else {
            CHECK(name != NULL);
            if (i >= 247 && name) {
                sprintf(expect, "RESERVED_%d", i);
                CHECK(strcmp(name, expect) == 0);
                CHECK(trit5_control_is_assigned((uint8_t)i) == 0);
            }
            for (j = 243; j < i; j++)
                CHECK(name && strcmp(name, trit5_control_name((uint8_t)j)) != 0);
        }
    }
    CHECK(n_data == 243 && n_ctrl == 13 && n_assigned == 4);
    CHECK(strcmp(trit5_control_name(243), "UNCERTAIN") == 0);
    CHECK(strcmp(trit5_control_name(244), "POISON") == 0);
    CHECK(strcmp(trit5_control_name(245), "NOT_READY") == 0);
    CHECK(strcmp(trit5_control_name(246), "BIAS_DRIFT") == 0);
    CHECK(TRIT5_CTRL_BIAS_DRIFT == 246);
    CHECK(TRIT5_CTRL_UNCERTAIN == 243 && TRIT5_CTRL_POISON == 244 &&
          TRIT5_CTRL_NOT_READY == 245 && TRIT5_CTRL_RESERVED_255 == 255);
    CHECK(trit5_control_is_assigned(243) && trit5_control_is_assigned(244) &&
          trit5_control_is_assigned(245));
    CHECK(strcmp(trit5_status_name(TRIT5_ERR_CONTROL), "TRIT5_ERR_CONTROL") == 0);
    CHECK(strcmp(trit5_status_name(12345), "TRIT5_?") == 0);
    CHECK(strcmp(trit5_strerror(TRIT5_OK), "ok") == 0);
    CHECK(trit5_strerror(-99) != NULL);
    end();
}

static void test_tq1_bytes(void)
{
    int i, n, st, valid = 0, high = 0, unused_seen = 0, prev = -1;
    uint8_t q, r, hit[256];
    int8_t t[5];

    begin("TQ1_0 byte map, both directions");
    memset(hit, 0, sizeof hit);
    /* raw -> tq1: all 256 inputs */
    for (i = 0; i < 256; i++) {
        q = 7;
        st = trit5_raw_to_tq1((uint8_t)i, &q);
        if (i <= 242) {
            CHECK(st == TRIT5_OK);
            CHECK(q == upstream_tq1_byte((uint8_t)i));       /* upstream formula */
            CHECK(q == (i * 256 + 242) / 243);
            CHECK((int)q > prev);                             /* strictly increasing */
            prev = q;
            CHECK(!hit[q]);
            hit[q] = 1;
            high += q >= 243;
            /* round trip raw -> tq1 -> raw */
            r = 255;
            CHECK(trit5_tq1_to_raw(q, &r) == TRIT5_OK && r == i);
            /* upstream decoder reads the same trits out of the stored byte */
            CHECK(trit5_unpack5((uint8_t)i, t) == TRIT5_OK);
            for (n = 0; n < 5; n++)
                CHECK(upstream_tq1_digit(q, n) == t[n] + 1);
        } else {
            CHECK(st == TRIT5_ERR_CONTROL);                   /* all 13 codes */
            CHECK(q == 7);
        }
    }
    CHECK(high == 13); /* audit B2: 13 stored values fall in 243..255 */
    CHECK(hit[0] && hit[255]);

    /* tq1 -> raw: all 256 inputs */
    for (i = 0; i < 256; i++) {
        r = 9;
        st = trit5_tq1_to_raw((uint8_t)i, &r);
        CHECK(trit5_tq1_is_valid((uint8_t)i) == (st == TRIT5_OK));
        CHECK((st == TRIT5_OK) == (hit[i] != 0));
        if (st == TRIT5_OK) {
            valid++;
            CHECK(r <= 242);
            /* round trip tq1 -> raw -> tq1 */
            q = 0;
            CHECK(trit5_raw_to_tq1(r, &q) == TRIT5_OK && q == i);
            CHECK(!in_audit_unused(i));
        } else {
            CHECK(st == TRIT5_ERR_TQ1_INVALID);
            CHECK(r == 9);
            /* audit B2: the unused bytes are exactly this list, in order */
            CHECK(unused_seen < 13 && audit_unused[unused_seen] == i);
            unused_seen++;
        }
    }
    CHECK(valid == 243);
    CHECK(unused_seen == 13);
    CHECK(trit5_raw_to_tq1(0, NULL) == TRIT5_ERR_ARG);
    CHECK(trit5_tq1_to_raw(0, NULL) == TRIT5_ERR_ARG);
    end();
}

static void test_rows(void)
{
    uint8_t all[256], out[256], back[256], img[243];
    size_t err, i;
    int st;

    begin("row API");
    for (i = 0; i < 256; i++)
        all[i] = (uint8_t)i;

    /* valid: all 243 data values */
    CHECK(trit5_raw_to_tq1_row(all, img, 243, &err) == TRIT5_OK);
    for (i = 0; i < 243; i++)
        CHECK(img[i] == upstream_tq1_byte((uint8_t)i));
    CHECK(trit5_tq1_to_raw_row(img, back, 243, &err) == TRIT5_OK);
    CHECK(memcmp(back, all, 243) == 0);

    /* in place */
    memcpy(out, all, 243);
    CHECK(trit5_raw_to_tq1_row(out, out, 243, NULL) == TRIT5_OK);
    CHECK(memcmp(out, img, 243) == 0);
    CHECK(trit5_tq1_to_raw_row(out, out, 243, NULL) == TRIT5_OK);
    CHECK(memcmp(out, all, 243) == 0);

    /* all 256 raw bytes: first control code is at index 243 */
    memset(out, 0xAA, sizeof out);
    err = 9999;
    CHECK(trit5_raw_to_tq1_row(all, out, 256, &err) == TRIT5_ERR_CONTROL);
    CHECK(err == 243);
    for (i = 0; i < 256; i++)
        CHECK(out[i] == 0xAA); /* nothing written on error */

    /* all 256 tq1 bytes: first non-image is byte 1 */
    err = 9999;
    CHECK(trit5_tq1_to_raw_row(all, out, 256, &err) == TRIT5_ERR_TQ1_INVALID);
    CHECK(err == 1);
    for (i = 0; i < 256; i++)
        CHECK(out[i] == 0xAA);

    /* a bad byte at every position, every bad value */
    for (i = 0; i < 243; i++) {
        int k;
        for (k = 0; k < 13; k++) {
            memcpy(back, all, 243);
            back[i] = (uint8_t)(243 + k);
            err = 9999;
            st = trit5_raw_to_tq1_row(back, out, 243, &err);
            CHECK(st == TRIT5_ERR_CONTROL && err == i);
            memcpy(back, img, 243);
            back[i] = audit_unused[k];
            err = 9999;
            st = trit5_tq1_to_raw_row(back, out, 243, &err);
            CHECK(st == TRIT5_ERR_TQ1_INVALID && err == i);
        }
    }
    CHECK(trit5_raw_to_tq1_row(NULL, NULL, 0, NULL) == TRIT5_OK);
    CHECK(trit5_tq1_to_raw_row(NULL, NULL, 0, NULL) == TRIT5_OK);
    CHECK(trit5_raw_to_tq1_row(NULL, out, 1, NULL) == TRIT5_ERR_ARG);
    CHECK(trit5_tq1_to_raw_row(all, NULL, 1, NULL) == TRIT5_ERR_ARG);
    /* error without err_index must not crash */
    CHECK(trit5_raw_to_tq1_row(all, out, 256, NULL) == TRIT5_ERR_CONTROL);
    end();
}

static void test_pack_arrays(void)
{
    int8_t trits[80], back[80];
    uint8_t buf[32], ref5[32];
    size_t n, i, written, err;
    int b, used;

    begin("trit arrays + padding");
    for (n = 0; n <= 64; n++) {
        lcg_state = (uint32_t)(n + 1);
        for (i = 0; i < n; i++)
            trits[i] = lcg_trit();
        memset(buf, 0xEE, sizeof buf);
        written = 999;
        CHECK(trit5_pack(trits, n, buf, sizeof buf, &written, &err) == TRIT5_OK);
        CHECK(written == (n + 4) / 5);
        CHECK(written == trit5_packed_size(n));
        CHECK(buf[written] == 0xEE);
        /* same bytes as pack5 on zero-padded groups */
        for (i = 0; i < written; i++) {
            int8_t g[5] = { 0, 0, 0, 0, 0 };
            size_t j;
            for (j = 0; j < 5 && i * 5 + j < n; j++)
                g[j] = trits[i * 5 + j];
            CHECK(trit5_pack5(g, &ref5[i]) == TRIT5_OK && ref5[i] == buf[i]);
            CHECK(buf[i] <= 242);
        }
        memset(back, 9, sizeof back);
        CHECK(trit5_unpack(buf, written, back, n, &err) == TRIT5_OK);
        CHECK(memcmp(back, trits, n) == 0);
        CHECK(back[n] == 9); /* no write past n */

        /* wrong byte count */
        CHECK(trit5_unpack(buf, written + 1, back, n, &err) == TRIT5_ERR_LENGTH);
        if (written)
            CHECK(trit5_unpack(buf, written - 1, back, n, &err) == TRIT5_ERR_LENGTH);
        /* too small output */
        if (written)
            CHECK(trit5_pack(trits, n, buf, written - 1, &written, &err) ==
                  TRIT5_ERR_NOSPACE);
        /* control byte at every position */
        for (i = 0; i < trit5_packed_size(n); i++) {
            uint8_t save = buf[i];
            buf[i] = (uint8_t)(243 + (i + n) % 13);
            err = 999;
            memset(back, 9, sizeof back);
            CHECK(trit5_unpack(buf, trit5_packed_size(n), back, n, &err) ==
                  TRIT5_ERR_CONTROL);
            CHECK(err == i && back[0] == 9);
            buf[i] = save;
        }
        /* bad trit at every position */
        for (i = 0; i < n; i++) {
            int8_t save = trits[i];
            trits[i] = 2;
            err = 999;
            CHECK(trit5_pack(trits, n, buf, sizeof buf, &written, &err) ==
                  TRIT5_ERR_TRIT && err == i);
            trits[i] = save;
        }
    }

    /* padding rule, exhaustive: one byte, every value, every trit count */
    for (b = 0; b < 256; b++) {
        for (used = 1; used <= 5; used++) {
            int8_t t[5], u[5];
            int j, pad_zero = 1, st;
            uint8_t byte = (uint8_t)b;

            memset(u, 9, sizeof u);
            err = 999;
            st = trit5_unpack(&byte, 1, u, (size_t)used, &err);
            if (b > 242) {
                CHECK(st == TRIT5_ERR_CONTROL && err == 0);
                continue;
            }
            trit5_unpack5(byte, t);
            for (j = used; j < 5; j++)
                pad_zero &= (t[j] == 0);
            if (pad_zero) {
                CHECK(st == TRIT5_OK);
                CHECK(memcmp(t, u, (size_t)used) == 0);
            } else {
                CHECK(st == TRIT5_ERR_PADDING && err == 0);
                CHECK(u[0] == 9);
            }
        }
    }
    CHECK(trit5_pack(NULL, 0, NULL, 0, &written, NULL) == TRIT5_OK && written == 0);
    CHECK(trit5_unpack(NULL, 0, NULL, 0, NULL) == TRIT5_OK);
    CHECK(trit5_pack(NULL, 3, buf, 8, NULL, NULL) == TRIT5_ERR_ARG);
    CHECK(trit5_unpack(NULL, 1, back, 5, NULL) == TRIT5_ERR_ARG);
    CHECK(trit5_packed_size(0) == 0 && trit5_packed_size(1) == 1 &&
          trit5_packed_size(5) == 1 && trit5_packed_size(6) == 2);
    /* no overflow at the top of the range (SIZE_MAX is a multiple of 5) */
    CHECK(trit5_packed_size((size_t)-1) == ((size_t)-1) / 5);
    CHECK(trit5_packed_size((size_t)-2) == ((size_t)-1) / 5);
    end();
}

static void test_stream(void)
{
    uint8_t buf[256], one;
    int8_t trits[400], back[400], five[5];
    trit5_ctrl_event ev[64];
    trit5_writer w;
    trit5_reader r;
    trit5_item it;
    size_t len, nt, ne, err, i;
    int b, k, st;

    begin("streams + interleaved controls");

    /* every byte value as a one-byte stream */
    for (b = 0; b < 256; b++) {
        one = (uint8_t)b;
        trit5_reader_init(&r, &one, 1);
        CHECK(trit5_reader_next(&r, &it) == TRIT5_OK);
        CHECK(it.byte == b && it.pos == 0);
        nt = ne = 999;
        st = trit5_stream_decode(&one, 1, back, 5, TRIT5_LEN_ANY, &nt, ev, 1,
                                 &ne, &err);
        CHECK(st == TRIT5_OK);
        if (b <= 242) {
            CHECK(it.kind == TRIT5_ITEM_DATA);
            CHECK(trit5_unpack5(one, five) == TRIT5_OK);
            CHECK(memcmp(five, it.trits, 5) == 0);
            CHECK(nt == 5 && ne == 0 && memcmp(five, back, 5) == 0);
            /* as a stream of exactly 5 trits: fine. of 0 trits: wrong length */
            CHECK(trit5_stream_decode(&one, 1, back, 5, 5, &nt, ev, 1, &ne,
                                      &err) == TRIT5_OK);
            CHECK(trit5_stream_decode(&one, 1, back, 5, 0, &nt, ev, 1, &ne,
                                      &err) == TRIT5_ERR_LENGTH);
        } else {
            CHECK(it.kind == TRIT5_ITEM_CONTROL);
            CHECK(nt == 0 && ne == 1);
            CHECK(ev[0].code == b && ev[0].byte_pos == 0 && ev[0].data_before == 0);
            CHECK(trit5_stream_decode(&one, 1, back, 5, 0, &nt, ev, 1, &ne,
                                      &err) == TRIT5_OK);
            /* where 5 data trits are expected, a control byte is not data */
            CHECK(trit5_stream_decode(&one, 1, back, 5, 5, &nt, ev, 1, &ne,
                                      &err) == TRIT5_ERR_LENGTH);
            /* no room for the event */
            CHECK(trit5_stream_decode(&one, 1, back, 5, TRIT5_LEN_ANY, &nt,
                                      NULL, 0, &ne, &err) == TRIT5_ERR_NOSPACE);
        }
        CHECK(trit5_reader_next(&r, &it) == TRIT5_END);
        CHECK(trit5_reader_next(&r, &it) == TRIT5_END);

        /* writer: put_control accepts exactly the 13 codes */
        trit5_writer_init(&w, buf, sizeof buf);
        st = trit5_writer_put_control(&w, (uint8_t)b);
        if (b >= 243) {
            CHECK(st == TRIT5_OK && w.pos == 1 && buf[0] == b);
        } else {
            CHECK(st == TRIT5_ERR_NOT_CONTROL && w.pos == 0);
            CHECK(trit5_writer_finish(&w, &len) == TRIT5_ERR_NOT_CONTROL); /* sticky */
        }
    }

    /* all 13 codes interleaved with segments of every length mod 5 */
    for (k = 0; k < 40; k++) {
        size_t seg, total = 0, data_bytes = 0, expect_len = 0;
        size_t ev_pos[13], ev_data[13];

        lcg_state = (uint32_t)(1000 + k);
        trit5_writer_init(&w, buf, sizeof buf);
        for (seg = 0; seg < 13; seg++) {
            size_t n = (size_t)((k + 3 * seg) % 12);
            size_t padded = (n + 4) / 5 * 5;

            for (i = 0; i < n; i++)
                trits[total + i] = lcg_trit();
            for (i = n; i < padded; i++)
                trits[total + i] = 0; /* explicit pad shows up as 0 trits */
            CHECK(trit5_writer_put_trits(&w, trits + total, n) == TRIT5_OK);
            CHECK(trit5_writer_pad(&w) == TRIT5_OK);
            total += padded;
            data_bytes += padded / 5;
            ev_pos[seg] = data_bytes + seg;
            ev_data[seg] = data_bytes;
            CHECK(trit5_writer_put_control(&w, (uint8_t)(243 + (seg + (size_t)k) % 13)) ==
                  TRIT5_OK);
        }
        /* unpadded tail of k%5 trits */
        for (i = 0; i < (size_t)(k % 5); i++)
            trits[total + i] = lcg_trit();
        CHECK(trit5_writer_put_trits(&w, trits + total, (size_t)(k % 5)) == TRIT5_OK);
        total += (size_t)(k % 5);
        CHECK(trit5_writer_finish(&w, &len) == TRIT5_OK);
        expect_len = data_bytes + 13 + (k % 5 ? 1 : 0);
        CHECK(len == expect_len);

        nt = ne = 0;
        memset(back, 9, sizeof back);
        CHECK(trit5_stream_decode(buf, len, back, sizeof back, total, &nt, ev,
                                  64, &ne, &err) == TRIT5_OK);
        CHECK(nt == total && ne == 13);
        CHECK(memcmp(back, trits, total) == 0);
        for (seg = 0; seg < 13 && seg < ne; seg++) {
            CHECK(ev[seg].code == 243 + (seg + (size_t)k) % 13);
            CHECK(ev[seg].byte_pos == ev_pos[seg]);
            CHECK(ev[seg].data_before == ev_data[seg]);
            CHECK(buf[ev[seg].byte_pos] == ev[seg].code);
        }
        /* LEN_ANY gives the padded count */
        CHECK(trit5_stream_decode(buf, len, back, sizeof back, TRIT5_LEN_ANY,
                                  &nt, ev, 64, &ne, &err) == TRIT5_OK);
        CHECK(nt == (len - 13) * 5);
        /* reader walks the same bytes */
        trit5_reader_init(&r, buf, len);
        i = 0;
        while ((st = trit5_reader_next(&r, &it)) == TRIT5_OK) {
            CHECK(it.pos == i && it.byte == buf[i]);
            CHECK(it.kind == (buf[i] >= 243 ? TRIT5_ITEM_CONTROL : TRIT5_ITEM_DATA));
            i++;
        }
        CHECK(st == TRIT5_END && i == len);
        /* wrong expected counts */
        CHECK(trit5_stream_decode(buf, len, back, sizeof back, total + 5, &nt,
                                  ev, 64, &ne, &err) == TRIT5_ERR_LENGTH);
        if (total >= 5)
            CHECK(trit5_stream_decode(buf, len, back, sizeof back, total - 5,
                                      &nt, ev, 64, &ne, &err) == TRIT5_ERR_LENGTH);
        /* too little room */
        if (total)
            CHECK(trit5_stream_decode(buf, len, back, total - 1, total, &nt,
                                      ev, 64, &ne, &err) == TRIT5_ERR_NOSPACE);
        CHECK(trit5_stream_decode(buf, len, back, sizeof back, total, &nt, ev,
                                  12, &ne, &err) == TRIT5_ERR_NOSPACE);
    }

    /* padding check in a stream: last data byte is followed by a control */
    {
        static const int8_t t3[3] = { 1, -1, 1 };
        trit5_writer_init(&w, buf, sizeof buf);
        CHECK(trit5_writer_put_trits(&w, t3, 3) == TRIT5_OK);
        CHECK(w.pos == 0 && w.nacc == 3);
        /* control inside a group is refused */
        CHECK(trit5_writer_put_control(&w, 244) == TRIT5_ERR_UNALIGNED);
        CHECK(trit5_writer_put_trits(&w, t3, 1) == TRIT5_ERR_UNALIGNED); /* sticky */
        CHECK(trit5_writer_finish(&w, &len) == TRIT5_ERR_UNALIGNED);

        trit5_writer_init(&w, buf, sizeof buf);
        CHECK(trit5_writer_put_trits(&w, t3, 3) == TRIT5_OK);
        CHECK(trit5_writer_pad(&w) == TRIT5_OK);
        CHECK(trit5_writer_pad(&w) == TRIT5_OK); /* idempotent */
        CHECK(trit5_writer_put_control(&w, 244) == TRIT5_OK);
        CHECK(trit5_writer_finish(&w, &len) == TRIT5_OK && len == 2);
        CHECK(buf[0] == 2 * 81 + 0 + 2 * 9 + 3 + 1 && buf[1] == 244);
        CHECK(trit5_stream_decode(buf, 2, back, 8, 3, &nt, ev, 4, &ne, &err) ==
              TRIT5_OK && nt == 3 && ne == 1 && ev[0].data_before == 1);
        CHECK(memcmp(back, t3, 3) == 0);
        buf[0]++; /* last pad trit becomes +1 */
        err = 999;
        CHECK(trit5_stream_decode(buf, 2, back, 8, 3, &nt, ev, 4, &ne, &err) ==
              TRIT5_ERR_PADDING && err == 0);
        CHECK(trit5_stream_decode(buf, 2, back, 8, 5, &nt, ev, 4, &ne, &err) ==
              TRIT5_OK);
    }

    /* writer: no space, bad trit, null */
    {
        static const int8_t t10[10] = { 1, 1, 1, 1, 1, 0, 0, 0, 0, 0 };
        static const int8_t bad[2] = { 0, 5 };
        trit5_writer_init(&w, buf, 1);
        CHECK(trit5_writer_put_trits(&w, t10, 10) == TRIT5_ERR_NOSPACE);
        CHECK(w.pos == 1 && buf[0] == 242);
        CHECK(trit5_writer_put_control(&w, 243) == TRIT5_ERR_NOSPACE);
        trit5_writer_init(&w, buf, 0);
        CHECK(trit5_writer_put_control(&w, 243) == TRIT5_ERR_NOSPACE);
        trit5_writer_init(&w, buf, 8);
        CHECK(trit5_writer_put_trits(&w, bad, 2) == TRIT5_ERR_TRIT);
        CHECK(trit5_writer_pad(&w) == TRIT5_ERR_TRIT);
        trit5_writer_init(&w, NULL, 8);
        CHECK(trit5_writer_put_control(&w, 243) == TRIT5_ERR_NOSPACE);
        trit5_writer_init(&w, buf, 8);
        CHECK(trit5_writer_finish(&w, &len) == TRIT5_OK && len == 0);
        CHECK(trit5_writer_put_trits(NULL, t10, 1) == TRIT5_ERR_ARG);
        CHECK(trit5_writer_put_control(NULL, 243) == TRIT5_ERR_ARG);
        CHECK(trit5_writer_pad(NULL) == TRIT5_ERR_ARG);
        CHECK(trit5_reader_next(NULL, &it) == TRIT5_ERR_ARG);
        CHECK(trit5_stream_decode(NULL, 0, NULL, 0, TRIT5_LEN_ANY, &nt, NULL,
                                  0, &ne, NULL) == TRIT5_OK && nt == 0 && ne == 0);
        CHECK(trit5_stream_decode(NULL, 0, NULL, 0, 0, NULL, NULL, 0, NULL,
                                  NULL) == TRIT5_OK);
        CHECK(trit5_stream_decode(NULL, 3, back, 15, TRIT5_LEN_ANY, &nt, ev, 4,
                                  &ne, NULL) == TRIT5_ERR_ARG);
    }
    end();
}

static void test_block(void)
{
    int8_t trits[256], back[256], ref[256];
    uint8_t qs[48], qh[4], rqs[48], rqh[4];
    size_t err, i;
    int seed, b, pos, st, qh_ok = 0;

    begin("TQ1_0 block layout");
    for (seed = 1; seed <= 64; seed++) {
        lcg_state = (uint32_t)(seed * 7919);
        for (i = 0; i < 256; i++)
            trits[i] = lcg_trit();
        if (seed == 1)
            memset(trits, -1, sizeof trits);
        if (seed == 2)
            memset(trits, 1, sizeof trits);
        if (seed == 3)
            memset(trits, 0, sizeof trits);
        CHECK(trit5_tq1_block_pack(trits, qs, qh, &err) == TRIT5_OK);
        upstream_block_pack(trits, rqs, rqh);
        CHECK(memcmp(qs, rqs, 48) == 0);
        CHECK(memcmp(qh, rqh, 4) == 0);
        memset(back, 9, sizeof back);
        CHECK(trit5_tq1_block_unpack(qs, qh, back, &err) == TRIT5_OK);
        CHECK(memcmp(back, trits, 256) == 0);
        upstream_block_unpack(qs, qh, ref);
        CHECK(memcmp(ref, trits, 256) == 0);
    }
    /* each element lands in exactly one digit: single +1 among -1s */
    for (i = 0; i < 256; i++) {
        memset(trits, -1, sizeof trits);
        trits[i] = 1;
        CHECK(trit5_tq1_block_pack(trits, qs, qh, &err) == TRIT5_OK);
        upstream_block_pack(trits, rqs, rqh);
        CHECK(memcmp(qs, rqs, 48) == 0 && memcmp(qh, rqh, 4) == 0);
        CHECK(trit5_tq1_block_unpack(qs, qh, back, &err) == TRIT5_OK);
        CHECK(memcmp(back, trits, 256) == 0);
        /* bad trit at each element */
        trits[i] = -2;
        err = 999;
        memset(qs, 0x55, sizeof qs);
        CHECK(trit5_tq1_block_pack(trits, qs, qh, &err) == TRIT5_ERR_TRIT);
        CHECK(err == i && qs[0] == 0x55);
    }
    /* every byte value at several qs positions and every qh position */
    memset(trits, 0, sizeof trits);
    CHECK(trit5_tq1_block_pack(trits, rqs, rqh, &err) == TRIT5_OK);
    for (b = 0; b < 256; b++) {
        static const int qs_pos[] = { 0, 31, 32, 47 };
        int8_t t[5];
        uint8_t raw = 0;
        int valid = trit5_tq1_to_raw((uint8_t)b, &raw) == TRIT5_OK;

        for (pos = 0; pos < 4; pos++) {
            memcpy(qs, rqs, 48);
            memcpy(qh, rqh, 4);
            qs[qs_pos[pos]] = (uint8_t)b;
            err = 999;
            memset(back, 9, sizeof back);
            st = trit5_tq1_block_unpack(qs, qh, back, &err);
            if (valid) {
                CHECK(st == TRIT5_OK);
                upstream_block_unpack(qs, qh, ref);
                CHECK(memcmp(back, ref, 256) == 0);
            } else {
                CHECK(st == TRIT5_ERR_TQ1_INVALID);
                CHECK(err == (size_t)qs_pos[pos] && back[0] == 9);
            }
        }
        for (pos = 0; pos < 4; pos++) {
            memcpy(qs, rqs, 48);
            memcpy(qh, rqh, 4);
            qh[pos] = (uint8_t)b;
            err = 999;
            memset(back, 9, sizeof back);
            st = trit5_tq1_block_unpack(qs, qh, back, &err);
            if (valid && raw % 3 == 0) {
                CHECK(st == TRIT5_OK);
                upstream_block_unpack(qs, qh, ref);
                CHECK(memcmp(back, ref, 256) == 0);
                /* the four trits are the top four digits */
                trit5_unpack5(raw, t);
                for (i = 0; i < 4; i++)
                    CHECK(back[240 + (size_t)pos + 4 * i] == t[i]);
                qh_ok += pos == 0;
            } else {
                CHECK(st == (valid ? TRIT5_ERR_TQ1_TAIL : TRIT5_ERR_TQ1_INVALID));
                CHECK(err == (size_t)(48 + pos) && back[0] == 9);
            }
        }
    }
    CHECK(qh_ok == 81);
    CHECK(trit5_tq1_block_pack(NULL, qs, qh, NULL) == TRIT5_ERR_ARG);
    CHECK(trit5_tq1_block_unpack(qs, NULL, back, NULL) == TRIT5_ERR_ARG);
    end();
}

int main(void)
{
    test_pack5();
    test_classify();
    test_tq1_bytes();
    test_rows();
    test_pack_arrays();
    test_stream();
    test_block();
    printf("TOTAL %lu checks, %lu failed: %s\n", n_checks, n_failed,
           n_failed ? "FAIL" : "PASS");
    return n_failed ? 1 : 0;
}
