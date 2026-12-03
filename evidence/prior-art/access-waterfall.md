# Open-access fallback waterfall

- **Project policy (2026-11-30):** "use an open-access fallback waterfall whenever ACM DL or IEEE Xplore etc returns a 403, 418, or wall": author preprints (arXiv, institutional repositories, author homepages), other open-access aggregator APIs, related patents and patent applications, abstracts, citations and figures via metadata APIs, et cetera.
- **Applies to:** every source in this workstream, papers and patents alike. A source is recorded as inaccessible (`inaccessible.md`) only after every legal step below has been tried, and the record lists the steps tried.
- **Tool:** `python3 -I evidence/prior-art/tools/oa_find.py --doi <DOI> [--title "<title>"] [--patents]` runs steps 1, 2, 4 and 5 automatically. It fetches metadata only and prints candidate locations, each tagged with its step.

## Source-provenance standard (2026-11-30)

- **Primary and verified open sources.** Prioritize sources with verifiable publication dates and clear provenance: publisher metadata APIs (Crossref, OpenAlex, Semantic Scholar), indexed preprint servers (arXiv, HAL, bioRxiv), institutional repositories, author-hosted manuscripts, and public patent registries.
- **Unverified or non-canonical mirrors.** Don't pull from shadow repositories or unverified third-party mirrors (for example Sci-Hub, LibGen, or unindexed file-sharing hosts). They lack auditable publication-date provenance and break the workstream's compliance rules. A document found only on such a host is treated as **unverified**; the ledger relies on its canonical metadata, abstract and citation records instead.

In the ledger, a source's `version` field carries its provenance: DOI, arXiv version, repository handle, registry publication number, or the author page with the date it shows.

## What stays forbidden

The waterfall finds **legal** open copies. It doesn't relax the workstream's boundary: "Don't get around paywalls."
- No Sci-Hub, LibGen, Anna's Archive, Z-Library or any unofficial mirror of a paywalled PDF.
- No logins, shared credentials, CAPTCHA solving, or tricks to defeat a publisher's bot block.
- No scraping of sites that need an account (ResearchGate full texts, Academia.edu).

## Steps, in order

| Step | Where | How | What it can establish |
|---|---|---|---|
| 0 | Record the block | Host, HTTP status (403, 418, 202 challenge, paywall page) and date | Nothing; it starts the waterfall |
| 1 | **Author preprints** | arXiv (API title search; `ar5iv.labs.arxiv.org` for HTML and figures). Institutional repositories, found through OpenAlex `locations` with `source.type = repository` (MIT DSpace, ETH Research Collection, EPFL Infoscience, HKUST, HAL and others). Author homepages, found by WebSearch on the exact title with `filetype:pdf` or `site:<university>`. The venue's own open proceedings (USENIX, NDSS, sigops.org for HotOS and SOSP, PMLR, NeurIPS, CVF, VLDB). Dissertations and technical reports that contain the paper | Full text. **Record the version** (preprint, accepted manuscript or published) and that it may differ from the published paper |
| 2 | **Open-access aggregator APIs** | Unpaywall (`oa_locations`), OpenAlex (`open_access`, `best_oa_location`), Semantic Scholar (`openAccessPdf`, `externalIds.ArXiv`), DOAJ, HAL API, dblp `ee` links, Crossref `link` and `relation` (e.g. `has-preprint`), the Internet Archive availability API (`archive.org/wayback/available`) for archived author copies | Locations for step 1, or a legal publisher OA copy |
| 3 | **Publisher's own free routes** | ACM Author-Izer links on authors' pages; ACM OpenTOC pages; IEEE accepted manuscripts in repositories; journal OA versions; publisher-issued free share links | Full published text |
| 4 | **Related patents and applications** | Google Patents and WIPO PATENTSCOPE, searched by the paper's authors as inventors, its assignee and its key terms. A system paper often has a patent with the same figures and a fuller description of the mechanism | What the mechanism is and does. **Not** the paper's evaluation numbers. Tag it "patent text, not the paper" |
| 5 | **Metadata APIs: abstracts, citations, figures** | Abstract: OpenAlex `abstract_inverted_index`, Crossref `abstract`, Semantic Scholar `abstract`. Citations: OpenCitations, OpenAlex `cited_by_count`, Semantic Scholar. Figures: ar5iv, the venue's slides | An abstract can confirm a claim that lies wholly inside the abstract. A claim that needs the body stays `partly` or `unverifiable` |
| 6 | **Et cetera** | The venue's slides and talk video (USENIX posts both); the project's code repository and README; a later journal version or thesis chapter by the same authors; surveys that describe the work (secondary: a lead, not confirmation) | Varies; say which |
| 7 | **Stop** | Every legal step tried | Record it as inaccessible, listing each step and its result |

## Patent offices: the same idea

| Order | Source | Recorded access (2026-11-30 unless noted) | Use |
|---|---|---|---|
| 1 | Google Patents (pages and `xhr/query`) | 200 | Full text, claims, family, Google's status and legal-events table |
| 2 | WIPO PATENTSCOPE | 200 (web) | PCT publications, national-phase entries, family |
| 3 | USPTO Patent Public Search (`ppubs.uspto.gov/pubwebapp/`) | 200 (JS app; root URL 404) | US full text |
| 4 | EPO Register / Espacenet web | 403 | Office legal status: **not reachable**; say so wherever legal status matters |
| 4a | EPO OPS API (`ops.epo.org`) | **Deferred (2026-12-01).** The token endpoint returned HTTP 200 (`ops-prod`), but data calls returned `400 invalid_access_token`. The suspected cause was host-wide credential injection replacing the bearer header. | Reassess if path-scoped credentials become available or project leadership approves an alternative credential configuration |
| 5 | Lens API (`api.lens.org`) | **Working since 2026-12-01.** Authenticated `POST /patent/search` returned HTTP 200 | Patent families, Lens's legal-status calculation, citations. **Quota, from the response headers: 10 requests a minute, 1,000 requests and 100,000 records a month, resetting 2026-12-30.** Batch identifiers into one `terms` query, request only the fields needed with `include`, and log every request. Lens's legal status is a calculation from office events, not an office register check: say so |
| 6 | USPTO Open Data Portal API, PatentsView | 401 / timeout (need keys) | Not used |

Legal status in this workstream is the status **as Google Patents shows it**, cross-checked against Lens's legal-status calculation (from 2026-12-01) and PATENTSCOPE where possible. It is never an office-register check unless the record says so.

## Observed source access on 2026-11-30

| Reachable | Blocked or failing |
|---|---|
| arXiv and its API, ar5iv, OpenAlex, Crossref, Unpaywall (generic contact address), Semantic Scholar (intermittent 429), DOAJ, HAL API, dblp (returns 202 first; retry), Internet Archive availability API, OpenCitations v2, USENIX, NDSS, sigops.org, author homepages tested (people.csail.mit.edu, groups.csail.mit.edu), MIT DSpace, HKUST repository, Springer landing pages, rfc-editor.org, Google Patents, WIPO PATENTSCOPE, git clones | dl.acm.org (403), ieeexplore.ieee.org (418, or a 202 challenge with an empty body), ResearchGate (403), nature.com (429, rate limit), CiteSeerX (timeout), web.archive.org snapshot fetches (timeout; the availability API works), Europe PMC (timeout), CORE (429 without a key), BASE (denies this IP), Zenodo (403), EPO Register and Espacenet (403), Lens API (401), USPTO ODP API (401) |

## More routes found by the recovery pass (2026-11-30, 2026-12-02)

- **Vendor documentation portals.** `docs.altera.com` and `docs.amd.com` serve a public, no-login Fluid Topics API (`/api/khub/clustered-search`, `/maps/{id}/toc`, `/maps/{id}/topics/{cid}/content`, `/documents/{id}/content`). It returns 200 where intel.com gives 403 and docs.amd.com's web page is a JavaScript shell.
- **NCBI E-utilities** (`eutils.ncbi.nlm.nih.gov`): reachable for PubMed abstracts.
- **University technical-report archives** (e.g. Berkeley EECS `www2.eecs.berkeley.edu/Pubs/TechRpts/`): dissertations often contain the proofs behind a paywalled conference paper. Record that the thesis version may differ.
- **Dated trade-press reprints of press releases** (e.g. Design & Reuse, HPCwire): usable where the standards body's own site blocks, marked as reprints.
- **Not reachable for some repositories:** `raw.githubusercontent.com` returned 404 for files that exist in `microsoft/onnxruntime` (`gh-pages`). Use a git clone, or attach the repository read-only with `add_repo`.

## Recording

Each source in the ledger gets `access_note` saying which step produced it, for example "step 1: author copy at people.csail.mit.edu, preprint version; ACM DL 403". `inaccessible.md` lists each source that reached step 7, with the steps tried.
