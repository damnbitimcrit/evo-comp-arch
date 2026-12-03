#!/usr/bin/env python3
"""Check the GitHub Pages site built from this repository.

Without arguments (no build needed):
- Liquid. GitHub Pages (Jekyll 3.10) runs a Markdown page through Liquid before
  Markdown whenever the page contains "{{" or "{%", including inside code. Set
  notation such as {{i} : i ∈ I} then fails the build, and a well-formed {{x}} or
  {% x %} vanishes from the page without an error. Every such delimiter outside a
  {% raw %} ... {% endraw %} block is a problem. Fix: wrap the page body, after its
  first heading, in
      <!-- {% raw %} -->
      ...
      <!-- {% endraw %} -->
  The HTML comments keep the tags out of GitHub's rendering of the file.
- _data/seo.yml, the pages' search titles and descriptions: its form, description
  lengths (50 to 160 characters), no two pages with the same description or title,
  and entries for files that no longer exist (warning).

With --site DIR, after a build, also:
- every Markdown file came out as a page (README.md as its folder's index.html),
  since _config.yml publishes by file pattern;
- sitemap.xml lists each page exactly once, by the absolute URL that the page gives
  as canonical (under url and baseurl in _config.yml), and nothing else: no
  verification file, source or data file, and no URL without a page;
- the Google site-verification files are published unchanged;
- every page has a lang attribute, a description, one main landmark with an h1;
- table header cells have text, and headings do not skip a level (warnings; the
  layout corrects the patterns the documents use, see _layouts/default.html);
- every link that points into the site reaches a file the site publishes, so no
  link depends on JavaScript (links to unpublished files must point at GitHub,
  see _includes/source-links.html), and a link into the list of all pages reaches
  an entry there;
- the list of all pages (contents.html) links every page.

Problems make the exit status 1. Warnings are printed but do not fail the check:
a Markdown page without a description in _data/seo.yml, two pages with the same
title, a link to a repository path that does not exist, an empty table header cell,
a heading that skips a level. They are for the publishing
workstream to fill in, and do not block branches that add documents.

Run from the repository root: python3 .github/scripts/check_pages.py [--site _site]
"""

import glob
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

MARKDOWN = ["*.md", "*.markdown", "*.mkdown", "*.mkdn", "*.mkd"]
VERIFICATION = ["google*.html"]  # Google Search Console; kept out of the sitemap in _config.yml
SITE_PAGES = "_pages"  # the site's own pages (list of all pages, 404), published by permalink
SEO = "_data/seo.yml"
CONTENTS = "contents.html"
RAW_BLOCK = re.compile(r"\{%-?\s*raw\s*-?%\}.*?\{%-?\s*endraw\s*-?%\}", re.S)
DELIMITER = re.compile(r"\{\{|\{%")
FIX = "wrap the page body in <!-- {% raw %} --> ... <!-- {% endraw %} -->"
SITEMAP = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
SEO_LINE = re.compile(r'(?:(?P<key>[^\s#"][^:]*):|  (?P<field>title|description): (?P<value>".*"))')
GITHUB_LINK = re.compile(r"https://github\.com/[^/]+/[^/]+/(?:blob|tree)/([0-9a-f]{40})/([^?#]*)")
DESCRIPTION_LENGTH = (50, 160)
TITLE_LENGTH = 80

counts = {"problems": 0, "warnings": 0}


def report(path, line, message):
    counts["problems"] += 1
    print(f"{path}:{line}: {message}")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error file={path},line={line}::{message}")


def warn(path, line, message):
    counts["warnings"] += 1
    print(f"{path}:{line}: warning: {message}")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning file={path},line={line}::{message}")


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def tracked(patterns):
    return [p for p in git("ls-files", "-z", "--", *patterns).split("\0") if p]


def published(path):
    """Jekyll does not read folders whose names start with "_" or "."."""
    return not any(part.startswith(("_", ".")) for part in path.split("/")[:-1])


def page_for(path):
    """The HTML file Jekyll writes for a Markdown file."""
    folder, name = os.path.split(path)
    stem = os.path.splitext(name)[0]
    return os.path.join(folder, "index.html" if stem.lower() == "readme" else stem + ".html")


def site_pages():
    """The site's own pages in _pages: {HTML file: (source, listed in the sitemap)}."""
    pages = {}
    for path in sorted(glob.glob(f"{SITE_PAGES}/*.html")):
        with open(path, encoding="utf-8") as f:
            match = re.match(r"---[ \t]*\n(.*?\n)---[ \t]*\n", f.read(), re.S)
        front = match.group(1) if match else ""
        link = re.search(r"^permalink:\s*(\S+)", front, re.M)
        if not link:
            report(path, 1, "a page in _pages needs a permalink")
            continue
        page = link.group(1).lstrip("/")
        page = page + "index.html" if page == "" or page.endswith("/") else page
        pages[page] = (path, page != "404.html" and not re.search(r"^sitemap:\s*false", front, re.M))
    return pages


def config_value(key):
    """A top-level string value from _config.yml (the standard library reads no YAML)."""
    with open("_config.yml", encoding="utf-8") as f:
        match = re.search(rf"^{key}:[ \t]*[\"']?([^\"'\s#]*)", f.read(), re.M)
    return match.group(1) if match else ""


def check_liquid(paths):
    for path in paths:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        # Blank out raw blocks but keep their line breaks, so line numbers stay right.
        outside = RAW_BLOCK.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
        for match in DELIMITER.finditer(outside):
            line = outside.count("\n", 0, match.start()) + 1
            report(path, line, f"'{match.group(0)}' is read as Liquid by GitHub Pages; {FIX}")


def read_seo():
    """_data/seo.yml as {path: ({field: value}, line)}. The file keeps one simple form, a
    Markdown path followed by indented title and description strings in double quotes
    (JSON string syntax, which YAML reads the same way), so no YAML library is needed."""
    entries, key = {}, None
    if not os.path.isfile(SEO):
        return entries
    with open(SEO, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            match = SEO_LINE.fullmatch(line)
            if not match:
                report(SEO, n, 'expected "path/to/file.md:" or "  description: \\"...\\"" (or title)')
            elif match["key"]:
                key = match["key"]
                if key in entries:
                    report(SEO, n, f"{key} is listed twice")
                entries[key] = ({}, n)
            elif key is None:
                report(SEO, n, "a field before the first path")
            else:
                try:
                    entries[key][0][match["field"]] = json.loads(match["value"])
                except json.JSONDecodeError as error:
                    report(SEO, n, f"not a double-quoted string: {error}")
    return entries


def check_seo(paths):
    entries = read_seo()
    seen = defaultdict(list)
    for path, (fields, line) in entries.items():
        if path not in paths:
            warn(SEO, line, f"{path} is not a published Markdown file; remove or rename the entry")
        description = fields.get("description")
        if description is None:
            report(SEO, line, f"{path} has no description")
        elif not DESCRIPTION_LENGTH[0] <= len(description) <= DESCRIPTION_LENGTH[1]:
            report(SEO, line, f"{path}: description is {len(description)} characters, not "
                              f"{DESCRIPTION_LENGTH[0]} to {DESCRIPTION_LENGTH[1]}")
        else:
            seen["description", description].append(path)
        title = fields.get("title")
        if title is not None:
            if not 0 < len(title) <= TITLE_LENGTH:
                report(SEO, line, f"{path}: title is {len(title)} characters, not 1 to {TITLE_LENGTH}")
            seen["title", title].append(path)
    for (field, value), where in seen.items():
        if len(where) > 1:
            report(SEO, entries[where[1]][1], f"same {field} for {', '.join(where)}")
    for path in paths:
        if path not in entries:
            warn(path, 1, f"no description in {SEO}; search results show the site's description instead")


def check_sitemap(site, pages):
    """pages maps the HTML file of each page that belongs in the sitemap to its source."""
    sitemap = os.path.join(site, "sitemap.xml")
    base = config_value("url").rstrip("/") + config_value("baseurl").rstrip("/") + "/"
    if not re.fullmatch(r"https://[^/?#]+/([^?#]*/)?", base):
        report("_config.yml", 1, f"url and baseurl must give the site's https address, not {base!r}")
        return
    try:
        root = ET.parse(sitemap).getroot()
    except (OSError, ET.ParseError) as error:
        report(sitemap, 1, f"not a readable XML file: {error}")
        return
    if root.tag != SITEMAP + "urlset":
        report(sitemap, 1, f"root element is {root.tag}, not a sitemap <urlset>")
        return
    entries = root.findall(SITEMAP + "url")
    if len(entries) > 50000 or os.path.getsize(sitemap) > 50 * 1024 * 1024:
        report(sitemap, 1, "over the sitemap protocol's limit of 50,000 URLs or 50 MB")
    seen, listed = set(), set()
    for entry in entries:
        locs = [(loc.text or "").strip() for loc in entry.findall(SITEMAP + "loc")]
        loc = locs[0] if len(locs) == 1 else f"<url> with {len(locs)} <loc>"
        path = unquote(loc[len(base):])
        page = path + "index.html" if path == "" or path.endswith("/") else path
        if not loc.startswith(base) or "?" in loc or "#" in loc:
            problem = f"not an absolute URL under {base}"
        elif loc in seen:
            problem = "listed more than once"
        elif page not in pages:
            problem = ("not a documentation page; keep it out with a 'sitemap: false' default in _config.yml"
                       if os.path.isfile(os.path.join(site, page)) else "no such page")
        elif not os.path.isfile(os.path.join(site, page)):
            problem = f"no such page: {page} is missing from {site}"
        elif parse(site, page).canonical != loc:
            problem = f"the page gives {parse(site, page).canonical} as its canonical URL"
        else:
            problem = None
            listed.add(page)
        seen.add(loc)
        if problem:
            report(sitemap, 1, f"{loc}: {problem}")
    for page, path in pages.items():
        if page not in listed and os.path.isfile(os.path.join(site, page)):
            report(path, 1, f"published as {page} but not listed in {sitemap}")
    print(f"{sitemap}: {len(entries)} URLs, {len(listed)} pages listed.")


def check_verification(site):
    """Google Search Console fetches these files to verify ownership of the site."""
    for path in tracked(VERIFICATION):
        copy = os.path.join(site, path)
        with open(path, "rb") as f:
            original = f.read()
        if not os.path.isfile(copy) or open(copy, "rb").read() != original:
            report(path, 1, f"site-verification file not published unchanged as {copy}")


class Page(HTMLParser):
    """The parts of a built page that the checks read."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = self.description = self.canonical = None
        self.title, self.mains, self.h1, self.links, self.ids = "", 0, 0, [], set()
        self.headings, self.empty_th = [], 0
        self._in_title = self._in_main = 0
        self._th = None  # text of the open <th>, or None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title":
            self._in_title += 1
        elif tag == "meta" and a.get("name") == "description":
            self.description = a.get("content")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
        elif tag == "main":
            self.mains += 1
            self._in_main += 1
        elif tag == "th":
            self._th = "" if not (a.get("aria-label") or a.get("title")) else "label"
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append(int(tag[1]))
            if tag == "h1" and self._in_main:
                self.h1 += 1
        elif tag == "a" and a.get("href") is not None:
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title -= 1
        elif tag == "main":
            self._in_main -= 1
        elif tag == "th" and self._th is not None:
            if not self._th.strip():
                self.empty_th += 1
            self._th = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._th is not None:
            self._th += data


_parsed = {}


def parse(site, page):
    if page not in _parsed:
        parser = Page()
        with open(os.path.join(site, page), encoding="utf-8") as f:
            parser.feed(f.read())
        _parsed[page] = parser
    return _parsed[page]


def check_built_pages(site, sources):
    """sources maps the HTML file of every built page to its source file."""
    base = config_value("url").rstrip("/") + config_value("baseurl").rstrip("/") + "/"
    head = git("rev-parse", "HEAD").strip()
    files = set(git("ls-files", "-z").split("\0"))
    folders = {os.path.dirname(f) for f in files}
    for f in list(folders):
        while f:
            f = os.path.dirname(f)
            folders.add(f)
    titles = defaultdict(list)
    contents = parse(site, CONTENTS) if os.path.isfile(os.path.join(site, CONTENTS)) else None
    listed = set()
    for page, source in sorted(sources.items()):
        if not os.path.isfile(os.path.join(site, page)):
            continue
        p = parse(site, page)
        if not p.lang:
            report(source, 1, f"{page}: <html> has no lang attribute")
        if p.description is None:
            report(source, 1, f"{page}: no <meta name=\"description\">")
        if p.mains != 1 or p.h1 < 1:
            report(source, 1, f"{page}: needs one <main> with an <h1> (has {p.mains} <main>, {p.h1} <h1> in it)")
        if p.empty_th:
            warn(source, 1, f"{page}: {p.empty_th} table header cell(s) without text; a screen reader "
                            "announces no name for their column (_layouts/default.html turns <th></th> into <td></td>)")
        skips = [(a, b) for a, b in zip(p.headings, p.headings[1:]) if b > a + 1]
        if skips:
            warn(source, 1, f"{page}: heading levels skip, first h{skips[0][0]} to h{skips[0][1]} "
                            f"({len(skips)} place(s)); use the next level down")
        if page != "404.html":
            titles[p.title.strip()].append(source)
        url = base + (page[: -len("index.html")] if page == "index.html" or page.endswith("/index.html") else page)
        for href in p.links:
            target = urljoin(url, href)
            parts = urlsplit(target)
            # the site root without its final slash, which GitHub Pages redirects to the root
            if target.startswith(base) or parts._replace(query="", fragment="").geturl() == base.rstrip("/"):
                path = unquote(parts.path[len(urlsplit(base).path):])
                file = path + "index.html" if path == "" or path.endswith("/") else path
                if not os.path.isfile(os.path.join(site, file)) and not os.path.isfile(os.path.join(site, file, "index.html")):
                    report(source, 1, f"{page}: link {href!r} leads to {path or '/'}, which the site does not publish "
                                      "(see _includes/source-links.html)")
                elif (file == CONTENTS and parts.fragment and contents
                      and parts.fragment not in contents.ids and unquote(parts.fragment) not in contents.ids):
                    # a browser matches the fragment as written, then decoded; Jekyll writes
                    # non-ASCII folder names percent-encoded
                    report(source, 1, f"{page}: link {href!r} names no entry in {CONTENTS}")
                if page == CONTENTS:
                    listed.add(os.path.normpath(file if os.path.isfile(os.path.join(site, file)) else os.path.join(file, "index.html")))
            elif parts.scheme in ("http", "https") and parts.netloc == urlsplit(base).netloc:
                report(source, 1, f"{page}: link {href!r} leads outside the site ({parts.path})")
            else:
                github = GITHUB_LINK.fullmatch(target.split("#")[0].split("?")[0])
                if github and github.group(1) == head:
                    path = unquote(github.group(2)).rstrip("/")
                    if path not in files and path not in folders:
                        warn(source, 1, f"{page}: link {href!r}: {path} is not in the repository")
    for title, where in titles.items():
        if " | " not in title:  # _includes/seo.html: "page title | site title", or the site title alone
            for source in where:
                warn(source, 1, f"page has no title of its own; give it one in {SEO}")
        elif len(where) > 1:
            for source in where:
                warn(source, 1, f"title {title!r} is shared by {', '.join(where)}; give each a title in {SEO}")
    if contents:
        for page, source in sources.items():
            if page not in ("404.html", CONTENTS) and os.path.normpath(page) not in listed:
                report(source, 1, f"{page} is not linked from {CONTENTS}")
    else:
        report(SITE_PAGES, 1, f"{CONTENTS} is missing from {site}")


def main(argv):
    site = argv[argv.index("--site") + 1] if "--site" in argv else None
    paths = [p for p in tracked(MARKDOWN) if published(p)]
    check_liquid(paths)
    check_seo(set(paths))
    if site:
        pages = {page_for(p): p for p in paths}
        for path in paths:
            if not os.path.isfile(os.path.join(site, page_for(path))):
                report(path, 1, f"not published: {page_for(path)} is missing from {site} (see _config.yml)")
        own = site_pages()
        check_sitemap(site, {**pages, **{page: src for page, (src, listed) in own.items() if listed}})
        check_verification(site)
        check_built_pages(site, {**pages, **{page: src for page, (src, _) in own.items()}})
    print(f"{len(paths)} Markdown pages checked, {counts['problems']} problem(s), {counts['warnings']} warning(s).")
    return 1 if counts["problems"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
