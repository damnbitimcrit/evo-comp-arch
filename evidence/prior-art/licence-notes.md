# Licence notes: Capstone and eBPF rechecks

- **Workstream:** prior-art · **Date:** 2026-11-30 (all sources accessed 2026-11-30)
- **Scope:** two flags from the [reuse map](reuse-map.md). Landscape and fact-finding only; this is not legal advice. Where a question remains, it's marked **counsel** and stated as narrowly as the evidence allows.
- **Supersedes:** the Capstone and eBPF flags in `raw/reuse-map.json` (`flags_for_owner`), which overstated both.

## 1. Capstone and GPLv2: the explicit LLVM exception  [source]

### What Capstone actually ships

The RISC-V module's licence depends on the release.

| Release | Commit | RISC-V module licence | Licence texts shipped |
|---|---|---|---|
| **5.0.9** (latest stable, 2026-05-28) | `022575848782a4801fd150fdbc927effcbca0864` | University of Illinois/NCSA, the old LLVM licence: `arch/RISCV/RISCVDisassembler.c:1-6` "This file is distributed under the University of Illinois Open Source License. See LICENSE.TXT" | `LICENSE.TXT` (Capstone, BSD-3), `LICENSE_LLVM.TXT` (NCSA) |
| **next** (6.0 alphas; HEAD `1c22fc0d6dfb0007d83591f93f97fc43bd890b38`, 2026-11-26; latest tag 6.0.0-Alpha11) | as left | **Apache-2.0 WITH LLVM-exception**: `arch/RISCV/RISCVDisassembler.c:19` `SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception`. Same in `RISCVBaseInfo.{c,h}` and `RISCVInstPrinter.{c,h}`; 43 files under `arch/` carry it | `LICENSES/LICENSE.TXT` (BSD-3), `LICENSE_BSD_3_CLAUSE.txt`, `LICENSE_LLVM.TXT` (NCSA only). **No Apache-2.0 or LLVM-exception text is shipped**, although 43 files declare it |

### What the LLVM exception says

From `LICENSE.TXT:208-222` and `llvm/docs/DeveloperPolicy.md` ("New LLVM Project License Framework") in `llvm/llvm-project` at `41d4aa7de68ed551010f27ff04ffc54e7616292a`. The SPDX entry `LLVM-exception` (license-list-data `cc4fe1ac`) points to the same text.

1. **Embedded object code.** Portions of the software embedded into an object file "as a result of your compiling your source code" may be redistributed without complying with Apache sections 4(a), 4(b) and 4(d).
2. **GPLv2 combinations, verbatim:** "if you combine or link compiled forms of this Software with software that is licensed under the GPLv2 ("Combined Software") and if a court of competent jurisdiction determines that the patent provision (Section 3), the indemnity provision (Section 9) or other Section of the License conflicts with the conditions of the GPLv2, you may retroactively and prospectively choose to deem waived or otherwise exclude such Section(s) of the License, but only in their entirety and only with respect to the Combined Software."

The licensor's stated intent, in the same policy file: the licence allows you to "combine LLVM with code licensed under every other major open source license (including BSD, MIT, GPLv2, GPLv3...)".

**Why the exception targets those sections.** The Apache Software Foundation's own page (`apache.org/licenses/GPL-compatibility.html`, accessed 2026-11-30) says: "the FSF has never considered the Apache License to be compatible with GPL version 2, citing the patent termination and indemnification provisions." Those are Apache sections 3 and 9, exactly the ones the exception lets a GPLv2 combination waive. The FSF's own licence list (`gnu.org/licenses/license-list.html`) returned 403 and then a closed tunnel from this container, so the FSF's current view of the LLVM exception was **not read**.

### Corrected reading

- **The earlier flag was overstated.** It said Capstone's RISC-V decoder "shouldn't be compiled into a GPL-2.0-only supervisor". In fact the licensor wrote the exception to make combination with GPLv2 code possible, and its waiver covers the two provisions behind the FSF's objection. Combining Capstone `next` with GPL-2.0-only code (for example Xvisor-derived code under D17) is explicitly contemplated by the licence.
- **Residual question (counsel, narrow).** The waiver is conditional: it applies "if a court of competent jurisdiction determines" that a section conflicts. Whether that conditional wording satisfies GPLv2 section 6 ("no further restrictions") for a binary distributed to others is an interpretation question. It matters only if Square 0 **distributes** a GPL-2.0-only binary that statically includes Capstone `next` code.
- **Compliance gap, regardless of which licence Square 0 picks.** Capstone `next` doesn't ship the Apache-2.0 or LLVM-exception text. Anyone redistributing those files must supply the Apache-2.0 text (section 4(a)); paragraph 1 of the exception covers only portions embedded by compiling one's own source.
- **Capstone 5.0.9 avoids the question.** Its RISC-V module is NCSA, a permissive BSD-style licence with attribution and no-endorsement clauses, the same structure as BSD-3 [reasoned]. The FSF's classification of NCSA couldn't be read today (gnu.org unreachable) [unverified].
- **Recommendation for the supervisor (unchanged, new reason).** Still generate the in-supervisor length and allowlist decoder from `riscv/riscv-opcodes` (BSD-3), and use Capstone and the Sail model as independent cross-checks in CI. The reason is now size and auditability of the trusted base (D-wp1-28: openness and inspectability of the trusted foundation), not licence incompatibility.

## 2. eBPF: the runtime licence declaration is not the source licence  [source]

### Two different things

| | Source licence | Runtime licence declaration |
|---|---|---|
| What it is | The copyright licence under which the file may be copied, changed and redistributed | A string in the BPF object's `license` ELF section, read by the kernel when the program is loaded |
| In llm.asm phase 05 (`677cd6c893ae`) | `05-ebpf-jev/bpf/ebpf_jev.bpf.c` has **no** licence notice of its own, so the repository's `LICENSE` applies: **MIT**, "Copyright (c) 2026 Alexey Fateev (alesha-pro)" | `ebpf_jev.bpf.c:405`: `char LICENSE[] SEC("license")="GPL";` |
| Who acts on it | People: whoever copies or redistributes the source | The kernel: `kernel/bpf/syscall.c:2794 @ v6.12` sets `prog->gpl_compatible = license_is_gpl_compatible(license)` |

### What the declaration controls in the kernel (Linux v6.12, tag commit `adc218676eef`)

- **Accepted strings** (`include/linux/license.h`): `"GPL"`, `"GPL v2"`, `"GPL and additional rights"`, `"Dual BSD/GPL"`, `"Dual MIT/GPL"`, `"Dual MPL/GPL"`.
- **GPL-only helpers.** The verifier refuses a call to a helper marked `gpl_only` from a non-GPL-compatible program: "cannot call GPL-restricted function from non-GPL compatible program" (`kernel/bpf/verifier.c:10455`).
- **LSM programs.** These must be GPL-compatible even if they call no GPL-only helper: `kernel/bpf/bpf_lsm.c:120-124`, "LSM programs must have a GPL compatible license". The kernel's own `Documentation/bpf/bpf_licensing.rst` explains why: LSM registration goes through `EXPORT_SYMBOL_GPL` functions, so "LSM and struct_ops BPF programs are implicitly calling 'GPL only' functions". The same rule applies to kfuncs.
- **Phase 05 needs a GPL-compatible string to load at all.** Its five programs are `SEC("lsm/...")`, and it calls three `gpl_only` helpers:
  - `bpf_probe_read_kernel` (`kernel/trace/bpf_trace.c:242`);
  - `bpf_probe_read_kernel_str` (`:277`);
  - `bpf_get_current_task_btf` (`:776`).

  The other helpers it uses are `gpl_only = false`: `bpf_get_current_comm`, `pid_tgid`, `cgroup_id`, `ktime_get_ns`, `map_lookup_elem`, `task_storage_get`.

### Corrected reading

- **The declaration doesn't relicense the file.** The `"GPL"` string is a load-time representation to the kernel. The grant Square 0 relies on to reuse the source is the repository's MIT licence. The earlier counsel question ("does the 'GPL' declaration affect how that file can be relicensed?") is narrowed below.
- **It isn't meaningless either.** The kernel's documentation treats loading a program that uses GPL-only interfaces like loading a kernel module that uses `EXPORT_SYMBOL_GPL` symbols, which brings the kernel community's module-licensing position (GPL-compatibility required) to the **compiled program as loaded**. That concerns distributing and loading object code, not the MIT grant on the source.
- **Practical rule for any Square 0 eBPF component** (a Linux-side Tier 1 or telemetry probe):
  - Keep the source under MIT (D17).
  - Declare `"Dual MIT/GPL"` in `SEC("license")`. The kernel accepts it, and it states truthfully that the file is offered under both.
  - Put an SPDX line `MIT OR GPL-2.0-only` in the file, so the source licence and the runtime declaration agree. This is the same pattern as eiln/ane's kernel files (`GPL-2.0-only OR MIT`).
- **Counsel (narrowed).** Only if Square 0 copies `ebpf_jev.bpf.c` and keeps upstream's bare `"GPL"` string, and someone later wants the copy to stay MIT-only: does the upstream author's `"GPL"` declaration amount to an offer of the file under GPL? It doesn't remove the MIT grant either way [reasoned]. Avoid the question by re-declaring the copy as `"Dual MIT/GPL"` with the matching SPDX line.
- **Phase 1 relevance.** Square 0's Tier 1 runs in the hypervisor, not in Linux eBPF, so this applies only if a Linux-side eBPF component is built.

## Sources (all accessed 2026-11-30)

| Source | Pin |
|---|---|
| LLVM `LICENSE.TXT` and `llvm/docs/DeveloperPolicy.md` | `llvm/llvm-project` @ `41d4aa7de68ed551010f27ff04ffc54e7616292a` (main) |
| SPDX `LLVM-exception` | `spdx/license-list-data` @ `cc4fe1ac462bd3ad3c81a07234baf7d9541ee871`, `json/exceptions/LLVM-exception.json` |
| ASF, "GPL compatibility" | https://www.apache.org/licenses/GPL-compatibility.html (undated page) |
| FSF licence list | https://www.gnu.org/licenses/license-list.html: **not accessible** (403, then tunnel closed) |
| Capstone | `capstone-engine/capstone` `next` @ `1c22fc0d6dfb0007d83591f93f97fc43bd890b38`; tag `5.0.9` @ `022575848782a4801fd150fdbc927effcbca0864` |
| Linux | tag `v6.12` (commit `adc218676eef25575469234709c2d87185ca223a`): `include/linux/license.h`, `kernel/bpf/syscall.c`, `kernel/bpf/bpf_lsm.c`, `kernel/bpf/verifier.c`, `kernel/trace/bpf_trace.c`, `kernel/bpf/helpers.c`, `kernel/bpf/bpf_task_storage.c`, `Documentation/bpf/bpf_licensing.rst` |
| llm.asm | `alesha-pro/llm.asm` @ `677cd6c893ae884842c21d3776f44d4b0663148d` (HEAD on 2026-11-30): `LICENSE`, `05-ebpf-jev/bpf/ebpf_jev.bpf.c` |
