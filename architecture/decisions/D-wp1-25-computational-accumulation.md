# D-wp1-25: Computational Accumulation

- **Status:** investigation requested; principle named by the owner, definition and adoption pending
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Formerly:** D25 on `ws/wp1`, renumbered on 2026-11-30 under D-wp1-30 because formal's D25 on `ws/formal` has the same number
- **Background:** owner message, 2026-11-30

## Decision

The owner names a new architectural principle, **Computational Accumulation**: a person's computing capacity accumulates over their lifetime instead of resetting with each hardware purchase. Hardware is additive rather than disposable. Every device the owner authorizes joins one persistent personal computing environment; individual components are added or replaced over decades while the environment persists. ECA discovers authorized hardware, benchmarks it, identifies its capabilities, measures its reliability and decides where it contributes positively. An aging or partially defective device stays useful for noncritical work. A device whose energy cost outweighs its contribution is left idle until needed.

The owner pairs it with **foundational completeness**: "a once and done release, anything beyond is extras". The owner defined that term separately; see D-wp1-26.

The owner asks that the practical limits be considered and, where possible, overcome: network latency, power consumption, hardware access and security.

## Owner's words

"Your computing capacity should accumulate throughout your lifetime, rather than reset every time you purchase new hardware. Combined with the idea of foundational completeness (a once and done release, anything beyond is extras), that's a compelling consumer philosophy: buy hardware, own it forever, and let it contribute for as long as it's useful. Hardware becomes additive rather than disposable."

"ECA automatically discovers authorized hardware, benchmarks it, identifies its capabilities, measures its reliability and determines where it contributes positively. Even an aging, partially defective machine could remain useful for noncritical workloads."

"Sometimes an older device consumes more energy than its contribution warrants. ECA should recognize that and leave it idle until needed."

The owner described the device list (laptop, desktop, GPU, smartphone, game console, old SSD, Raspberry Pi) as "just muh ideas for AI food": examples to investigate, not requirements.

## Consequences

wp1 writes an investigation as a proposal (`architecture/proposals/2026-11-30-wp1-computational-accumulation.md`). Building any of it is outside Phase 1 scope (the memory fabric and cross-device work come after Gate 1); the proposal says which Phase 1 choices keep the path open. Nothing is adopted until the owner says so.
