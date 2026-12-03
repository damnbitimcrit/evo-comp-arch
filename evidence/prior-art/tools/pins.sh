#!/usr/bin/env bash
# Re-derive the version pins in evidence/prior-art/version-pins.md.
# Usage: bash evidence/prior-art/tools/pins.sh <empty-work-dir>
# Clones (blob-less) into the work dir; never builds or runs upstream code.
set -euo pipefail
W=${1:?usage: pins.sh <work-dir outside the repo>}
mkdir -p "$W" && cd "$W"
clone() { [ -d "$2" ] || GIT_LFS_SKIP_SMUDGE=1 git clone -q --filter=blob:none --no-checkout "$1" "$2"; git -C "$2" config gc.auto 0; }

echo "== 1. llama.cpp TQ1_0"
clone https://github.com/ggml-org/llama.cpp llama.cpp
L=llama.cpp; C=9bc6db28d011d47a5f318dc4aebbe7927fac4629
git -C $L log -1 --format='HEAD %H %cI'
git -C $L log -1 --format='defining commit %H %cI %an | %s' $C
git -C $L show $C:ggml/src/ggml-quants.c | grep -n '243 - 1' | head -3
git -C $L log --format='%H %s' -S'(243 - 1)' -- ggml/src/ggml-quants.c ggml-quants.c
body() { git -C $L show "$1":ggml/src/ggml-quants.c | awk '/^void quantize_row_tq1_0_ref/{p=1} p{print} p&&/^}/{exit}' | sed 's/GGML_RESTRICT //g;s/restrict //g'; }
if diff <(body $C) <(body HEAD) >/dev/null; then echo "quantize_row_tq1_0_ref identical at HEAD"; else echo "quantize_row_tq1_0_ref CHANGED since $C"; fi
git -C $L show HEAD:ggml/src/ggml-common.h | grep -n -B5 '} block_tq1_0;'

echo "== 3. QEMU 8.2: H default and priv_spec values"
clone https://gitlab.com/qemu-project/qemu.git qemu
git -C qemu log -1 --format='HEAD %H %cI'
git -C qemu show v8.2.0:target/riscv/tcg/tcg-cpu.c | grep -n 'MISA_CFG(RVH\|"v1.1[0-3].0"\|PRIV_VERSION_1_12_0) {' | head
git -C qemu show v8.2.0:target/riscv/cpu.c | grep -n 'MULTI_EXT_CFG_BOOL("sstc"'
git -C qemu show v9.1.0:target/riscv/cpu.h | grep -n 'PRIV_VER_1_13_0_STR'

echo "== 3. Xvisor"
clone https://github.com/xvisor/xvisor xvisor
git -C xvisor log -1 --format='HEAD %H %cI'
git -C xvisor for-each-ref --sort=-creatordate --format='%(refname:short) %(creatordate:short)' refs/tags | head -1
git -C xvisor show HEAD:docs/riscv/riscv64-qemu.txt | sed -n 8p
git -C xvisor show v0.3.2:docs/riscv/riscv64-qemu.txt | sed -n 8p
git -C xvisor log -1 --format='%H %cI %s' 9cd344d0

echo "== 3. Bao"
clone https://github.com/bao-project/bao-hypervisor bao
clone https://github.com/bao-project/bao-demos bao-demos
git -C bao log -1 --format='HEAD %H %cI'
git -C bao for-each-ref --sort=-creatordate --format='%(refname:short) %(objectname:short) %(creatordate:short)' refs/tags | head -2
git -C bao show HEAD:README.md | grep -n 'IO is pass-through\|RISC-V RV64'
git -C bao-demos log -1 --format='demos HEAD %H %cI'
git -C bao-demos show HEAD:platforms/qemu-riscv64-virt/README.md | grep -n '7.2.0\|--branch v'
git -C bao-demos show HEAD:platforms/qemu-riscv64-virt/make.mk | grep -n 'priv_spec'

echo "== 4. QEMU RISC-V IOMMU"
for t in v8.2.0 v8.2.2 v9.0.0 v9.1.0 v9.2.0 v10.0.0; do printf '%s: ' $t; git -C qemu ls-tree --name-only $t hw/riscv/ | grep -i iommu | tr '\n' ' ' || true; echo; done
git -C qemu log --diff-filter=A --format='%H %cI %s' -- hw/riscv/riscv-iommu.c | tail -1
git -C qemu describe --contains 0c54acb8243dfc51a021d108ffef794c89c84f72
git -C qemu log --diff-filter=A --format='%H %cI %s' -- hw/riscv/riscv-iommu-sys.c | tail -1
