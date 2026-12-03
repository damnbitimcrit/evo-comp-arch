# ANE inference and training projects: relevance to Square 0

- **Workstream:** prior-art · **Date:** 2026-12-02 · **Owner's request:** investigate `eejd/rs-ane-infer`, its upstream `thebasedcapital/ane-infer`, `maderix/ANE` and their references. Assess relevance to heterogeneous engine collaboration, dispatch granularity, kernel fusion, mixed precision and NPU integration. Separate reusable mechanisms from Apple-specific dependencies. No architectural changes.
- **Evidence:**
  - 63 ledger records: `NEW-ANE-INFER-01..21`, `NEW-ANE-MADERIX-01..21`, `NEW-ANE-UPSTREAM-01..21` in `claims.jsonl`; raw output in `raw/ane-projects-full.json`.
  - 55 classified mechanisms.
  - One adversarial re-check by an agent of the same model family, so independence is not established (D-ref-impl-01).
- **Nothing was built or run.** There is no Apple hardware here. Every speed or power figure below is **claimed by its project**, not reproduced.
- **Pins:**
  - `thebasedcapital/ane-infer` and `eejd/rs-ane-infer`: `7d93fddf6ef0` (2026-10-02).
  - `maderix/ANE`: `d91c9845c078` (2026-03-10).
  - `maderix/mil-hwx-compiler`: `077a3e80`.
  - `hollance/neural-engine`: `beef0000`.
  - `eiln/ane`: `0dcea997`.
  - `UbiquitousLearning/mllm`: `013e4cec`.
  - `fla-org/flash-linear-attention`: `f4804747`.

## 1. What the projects are

| Project | What it is | Maturity (evidence) | Licence |
|---|---|---|---|
| **eejd/rs-ane-infer** | An unmodified copy of ane-infer. Same commit, same 33-commit history, identical trees; GitHub's fork metadata itself wasn't readable (`NEW-ANE-INFER-01`) | — | MIT |
| **thebasedcapital/ane-infer** | Rust, Objective-C and Metal inference for Qwen3.5-2B: ANE through Apple private APIs, Metal GPU shaders, CPU NEON. Its README says it is not production-ready and breaks with macOS updates | 33 commits. 32 were written by an AI-agent identity in one ~6 h 40 min session on 2026-03-04; one later commit adds the licence. 19 toy-input unit tests, no CI, no raw benchmark logs, a committed prebuilt `q8_gemv.metallib`. Tests share an authoring common cause with the code (`NEW-ANE-INFER-02`) | MIT; it acknowledges maderix/ANE and llama.cpp but doesn't reproduce their notices |
| **maderix/ANE** | A research proof of concept for training on the ANE through private `_ANEClient` and `_ANECompiler` APIs, plus benchmarks and three Substack articles. Two later author articles (Part 4 and 4b, Aug 2026, maderix.github.io) correct Parts 2–3 | 42 commits, about 10 people, no CI, dormant since 2026-03-10. Its benchmark harness **mis-times training**: `t_ane` counts only the forward evaluations, so the reported "ANE ms" and "Util%" are not measurements of ANE efficiency (adversarial check of `NEW-ANE-MADERIX-03`) | MIT |
| **maderix/mil-hwx-compiler** | The same author's MIL-to-HWX research compiler: typed SSA IR, passes, a planner, fail-closed legality, a binding manifest, self-reparse and CPU-reference gates | One commit (2026-09-03), one author, software tests | MIT for the original code; its own disclaimer says it "cannot grant rights in third-party material" |
| **eiln/ane** (already in the ledger) | An open Linux/Asahi kernel driver for the ANE | Dormant since 2023-11 | GPL-2.0-only OR MIT (driver files) |

## 2. Findings by focus area

### Heterogeneous engine collaboration

- **ane-infer selects engines; it doesn't collaborate.**
  - Placement is hard-coded per phase and per op. The only runtime choices are capability fallbacks: CPU prefill if the ANE compile fails, and skipping the GPU if Metal is absent.
  - Every engine call is synchronous; nothing overlaps.
  - Its user-facing `generate` for Qwen3.5 runs **entirely on the CPU**.
  - The README's "runs … on three Apple Silicon accelerators simultaneously" is **refuted** by its own code and handover notes (`NEW-ANE-INFER-04`).
- **maderix/ANE has the only real concurrent cross-engine work in this batch.** ANE backward evaluations overlap CPU weight-gradient sgemm on a GCD queue, with a deferred join (`train.m:506-707`). It's still a static op-level partition.
- **Closer precedents for principle 3 ("collaborate, don't just select")** came from the references search:
  - **HeteroInfer** (SOSP '25, arXiv 2501.14794v2) splits **one operator's weight rows between GPU and NPU** by a ratio from an offline solver, with fences between engines. That is cooperation on one computation, without convergence checks or re-planning.
  - **mllm / llm.npu** (ASPLOS 2025) runs an INT8 layer on the NPU and corrects activation outliers on the CPU. In the v1 code this is a **dependent post-pass** on the NPU output, not parallel work.
  - These bear on opportunity O5 and on `PA-PHIL-05`. `PA-PHIL-05` stays confirmed; ane-infer adds only a static instance (`NEW-ANE-INFER-03`).

### Dispatch granularity

- **Per-dispatch overhead is the quantity that decides granularity.** maderix's articles report a dispatch floor of about 90 µs per ANE evaluation, and a crossover model of floor plus throughput ratio for choosing ANE, GPU or CPU. These are claimed, Apple-specific numbers [unverified].
- That makes them evidence for the doc's limits row "per-operation decision overhead", and for principle 4's "switch wherever the gain exceeds the cost of deciding", **as a method**: measure the floor per engine and choose the fusion depth against it (`NEW-ANE-MADERIX-07`, `-08`; `NEW-ANE-INFER-07`, `-08`).
- **None of these numbers can enter the limits register.** They are vehicle- and vendor-specific (D-exp-framework-04).
- **Measurement design is reusable.** Deep chains of identical convolutions approach peak; weight-size sweeps find the residency threshold; per-evaluation hardware execution time is separated from host time. Square 0's measurement log needs exactly that last separation to keep method cost apart from vehicle cost.

### Kernel fusion

- **Reusable idea:** fuse a layer's operations into one submitted program, so intermediates stay on chip and the dispatch floor is paid once.
  - ane-infer's "mega-kernels" fuse gate and up projections, SiLU and the down projection (8 ops); its README claims about 3× the throughput of single ops [unverified].
  - maderix fuses QKV, RoPE and attention.
  - HA-NPU (arXiv 2609.32114v1, abstract only) fuses linear-attention layers with awareness of local buffers.
  - The **implementations are Apple-specific**: MIL text and Apple's private compiler.
- **Lesson from maderix:** low precision pays only when the edges *between* fused ops are also narrow, so precision is a property of a fused chain, not of one op.

### Mixed precision

- **The ANE computes in FP16** (hollance/neural-engine, documented from experiment, `NEW-ANE-UPSTREAM-10`).
- **INT8 helps mainly as storage:** weights are dequantised at compile time (`constexpr_affine_dequantize`). maderix's claimed 1.88× INT8 gain needs activations that are INT8 too (`NEW-ANE-MADERIX-20`, partly).
- ane-infer dequantises GGUF Q8_0 and Q4_0 to FP16 on the CPU before the ANE sees them.
- **An anti-pattern to avoid:** an unsupported Q6_K tensor **silently becomes zeros** on the ANE path (`ane_prefill.rs:207-211`). That is exactly the silent representation fallback Square 0's exchange format must make impossible: every conversion carries its bound or fails (audit B5).
- **Reusable:** precision as an explicit cast in a program IR, and a dequantise-then-repack stage for an engine with one accepted format. FP16 training with global loss scaling is a standard technique.

### NPU integration (the doc's Supervisor NPU command interface)

- **Only eiln/ane's Linux driver shows the register-level pattern the doc describes.** It programs the queue registers, then writes `TM_ADDR`, `TM_INFO` and `TM_PUSH`, then polls: three writes, as `PA-NPU-03` already says.
- **maderix/ANE and ane-infer never reach the registers.** They go through Apple's private `_ANEClient`, the `aned` daemon and closed compilers (`NEW-ANE-UPSTREAM-02`, `NEW-ANE-INFER-10`).
- **Reusable ideas that match "command buffers built at boot and pinned":**
  - compile once, and pre-build every submission object and I/O buffer, so the hot path allocates nothing;
  - bind weights as runtime operands, so a weight-generation swap needs no recompile (maderix `mil_dynamic.h`);
  - one loaded image with several indexed entry points (multi-procedure programs);
  - one submission that runs several programs with outputs looped back as inputs ("chaining"). ane-infer's claim that chaining preparation succeeds is **unverifiable**: no output log is committed (`NEW-ANE-INFER-13`, revised by the check).
- **The per-tier priority queue is not shown by any of them.** Both researchers found no evidence of hardware queue priorities reachable from these paths (`NEW-ANE-MADERIX-06`, `NEW-ANE-UPSTREAM-19`: unverifiable). Square 0's own queue design must establish it.
- **Design reference for Square 0's Phase 2 descriptor compiler:** maderix/mil-hwx-compiler's pass and planner structure, binding manifest and fail-closed legality checks. Not its H16G encoders.

### Security and trust (bears on D-wp1-28)

- **The ANE kernel driver has had exploitable bugs.** Project Zero's 2020 write-up describes a copy-paste bound that let a less-privileged "direct path" client reach full user-client methods.
- ane-infer's own summary of that bug is **refuted** in its details (`NEW-ANE-UPSTREAM-13`). The design lesson stands: a restricted submission interface must generate its bounds and dispatch table from one declaration.
- **A closed NPU programmed through private APIs can take part only as a restricted-trust resource** under D-wp1-28, never in the trusted foundation. No architectural change is implied.
- "The ANE can be programmed only through private frameworks" is **partly** true: Core ML is public, and maderix/mil-hwx-compiler claims to generate task descriptors directly (`NEW-ANE-UPSTREAM-20`, revised).

## 3. Reusable mechanisms versus Apple-specific dependencies

| Mechanism | Class | What is reusable | What is Apple-specific | Bears on |
|---|---|---|---|---|
| Fuse a layer's ops into one submitted program | mixed | The fusion and the fusion-depth choice against dispatch cost | MIL text, Apple's private compiler, `_ANEInMemoryModel` | Kernel fusion, dispatch granularity |
| Pre-build submissions and buffers; nothing allocated per dispatch | mixed | The pattern (matches "built at boot and pinned") | `_ANERequest`, IOSurface, `aned` | NPU command interface |
| Weights bound as runtime operands; one shared program per kernel type | mixed | Weight swap without recompile; descriptors independent of weights | IOSurface packing layout | NPU interface, hot-swap (phase 05 style) |
| Multi-procedure image selected by index | mixed | A descriptor table chosen per job. Also documented publicly by Apple as Core ML multifunction programs | `procedureIndex`, `ANEFModelProcedures` | NPU interface |
| Chaining with loopback and cross-engine fences | mixed (the checker unified three different classifications) | One submission for several programs; fences between engines (better evidenced by HeteroInfer) | `_ANEChainingRequest`, shared signal events, `fwEnqueueDelay` | Dispatch granularity, collaboration |
| Direct evaluation bypassing the daemon | apple-specific | — | `doEvaluateDirectWithModel`. Its benefit is contested: maderix Part 4 says evaluation is already direct | — |
| One Metal command buffer per token | mixed | Record a whole step as one submission (like CUDA Graphs) | Metal API | Dispatch granularity |
| Phase-based engine assignment (prefill on one engine, decode on another) | reusable (idea) | The idea, whose placement must be measured per platform | ane-infer's CPU decode uses Accelerate `cblas_sgemv` (replaceable by any CBLAS) | Collaboration (selection only) |
| Static op split with asynchronous overlap and deferred join (maderix) | mixed | Assign ops by precision and fit; overlap independent work | GCD, Accelerate, IOSurface | Collaboration |
| Engine choice by a crossover model (dispatch floor plus throughput ratio) | reusable | The model, measured per engine | The numbers | Principle 4, coordinator cost model |
| Per-evaluation hardware time separated from host time | mixed | Method cost apart from vehicle cost in the measurement log | `_ANEPerformanceStats` | Measurement log |
| SRAM-aware tiling, per-operand resident or streamed decisions | mixed | Tiling and residency choices | ANE parameters | Kernel fusion, NPU design |
| Quantised GEMV kernels, NEON Q8_0 | mixed | CPU kernels (AArch64 NEON; RVV would need a port) | Metal shaders. README's "AMX" isn't used by these kernels | Mixed precision |
| Dequantise-then-repack weight pipeline | mixed | GGUF block dequant; repack for a single-format engine | ANE weight-blob layout | Mixed precision |
| Silent zero fallback for an unsupported format | reusable **lesson** (anti-pattern) | Never substitute; carry a bound or fail | — | Exchange format (B5) |
| Exact transfer-size checks in the FFI wrapper | reusable | Bounds-checked I/O at the engine boundary | — | Security, verification |
| Self-speculative decoding (FFN-skip draft, greedy-equality verify) | reusable | The pattern; matches the doc's Tier 1 and Tier 2 analogy | — | Verification, collaboration |
| Content-addressed cache of compiled programs | mixed | Cache descriptors by content. Under the owner's integrity rule an **unkeyed digest identifies but doesn't authenticate**: authenticity needs a signature or a MAC | `aned` cache | NPU interface, security |
| Restricted submission interface generated from one declaration | reusable **lesson** | Bounds and dispatch tables from one source | IOKit, H11ANE | Security (D-wp1-28) |
| IOKit H11ANE probing; Core ML and Espresso introspection; QoS and real-time paths; weight-reload probes; compile-leak workaround by `exec()` | apple-specific | — | All of it | — |

## 4. Reuse decisions (added to `reuse-map.md`)

- **No code from ane-infer or maderix/ANE is a reuse candidate for Square 0 components.** Their code depends on Apple private frameworks throughout. Learn from the patterns in §3.
- **Experiments on Apple hardware**, if the owner ever wants them (D-prior-art-01), would be experiment-only and never trusted foundation (D-wp1-28, D-prior-art-06). maderix/ANE is the better base, provided its timing bug is fixed first.
- **Design reference:** `maderix/mil-hwx-compiler` (MIT) for the structure of Square 0's Phase 2 descriptor compiler and command-buffer builder.
- **Collaboration baselines:**
  - llama.cpp's `ggml-backend-sched` (already component 7) as the measured baseline for the first collaboration experiment;
  - HeteroInfer (paper only) and mllm (MIT) as design references for splitting one operator across engines.
- **Component 10** (NPU command-queue pattern) is unchanged: eiln/ane under MIT, with the queue written fresh. Only that Linux driver shows the register-level pattern.
