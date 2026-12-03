/* Reproduces measurement-log M-lead-0004: RISC-V integer divide by zero does not trap.
 * Build and run:
 *   riscv64-linux-gnu-gcc -O2 -static -o riscv_divzero evidence/scripts/riscv_divzero.c
 *   qemu-riscv64 ./riscv_divzero
 */
#include <stdio.h>
#include <stdint.h>
int main(int argc, char **argv) {
    (void)argv;
    volatile int64_t a = 42, z = argc - 1;   /* z == 0 at runtime, so no constant folding */
    int64_t q, r;
    __asm__ volatile ("div %0, %1, %2" : "=r"(q) : "r"(a), "r"(z));
    __asm__ volatile ("rem %0, %1, %2" : "=r"(r) : "r"(a), "r"(z));
    printf("div 42/0 = %lld (0x%llx), rem 42%%0 = %lld, no trap\n",
           (long long)q, (unsigned long long)q, (long long)r);
    return 0;
}
