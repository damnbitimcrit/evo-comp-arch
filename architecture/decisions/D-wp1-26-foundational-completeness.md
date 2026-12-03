# D-wp1-26: Foundational completeness

- **Status:** approved (definition); what it requires of each component is to be worked out
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Formerly:** D26 on `ws/wp1`, renumbered on 2026-11-30 under D-wp1-30 because formal's D26 on `ws/formal` has the same number
- **Background:** owner message, 2026-11-30, defining the term used in D-wp1-25

## Decision

A foundationally complete release of ECA is capable of standing indefinitely on its own. Future releases expand what is possible; they do not complete what was missing.

## Owner's words

"foundationally complete release of ECA: capable of standing indefinitely on its own. future releases should expand what is possible, rather than complete what was missing."

And, in a follow-up message: "something that can evolve forever without requiring its owner to upgrade forever..."

## Consequences

- In short: the system may evolve forever, but its owner is never required to upgrade. Evolution is optional for the owner and additive for the system.
- This is a requirement on the foundation, not a freeze. It sits with foundational rule 11 ("No permanent freezing"): the foundation keeps evolving, but a system that never receives another release must still be whole, safe and usable for as long as its hardware runs.
- Read with D-wp1-25 (Computational Accumulation): a device or installation that stops receiving updates must keep working and keep its data and authority intact, rather than degrade or depend on an outside service.
- What "standing on its own" requires (no mandatory network service or vendor, self-contained documentation and specifications, recovery without a vendor backdoor, readable formats decades later) is worked out in `architecture/proposals/2026-11-30-wp1-computational-accumulation.md`. The design doc's "Measured retirement" rule and open decision 6 ("recovery without a vendor backdoor is still unsolved") bear on it directly.
