# F1 run 2: pre-registered protocol

- **Status:** frozen. Committed to `ws/prior-art` **before any run-2 retrieval**. The commit that adds this file is the registration, and its hash goes in the results file.
- **Approved by the owner, 2026-12-02:** "Proceed with the second gap search using the critic's revised protocol and within the existing Lens API allowance." No additional spending.
- **Machine-readable spec:** `f1-run2-spec.json` (vocabulary, query families, databases, selection rule, closeness scale, recall estimates).
- **Retrieval script:** `tools/f1_run2_retrieve.py`. Raw outputs go under `raw/f1-run2/`.
- **Run 1 and the critic pass are preserved unchanged** (`f1-gap-search.md`, `f1-search-log.md`, `raw/gap-and-patents-final.json`, `raw/f1-critic.json`). Run 2 adds files; it overwrites nothing.

## 1. What this run can and cannot establish

- **It can find prior art.** A source with all four core blocks in one system, opened in full, would refute "nobody is building the whole of Square 0".
- **It cannot show absence.** If nothing turns up, the verdict stays `unverifiable`: no evidence found, not evidence of absence. The run reports how far its search reached and estimates what it may have missed (§7). That estimate is not a guarantee.
- **The protocol is not independent.** It was written by the same session, and the same model family, that ran run 1 and the critic. The owner's rules D-wp1-36 and D-wp1-37 classify novelty claims as consequential, so the verdicts here are hypotheses for a non-Anthropic or human auditor (§8). Pre-registration only stops the criteria from being tuned after the results are seen. It does not make them independent.

## 2. Claims under test (design doc)

| Claim | Ledger | Run-1 verdict |
|---|---|---|
| "Nobody is building the whole of Square 0" | `F1` | unverifiable (no evidence found) |
| "Each project above covers one layer, none combines them" | `F1` | refuted as worded |
| L108 joint: open hardware built for a below-the-OS supervisor (rollback state, fault metadata, telemetry, reserved NPU queue), both llm.asm tiers ported, hardware and software faults through one action menu | `PA-EXIST-14`, `NEW-FPGA-02` | partly (only some dimensions covered; see `coverage-gaps.md`) |
| Opportunity rows that run 2 could move | O1, O2, O10 (`opportunities.md`) | as dated there |

## 3. Blocks and vocabulary (the critic's fixes applied)

Full term lists are in `f1-run2-spec.json`. Changes from run 1:

| Critic defect (`f1-gap-search.md` §6) | Fix in run 2 |
|---|---|
| 1. Missing synonym blocks | New block **H**: autonomic, organic computing, self-aware, self-adaptive, FDIR, health monitoring, dependability, resilience, reliability |
| 2. Block A narrowed to hypervisor or VMM | **A** now includes firmware, BMC, management controllers, service processors, SMM, machine mode, secure monitors, trusted firmware, hardware supervisory layers |
| 3. The hardware-fault half never run alone | New block **G** (machine check, memory error, ECC, soft, hard, permanent and transient faults, silent data corruption, bit flips) and family **F-3** = A ∧ G ∧ B ∧ C |
| 4. Block F missed output buffering and input commit | **F** now includes output buffering, input commit, buffered output, hold I/O, I/O buffering |
| 5. Lens API unused; dblp behind a bot challenge | **Lens patent API** used, capped at 60 requests (974 of 1,000 monthly requests were left on 2026-12-02). Lens's scholarly endpoint returns 401 for this token, so it isn't used. dblp still returns a 202 challenge; it isn't defeated, only logged |
| 6. Loose stemming; the screening regex missed dependab-, resilien-, reliab-, self-aware, organic, autonomic, FDIR | Deterministic tagger in the script, with those stems added (`screen_regex_extra`) |
| 7. The stopping rule was applied per database | **Every pre-registered query runs on every database**, with no early stop. A second modality (citation snowballing) replaces "stop when a database runs dry" (§6) |
| 8. The two agents used different closeness scales | **One scale**, defined in §5, for every screener |
| 9. Hits marked unopened that the waterfall could have reached | Every close hit goes through the open-access waterfall (`access-waterfall.md`) before it's rated from full text |

## 4. Query families and databases

| Family | Combination |
|---|---|
| F-1 | A ∧ B ∧ C ∧ D (core joint) |
| F-2 | A ∧ B ∧ C ∧ E (open hardware) |
| F-3 | A ∧ G ∧ B ∧ C (hardware-fault half) |
| F-4 | (A ∨ G) ∧ B ∧ F (output commit) |
| F-5 | H ∧ C ∧ (B ∨ G) (synonym families) |
| F-6 | H ∧ (D ∨ E) ∧ B (autonomic SoC) |
| F-7 | A ∧ C ∧ D-requirements (learned dispatch under stated requirements) |
| F-8 | language model ∧ (kernel ∨ hypervisor ∨ firmware ∨ OS) ∧ (recovery ∨ patch ∨ rollback ∨ fault ∨ crash) |

Each block's terms are OR-ed.

**Databases:**
- **OpenAlex:** title-and-abstract boolean search, 100 results per family.
- **arXiv:** abstract boolean search, 50 per family.
- **Semantic Scholar:** bulk boolean search, best effort; 429 responses are logged.
- **Crossref:** a free-text phrase, 50 per family. Crossref is weak at this kind of search; it's included for metadata coverage.
- **Lens patents:** query string over title, abstract and claims, 50 per family.
- **Web search by agents:** a third, non-reproducible modality. Its hits are leads, logged with the query and date. They enter screening only through an opened source.

## 5. Screening

1. **Deterministic selection** (script): an item is screened if the tagger finds at least 3 distinct blocks in its title and abstract, and either A or H is among them, or G, B and C all are. An item without an abstract is kept if it matches at least 2 blocks in its title.
2. **Agent screening** uses one closeness scale for every block. Each block gets a score:
   - **0:** absent;
   - **1:** partial, with the reason;
   - **2:** present, with a quote.

   An item is a **close hit** if it has A ≥ 1 and A + B + C + D ≥ 5. It's also a close hit under the hardware-fault half if it has A ≥ 1, G = 2, B = 2 and C ≥ 1.
3. **Ratings from abstracts are leads.** Only ratings from an opened full text, or a patent's claims, count toward a verdict. Each close hit is opened through the legal waterfall. If it can't be opened, it stays a lead and is listed as such.
4. **Refuting "nobody builds the whole"** needs A = 2, B = 2, C = 2 and D = 2 in **one described system**, not a survey that lists the parts, from an opened primary source.
5. **Patents:** a patent counts toward the same scale from its claims and description. Counsel flags follow the existing landscape rules: facts only, no freedom-to-operate or infringement opinion.

## 6. Second modality and stopping rule

- **Citation snowballing.** Through OpenAlex, take each seed's references (backward) and the works that cite it (forward). The seeds are run 1's and the critic's close hits, plus run 2's close hits. The same tagger and screening apply.
- **Stopping rule.** One round, then a second round only from new close hits. Stop when a round adds no item that scores at least 3 on the closeness sum.

## 7. How far the search reached (reported, never as a guarantee)

- **Known-item re-retrieval.** Report the fraction of run 1's and the critic's close hits that run 2's keyword retrieval finds again. This figure is **leaky**: the vocabulary was written after seeing those hits, so it's an optimistic bound and will be labelled so.
- **Capture-recapture.** Compute the Chapman estimate N = (n₁+1)(n₂+1)/(m+1) − 1, with a 95% interval, over close hits:
  - n₁ = found by keyword retrieval;
  - n₂ = found by snowballing;
  - m = found by both.

  It assumes the two modalities capture independently, but both favour well-cited English computer-science papers. So N is probably an **underestimate**, and it's reported with that caveat.

## 8. What an outside auditor would need (D-wp1-37)

Everything is in the repository:
- this protocol and its commit hash;
- the request log, with every URL or request body, status and hit count;
- the candidate list with tags;
- each screening decision with its quote;
- the close-hit table, with each source's waterfall route.

An auditor from another model family, or a human, can re-run retrieval with the script from a clean checkout and re-screen independently. This session can't start such an audit: every agent it can run is an Anthropic model.

## 9. Deviations

Each deviation is logged here with a date and reason, after the run. A query that a database rejects for syntax, and is reformulated, counts as a deviation.

1. **2026-12-02, OpenAlex query length.**
   - **What happened:** the first attempt sent F-1 to OpenAlex unsplit (59 terms). OpenAlex answered `504 query_timeout`: "Your query took longer than 9 seconds and was stopped". After retries it returned page 1 and 2 of results, and the run was stopped by hand.
   - **Fix:** the spec's own split rule, which halves blocks A and B, is now applied to OpenAlex above 45 terms. A probe confirmed it works: A-half ∧ B-half ∧ C ∧ D is 42 terms and returned in 0.5 s. arXiv and Semantic Scholar still take the whole expression. The vocabulary, families and selection rule are unchanged.
   - **Kept:** the aborted attempt's logs, as `raw/f1-run2/attempt1-aborted-*.jsonl` (2 requests, 54 records). They aren't merged into the run.
2. **2026-12-02, Lens `include` field and arXiv rate limit (attempt 2 stopped by hand).**
   - **What happened, Lens:**
     - All five F-1 Lens requests (whole, then four splits) returned **400**.
     - A resend of one body showed the cause: `"Unrecognized fields - [families.simple_family.id]"` in the `include` list, not the query.
     - A short probe with the same `include` returned 200 only because it matched nothing.
     - The script also split a family whenever Lens returned **no hits**, which would have spent four extra requests on every legitimately empty family.
     - **Cost:** 7 Lens requests spent against the run's cap of 60 (5 in the attempt, 2 probes, in `raw/f1-run2/lens-probes.jsonl`). The monthly counter read 972 remaining afterwards.
   - **What happened, arXiv:** the whole 59-term F-1 expression got **429** after retries (about four minutes). A short query a few minutes later answered 200, taking 15 s.
   - **Fix, Lens:**
     - Drop `families.simple_family.id` from `include`; no family identifiers are retrieved.
     - Split only when Lens rejects the whole expression (non-200), not when it returns zero hits.
     - Log the error text of every non-200.
     - Count requests already spent this run (attempt logs and probes) toward the cap of 60.
   - **Fix, arXiv:** when the whole expression fails, apply the spec's split rule (halve A and B, as for OpenAlex at 45 terms), with 3 tries per request instead of 4.
   - **Unchanged:** vocabulary, families, selection rule, OpenAlex handling.
   - **Kept:** the stopped attempt's logs as `raw/f1-run2/attempt2-stopped-*.jsonl` (16 requests, 129 records), not merged. Retrieval restarted from the first family as attempt 3, whose outputs are the run's `requests.jsonl`, `records.jsonl` and `candidates.jsonl`.
3. **2026-12-02, arXiv moved to its own pass; correction to deviation 2.**
   - **What happened:** attempt 3 showed arXiv's answer to be `Rate exceeded` (429) on a whole expression and on its first split alike. The cause is a rate limit on this IP, not query length, so deviation 2's arXiv fix (split when the whole expression fails) was based on a wrong cause. Attempt 3 was stopped before it reached Lens; its logs are kept as `raw/f1-run2/attempt3-stopped-*.jsonl`, not merged.
   - **Fix:**
     - Attempt 4 ran OpenAlex, Semantic Scholar, Crossref and Lens for all eight families (mode `retrieve`).
     - arXiv then runs as its own pass (mode `arxiv`): one request per 20 s; on a 429, wait 150 s and resend the same whole expression, up to three times per family. The split rule applies only to a non-429 failure.
     - The same pass retries Semantic Scholar once for families whose every request failed (F-2 and F-7 answered 429 in attempt 4).
   - **Freeze point:** the main-pass candidate set (1,448 unique items, 736 selected) was committed as `raw/f1-run2/candidates-mainpass.jsonl` before any screening. Screening starts on it. Items that the arXiv pass or the Semantic Scholar retry add are screened as a separate delta, under the same scale.
   - **Concurrency note:** the coverage-gap and access-recovery workflow (not part of this protocol) was launched at 20:11 UTC, about a minute before attempt 4 finished. Its agents were told not to call the arXiv API or Lens and to pace OpenAlex. The only failures in attempt 4's last minute were Semantic Scholar 429s on F-7, which also occurred on F-2 before that launch.
   - **Truncation, as pre-registered:**
     - OpenAlex takes the top 100 by relevance per split, Semantic Scholar 100 per family, Crossref 50 and Lens 50.
     - The broad synonym families exceed these caps by far: F-5 matched 13,062 and 2,306 OpenAlex works in its two splits, 9,268 in Semantic Scholar and 1,505 Lens patents. F-6 matched 1,634 and 10,285 in OpenAlex, 8,242 in Semantic Scholar and 1,693 in Lens.
     - What lies below those caps is not screened. That is a stated limit of the run's reach, not evidence of absence (§7).
4. **2026-12-02, one snowball seed resolved to the wrong work.**
   - **What happened:** round 1a of the snowball ran from the 32 frozen scholarly seeds (`raw/f1-run2/seeds-round1.json`) and returned 1,489 unique neighbours, 203 selected by the tagger. Two seeds had no DOI and were resolved by OpenAlex title search. K02 resolved correctly. **K01 (Narya, OSDI 2020) resolved to a different paper, Deoxys (SoCC 2024, DOI 10.1145/3698038.3698534).** Narya is not in OpenAlex: a full-title filter, a short-title filter and a keyword search all found nothing.
   - **Consequence:** K01's neighbours in `snowball-records.jsonl` (labelled `backward:K01` and `forward:K01`) are Deoxys's. They are real retrieved works and stay in the candidate set. Narya itself could not be snowballed through OpenAlex, and keyword retrieval in OpenAlex cannot re-find it either. This is a coverage hole in the chosen database, reported with the known-item figures.
   - **Fix for later rounds:** a seed without a DOI is accepted only if the resolved title matches the seed's title; otherwise it is logged as unresolvable.
