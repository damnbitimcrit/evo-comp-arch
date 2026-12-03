# GitHub Pages site: maintenance notes and open items

The documentation site at https://damnbitimcrit.github.io/evo-comp-arch/ is built from
`main` by GitHub's classic Pages build ("pages build and deployment": the github-pages
gem, Jekyll 3.10). This file records how the site is checked, decisions about it, and
what is still open. It is in `.github/`, which the site does not publish. Written by the
publishing session on 2026-12-02 and updated on 2026-12-03; update it when an item
changes.

**Moved 2026-12-03.** The site was first published from the development repository at
`/sq0/`. That repository is now private and its site no longer serves. This repository
is a curated public snapshot of it ([PUBLIC-SNAPSHOT.md](../PUBLIC-SNAPSHOT.md)), and
`baseurl` is `/evo-comp-arch`. Results below dated 2026-12-02 were measured on the old
site, which had more pages; the checks themselves are unchanged.

## Files

| File | Role |
|---|---|
| `_config.yml` | What is published (Markdown pages only), Markdown engine, canonical URL, sitemap |
| `_layouts/default.html` | Page structure, and corrections made at build time: links to unpublished files point at GitHub; empty table header cells become data cells; pages with h3 but no h2 have their headings raised one level |
| `_includes/` | Search metadata (`seo.html`), source links, header, footer, folder list, scripts and styles (`head-custom.html`) |
| `_data/seo.yml` | Per-page search titles and descriptions |
| `_pages/` | List of all pages (`contents.html`), 404 page |
| `.github/scripts/check_pages.py`, `.github/workflows/pages-check.yml` | The Pages check, run on every push and pull request on every branch |
| `google755a4910301f5e6c.html` | Search Console HTML-file verification, served at the site root; must stay unchanged |
| `.gitattributes` | Which files count in the repository's language statistics (not part of the site) |

## Checks

The Pages check (CI) runs `check_pages.py` before and after a build with the same builder
Pages uses. Its docstring lists what it checks. Problems fail the job; missing
descriptions, shared titles, empty table header cells and skipped heading levels are
warnings, so that engineering branches adding documents are not blocked.

Run by the publishing session for its own deployments; not in CI, so nothing repeats
them automatically:

- Accessibility: axe-core 4.10.2 in Chromium (Playwright 1.63), rules tagged WCAG 2.0,
  2.1 and 2.2 A and AA plus best practices, on every built page at 1280 px width; and a
  check for horizontal scrolling at 390 px. Result on 2026-12-02, with the corrections
  above: 288 pages, no violations, no script errors, no horizontal scrolling. axe covers
  only what can be tested automatically; no manual screen-reader test has been done.
- After deployment: every sitemap URL returns 200 with no redirect, its canonical link
  equals the sitemap URL, and the footer names the deployed commit.

## Decisions

- **No `lastmod` in the sitemap** (owner, 2026-12-02: omit for now). Google uses
  `lastmod` only when it is consistently accurate, and the classic build cannot produce
  accurate dates: jekyll-sitemap 1.4.0 takes a page's date only from `last_modified_at`
  in front matter, the jekyll-last-modified-at plugin is not allowed in the classic
  build, and static HTML files get the checkout time. If dates are wanted later, the two
  options found were: (1) a workflow on `main` that recomputes the dates from git history
  and commits them (no settings change, but automatic commits to `main`); (2) switching
  the Pages source to "GitHub Actions" (a repository setting; needs the owner) and
  computing them at build time. The check fails if the sitemap lists anything but the
  site's pages, so a static HTML file with a build-time date cannot enter it unnoticed.
- **Root `robots.txt` unchanged** (owner, 2026-12-02). Crawlers read only
  `https://damnbitimcrit.github.io/robots.txt` (RFC 9309, section 2.3), which returns
  404; Google and RFC 9309 treat that as no restrictions. jekyll-sitemap also writes
  `/evo-comp-arch/robots.txt`, which crawlers ignore; it is harmless. Risk to watch: a future user
  site in a repository named `damnbitimcrit.github.io` would serve the root
  `robots.txt`, and a rule there could block `/evo-comp-arch/`.
- **Deployment stays the classic branch build** from `main`. The Pages check builds with
  the same builder but does not deploy.

## Open items

1. **Search Console for the new address** (owner steps, 2026-12-03). Add a URL-prefix
   property for `https://damnbitimcrit.github.io/evo-comp-arch/`, verify it (the HTML
   file above is served at
   `https://damnbitimcrit.github.io/evo-comp-arch/google755a4910301f5e6c.html`), submit
   `https://damnbitimcrit.github.io/evo-comp-arch/sitemap.xml`, and request indexing of
   the home page. The property and sitemap for the old `/sq0/` address belong to a site
   that no longer serves; they can be removed. A sitemap can show "Couldn't fetch" for a
   while after it is submitted; if nothing has been read after one to two weeks, run URL
   Inspection's live test on the sitemap URL. Every page is linked from the list of all
   pages, so discovery does not depend on the sitemap.
2. **Review coverage of the site's metadata and templates.** Everything below was done
   by agents of one model family, so none of it is an independent review.
   - The descriptions in `_data/seo.yml` were drafted by agents that read each
     document. Every number and identifier in them, and the 117 descriptions that state
     a result, were checked against the documents. A planned re-read of all
     descriptions by a separate agent was stopped before it finished.
   - On 2026-12-02 the wording was reviewed for promotional or unsupported phrasing and
     for qualifiers or status labels lost in summarising: the 76 decision entries by the
     publishing session against each decision's text, the other 210 by two agents that
     read each document's status and summary and searched it for the description's
     claims (not a full re-read). 15 descriptions were changed in the commit that added
     this file: 10 had dropped a qualifier, condition or status (for example "as they
     are", "QEMU TCG only", "partly answers", a decision's mandatory conditions), 2
     misstated the document (L40 says marginals cannot show independence; the
     patch-policy suite reviewed is exp-framework's), and 3 were wording ("best",
     "early", a mean given without its standard deviation).
   - A code review of the templates and of `check_pages.py` was stopped before it
     reported. The three defects found in its notes (JSON-LD title escaping,
     root-relative links leaving `/sq0/`, two false rejections in the check) were fixed
     in 35ef14a. No completed review of `_layouts/`, `_includes/` or `check_pages.py`
     exists.
3. **What still needs JavaScript.** Links work without it. Not without it: the
   GitHub-style heading ids that links written for GitHub use (cmark-gfm's ids differ,
   for example for headings that start with a section number), so such a link opens the
   page but not the section; Mermaid diagrams (loaded from cdnjs); heading anchor icons;
   tab stops that let wide tables and code blocks be scrolled from the keyboard.
4. **Table headers.** The build turns empty header cells into data cells, which removes
   the empty headers axe reported (98 cells on 39 pages). The first column of key/value
   and matrix tables is still made of data cells, not row headers, so a screen reader
   names no row or column in those tables. Marking row headers needs either edits to the
   documents or a rule that guesses which tables have them; neither was done.
5. **Custom domain.** If the site moves to one, `url` and `baseurl` in `_config.yml`
   must change; canonical links and the sitemap follow them, and the check verifies the
   result.
