"""Source « crawl » — the sites of the institution's lists, read politely, page by page.

Seeds: every listed address, the sitemaps announced by robots.txt (XML, text, index; otherwise /sitemap.xml), the
subdomains of a listed domain found in public certificate logs, then the links of the pages read. A page is judged on
its text: a page describing a project or a training (defaults/crawl.toml) becomes a candidate of that type; every
other page is evidence only (it leads to candidates, it is never a card). From pages judged strong, links leaving the
listed sites are followed one step; what they give comes from an unlisted organisation and goes to review.

Polite: the honest User-Agent of the instance, robots.txt (with Crawl-delay and Request-rate) read before any page of a
host, one request at a time, the instance's delay between two requests to a host (a longer one asked by the host wins),
size and type limits, conditional requests (ETag, Last-Modified). A host that keeps failing or refusing is left alone
for the rest of the run and reported.

Bounded and resumable: the frontier is a SQLite file in the data folder; each run takes up to `pages_per_site` requests
per organisation, best pages first, organisations in list order, and stops after `minutes_per_run`. A run that is
stopped (time, kill, crash) leaves the rest for the next one. Weekly lane.

Trial:  python3 -m harvest.crawl --pages 5 --minutes 10        report of the last run:  python3 -m harvest.crawl --report
"""
from __future__ import annotations

import argparse
import gzip
import html as _html
import http.client
import json
import os
import posixpath
import re
import socket
import sqlite3
import ssl
import sys
import time
import urllib.parse
import urllib.robotparser
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import people
import scp_pertinence as pertinence
from harvest import common
from instance import config
from instance import runtime as rt
from instance.paths import DATA
from instance.text import norm

RULES = config.crawl_rules()
UA = rt.INST.user_agent

PAGE_LIMIT = 3_000_000           # bytes of a page (after decompression)
SITEMAP_LIMIT = 40_000_000       # bytes of a sitemap; the protocol allows 50 MB
ROBOTS_LIMIT = 500_000           # RFC 9309 asks crawlers to read at least 500 KiB
SUBDOMAINS_LIMIT = 40_000_000
TIMEOUT = 20                     # seconds without data on the socket
DEADLINE = 60                    # seconds for a whole response
MAX_DELAY = 300                  # a Crawl-delay above this is read as « do not crawl »
FAILURES_STOP = 5                # failures in a row after which a host is left alone for the run
FAILURES_STOP_NEW = 2            # … for a host that has not answered once in this run
REFUSALS_STOP = 5                # 401, 403 or 429 in a row
RECRAWL_DAYS = 6                 # a page read longer ago is read again (conditional request)
KEEP_DAYS = 45                   # a candidate not confirmed for that long leaves the lane's output
ROBOTS_HOURS = 24
SUBDOMAINS_DAYS = 30
SITEMAP_CHILDREN = 50            # sub-sitemaps of an index, most recent first
SITEMAP_URLS = 50_000
LINKS_PER_PAGE = 3_000
MAX_SUBDOMAINS = 3_000
OUTGOING_RANK = 1_000_000        # outgoing pages come after every listed organisation
NEAR = 5                         # a host is read while its best page is this close to its organisation's best one
# Version of what a page gives (people since 2): a candidate read by an older version is fetched again in full, not
# with a conditional request whose « not modified » would keep the old reading.
READER = 2
ROBOTS_TIMEOUT = 10              # a host that does not answer this fast is not a web site (internal, switched off)

# connect(scheme, host, port, timeout) -> http.client.HTTPConnection; the tests point every host to a local server
CONNECT = None

_SKIP_EXT = {"." + e for e in RULES["skip"]["extensions"]}
_SKIP_LABELS = set(RULES["skip"]["subdomain_labels"])
_SKIP_OUT = tuple(RULES["outgoing"]["skip_hosts"])
_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|_hs|jsessionid$|phpsessid$|sid$|sessionid$)", re.I)


# ------------------------------------------------------------------------------------------- addresses

_RX_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$")


def normalise(url: str, base: str = "", page: bool = True) -> str | None:
    """Absolute http(s) address without fragment, tracking parameters, default port or « . » segments, its path in
    one spelling (« ä » and « %C3%A4 » are the same page); None for what is not a page worth asking for."""
    url = _html.unescape((url or "").strip())
    if not url or url.startswith(("mailto:", "tel:", "javascript:", "data:", "#")):
        return None
    try:
        p = urllib.parse.urlsplit(urllib.parse.urljoin(base, url) if base else url)
        host = (p.hostname or "").rstrip(".").lower()
        port = p.port
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not host or p.username or p.password:
        return None
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    # A host name: labels of letters, digits and hyphens, at least one dot, a top-level label of letters
    # (« https://https://… » gives « https », a person's name in a link gives « dr.xn--%20urs… »).
    if not _RX_HOST.match(host):
        return None
    netloc = host if port in (None, 80 if p.scheme == "http" else 443) else f"{host}:{port}"
    path = urllib.parse.quote(urllib.parse.unquote(p.path or "/"), safe="/:@!$&'()*+,;=~-._%")
    path = re.sub(r"/{2,}", "/", path)
    if "/." in path:                                         # « /a/./b/../c » → « /a/c »
        path = posixpath.normpath(path) + ("/" if path.endswith(("/", "/.", "/..")) and path != "/" else "")
    query = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)]
    if len(query) > 3:                                       # search forms and calendars: endless combinations
        return None
    out = urllib.parse.urlunsplit((p.scheme, netloc, path, urllib.parse.urlencode(query), ""))
    segments = [s for s in path.split("/") if s]
    if len(out) > 400 or any(segments.count(s) > 2 for s in segments):   # « /a/b/a/b/a/b »: a loop of relative links
        return None
    if page and Path(urllib.parse.unquote(path).lower()).suffix in _SKIP_EXT:
        return None
    return out


def host_of(url: str) -> str:
    return (urllib.parse.urlsplit(url).netloc or "").lower()


# ------------------------------------------------------------------------------------------- reading a page

_RX_DROP = re.compile(r"(?is)<(script|style|noscript|svg|template|nav|header|footer|form|aside)\b[^>]*>.*?</\1\s*>")
_RX_MAIN = re.compile(r"(?is)<(main|article)\b[^>]*>(.*)</\1\s*>")
_RX_TAG = re.compile(r"<[^>]+>")
_RX_TITLE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
_RX_OG = re.compile(r"""(?is)<meta[^>]+property=["']og:title["'][^>]*content=["']([^"']+)""")
_RX_H1 = re.compile(r"(?is)<h1[^>]*>(.*?)</h1>")
_RX_LANG = re.compile(r"""(?is)<html[^>]*\blang=["']?([a-zA-Z]{2})""")
_RX_DATE = re.compile(r"""(?i)(?:article:published_time|article:modified_time|dcterms\.modified|dcterms\.date|"""
                      r"""datePublished|dateModified)["']?[^0-9<]{0,40}([0-9]{4}-[0-9]{2}-[0-9]{2})""")
_RX_ROBOTS = re.compile(r"""(?is)<meta[^>]+name=["']robots["'][^>]*content=["']([^"']+)""")
_RX_BASE = re.compile(r"""(?is)<base[^>]+href=["']([^"']+)""")
_RX_HEAD_LINK = re.compile(r"(?is)<link\b[^>]*>")
_RX_ATTR = re.compile(r"""(?s)([a-zA-Z][\w:-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
_RX_LINK = re.compile(r"""(?is)<a\s[^>]*?href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>(?:(.{0,2000}?)</a\s*>)?""")
_RX_LDJSON = re.compile(r"""(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>""")
_RX_CHARSET = re.compile(rb"""(?i)<meta[^>]+charset=["']?([a-zA-Z0-9_-]+)""")
_RX_LOC = re.compile(r"(?is)<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+?)\s*(?:\]\]>)?\s*</loc>")
_RX_SITEMAP = re.compile(r"(?is)<sitemap>(.*?)</sitemap>")
_RX_LASTMOD = re.compile(r"(?is)<lastmod>\s*([^<]+?)\s*</lastmod>")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(_RX_TAG.sub(" ", fragment))).strip()


def _ld_blocks(html: str) -> list:
    """The page's JSON-LD blocks, parsed (unreadable ones left out)."""
    out = []
    for block in _RX_LDJSON.findall(html)[:10]:
        try:
            out.append(json.loads(block.strip()[:500_000]))
        except ValueError:
            continue
    return out


def _types(html: str) -> set[str]:
    """schema.org types of the page's JSON-LD blocks."""
    found: set[str] = set()

    def walk(v, depth=0):
        if depth > 6:
            return
        if isinstance(v, dict):
            t = v.get("@type")
            for x in (t if isinstance(t, list) else [t]):
                if isinstance(x, str):
                    found.add(x.rsplit("/", 1)[-1])
            for k in ("@graph", "mainEntity", "about", "subjectOf"):
                if k in v:
                    walk(v[k], depth + 1)
        elif isinstance(v, list):
            for x in v[:50]:
                walk(x, depth + 1)

    for block in _ld_blocks(html):
        walk(block)
    return found


@dataclass
class Page:
    title: str
    text: str
    lang: str
    date: str
    types: set[str]
    links: list[tuple[str, str]]          # (address, link text)
    alternates: list[str] = field(default_factory=list)   # the page in other languages, its canonical address
    index: bool = True
    follow: bool = True


def read_page(html: str, url: str) -> Page:
    m = _RX_ROBOTS.search(html)
    directives = norm(m.group(1)) if m else ""
    base = _RX_BASE.search(html)
    base_url = urllib.parse.urljoin(url, base.group(1)) if base else url
    links = []
    for mm in _RX_LINK.finditer(html):
        if len(links) >= LINKS_PER_PAGE:
            break
        href = next(g for g in mm.groups()[:3] if g is not None)
        if " nofollow" in f" {norm(mm.group(0)[:mm.group(0).find('>')])}":
            continue
        u = normalise(href, base_url)
        if u:
            links.append((u, _text(mm.group(4) or "")[:200]))
    alternates = []
    for tag in _RX_HEAD_LINK.findall(html[:300_000]):
        attrs = {m.group(1).lower(): _html.unescape(next(g for g in m.groups()[1:] if g is not None))
                 for m in _RX_ATTR.finditer(tag)}
        rel = f" {norm(attrs.get('rel', ''))} "
        if attrs.get("href") and (" canonical " in rel or (" alternate " in rel and attrs.get("hreflang"))):
            u = normalise(attrs["href"], base_url)
            if u and u != url and u not in alternates and len(alternates) < 12:
                alternates.append(u)
    title_m = _RX_OG.search(html) or _RX_TITLE.search(html) or _RX_H1.search(html)
    title = _text(title_m.group(1))[:300] if title_m else ""
    body = _RX_DROP.sub(" ", html)
    main = _RX_MAIN.search(body)
    text = _text(main.group(2) if main else body)
    lang = _RX_LANG.search(html)
    date = _RX_DATE.search(html)
    return Page(title=_short_title(title), text=text[:200_000], lang=(lang.group(1).lower() if lang else ""),
                date=date.group(1) if date else "", types=_types(html), links=links, alternates=alternates,
                index="noindex" not in directives and "none" not in directives.split(),
                follow="nofollow" not in directives and "none" not in directives.split())


_NAMES = [norm(n) for n in rt.names()]


def _short_title(title: str) -> str:
    """« Projekt X | Universität Y » → « Projekt X »: the site's name is not the page's."""
    parts = [p.strip() for p in re.split(r"\s+[|–—]\s+|\s+-\s+", title) if p.strip()]
    while len(parts) > 1 and (any(n and n in norm(parts[-1]) for n in _NAMES) or len(parts[-1]) < 4):
        parts.pop()
    return " – ".join(parts) if parts else title


def _phrases(values) -> list[str]:
    return [norm(v) for v in values if norm(v)]


_KINDS = {k: {"types": set(RULES[k]["schema_types"]), "sections": set(_phrases(RULES[k]["sections"])),
              "wording": _phrases(RULES[k]["wording"])} for k in ("training", "project", "structure")}


def page_kind(url: str, page: Page) -> tuple[str, str]:
    """(« project » | « training » | « structure » | « », the reason). Earlier kinds win at equal evidence."""
    for kind, r in _KINDS.items():
        t = sorted(page.types & r["types"])
        if t:
            return kind, f"structured data: {t[0]}"
    segments = [norm(urllib.parse.unquote(s)) for s in urllib.parse.urlsplit(url).path.split("/") if s]
    segments = [re.sub(r" (x?html?|php|aspx?)$", "", s) for s in segments]
    for i in range(len(segments) - 2, -1, -1):                # the section must lead to a page, not be the overview
        for kind, r in _KINDS.items():
            if segments[i] in r["sections"]:
                return kind, f"address section /{segments[i]}/"
    blob = f" {norm(page.title + ' ' + page.text[:20_000])} "
    best = ("", [])
    for kind, r in _KINDS.items():
        hits = [w for w in r["wording"] if f" {w} " in blob]
        if len(hits) >= 2 and len(hits) > len(best[1]):
            best = (kind, hits)
    return (best[0], "wording: " + ", ".join(best[1][:3])) if best[0] else ("", "")


# Vocabulary of the institution and the shared one: an address or a link text that names it is read first
_URL_TERMS = common.KeywordMatcher(rt.INST.vocabulary("core", "core-soft", "strong", "search"))
_SECTIONS = set().union(*(r["sections"] for r in _KINDS.values()))
# « citizenscience », « buergerwissenschaft »: host names and slugs often write a phrase as one word
_COMPACT = sorted({norm(t).replace(" ", "") for t in rt.INST.vocabulary("core", "strong", "search")
                   if len(norm(t).replace(" ", "")) >= 10})


def _url_words(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    words = norm(urllib.parse.unquote(f"{p.netloc.split('.')[0]} {p.path} {p.query}"))
    return f"{words} {words.replace('ae', 'a').replace('oe', 'o').replace('ue', 'u')}"


def link_score(url: str, text: str = "", depth: int = 0, parent: str = "") -> float:
    """Order of reading: vocabulary in the address or the link text, a project or training section, a good parent."""
    words = _url_words(url)
    score = 10.0 - depth
    compact = words.replace(" ", "")
    if _URL_TERMS.match(words, text) or any(t in compact for t in _COMPACT):
        score += 50
    if any(f" {s} " in f" {words} " for s in _SECTIONS):
        score += 15
    score += {"fort": 10, "limite": 5}.get(parent, 0)
    return score


# ------------------------------------------------------------------------------------------- HTTP

@dataclass
class Response:
    url: str
    status: int = 0                       # 0: no answer (see error)
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    error: str = ""
    seconds: float = 0.0


def _connect(scheme: str, host: str, port: int | None, timeout: float):
    if scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=timeout, context=ssl.create_default_context())
    return http.client.HTTPConnection(host, port, timeout=timeout)


def fetch(url: str, *, limit: int, headers: dict | None = None, types: tuple = (), timeout: float = TIMEOUT,
          deadline: float = DEADLINE) -> Response:
    """One GET, without following redirects. The body is read up to `limit` bytes (decompressed): beyond it, or with
    a type not in `types`, the response is dropped and `error` says why."""
    start = time.monotonic()
    p = urllib.parse.urlsplit(url)
    target = (p.path or "/") + (f"?{p.query}" if p.query else "")
    hdrs = {"Host": p.netloc, "User-Agent": UA, "Accept-Encoding": "gzip",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5",
            "Accept-Language": ", ".join(rt.LANGS) + ", en;q=0.5", "Connection": "close", **(headers or {})}
    out = Response(url)
    conn = None
    try:
        conn = (CONNECT or _connect)(p.scheme, p.hostname, p.port, timeout)
        conn.request("GET", target, headers=hdrs)
        r = conn.getresponse()
        out.status = r.status
        out.headers = {k.lower(): v for k, v in r.getheaders()}
        ctype = out.headers.get("content-type", "").split(";")[0].strip().lower()
        if r.status != 200:
            return out
        if types and ctype and not ctype.startswith(types):
            out.error = f"type {ctype}"
            return out
        declared = out.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            out.error = f"too large ({int(declared) // 1000} kB)"
            return out
        gz = "gzip" in out.headers.get("content-encoding", "").lower()
        unzip = zlib.decompressobj(16 + zlib.MAX_WBITS) if gz else None
        chunks, size = [], 0
        while True:
            if time.monotonic() - start > deadline:
                raise TimeoutError(f"no complete answer after {deadline:.0f} s")
            chunk = r.read(65536)
            if not chunk:
                break
            if unzip:
                chunk = unzip.decompress(chunk, limit + 1 - size)
            size += len(chunk)
            if size > limit:
                out.error = f"too large (over {limit // 1000} kB)"
                return out
            chunks.append(chunk)
        out.body = b"".join(chunks)
        if out.body[:2] == b"\x1f\x8b":                     # a .xml.gz served as a file, not as an encoding
            out.body = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(out.body, limit + 1)
            if len(out.body) > limit:
                out.error, out.body = f"too large (over {limit // 1000} kB)", b""
    except (OSError, http.client.HTTPException, zlib.error, ValueError) as exc:
        out.status, out.error = 0, (f"{exc.__class__.__name__}: {exc}")[:200]
    finally:
        out.seconds = time.monotonic() - start
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass
    return out


def decode(resp: Response) -> str:
    ctype = resp.headers.get("content-type", "")
    m = re.search(r"charset=([\w-]+)", ctype, re.I) or _RX_CHARSET.search(resp.body[:4096])
    charset = (m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)) if m else ""
    for enc in (charset, "utf-8"):
        if enc:
            try:
                return resp.body.decode(enc)
            except (LookupError, UnicodeDecodeError):
                continue
    return resp.body.decode("cp1252", errors="replace")


# ------------------------------------------------------------------------------------------- the crawl

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages(
  url TEXT PRIMARY KEY, host TEXT NOT NULL, org TEXT NOT NULL, rank INTEGER NOT NULL, score REAL NOT NULL,
  depth INTEGER NOT NULL, origin TEXT NOT NULL, parent TEXT, state TEXT NOT NULL DEFAULT 'todo',
  http INTEGER, note TEXT, etag TEXT, modified TEXT, fetched REAL, kind TEXT, verdict TEXT, title TEXT, item TEXT);
CREATE INDEX IF NOT EXISTS pages_host ON pages(host, state, rank, score DESC);
CREATE INDEX IF NOT EXISTS pages_state ON pages(state, fetched);
CREATE TABLE IF NOT EXISTS hosts(host TEXT PRIMARY KEY, robots TEXT, robots_status INTEGER, robots_at REAL);
CREATE TABLE IF NOT EXISTS domains(domain TEXT PRIMARY KEY, names TEXT, at REAL);
"""


@dataclass
class HostState:
    delay: float
    ready: float = 0.0                    # monotonic time of the next allowed request
    robots: urllib.robotparser.RobotFileParser | None = None
    answered: bool = False
    failures: int = 0
    refusals: int = 0
    stopped: str = ""


class Crawler:
    def __init__(self, db: Path, *, organisations=None, pages_per_site: int | None = None, minutes: float | None = None,
                 delay: float | None = None, max_depth: int | None = None, outgoing_pages: int | None = None,
                 follow_outgoing: bool | None = None, subdomains: bool = True, log=print):
        c = rt.INST.crawl
        self.orgs = [o for o in (organisations if organisations is not None else rt.INST.organisations) if o.crawl]
        self.org_ids = {o.id for o in self.orgs}
        self.listed_ids = {o.id for o in rt.INST.organisations}   # candidates kept: every listed site, read now or before
        self.pages_per_site = pages_per_site or c["pages_per_site"]
        self.seconds = 60 * (minutes or c["minutes_per_run"])
        self.delay = c["delay_seconds"] if delay is None else delay
        self.max_depth = max_depth or c["max_depth"]
        self.outgoing_pages = c["outgoing_pages"] if outgoing_pages is None else outgoing_pages
        self.follow_outgoing = c["follow_outgoing"] if follow_outgoing is None else follow_outgoing
        self.subdomains = subdomains
        self.log = log
        db.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db, isolation_level=None, timeout=60)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.hosts: dict[str, HostState] = {}
        self.todo: dict[str, tuple[int, float]] = {}       # host → (best rank, best score) among its pages to read
        self.used: dict[str, int] = {}                     # organisation ('' = outgoing) → requests this run
        self.out_per_host: dict[str, int] = {}
        self.report: dict = {"organisations": {}, "outgoing": {}, "hosts_stopped": {}, "subdomains": {}}

    # ---- frontier

    def add(self, url: str, *, depth: int, origin: str, score: float, parent: str = "", outgoing: bool = False) -> bool:
        org = rt.INST.matcher.by_url(url) if not outgoing else None
        if outgoing:
            org_id, rank = "", OUTGOING_RANK
        elif org is None or org.id not in self.org_ids:
            return False
        else:
            org_id, rank = org.id, org.priority
        host = host_of(url)
        cur = self.db.execute("INSERT OR IGNORE INTO pages(url, host, org, rank, score, depth, origin, parent) "
                              "VALUES (?,?,?,?,?,?,?,?)", (url, host, org_id, rank, score, depth, origin, parent))
        if cur.rowcount:
            r, s = self.todo.get(host, (rank, score))
            self.todo[host] = (min(r, rank), max(s, score))
        return bool(cur.rowcount)

    def _refresh_host(self, host: str) -> None:
        allowed = self._allowed()
        row = self.db.execute(
            f"SELECT MIN(rank), MAX(score) FROM pages WHERE host=? AND state='todo' "
            f"AND org IN ({','.join('?' * len(allowed))})", (host, *allowed)).fetchone()
        if row[0] is None:
            self.todo.pop(host, None)
        else:
            self.todo[host] = (row[0], row[1])

    def _allowed(self) -> list[str]:
        """Organisations whose budget is not used up (« » = pages outside the lists)."""
        out = [o for o in self.org_ids if self.used.get(o, 0) < self.pages_per_site]
        if self.follow_outgoing and self.used.get("", 0) < self.outgoing_pages:
            out.append("")
        return out

    def _requeue(self) -> None:
        """Pages read more than RECRAWL_DAYS ago are read again (a conditional request when possible)."""
        old = time.time() - RECRAWL_DAYS * 86400
        n = self.db.execute("UPDATE pages SET state='todo' WHERE state IN ('done','failed','moved','skipped') "
                            "AND fetched < ?", (old,)).rowcount
        if n:
            self.log(f"    [crawl] {n} pages read more than {RECRAWL_DAYS} days ago are due again")

    def _seed(self) -> None:
        for o in self.orgs:
            self.add(normalise(o.url) or o.url, depth=0, origin="list", score=100)
            for h in o.priority_hosts:
                u = normalise(f"https://{h}/")
                if u:
                    self.add(u, depth=0, origin="list", score=95)
        if self.subdomains:
            for o in self.orgs:
                if o.scope == "domain":
                    self._subdomains(o)

    def _subdomains(self, org) -> None:
        """Hosts under a listed domain, from public certificate logs (cached for SUBDOMAINS_DAYS)."""
        row = self.db.execute("SELECT names, at FROM domains WHERE domain=?", (org.host,)).fetchone()
        if row and time.time() - row[1] < SUBDOMAINS_DAYS * 86400:
            names = json.loads(row[0])
        else:
            url = rt.endpoint("crawl", "subdomains").replace("{domain}", org.host)
            resp = fetch(url, limit=SUBDOMAINS_LIMIT, headers={"Accept": "application/json"}, timeout=90, deadline=240)
            if resp.status != 200 or not resp.body:
                self.report["subdomains"][org.host] = f"certificate logs did not answer ({resp.status or resp.error})"
                names = json.loads(row[0]) if row else []
            else:
                raw = set()
                for v in re.findall(rb'"(?:name_value|common_name)"\s*:\s*"([^"]+)"', resp.body):
                    raw.update(v.decode("utf-8", "replace").replace("\\n", "\n").split("\n"))
                names = sorted({n.strip().lower().removeprefix("*.") for n in raw})
                names = [n for n in names if n.endswith("." + org.host) and re.fullmatch(r"[a-z0-9.-]+", n)
                         and n.count(".") <= org.host.count(".") + 3 and not n.startswith("www.")
                         and not set(re.split(r"[-_\d]+", n.split(".")[0])) & _SKIP_LABELS][:MAX_SUBDOMAINS]
                self.db.execute("INSERT OR REPLACE INTO domains VALUES (?,?,?)", (org.host, json.dumps(names), time.time()))
                time.sleep(5)
        added = sum(self.add(u, depth=1, origin="subdomain", score=link_score(u, depth=3))
                    for u in (normalise(f"https://{n}/") for n in names) if u)
        self.report["subdomains"].setdefault(org.host, f"{len(names)} known, {added} new")

    # ---- politeness

    def _host(self, url: str, score: float) -> HostState:
        host = host_of(url)
        st = self.hosts.get(host)
        if st is None:
            st = self.hosts[host] = HostState(delay=self.delay)
            self._robots(url, st, score)
        return st

    def _robots(self, url: str, st: HostState, score: float) -> None:
        """Reads robots.txt; its sitemaps are read before the pages of the host, not before better hosts (`score`:
        the best page known on the host)."""
        p = urllib.parse.urlsplit(url)
        host = p.netloc.lower()
        row = self.db.execute("SELECT robots, robots_status, robots_at FROM hosts WHERE host=?", (host,)).fetchone()
        if row and time.time() - row[2] < ROBOTS_HOURS * 3600:
            text, status = row[0], row[1]
        else:
            target, status, text = f"{p.scheme}://{p.netloc}/robots.txt", 0, ""
            for _ in range(5):                                       # RFC 9309: follow up to five redirects
                resp = fetch(target, limit=ROBOTS_LIMIT, timeout=ROBOTS_TIMEOUT, deadline=2 * ROBOTS_TIMEOUT)
                st.ready = time.monotonic()                          # the delay is added once robots.txt is read
                status = resp.status
                if status in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                    target = urllib.parse.urljoin(target, resp.headers["location"])
                    continue
                if status == 200:
                    text = decode(resp)
                break
            if status:
                st.answered = True
            self.db.execute("INSERT OR REPLACE INTO hosts VALUES (?,?,?,?)", (host, text, status, time.time()))
        rp = urllib.robotparser.RobotFileParser()
        if status == 200:
            rp.parse(text.splitlines())
        elif status in (401, 403):
            rp.disallow_all = True
            st.stopped = f"robots.txt refused ({status})"
        elif 400 <= status < 500:
            rp.allow_all = True
        else:                         # no answer or server error: RFC 9309 asks to assume a complete disallow
            rp.disallow_all = True
            st.stopped = f"robots.txt unreachable ({status or 'no answer'})"
        rp.modified()
        st.robots = rp
        asked = rp.crawl_delay(UA)
        rate = rp.request_rate(UA)
        if rate and rate.requests:
            asked = max(asked or 0, rate.seconds / rate.requests)
        if asked:
            if float(asked) > MAX_DELAY:
                st.stopped = f"robots.txt asks {asked} s between requests"
            st.delay = max(st.delay, float(asked))
        if st.ready:
            st.ready += st.delay
        if not st.stopped:
            announced = [u for u in (normalise(x, page=False) for x in dict.fromkeys(rp.site_maps() or [])) if u]
            for u in announced or [f"{p.scheme}://{p.netloc}/sitemap.xml"]:
                if self._covered(u) and rp.can_fetch(UA, u):
                    self.add(u, depth=1, origin="sitemap", score=min(90, score + 1) - (0 if announced else 1))

    def _covered(self, url: str) -> bool:
        org = rt.INST.matcher.by_url(url)
        return org is not None and org.id in self.org_ids

    # ---- the loop

    def run(self) -> dict:
        start, t0, started = time.monotonic(), time.time(), common.now_iso()
        with self._transaction():
            self._requeue()
            self._seed()
        allowed = self._allowed()
        for host, rank, score in self.db.execute(
                f"SELECT host, MIN(rank), MAX(score) FROM pages WHERE state='todo' "
                f"AND org IN ({','.join('?' * len(allowed))}) GROUP BY host", allowed).fetchall():
            self.todo[host] = (rank, score)
        reason = "nothing left to read"
        while self.todo:
            if time.monotonic() - start > self.seconds:
                reason = f"time budget reached ({self.seconds // 60:.0f} min)"
                break
            now = time.monotonic()
            # best first within an organisation: while its best host waits for its delay, another organisation's
            # host is read, never a worse host of the same organisation
            live = {h: v for h, v in self.todo.items() if not (self.hosts.get(h) and self.hosts[h].stopped)}
            top: dict[int, float] = {}
            for rank, score in live.values():
                top[rank] = max(top.get(rank, score), score)
            eligible = {h: v for h, v in live.items() if v[1] >= top[v[0]] - NEAR}
            ready = [(v, h) for h, v in eligible.items() if not (self.hosts.get(h) and self.hosts[h].ready > now)]
            if not ready:
                waiting = [self.hosts[h].ready for h in eligible if h in self.hosts]
                if not waiting:
                    reason = "the hosts left were left alone"
                    break
                time.sleep(max(0.0, min(min(waiting) - now, 5.0)))
                continue
            (_rank, _score), host = min(ready, key=lambda x: (x[0][0], -x[0][1], x[1]))
            allowed = self._allowed()
            row = self.db.execute(
                f"SELECT url, org, depth, origin, score, etag, modified, item LIKE '%\"reader\": {READER}%', parent FROM pages "
                f"WHERE host=? AND state='todo' AND org IN ({','.join('?' * len(allowed))}) "
                f"ORDER BY rank, score DESC, depth LIMIT 1", (host, *allowed)).fetchone()
            if row is None:
                self.todo.pop(host, None)
                continue
            with self._transaction():
                st = self._host(row[0], row[4])
            if st.stopped:
                self._stop_report(host, st)
                continue
            if st.ready > time.monotonic():
                continue                                   # robots.txt was just read: wait for the delay
            with self._transaction():                      # a page and what it adds, or nothing (kill, crash)
                self._visit(st, *row)
            self._refresh_host(host)
        else:
            reason = "nothing left to read" if len(allowed) > len(self.org_ids) else "budget of every site used"
        for host, st in self.hosts.items():
            if st.stopped:
                self._stop_report(host, st)
        left = self.db.execute("SELECT COUNT(*) FROM pages WHERE state='todo'").fetchone()[0]
        self.report.update(started=started, seconds=round(time.time() - t0), stopped_because=reason,
                           pages_left=left)
        return self.report

    def _transaction(self):
        db = self.db

        class T:
            def __enter__(self):
                db.execute("BEGIN")

            def __exit__(self, kind, *_):
                db.execute("ROLLBACK" if kind else "COMMIT")
        return T()

    def _stop_report(self, host: str, st: HostState) -> None:
        self.report["hosts_stopped"][host] = st.stopped
        self.todo.pop(host, None)

    def _count(self, org: str, key: str, n: int = 1) -> None:
        bucket = self.report["outgoing"] if not org else self.report["organisations"].setdefault(org, {})
        bucket[key] = bucket.get(key, 0) + n

    def _mark(self, url: str, state: str, **cols) -> None:
        cols = {"state": state, "fetched": time.time(), **cols}
        self.db.execute(f"UPDATE pages SET {', '.join(f'{k}=?' for k in cols)} WHERE url=?", (*cols.values(), url))

    def _visit(self, st: HostState, url, org, depth, origin, score, etag, modified, has_item, parent) -> None:
        if not st.robots.can_fetch(UA, url):
            self._mark(url, "skipped", note="disallowed by robots.txt")
            self._count(org, "disallowed by robots.txt")
            return
        cond = {}
        if has_item or origin == "sitemap":
            if etag:
                cond["If-None-Match"] = etag
            if modified:
                cond["If-Modified-Since"] = modified
        sitemap = origin == "sitemap"
        resp = fetch(url, limit=SITEMAP_LIMIT if sitemap else PAGE_LIMIT, headers=cond,
                     types=("text/xml", "application/xml", "text/plain", "application/gzip", "application/x-gzip",
                            "application/octet-stream") if sitemap else ("text/html", "application/xhtml+xml"))
        st.ready = time.monotonic() + st.delay
        self.used[org] = self.used.get(org, 0) + 1
        self._count(org, "requests")
        status = resp.status
        if status == 0:
            st.failures += 1
            self._mark(url, "failed", http=0, note=resp.error)
            self._count(org, "failures")
            if st.failures >= (FAILURES_STOP if st.answered else FAILURES_STOP_NEW):
                st.stopped = f"{st.failures} requests in a row without answer (last: {resp.error})"
            return
        st.answered = True
        if status in (401, 403, 429):
            st.refusals += 1
            self._mark(url, "failed" if status == 429 else "skipped", http=status, note="refused")
            self._count(org, f"refused ({status})")
            retry = resp.headers.get("retry-after", "")
            if status == 429:
                wait = float(retry) if retry.isdigit() else 60.0
                if wait > MAX_DELAY:
                    st.stopped = f"asked to come back in {wait:.0f} s"
                st.ready = time.monotonic() + max(st.delay, wait)
            if st.refusals >= REFUSALS_STOP:
                st.stopped = f"{st.refusals} refusals in a row ({status}); is the User-Agent blocked?"
            return
        if status >= 500:
            st.failures += 1
            self._mark(url, "failed", http=status, note="server error")
            self._count(org, "failures")
            if status == 503 and resp.headers.get("retry-after", "").isdigit():
                st.ready = time.monotonic() + max(st.delay, min(float(resp.headers["retry-after"]), MAX_DELAY))
            if st.failures >= FAILURES_STOP:
                st.stopped = f"{st.failures} server errors in a row ({status})"
            return
        st.failures = st.refusals = 0
        if status == 304:
            self._mark(url, "done", http=304)
            self._count(org, "not modified")
            return
        if status in (301, 302, 303, 307, 308):
            target = normalise(resp.headers.get("location", ""), url)
            self._mark(url, "moved", http=status, note=target or "unusable address")
            if target and target != url:
                if self._covered(target):
                    self.add(target, depth=depth, origin=origin, score=score, parent=parent)
                elif not org:                                    # a page outside the lists that moved
                    self.add(target, depth=depth, origin=origin, score=score, parent=parent, outgoing=True)
                else:
                    self._count(org, "redirected outside the lists")
            return
        if status in (404, 410):
            self._mark(url, "gone", http=status, item=None)
            return
        if status != 200 or resp.error:
            self._mark(url, "skipped", http=status, note=resp.error or f"status {status}")
            if resp.error.startswith("too large"):
                self._count(org, "too large")
            return
        headers = {"etag": resp.headers.get("etag"), "modified": resp.headers.get("last-modified")}
        if sitemap:
            self._sitemap(url, decode(resp), depth, score)
            self._mark(url, "done", http=200, **headers)
            self._count(org, "sitemaps")
            return
        self._page(url, decode(resp), org, depth, origin, headers)

    def _sitemap(self, url: str, text: str, depth: int, score: float) -> None:
        if not text.lstrip().startswith("<"):                    # text sitemap: one address per line
            locs = [line.strip() for line in text.splitlines()[:SITEMAP_URLS] if line.strip().startswith("http")]
            children = []
        else:
            blocks = _RX_SITEMAP.findall(text)
            children = [(m.group(1), (_RX_LASTMOD.search(b) or [None, ""])[1]) for b in blocks
                        if (m := _RX_LOC.search(b))]
            children.sort(key=lambda x: x[1] or "", reverse=True)
            locs = [] if children else _RX_LOC.findall(text)[:SITEMAP_URLS]
        for child, _ in children[:SITEMAP_CHILDREN]:
            u = normalise(child, page=False)
            if u and self._covered(u):
                self.add(u, depth=depth, origin="sitemap", score=score - 1)
        for loc in locs:
            u = normalise(loc)
            if u:
                self.add(u, depth=depth + 1, origin="sitemap-page", score=link_score(u, depth=depth + 1) - 1)

    def _page(self, url: str, html: str, org: str, depth: int, origin: str, headers: dict) -> None:
        page = read_page(html, url)
        kind, why = page_kind(url, page)
        v = pertinence.juger(page.title, page.text[:8000], lane="crawl", institutions=[org] if org else [])
        item = None
        if page.index and kind and v.verdict in ("fort", "limite") and page.title:
            item = common.build_item(
                MATCHER, type=kind, source=f"Site {host_of(url).removeprefix('www.')}",
                source_type="institutional" if org else "web", title=page.title, url=url, date_raw=page.date,
                snippet=page.text[:400], lang=page.lang, extra_inst=[org] if org else [],
                text_for_match=f"{page.title} {page.text[:20_000]}")
            if item:
                item["abstract"] = page.text[:8000]
                item["texte_page"] = True
                item["crawl"] = {"organisation": org, "kind": why, "verdict": v.verdict, "reason": v.motif,
                                 "found_via": origin, "outside_lists": not org}
                if page.alternates:                       # the same page in other languages: one card (duplicates.py)
                    item["crawl"]["alternates"] = page.alternates
                named = people.on_page(page.text, html, page.links, _ld_blocks(html))
                if named:                                 # project lead, team, contact (people.py)
                    item["crawl"]["people"] = named
                item["crawl"]["reader"] = READER
        self._mark(url, "done", http=200, kind=kind, verdict=v.verdict, title=page.title[:300],
                   item=json.dumps(item, ensure_ascii=False) if item else None, **headers)
        self._count(org, "pages")
        if item:
            self._count(org, f"{kind} candidates")
        elif v.verdict == "fort":
            self._count(org, "strong evidence pages")
        if not page.follow or not org:                        # outgoing pages: one step, their links are not read
            return
        out_here = 0
        for link, text in page.links:
            if depth + 1 <= self.max_depth and self._covered(link):
                self.add(link, depth=depth + 1, origin="link", parent=url,
                         score=link_score(link, text, depth + 1, v.verdict))
            elif (v.verdict == "fort" and self.follow_outgoing and out_here < RULES["outgoing"]["per_page"]
                  and rt.INST.matcher.by_url(link) is None and self._outgoing_ok(link)):
                out_here += 1
                self.add(link, depth=depth + 1, origin="outgoing", parent=url, outgoing=True,
                         score=link_score(link, text, 0, "fort"))

    def _outgoing_ok(self, url: str) -> bool:
        host = host_of(url).removeprefix("www.")
        if any(host == h or host.endswith("." + h) for h in _SKIP_OUT):
            return False
        n = self.out_per_host.get(host, 0)
        if n >= RULES["outgoing"]["per_host"]:
            return False
        self.out_per_host[host] = n + 1
        return True

    # ---- results

    def items(self) -> list[dict]:
        """Candidates confirmed within KEEP_DAYS, read in this run or an earlier one."""
        old = time.time() - KEEP_DAYS * 86400
        out = []
        for org, raw in self.db.execute("SELECT org, item FROM pages WHERE item IS NOT NULL AND state != 'gone' "
                                        "AND fetched >= ? ORDER BY rank, url", (old,)):
            if org and org not in self.listed_ids:
                continue
            out.append(json.loads(raw))
        return out


MATCHER = common.KeywordMatcher(rt.INST.vocabulary("strong") + rt.INST.vocabulary("medium"))


def db_path() -> Path:
    return DATA / "crawl" / "frontier.sqlite"


def report_path() -> Path:
    return DATA / "logs" / "crawl_report.json"


def _summary(report: dict) -> list[str]:
    lines = [f"  [crawl] {report['seconds']} s, stopped because: {report['stopped_because']}; "
             f"{report['pages_left']} addresses left for the next run"]
    status = {o.id: o.row.status for o in rt.INST.organisations}
    for org, c in report["organisations"].items():
        lines.append(f"    {org}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items()))
                     + (f" (list status: {status[org]})" if status.get(org) else ""))
    if report["outgoing"]:
        lines.append("    outside the lists: " + ", ".join(f"{k} {v}" for k, v in sorted(report["outgoing"].items())))
    for host, why in sorted(report["hosts_stopped"].items()):
        lines.append(f"    left alone: {host} — {why}")
    for dom, what in sorted(report["subdomains"].items()):
        lines.append(f"    subdomains of {dom}: {what}")
    return lines


def focus() -> list[str]:
    """SCP_CRAWL_FOCUS=<id>[,<id>…]: this run reads only these sites (« Crawl this site now » in the admin view); the
    candidates of the other sites, read before, stay in the output."""
    return [x for x in os.environ.get("SCP_CRAWL_FOCUS", "").replace(",", " ").split() if x]


def run(keywords=None, matcher=None, sources_cfg=None, **options) -> list[dict]:
    only = focus()
    if only and "organisations" not in options:
        options["organisations"] = [o for o in rt.INST.organisations if o.id in only]
        if not options["organisations"]:
            raise RuntimeError(f"crawl: SCP_CRAWL_FOCUS names no listed site ({', '.join(only)})")
    crawler = Crawler(db_path(), **options)
    report = crawler.run()
    if only:                                        # the other sites keep the lines of their last full run
        try:
            before = json.loads(report_path().read_text("utf-8")).get("organisations") or {}
        except (OSError, ValueError):
            before = {}
        report["organisations"] = {**{k: v for k, v in before.items() if k not in only}, **report["organisations"]}
        report["focus"] = only
    items = crawler.items()
    report["candidates_in_output"] = len(items)
    report_path().parent.mkdir(parents=True, exist_ok=True)
    report_path().write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    for line in _summary(report):
        print(line, flush=True)
    print(f"  [crawl] → {len(items)} project and training pages", flush=True)
    # A listed site whose main host did not answer: its previous results stay in service (harvest loop)
    main_hosts = {host_of(normalise(o.url) or o.url): o for o in crawler.orgs}
    failed = [f"Site {h.removeprefix('www.')}" for h in report["hosts_stopped"] if h in main_hosts]
    common.signaler_sous_sources_en_echec("crawl", failed)
    asked = sum(c.get("requests", 0) for c in report["organisations"].values())
    answered = sum(c.get("pages", 0) + c.get("sitemaps", 0) + c.get("not modified", 0)
                   for c in report["organisations"].values())
    if asked and not answered and not items:
        raise RuntimeError(f"crawl: {asked} requests, no page read")
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description="Polite crawl of the listed sites (see the module's docstring).")
    ap.add_argument("--pages", type=int, help="requests per organisation for this run")
    ap.add_argument("--minutes", type=float, help="time budget of this run")
    ap.add_argument("--only", nargs="*", help="organisation ids")
    ap.add_argument("--no-subdomains", action="store_true", help="do not ask certificate logs for subdomains")
    ap.add_argument("--report", action="store_true", help="print the report of the last run and stop")
    a = ap.parse_args()
    if a.report:
        print("\n".join(_summary(json.loads(report_path().read_text("utf-8")))))
        return
    orgs = [o for o in rt.INST.organisations if not a.only or o.id in a.only]
    items = run(organisations=orgs, pages_per_site=a.pages, minutes=a.minutes, subdomains=not a.no_subdomains)
    for it in items[:20]:
        print(f"   {it['type']:9} {it['title'][:80]} | {it['url']}")


if __name__ == "__main__":
    sys.exit(main())
