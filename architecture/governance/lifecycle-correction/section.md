## Contract evolution lifecycle

Six states: five form the adoption path, and Rejected is a separate terminal outcome. Verifier and governance versions follow the same lifecycle under separate, higher authority. Retired and Rejected versions stay readable, with their specifications, evidence and reference adapters, so old data can still be read.

```mermaid
stateDiagram-v2
    [*] --> Proposed
    Proposed --> Experimental: Independent verification passes
    Proposed --> Rejected: Verification fails or the proposal is withdrawn
    Experimental --> Adopted: Staged rollout, approved at the required authority, of the version verified
    Experimental --> Rejected: Fails or is outperformed
    Adopted --> Experimental: Roll back adoption
    Adopted --> Deprecated: Successor adopted
    Deprecated --> Adopted: Part of the successor's rollback, in the same step
    Deprecated --> Retired: No dependents without an adapter, and the successor is adopted
    Rejected --> [*]: Retain version and evidence
    Retired --> [*]: Specification and adapter stay published
```

The lifecycle keeps seven rules:
1. One gate per step: no version goes from Proposed to Adopted directly. A compatible minor extension is a new version: it enters as Proposed and follows this lifecycle, and its predecessor is deprecated when it is adopted.
2. A version that has run stays readable, whatever its later state.
3. Acceptance for new work is a separate policy. It can be revoked for an Adopted or Deprecated version, for example when a flaw is found before any successor exists. Revocation never affects readability.
4. A version retires only when nothing depends on it without an adapter and its successor is adopted.
5. The default for new work is always an adopted version, and while any version is adopted, exactly one is the default. If the default's acceptance is revoked, new work has no accepted default until a successor is adopted.
6. A deprecated version always has an adopted successor. Rolling back the successor returns the predecessor to Adopted in the same step.
7. The version adopted is the version verified. The adoption record names the content hash of the version verified and of the version adopted, and adoption is refused unless they are equal. Adopting part of a verified change, or a modified one, makes a new version, which goes back to Proposed.

Checked with Formal's two-version model of this diagram (`eca.meta` draft.3): in every reachable state, a deprecated version has an adopted successor and the default is an adopted version (rules 5 and 6); rules 2 and 4 hold by construction of the model. The four situations the rules call for are reachable: revoking a flawed version that has no successor, rejecting a failed proposal, reversing an adoption, and returning to the predecessor. A Python explorer and a TLA+ transcription by the same workstream agree on every invariant verdict, which guards against transcription errors, not against modelling choices they share. The diagram before 2026-12-02 drew rollback without the predecessor's same-step return: in six steps it left a deprecated version with no adopted successor and the default on a version that was no longer adopted.
