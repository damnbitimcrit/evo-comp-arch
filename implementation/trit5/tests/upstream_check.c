/*
 * Optional check against the REAL llama.cpp source (make test-upstream).
 * Links the unmodified upstream ggml/src/ggml-quants.c and compares
 * quantize_row_tq1_0_ref / dequantize_row_tq1_0 with the trit5 block API.
 * Nothing from upstream is copied here; the four functions below are stubs
 * for symbols ggml-quants.c references but the TQ1_0 paths never call.
 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "ggml-quants.h"
#include "trit5.h"

void ggml_abort(const char *file, int line, const char *fmt, ...)
{
    (void)fmt;
    fprintf(stderr, "ggml_abort %s:%d\n", file, line);
    abort();
}
size_t ggml_type_size(enum ggml_type type) { (void)type; abort(); }
size_t ggml_row_size(enum ggml_type type, int64_t ne) { (void)type; (void)ne; abort(); }
const char *ggml_type_name(enum ggml_type type) { (void)type; abort(); }

static unsigned long n_checks, n_failed;
#define CHECK(cond)                                                        \
    do {                                                                   \
        n_checks++;                                                        \
        if (!(cond)) {                                                     \
            n_failed++;                                                    \
            if (n_failed <= 20)                                            \
                printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);     \
        }                                                                  \
    } while (0)

static uint32_t lcg_state;
static int8_t lcg_trit(void)
{
    lcg_state = (lcg_state * 1103515245u + 12345u) & 0x7fffffffu;
    return (int8_t)((int)((lcg_state >> 16) % 3u) - 1);
}

int main(void)
{
    int8_t trits[256], back[256];
    float x[256], y[256];
    block_tq1_0 blk;
    uint8_t qs[48], qh[4];
    int seed, i, v, b, aliased = 0;
    static const float scales[] = { 1.0f, 0.5f, 3.0f, 0.0078125f };

    CHECK(sizeof blk.qs == TRIT5_TQ1_QS_BYTES);
    CHECK(sizeof blk.qh == TRIT5_TQ1_QH_BYTES);
    CHECK(QK_K == TRIT5_TQ1_BLOCK_TRITS);

    /* random ternary blocks, several scales */
    for (seed = 1; seed <= 2000; seed++) {
        float d = scales[seed % 4];
        int any = 0;

        lcg_state = (uint32_t)(seed * 7919);
        for (i = 0; i < 256; i++) {
            trits[i] = lcg_trit();
            any |= trits[i] != 0;
            x[i] = (float)trits[i] * d;
        }
        if (!any)
            continue;
        memset(&blk, 0xA5, sizeof blk);
        quantize_row_tq1_0_ref(x, &blk, 256);
        CHECK(trit5_tq1_block_pack(trits, qs, qh, NULL) == TRIT5_OK);
        CHECK(memcmp(qs, blk.qs, 48) == 0);
        CHECK(memcmp(qh, blk.qh, 4) == 0);
        CHECK(trit5_tq1_block_unpack(blk.qs, blk.qh, back, NULL) == TRIT5_OK);
        CHECK(memcmp(back, trits, 256) == 0);
        dequantize_row_tq1_0(&blk, y, 256);
        for (i = 0; i < 256; i++)
            CHECK(y[i] == x[i]); /* scales are exact in fp16 */
    }

    /* each of the 243 values in qs[0], via the real quantizer */
    for (v = 0; v < 243; v++) {
        int8_t t[5];
        uint8_t q;

        trit5_unpack5((uint8_t)v, t);
        for (i = 0; i < 256; i++)
            x[i] = 1.0f; /* keeps amax == 1 */
        for (i = 0; i < 5; i++)
            x[32 * i] = (float)t[i];
        quantize_row_tq1_0_ref(x, &blk, 256);
        CHECK(trit5_raw_to_tq1((uint8_t)v, &q) == TRIT5_OK && q == blk.qs[0]);
        /* and in qh[0] for the 81 four-trit values */
        if (v % 3 == 0) {
            for (i = 0; i < 256; i++)
                x[i] = 1.0f;
            for (i = 0; i < 4; i++)
                x[240 + 4 * i] = (float)t[i];
            quantize_row_tq1_0_ref(x, &blk, 256);
            CHECK(q == blk.qh[0]);
        }
    }

    /* every byte value through the real dequantizer, in qs[0] */
    for (i = 0; i < 256; i++)
        x[i] = 1.0f;
    quantize_row_tq1_0_ref(x, &blk, 256);
    for (b = 0; b < 256; b++) {
        uint8_t raw;
        int8_t t[5], up[5];

        blk.qs[0] = (uint8_t)b;
        dequantize_row_tq1_0(&blk, y, 256);
        for (i = 0; i < 5; i++)
            up[i] = (int8_t)y[32 * i];
        if (trit5_tq1_to_raw((uint8_t)b, &raw) == TRIT5_OK) {
            trit5_unpack5(raw, t);
            CHECK(memcmp(t, up, 5) == 0);
        } else {
            /* upstream has no validity check: it decodes non-image bytes to
             * some trits. trit5 refuses them. Informational. */
            printf("upstream decodes non-image byte %3d as %+d %+d %+d %+d %+d\n",
                   b, up[0], up[1], up[2], up[3], up[4]);
            aliased++;
        }
    }
    CHECK(aliased == 13);

    printf("UPSTREAM TOTAL %lu checks, %lu failed: %s\n", n_checks, n_failed,
           n_failed ? "FAIL" : "PASS");
    return n_failed ? 1 : 0;
}
