# trit5 - build and test on host and on riscv64 (qemu-user).
#
#   make test           everything, host + riscv64   (the default check)
#   make test-host      host only
#   make test-riscv64   riscv64 only (cross gcc + qemu-riscv64)
#   make test-upstream  also link the real llama.cpp source (needs UPSTREAM,
#                       see scripts/fetch-upstream.sh)
#   make bench          host throughput estimate
#
BUILD    ?= build
PYTHON   ?= python3
RV_CC    ?= riscv64-linux-gnu-gcc
RV_RUN   ?= qemu-riscv64
UPSTREAM ?= /home/user/build/trit5/upstream/llama.cpp

WARN     := -std=c11 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Werror
# Core library: freestanding, no stack protector (that would need
# __stack_chk_fail from libc).
CORE_CFLAGS := $(WARN) -O2 -ffreestanding -fno-stack-protector -Iinclude
TEST_CFLAGS := -std=c11 -Wall -Wextra -Werror -O2 -Iinclude

CC_host    := $(CC)
CC_riscv64 := $(RV_CC)
RUN_host    :=
RUN_riscv64 := $(RV_RUN)
# riscv64 test programs are static so qemu-user needs no sysroot.
LDFLAGS_host    :=
LDFLAGS_riscv64 := -static
# Code model a hypervisor can link anywhere.
ARCHFLAGS_host    :=
ARCHFLAGS_riscv64 := -mcmodel=medany

.PHONY: all test test-host test-riscv64 test-python test-upstream bench clean
all: $(BUILD)/host/libtrit5.a $(BUILD)/riscv64/libtrit5.a

test: test-python test-host test-riscv64
	@echo "trit5: all tests passed (python reference, host, riscv64 under qemu-user)"

$(BUILD)/ref-dump.txt: ref/trit5_ref.py
	@mkdir -p $(BUILD)
	$(PYTHON) ref/trit5_ref.py dump > $@

test-python:
	$(PYTHON) ref/trit5_ref.py selftest

define ARCH_RULES
$(BUILD)/$(1)/trit5.o: src/trit5.c include/trit5.h
	@mkdir -p $$(dir $$@)
	$$(CC_$(1)) $$(CORE_CFLAGS) $$(ARCHFLAGS_$(1)) -c $$< -o $$@

$(BUILD)/$(1)/libtrit5.a: $(BUILD)/$(1)/trit5.o
	rm -f $$@ && $$(AR_$(1)) rcs $$@ $$<

$(BUILD)/$(1)/%: tests/%.c $(BUILD)/$(1)/libtrit5.a include/trit5.h
	$$(CC_$(1)) $$(TEST_CFLAGS) $$< $(BUILD)/$(1)/libtrit5.a $$(LDFLAGS_$(1)) -o $$@

$(BUILD)/$(1)/upstream_check: tests/upstream_check.c $(BUILD)/$(1)/libtrit5.a
	$$(CC_$(1)) -O2 -Iinclude -I$(UPSTREAM)/ggml/include -I$(UPSTREAM)/ggml/src \
	    $$< $(UPSTREAM)/ggml/src/ggml-quants.c $(BUILD)/$(1)/libtrit5.a \
	    $$(LDFLAGS_$(1)) -lm -o $$@

.PHONY: test-$(1) test-upstream-$(1)
test-$(1): $(BUILD)/$(1)/libtrit5.a $(BUILD)/$(1)/test_trit5 $(BUILD)/$(1)/dump_trit5 $(BUILD)/ref-dump.txt
	@echo "== $(1): core object must have no undefined symbols"
	@test -z "$$$$($$(NM_$(1)) -u $(BUILD)/$(1)/trit5.o)" || \
	    { $$(NM_$(1)) -u $(BUILD)/$(1)/trit5.o; echo "FAIL: undefined symbols"; exit 1; }
	@echo "FREESTANDING $(1): 0 undefined symbols: PASS"
	@echo "== $(1): exhaustive C tests"
	$$(RUN_$(1)) $(BUILD)/$(1)/test_trit5
	@echo "== $(1): C dump vs Python reference dump"
	$$(RUN_$(1)) $(BUILD)/$(1)/dump_trit5 > $(BUILD)/$(1)/c-dump.txt
	@cmp $(BUILD)/$(1)/c-dump.txt $(BUILD)/ref-dump.txt || \
	    { diff $(BUILD)/$(1)/c-dump.txt $(BUILD)/ref-dump.txt | head -20; exit 1; }
	@echo "CROSSCHECK $(1): $$$$(wc -l < $(BUILD)/$(1)/c-dump.txt) lines identical to Python reference: PASS"

test-upstream-$(1): $(BUILD)/$(1)/upstream_check
	$$(RUN_$(1)) $(BUILD)/$(1)/upstream_check
endef

AR_host    := ar
AR_riscv64 := riscv64-linux-gnu-ar
NM_host    := nm
NM_riscv64 := riscv64-linux-gnu-nm

$(eval $(call ARCH_RULES,host))
$(eval $(call ARCH_RULES,riscv64))

test-upstream: test-upstream-host test-upstream-riscv64

bench: $(BUILD)/host/bench_trit5
	$(BUILD)/host/bench_trit5

clean:
	rm -rf $(BUILD)
