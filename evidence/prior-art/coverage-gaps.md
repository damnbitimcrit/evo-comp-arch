# Coverage gaps still open

Parts of doc claims that the ledger covers only in part, found by the two coverage critics on 2026-12-02 (`raw/completeness-full.json`). Each needs a record or an extended record in the next pass.

| Ledger record | Part not yet covered |
|---|---|
| PA-SUM-03 | Bullet L16 says hardware 'never uses good conditions to go faster or denser'. The notes address 'faster' (Turbo Boost) but not 'denser' (adaptive storage density, e.g. flash SLC/MLC mode switching or adaptive DRAM refresh). The record also leaves out bullets L13 and L17, listed separately as missing. |
| PA-EXIST-03 | The overlap column of the phases 01-03 row (L94), 'Proves supervisor-scale inference needs no OS underneath', is not covered. The record checks only the sizes and the pure-assembly claim. Its notes also say phase 03 trains a Mini-GPT, not Qwen3. |
| PA-EXIST-14 | The notes limit the scope to 'the patching part of this claim only; the full combination search belongs to F1', and no F1 record exists. Not covered: novelty of the whole joint (open hardware with rollback state, fault metadata, telemetry and a reserved NPU queue; both llm.asm tiers ported; hardware and software faults through one action menu), L108. |
| NEW-FPGA-02 | This record covers only the FPGA dimension of the L108 novelty claim. The supervisor, NPU-queue and two-tier-port dimensions, and the unified hardware/software fault menu, are not covered. |
| PA-CON-01 | L130: the 'internet's narrow waist' (hourglass) characterisation, and the claim that 'the links beneath it and the applications above it were replaced many times', are in neither the claim nor the notes. |
| PA-LIM-05 | The Speed-of-light row's 'what stays open' column (L75), 'Prefetching, replication and locality stay open', is not covered. NEW-LIM-01 does record the equivalent column for the Holevo row. |
| PA-LIM-12 | The 'what it rules out' column (L82), 'Would decide whether every quantum engine can be emulated digitally', is not covered. Digital emulation is always possible (BQP within PSPACE); only efficiency is open, so this wording can be checked separately. |
| NEW-F6-02 | The claim text drops two of the three example verifiers with '...' (L240): 'a batched check for draft tokens' and 'a length and policy check for a patch', each asserted to cost less than the computation it checks. The notes discuss only the residual for a linear solve. |
| NEW-F11-02 | Covers only the radix-3 row of the 'Beyond ternary' table. Five rows are unrecorded: radix 4 (1 digit in 2 bits, 100%), radix 5 (3 in 7 bits, 99.51%), radix 6 (5 in 13 bits, 99.42%), radix 7 (11 in 31 bits, 99.62%) and radix 10 (3 in 10 bits, 99.66%). So is the column heading's optimality claim that each is the 'best packing up to 32 bits' (doc lines 315-322). |
| NEW-F12-04 | Covers the FD-SOI and FPGA part of the Appendix A rows. It does not cover the 'Dynamic Wall Thickening' row's claim that 'adaptive body bias' is 'The standard term' for the concept (doc line 514). |
