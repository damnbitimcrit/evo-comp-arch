/*
 * Dump every table and a set of scripted vectors as text. The Python
 * reference (ref/trit5_ref.py dump) produces the same text independently;
 * `make test` compares the two byte for byte. Line formats are described in
 * README.md ("Cross-check dump").
 */
#include <stdio.h>

#include "trit5.h"

static uint32_t lcg_state;

static int8_t lcg_trit(void)
{
    lcg_state = (lcg_state * 1103515245u + 12345u) & 0x7fffffffu;
    return (int8_t)((int)((lcg_state >> 16) % 3u) - 1);
}

static void put_trits(const int8_t *t, size_t n)
{
    size_t i;
    for (i = 0; i < n; i++)
        putchar(t[i] < 0 ? '-' : t[i] > 0 ? '+' : '0');
}

static void put_hex(const uint8_t *p, size_t n)
{
    size_t i;
    for (i = 0; i < n; i++)
        printf("%02x", p[i]);
}

int main(void)
{
    int b, n, id, seed, s;

    for (s = -10; s <= 1; s++)
        printf("STATUS %d %s\n", s, trit5_status_name(s));

    for (b = 0; b < 256; b++) {
        int8_t t[5];
        uint8_t q;

        if (trit5_unpack5((uint8_t)b, t) == TRIT5_OK) {
            printf("RAW %d DATA ", b);
            put_trits(t, 5);
            if (trit5_raw_to_tq1((uint8_t)b, &q) != TRIT5_OK)
                return 2;
            printf(" TQ1 %d\n", q);
        } else {
            printf("RAW %d CONTROL %s %s\n", b, trit5_control_name((uint8_t)b),
                   trit5_control_is_assigned((uint8_t)b) ? "assigned" : "reserved");
        }
    }

    for (b = 0; b < 256; b++) {
        uint8_t raw;
        int8_t t[5];

        if (trit5_tq1_to_raw((uint8_t)b, &raw) == TRIT5_OK) {
            trit5_unpack5(raw, t);
            printf("TQ1 %d VALID RAW %d TRITS ", b, raw);
            put_trits(t, 5);
            printf(" QH ");
            if (raw % 3 == 0)
                put_trits(t, 4);
            else
                putchar('-');
            putchar('\n');
        } else {
            printf("TQ1 %d INVALID\n", b);
        }
    }

    for (b = 0; b < 256; b++) {
        for (n = 1; n <= 5; n++) {
            int8_t t[5];
            uint8_t byte = (uint8_t)b;
            int st = trit5_unpack(&byte, 1, t, (size_t)n, NULL);

            printf("UNPACK %d %d %s", b, n, trit5_status_name(st));
            if (st == TRIT5_OK) {
                putchar(' ');
                put_trits(t, (size_t)n);
            }
            putchar('\n');
        }
    }

    for (n = 0; n <= 40; n++) {
        int8_t t[40];
        uint8_t out[8];
        size_t w = 0;
        int i;

        lcg_state = (uint32_t)(n + 1);
        for (i = 0; i < n; i++)
            t[i] = lcg_trit();
        if (trit5_pack(t, (size_t)n, out, sizeof out, &w, NULL) != TRIT5_OK)
            return 2;
        printf("PACK %d ", n);
        put_trits(t, (size_t)n);
        putchar(' ');
        put_hex(out, w);
        putchar('\n');
    }

    for (id = 0; id < 16; id++) {
        uint8_t buf[64];
        int8_t t[16], out[320];
        trit5_ctrl_event ev[8];
        trit5_writer w;
        size_t len, nt, ne, i;
        int seg;

        lcg_state = (uint32_t)(100 + id);
        trit5_writer_init(&w, buf, sizeof buf);
        for (seg = 0; seg < 4; seg++) {
            n = (id + 2 * seg) % 11;
            for (i = 0; i < (size_t)n; i++)
                t[i] = lcg_trit();
            trit5_writer_put_trits(&w, t, (size_t)n);
            trit5_writer_pad(&w);
            trit5_writer_put_control(&w, (uint8_t)(243 + (5 * id + 3 * seg) % 13));
        }
        n = id % 7;
        for (i = 0; i < (size_t)n; i++)
            t[i] = lcg_trit();
        trit5_writer_put_trits(&w, t, (size_t)n);
        if (trit5_writer_finish(&w, &len) != TRIT5_OK)
            return 2;
        printf("STREAM %d ", id);
        put_hex(buf, len);
        putchar('\n');
        if (trit5_stream_decode(buf, len, out, sizeof out, TRIT5_LEN_ANY, &nt,
                                ev, 8, &ne, NULL) != TRIT5_OK)
            return 2;
        printf("DECODE %d %lu ", id, (unsigned long)nt);
        put_trits(out, nt);
        for (i = 0; i < ne; i++)
            printf(" %s@%lu/%lu", trit5_control_name(ev[i].code),
                   (unsigned long)ev[i].byte_pos, (unsigned long)ev[i].data_before);
        putchar('\n');
    }

    for (seed = 1; seed <= 8; seed++) {
        int8_t t[256];
        uint8_t qs[48], qh[4];
        int i;

        lcg_state = (uint32_t)(seed * 7919);
        for (i = 0; i < 256; i++)
            t[i] = lcg_trit();
        if (trit5_tq1_block_pack(t, qs, qh, NULL) != TRIT5_OK)
            return 2;
        printf("BLOCK %d ", seed);
        put_hex(qs, 48);
        putchar(' ');
        put_hex(qh, 4);
        putchar('\n');
    }
    return 0;
}
