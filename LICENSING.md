# Licensing and credits

The project's original code and documentation in this repository are licensed under the [MIT License](LICENSE), Copyright (c) 2026 damnbitimcrit. Upstream and third-party files and notices keep their existing terms.

[Decision D17](architecture/decisions/D17-licence.md) assigns MIT to independently developed ECA components, including trit5, the portable supervisor core and the experimental harness. [Decision D-prior-art-02](architecture/decisions/D-prior-art-02-xvisor-derived-file-licence.md) assigns GPL-2.0-or-later to newly authored Xvisor-derived files where inherited terms permit. Existing source notices and obligations apply. Use the component and source notices to determine the terms for the files and build being distributed.

| Upstream | Use and attribution |
| --- | --- |
| [Xvisor](https://github.com/xvisor/xvisor/tree/ddbfcd6aee19ba3e2687f18f1d246744edad3495) | Hypervisor of the RISC-V prototype. The [bring-up](implementation/supervisor/bringup/README.md) builds it from this pinned commit without source changes. The supervisor's Xvisor adapter and patches, with their file-level licence inventory, are kept in the project's private repository. The pinned upstream [GPL v2 text](implementation/supervisor/third_party/xvisor-COPYING) is kept here with this credit. |
| [llm.asm](https://github.com/alesha-pro/llm.asm/tree/677cd6c893ae884842c21d3776f44d4b0663148d) | Alexey Fateev's Phase 04 informs the supervisor fault path and baseline. The code ported from it is in the supervisor core, which is kept in the project's private repository; its upstream [MIT notice](implementation/supervisor/third_party/llm.asm-LICENSE) is kept here with this credit. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/9a278b02b83d476d7c9758c8c91e32392f896e66) | The ggml authors' TQ1_0 format is the interoperability target for [trit5](implementation/trit5/README.md). The derived test oracle retains the upstream [MIT notice](implementation/trit5/third_party/llama.cpp-LICENSE). |

The [bring-up inputs](implementation/supervisor/bringup/README.md) identify Linux, OpenSBI, BusyBox, QEMU and their versions and licences. The [prior-art reuse map](evidence/prior-art/reuse-map.md) distinguishes reused software from candidates and references. The [implementation](implementation/README.md), [architecture](architecture/README.md) and [evidence](evidence/README.md) guides credit workstream contributions by linking their original artifacts.

The linked Xvisor image is subject to its combined GPL obligations. The pinned `libs/common/rational.c` cited in the licence decision carries a legacy `GPL-2.0` SPDX tag and an express or-later grant in its prose. The exact terms for redistributing a linked image require checking its linked inputs and reconciling the notices.
