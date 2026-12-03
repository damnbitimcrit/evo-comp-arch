/* sq0h Gate 1 prototype target: HS-mode stand-in and VS-mode workload
 * (bare metal, QEMU virt with the H extension, under OpenSBI fw_jump).
 *
 * Guest (VS mode, functions in .text.guest): fills a 64 KiB buffer from a fixed
 * xorshift seed, then hashes it ROUNDS times with FNV-1a and prints the digest.
 * Console lines, all printed by HS on the guest's behalf:
 *   BUF <addr> <bytes>       the buffer's guest-physical address and size
 *   P <round> <hash>         every 256 rounds
 *   DONE <digest>            the workload finished
 *   TRAP <scause> <sepc> <stval> <htval> <mode>
 *                            any trap other than a guest ecall; the hart halts
 * A bit flip in the buffer after it is written is silent data corruption: no
 * trap, a different digest. A corrupted pointer or loop register usually traps
 * or changes the digest. The digest is FNV-1a, unkeyed: it detects accidental
 * corruption of the result, not deliberate modification.
 *
 * HS (functions in .text.hv): services ecall a7 = 1 (print the string at a0) and
 * a7 = 2 (halt); prints TRAP and halts on everything else. Fixed: no timer, no
 * interrupts, one hart. Free: ROUNDS (build.sh).
 */
#include <stdint.h>
#ifndef ROUNDS
#define ROUNDS 60000
#endif
#define N 8192
#define UART ((volatile uint8_t *)0x10000000UL)
#define HV __attribute__((section(".text.hv")))
#define GUEST __attribute__((section(".text.guest")))

/* ------------------------------------------------------------------ HS mode */

HV static void hv_putc(char c) { while (!(UART[5] & 0x20)) ; UART[0] = (uint8_t)c; }
HV static void hv_puts(const char *s, int max) { while (max-- > 0 && *s) hv_putc(*s++); }
HV static void hv_puthex(uint64_t v)
{
    for (int i = 60; i >= 0; i -= 4) {
        unsigned d = (unsigned)(v >> i) & 15;
        hv_putc((char)(d < 10 ? '0' + d : 'a' + d - 10));
    }
}
HV static void hv_word(const char *s) { hv_puts(s, 8); }
HV __attribute__((noreturn)) static void hv_halt(void) { for (;;) asm volatile("wfi"); }

struct frame { uint64_t x[32]; };

HV void hv_trap(struct frame *f)
{
    uint64_t cause, epc, tval, htval, hstatus, sstatus;
    asm volatile("csrr %0, scause" : "=r"(cause));
    asm volatile("csrr %0, sepc" : "=r"(epc));
    asm volatile("csrr %0, stval" : "=r"(tval));
    asm volatile("csrr %0, 0x643" : "=r"(htval));     /* htval */
    asm volatile("csrr %0, 0x600" : "=r"(hstatus));   /* hstatus */
    asm volatile("csrr %0, sstatus" : "=r"(sstatus));
    int spv = (int)((hstatus >> 7) & 1);
    int spp = (int)((sstatus >> 8) & 1);
    if (cause == 10 && spv) {                         /* ecall from VS mode */
        if (f->x[17] == 1) {
            hv_puts((const char *)f->x[10], 128);
            epc += 4;
            asm volatile("csrw sepc, %0" : : "r"(epc));
            return;
        }
        if (f->x[17] == 2)
            hv_halt();
    }
    hv_word("TRAP "); hv_puthex(cause); hv_putc(' '); hv_puthex(epc); hv_putc(' ');
    hv_puthex(tval); hv_putc(' '); hv_puthex(htval); hv_putc(' ');
    hv_word(spv ? (spp ? "VS" : "VU") : (spp ? "HS" : "U"));
    hv_putc('\n');
    hv_halt();
}

/* --------------------------------------------------------------- guest (VS) */

uint64_t buf[N];
volatile uint64_t progress;
static char line[80];

GUEST static void g_print(const char *s)
{
    register const char *a0 asm("a0") = s;
    register long a7 asm("a7") = 1;
    asm volatile("ecall" : : "r"(a0), "r"(a7) : "memory");
}

GUEST static char *g_hex(char *p, uint64_t v)
{
    for (int i = 60; i >= 0; i -= 4) {
        unsigned d = (unsigned)(v >> i) & 15;
        *p++ = (char)(d < 10 ? '0' + d : 'a' + d - 10);
    }
    return p;
}

GUEST static void g_line2(char a, char b, uint64_t x, int two, uint64_t y)
{
    char *p = line;
    *p++ = a;
    if (b) *p++ = b;
    *p++ = ' ';
    p = g_hex(p, x);
    if (two) { *p++ = ' '; p = g_hex(p, y); }
    *p++ = '\n';
    *p = 0;
    g_print(line);
}

GUEST void guest_main(void)
{
    uint64_t x = 0x9e3779b97f4a7c15ULL;
    for (int i = 0; i < N; i++) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; buf[i] = x; }
    /* "BUF addr size" */
    char *p = line;
    *p++ = 'B'; *p++ = 'U'; *p++ = 'F'; *p++ = ' ';
    p = g_hex(p, (uint64_t)(uintptr_t)buf); *p++ = ' ';
    p = g_hex(p, sizeof buf); *p++ = '\n'; *p = 0;
    g_print(line);
    uint64_t h = 0xcbf29ce484222325ULL;
    for (uint64_t r = 0; r < ROUNDS; r++) {
        for (int i = 0; i < N; i++) { h ^= buf[i]; h *= 0x100000001b3ULL; }
        progress = r;
        if ((r & 255) == 0)
            g_line2('P', 0, r, 1, h);
    }
    /* "DONE digest" */
    p = line;
    *p++ = 'D'; *p++ = 'O'; *p++ = 'N'; *p++ = 'E'; *p++ = ' ';
    p = g_hex(p, h); *p++ = '\n'; *p = 0;
    g_print(line);
}
