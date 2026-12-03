# D-prior-art-01: Proprietary development tools in experimental work

- **Status:** approved
- **Decided by:** owner
- **Date:** 2026-11-30
- **Recorded by:** prior-art
- **Background:** the prior-art reuse map found that the closest published ternary LLM datapath (TeLLMe) is released as Vitis HLS C++ plus a prebuilt KV260 bitstream, so regenerating it needs AMD's proprietary tools, and the report asked whether that conflicts with "open and owned".

## Decision

1. Prefer open, independently reproducible implementations where practical.
2. Proprietary development tools are not categorically excluded from experimental work.

## Owner's words

"Prefer open, independently reproducible implementations where practical, but do not categorically exclude proprietary development tools from experimental work."

## Consequences

- **Experiments may use proprietary development tools**, for example a vendor HLS or synthesis flow to evaluate a published ternary datapath.
- **What the owner's words leave open** (this file does not fill the gap): whether a component built with a proprietary tool may enter ECA's **trusted foundation**. D-wp1-28 makes openness mandatory for the trusted foundation ("the supervisor, the authorization monitor, the verifiers, key custody and whatever they run on"). Whether an open design that only a proprietary tool can regenerate counts as open for that purpose is a question for the owner when a case arises.
- **How the prior-art workstream applies it** [reasoned; not the owner's words]:
  - The reuse map ranks open, reproducible options first.
  - Where a proprietary tool is the practical route, the map records the tool, its edition and version, whether a no-cost edition covers the target device, and the commands, so others who have the tool can re-run the experiment.
- Related: D-wp1-28 (openness for the trusted foundation; proprietary hardware may take part at restricted trust levels), D17 (licence).
