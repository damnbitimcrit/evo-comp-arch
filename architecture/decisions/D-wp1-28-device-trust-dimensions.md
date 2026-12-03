# D-wp1-28: Device trust has four separate dimensions; openness for the trusted foundation

- **Status:** approved (principle); the trust model itself is to be proposed
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** wp1
- **Background:** owner message on the Computational Accumulation investigation (D-wp1-25, D-wp1-27)

## Decision

1. **Openness is mandatory for ECA's trusted foundation.** The parts that hold authority (the supervisor, the authorization monitor, the verifiers, key custody and whatever they run on) must be open and owner-inspectable, as the design doc already requires ("Everything is open and owned by the user").
2. **Proprietary or partially defective hardware is not categorically excluded.** It may participate at appropriately restricted trust levels.
3. **Device trust is assessed separately along four dimensions:** computational correctness, confidentiality, integrity and authorization. A device's standing on one dimension implies nothing about the others.

## Owner's words

"Openness is mandatory for ECA's trusted foundation, but proprietary or partially defective hardware should not be categorically excluded from participating at appropriately restricted trust levels."

"Distinguish computational correctness, confidentiality, integrity and authorization when assessing device trust."

## Consequences

- Trust is a vector, not a single level. An example of the reading, as wp1 understands it [reasoned]: the owner's own old laptop with failing RAM may be fully trusted with the owner's data (confidentiality) yet unreliable in what it computes (correctness); a closed game console may compute correctly and be usable for work whose results are verified, yet must never see private data and never hold authority.
- No proprietary component may become part of the trusted foundation. A closed device participates only as a resource that the open foundation checks, restricts and can remove.
- wp1 works out the four dimensions (what evidence establishes each, what restriction each level imposes, how they combine for a placement) in the accumulation proposals. The formal workstream would own any resulting contract.
