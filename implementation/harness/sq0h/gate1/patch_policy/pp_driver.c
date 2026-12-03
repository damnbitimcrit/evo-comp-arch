/*
 * pp_driver.c - exp-framework's stream driver for sq0_pp_check (wp1 patch-policy library).
 *
 * Written for the conformance harness; no wp1 code.  The prototype and the 12-byte
 * verdict layout are declared here from the text of sq0_pp.h; the driver copies the
 * verdict out as raw bytes and the Python side parses them.
 *
 * stdin:  frames  [u32le plen][plen bytes][u32le rlen][rlen bytes]
 *         plen or rlen == 0xffffffff passes a NULL pointer (length 0).
 * stdout: per frame [i32le rc][12 verdict bytes]; the verdict buffer is filled with
 *         0xa5 before each call, so an unwritten verdict is visible.
 * Each buffer is malloc'd at exactly its length, so an AddressSanitizer build
 * reports any read outside the request or the policy.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct pp_verdict_bytes {
    uint16_t type, version;
    uint32_t length;
    uint8_t decision, reason;
    uint16_t rule_index;
};
_Static_assert(sizeof(struct pp_verdict_bytes) == 12, "header: sizeof(struct sq0_pp_verdict) = 12");

int sq0_pp_check(const uint8_t *policy, size_t policy_len, const uint8_t *req, size_t req_len,
                 struct pp_verdict_bytes *out);

static int read_exact(void *p, size_t n)
{
    return fread(p, 1, n, stdin) == n;
}

static uint32_t le32(const uint8_t *b)
{
    return (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

static uint8_t *read_blob(int *is_null, size_t *len, int *eof)
{
    uint8_t hdr[4], *p;
    uint32_t n;

    if (!read_exact(hdr, 4)) {
        *eof = 1;
        return NULL;
    }
    n = le32(hdr);
    if (n == 0xffffffffu) {
        *is_null = 1;
        *len = 0;
        return NULL;
    }
    *is_null = 0;
    *len = n;
    p = malloc(n ? n : 1);
    if (!p || (n && !read_exact(p, n))) {
        fprintf(stderr, "pp_driver: short frame\n");
        exit(2);
    }
    return p;
}

int main(void)
{
    for (;;) {
        int pnull = 0, rnull = 0, eof = 0, rc;
        size_t plen = 0, rlen = 0;
        uint8_t *pol, *req, outb[4 + sizeof(struct pp_verdict_bytes)];
        struct pp_verdict_bytes v;

        pol = read_blob(&pnull, &plen, &eof);
        if (eof)
            break;
        req = read_blob(&rnull, &rlen, &eof);
        if (eof) {
            fprintf(stderr, "pp_driver: frame without request\n");
            return 2;
        }
        memset(&v, 0xa5, sizeof v);
        rc = sq0_pp_check(pnull ? NULL : pol, plen, rnull ? NULL : req, rlen, &v);
        outb[0] = (uint8_t)rc;
        outb[1] = (uint8_t)((uint32_t)rc >> 8);
        outb[2] = (uint8_t)((uint32_t)rc >> 16);
        outb[3] = (uint8_t)((uint32_t)rc >> 24);
        memcpy(outb + 4, &v, sizeof v);
        fwrite(outb, 1, sizeof outb, stdout);
        free(pol);
        free(req);
    }
    return 0;
}
