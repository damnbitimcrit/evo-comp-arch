/* Host throughput estimate (optional, `make bench`). Hosted; clock_gettime. */
#define _POSIX_C_SOURCE 199309L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "trit5.h"

#define N_TRITS (5u * 1024u * 1024u) /* 1 MiB of trit5-raw */

static double now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;
}

static int cmp(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

int main(void)
{
    enum { REPS = 15 };
    int8_t *trits = malloc(N_TRITS), *back = malloc(N_TRITS);
    uint8_t *raw = malloc(N_TRITS / 5), *tq1 = malloc(N_TRITS / 5);
    double t[4][REPS], t0;
    static const char *names[4] = { "pack", "unpack", "raw_to_tq1_row",
                                    "tq1_to_raw_row" };
    uint32_t s = 1;
    size_t i, w;
    unsigned sink = 0;
    int r, k;

    if (!trits || !back || !raw || !tq1)
        return 2;
    for (i = 0; i < N_TRITS; i++) {
        s = (s * 1103515245u + 12345u) & 0x7fffffffu;
        trits[i] = (int8_t)((int)((s >> 16) % 3u) - 1);
    }
    for (r = 0; r < REPS; r++) {
        t0 = now();
        if (trit5_pack(trits, N_TRITS, raw, N_TRITS / 5, &w, NULL)) return 1;
        t[0][r] = now() - t0;
        t0 = now();
        if (trit5_unpack(raw, w, back, N_TRITS, NULL)) return 1;
        t[1][r] = now() - t0;
        t0 = now();
        if (trit5_raw_to_tq1_row(raw, tq1, w, NULL)) return 1;
        t[2][r] = now() - t0;
        t0 = now();
        if (trit5_tq1_to_raw_row(tq1, raw, w, NULL)) return 1;
        t[3][r] = now() - t0;
        sink += raw[r] + tq1[r] + (unsigned)back[r];
    }
    for (k = 0; k < 4; k++) {
        qsort(t[k], REPS, sizeof(double), cmp);
        printf("BENCH %-15s median %7.1f MiB/s of packed bytes (min %7.1f, max %7.1f, n=%d)\n",
               names[k], 1.0 / t[k][REPS / 2], 1.0 / t[k][REPS - 1],
               1.0 / t[k][0], REPS);
    }
    return sink == 0xffffffffu;
}
