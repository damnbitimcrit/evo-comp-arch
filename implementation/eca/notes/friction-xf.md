# Friction: eca.xf codec and the engine/verifier boundary

Component: `eca/contracts/xf.py` (own eca.xf 1.0.0-draft.2 codec), `eca/boundary.py`
(EngineSession / VerifierSession). Contracts read: eca.xf SPEC.md in full with
Appendix A, registry.json and the vectors (Formal @ 636a286, vendored); eca.engine
and eca.verifier draft.1 SPEC.md; `security/GUARANTEES.md` (draft.3 proposal, read
for context only).

Status: the codec passes all 100 conformance vectors, and 600 random values
round-trip byte-identically against the reference codec in both directions
`[computed: tests/test_xf_vectors.py, tests/test_xf_codec.py]`. None of the items
below changes what a *valid* stream means. Items 1 to 4 concern which error code a
reader reports for a stream with more than one fault. Each conformance vector holds
exactly one fault, so the vectors do not pin these cases down. Where the text leaves
the order open, this codec follows the reference codec's order, so that the two
readers in this tree never disagree. Nothing is forked: no private codes, fields or
etypes.

Tags: `[source]` read in the cited text; `[computed]` a command was run and its
output read; `[reasoned]` argued here; `[unverified]` not checked.

## eca.xf

### 1. Position of the backward-sense kind check (SPEC 4 rule 3 item 4; 6.4)
- **Issue.** §6.4 lists, under "Backward sense (checked in VALUE)", three requirements:
  `kind ∈ {abs, prob.abs}`, `op`/granularity, and `count = 2`. §4 rule 3 item 4 lists
  only op/granularity and then count `[source]`. The reference checks `kind` at the end
  of BOUND's fixed part, before BOUND's children. That is neither "in VALUE" nor a
  cross-field check after the children (§4 rule 1). For BOUND
  `backward, rel` plus an unknown must-understand child in BOUND, the reference reports
  `E_DOMAIN` `[computed]`. A reader that follows §4 rule 1 literally reports
  `E_UNKNOWN_CRITICAL` `[reasoned]`.
- **Consequence here.** Our codec follows the reference (`E_DOMAIN`) `[computed]`.
- **Proposal.** State in §4 rule 3 item 4 (or §6.4) exactly when the kind/sense check
  runs: for example, "when BOUND's fixed part has been read".

### 2. Position of the `dist.moments` norm check (SPEC 6.4, 4 rule 1)
- **Issue.** "`dist.moments` MUST use norm = max (E_DOMAIN)" does not say when. The
  reference checks it after the `μ` magnitudes and before `family`. That is neither
  "as the field is read" (when `norm` is read) nor after the children. For
  `dist.moments, norm l1` with truncated magnitudes, the reference reports
  `E_TRUNCATED` `[computed]`. A reader that checks the norm's domain when `norm` is
  read reports `E_DOMAIN` `[reasoned]`.
- **Consequence here.** We follow the reference.
- **Proposal.** "Checked when `norm` is read", the most natural reading of §4 rule 1,
  plus one vector with both faults.

### 3. Order and duplicate checks on lists (SPEC 8.1)
- **Issue.** The text says HELLO offers and SELECT choices are "strictly increasing
  (E_ORDER; repeats are E_DUPLICATE)", and OFFER versions "E_ORDER, or E_DUPLICATE for
  equal entries" `[source]`. The reference implements them differently. Offers and
  choices: any repeat anywhere gives `E_DUPLICATE`, otherwise `E_ORDER`. Versions: the
  first adjacent pair that is not increasing decides. So offers `[b, a, a]` give
  `E_DUPLICATE`, but versions `[draft.2, draft.1, draft.1]` give `E_ORDER`
  `[computed]`.
- **Consequence here.** We follow the reference in both cases.
- **Proposal.** One rule for all three lists. The first adjacent violation is the one
  that matches "report the first failure" (§4).

### 4. Order of the role check in `check_select` (SPEC 8.3)
- **Issue.** "HELLO_I MUST have role initiator and HELLO_R role responder (E_DOMAIN)"
  appears at the end of step 4, after the step 3 checks. The reference checks the roles
  first `[source]`.
- **Consequence here.** We check the roles first (decoding the HELLOs is needed for
  anything else anyway).
- **Proposal.** Make the role check the first item of step 3.

### 5. Stream kind and role: from the bytes or from the caller? (SPEC 7; GUARANTEES.md SG-7(b), RS-3)
- **Issue.** Draft.2 takes the stream kind from `HELLO.role`, and the vectors require
  that for one-shot decoding. The draft.3 security text says kind and role are local
  inputs, never read from received bytes, because reading them from the bytes let the
  handshake be stripped (RS-3) `[source]`. Draft.2 defines no code for "HELLO role does
  not match the stream I expected".
- **Consequence here.** `decode_stream` keeps draft.2's behaviour. `StreamReader(kind,
  role=...)` takes both as local inputs and rejects a mismatching HELLO with `E_DOMAIN`,
  by analogy with §8.3's role check. A file stream fed to a session reader therefore
  fails instead of silently skipping the handshake `[computed:
  test_stream_kind_and_role_are_local_inputs]`. The boundary always uses the local-input
  form.
- **Proposal.** Draft.3 should name the code, and should say whether `decode_stream`-style
  readers (archives) keep taking the kind from the bytes.

### 6. A draft.2 implementation cannot offer draft.1 in a session (SPEC 7.5, 8.2)
- **Issue.** "A writer of this revision writes only draft.2", but readers also read
  draft.1 `[source]`. If a draft.2 endpoint offered `eca.xf draft.1` (to talk to old
  peers), the selection could choose draft.1, and the endpoint would then have to write
  draft.1. The text does not draw this consequence.
- **Consequence here.** Our endpoints offer only draft.2. `StreamWriter.select` refuses
  an `eca.xf` choice other than draft.2 (`E_NO_COMMON`).
- **Proposal.** State in §7.5 that offers list only versions the endpoint can write.

### 7. registry.json `wire_version` is stale
- **Issue.** `registry.json` has `"revision": "1.0.0-draft.2"` but
  `"wire_version": {"major": 1, "label": "draft.1"}` `[computed]`. The reference codec's
  module docstring also says "eca.xf 1.0.0-draft.1", while its `REVISION` says draft.2.
  The SPEC header cites "eca.spec.uncertainty 1.0.0-draft.1", while this implementation
  builds against draft.3 `[source]`.
- **Consequence here.** None: we do not read the registry at run time. A test compares
  our tables with the registry's record and code tables (not with `wire_version`).
- **Proposal.** Set `wire_version` to draft.2, or drop the field, and refresh the
  references.

### 8. Element-count limit but no per-dimension limit (SPEC 3, Limits)
- **Issue.** Limits are on rank (32) and elements (2^48). A zero-element tensor may
  have any dimension up to 2^64 − 1, for example `[0, 2^63]`, and that is a
  conforming stream `[computed: test_value_layer_limit_on_numpy_shapes]`.
- **Consequence here.** NumPy shapes stop at 2^63 − 1. The value layer reports
  `E_LIMIT` for such a value (a labelled prototype limit). The diagnostic layer decodes
  it.
- **Proposal.** Also bound each dimension by 2^48. Nothing meaningful is lost.

### 9. Zero-copy decode gives unaligned arrays (SPEC 3 canonical form, 6.2)
- **Issue.** The canonical encoding fixes every byte, so a DATA body starts at an
  arbitrary offset. Decoded views are then usually not aligned to the element size
  `[reasoned]`. NumPy handles this correctly. BLAS paths may copy.
- **Consequence here.** `StreamReader(copy=False)` returns read-only, possibly unaligned
  views, and `copy=True` returns aligned copies. The cost is not measured here; it is
  left to the contract-overhead benchmarks.
- **Proposal.** Consider this with X-O3 (chunking). A canonical alignment rule (padding
  derived from the offset) would keep encodings unique.

### 10. Rule 5.3 and a derivation cap (SPEC 5.3; eca.engine Rule 5.1)
- **Issue.** When the coordinator lowers an output's derivation (for example
  `certified` to `claimed`), it re-bounds the value. Applied mechanically, Rule 5.3 then
  drops BOUND's EVIDENCE and VALUE's not-copy-safe unknown children `[source]`. But a
  weaker statement is implied by the stronger one, so evidence for the stronger
  statement still supports the weaker one `[reasoned]`.
- **Consequence here.** We apply Rule 5.3 (conservative) and record the dropped evidence
  IDs in `CallReport.detail['cap']['lowered']`, so nothing is lost from the run report.
- **Proposal.** Exempt changes that only weaken the statement (lower derivation, larger
  magnitudes) from dropping EVIDENCE, or say that EVIDENCE may be kept when the new bound
  is implied by the old one (uncertainty §5).

### 11. GREASE placement in a session (SPEC 2)
- **Issue.** A sender SHOULD occasionally send GREASE. The text gives no guidance on
  where to place it in a session.
- **Consequence here.** Each side sends one GREASE record per session: the component
  between HELLO_R and SELECT_R (the grammar allows `(ERROR | skipped)*` there), and the
  coordinator after SELECT_I. Neither is in the transcript. Both our reader and the
  reference read these streams `[computed: test_handshake_negotiates_both_contracts]`.
- **Proposal.** None needed. A sentence on placement in sessions would help other
  implementers.

## eca.engine / eca.verifier (boundary)

### 12. Descriptor `contracts` has no floor (eca.engine §2)
- **Issue.** `contracts` is `{name: [version…]}`, but every OFFER needs a `min`
  `[source]`.
- **Consequence here.** HELLO_R uses the lowest major the engine lists. That never
  excludes one of the engine's own versions, so it is equivalent to "no floor".
- **Proposal.** Allow `{"min": k, "versions": [...]}` per contract, or state the default.

### 13. Verifier descriptors have no `contracts` field (eca.verifier §2)
- **Issue.** A verifier cannot say which `eca.xf` versions it speaks.
- **Consequence here.** The verifier endpoint offers the descriptor's own `eca.verifier`
  version plus `eca.xf` draft.2 (what this codec writes). That is an assumption about the
  verifier, not a statement by it.
- **Proposal.** Add `contracts` to the verifier descriptor, in the same shape as eca.engine.

### 14. The invocation envelope lacks the execution context, and its version cannot be negotiated (eca.engine E-O2; `eca/engines/api.py`)
- **Issue.** `Call.envelope()` carries the op, params and input digests, but not the seed
  or device time. The engine needs the seed for `PROV.SEED` and replay. The envelope's
  version label `"v0-prototype"` is not an eca.xf label (`""` or `draft.N`, else
  `E_DOMAIN`), so the envelope cannot be offered in HELLO.
- **Consequence here.** The JSON frame carries `{"envelope": …, "ctx": asdict(ExecContext)}`.
  The envelope is not negotiated; both sides check its contract and version by equality
  (`E_VERSION` otherwise). Verifier calls use a second v0-prototype frame `eca.check`
  (op, method, params, digests of candidate, inputs and extra values), and the verdict
  returns in that frame.
- **Proposal.** When the invocation contract is drafted, give it `ctx` (at least `seed`)
  and a draft label, so that it is negotiated like every other contract.

### 15. No code for "the engine failed" (eca.xf 10.2)
- **Issue.** ERROR codes cover format and negotiation failures only.
- **Consequence here.** Engine exceptions propagate unchanged to the in-process caller.
  The session stays usable, because nothing was written for the failed call. An engine
  output that is not a valid value raises the eca.xf code (`E_SHAPE`, `E_DOMAIN`, ...) on
  the component side. No VALUE bytes of that call reach the stream, not even earlier
  valid outputs of the same call `[computed:
  test_invalid_engine_output_does_not_desync_the_session]`.
- **Proposal.** Add an execution-failure code to the invocation contract (not to eca.xf).

### 16. `PROV.SEED` has no encoding (eca.xf 6.5)
- **Issue.** SEED is an opaque blob. `ExecContext.seed` is an integer, and the bytes it
  maps to are unspecified. Two engines (or an engine and its replayer) could encode the
  same seed differently.
- **Consequence here.** The codec requires `bytes` and invents no convention. The test
  engine uses 8-byte little-endian, and that is a test-only choice.
- **Proposal.** Either fix an encoding (uvarint, say), or state that replay hands the
  recorded bytes back verbatim and never re-derives them from an integer.

### 17. Verifier output identity has no code (eca.verifier §1)
- **Issue.** The established value "has the same DATA and REPR as v̂" `[source]`, but no
  code is defined for a violation.
- **Consequence here.** The boundary compares digests and reports `E_DIGEST`. It also
  requires `PROV.op` to equal the checked op (`E_OP`), which a backward bound needs
  anyway (eca.xf 6.4).
- **Proposal.** Name the check and its code in eca.verifier.

## Threat model of what the boundary checks
`DIGEST` records (on by default) and the envelope's input digests are unkeyed SHA-256.
They detect accidental corruption in transit, such as a flipped bit `[computed:
test_corrupted_input_is_detected]`. They do not detect a malicious component or relay,
which can recompute them. The PROV checks catch a component that mislabels its outputs.
They do not authenticate the component. Authentication would need AUTH with a session
key (X-O1) or an authenticated channel. The channel here is in-process.

## Added after the independent review (X-XF-1 to X-XF-4), 2026-12-02

### 18. Nothing binds a `measured` error model's evidence IDs to the engine (eca.engine Rule 5.1, E-O3)
- **Issue.** Rule 5.1 asks only for a non-empty list of measurement-log IDs `[source]`.
  Neither eca.engine nor the measurement-log schema (v0, v1) says how a record names the
  engine, version, op and error model it measured. A descriptor could cite an ID that no
  record has, and its self-declared `measured` lifted the boundary's cap to `certified`
  (review X-XF-3) `[computed: tests/test_review_codec.py::
  test_dangling_evidence_id_does_not_lift_the_cap, before the fix]`.
- **Consequence here.** `boundary.resolve_evidence` honours a provenance other than
  `claimed` only when every cited ID is exactly one record in `evidence/measurement-log/
  *.jsonl`, is not superseded, has class `measured` or `computed`, and has a `detail`
  naming `component` (the descriptor id), `version` (`implementation.version`), `op` and
  `family`. That binding is this implementation's convention. None of the 66 records in
  the log today carries `detail` `[computed, 2026-12-02]`, so every `measured` error
  model is capped as `claimed` until one does. The check is not authentication: the log
  is a plain file, so anyone who can write to it can add a matching record `[reasoned]`.
  The coordinator's planners (`coordinator/policy.py`, `strategies/direct.py`) still
  estimate the cap from the declared provenance. They can therefore expect a derivation
  that the boundary then lowers `[source: grep, not changed here]`.
- **Proposal.** Measurement-log v1 (exp-framework) adds a structured `subject_ref`
  (`component`, `version`, `op`, `error_model.family`). eca.engine E-O3 names that
  binding, and a signed link when authenticity is required.

### 19. A VALUE or DEFS during the handshake: refuse it or keep it? (eca.xf 7, 8.3 step 5)
- **Issue.** The session grammar allows `VALUE` and `DEFS` right after `SELECT`
  `[source: SPEC 7]`. Step 5 says only that no value "is acted on" before the checks
  `[source]`. It does not say whether a reader that receives one early sends `ERROR` or
  holds the value until the checks pass.
- **Consequence here.** In this boundary, values cross only in `call()`/`check()`,
  together with their envelope. A VALUE or DEFS in the handshake chunks (after SELECT_R,
  or with SELECT_I) is therefore `E_UNEXPECTED`: the side that sees it sends `ERROR`,
  and both sides end `failed`. Before the fix, the same input raised an AttributeError
  and left the session in state `new` (review X-XF-4) `[computed:
  test_value_or_defs_in_the_handshake_from_the_component,
  test_value_with_select_i_at_the_component]`.
- **Proposal.** State in 8.3 step 5 that a reader either refuses such a value with
  `E_UNEXPECTED` or buffers it, and says which.

### 20. An in-process transport has no contract of its own (eca.xf 6; DESIGN.md section 5)
- **Issue.** eca.xf defines bytes. The `inproc` transport skips the bytes, so the only
  definition of what it must deliver is the wire's: `decode(encode(v))`.
- **Consequence here.** The review found three places where `inproc` delivered something
  other than the wire (review X-XF-2): a read-only view of the engine's still-writable
  buffer, a missing DIGEST node with its retained children (Rule 5.2), and NOTE or
  EVIDENCE text that is not UTF-8. It also found one place where both transports trusted
  a stale `Value.digest()` cache (X-XF-1). `canonical_value(v, digest=, snapshot=True)`
  now builds what the reader builds. DATA is copied once into immutable bytes and
  delivered read-only. The DIGEST is computed from those bytes, and a cached digest that
  disagrees is `E_DIGEST`. Text is checked as UTF-8. Every digest the boundary sends or
  compares is recomputed (`xf.checked_digest`) `[computed: tests/test_review_codec.py,
  tests/test_boundary.py::test_wire_and_inproc_give_identical_outputs]`. Cost: one copy
  and one or more SHA-256 passes per value per crossing. These are vehicle costs of the
  prototype, and they make `inproc` a little less of a "no serialization" baseline in
  `bench/overhead.py` `[reasoned; not re-measured]`.
- **Proposal.** None for eca.xf. Any later binding that does not serialize (shared
  memory, a driver queue, eca.engine E-O2) should state the same snapshot rule.
