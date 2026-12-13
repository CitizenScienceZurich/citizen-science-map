#!/usr/bin/env python3
"""Polite crawler (scp-harvest/harvest/crawl.py) against a local web server that plays several sites: robots.txt and
its delays, one request at a time, loops, redirects leaving the lists, huge files, accents and encodings, failing and
refusing hosts, conditional requests, resume after a kill, memory. Offline (every host name points to 127.0.0.1);
about a minute. Exit code 1 if a check fails."""
import gzip
import http.client
import http.server
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True
import instances  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-crawl.")
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context", "valmont")
from instance import xlsx  # noqa: E402

xlsx.write(ROOT / "context" / "valmont" / "liste.xlsx", [{"name": "Liste", "header": ["Structure", "Lien"], "rows": [
    ["Université de Valmont", "https://www.univ-valmont.example"],
    ["Blog du Laboratoire citoyen", "https://blog.labo.example/valmont"],
    ["Laboratoire muet", "https://www.muet.example"],
    ["Centre en panne", "https://www.panne.example"],
    ["Institut fermé", "https://www.ferme.example"],
    ["Centre du refus", "https://www.refus.example"]]}])
os.environ["SCP_DATA"] = str(ROOT / "data")

KO = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  →  {detail}"))
    if not ok:
        KO.append(label)


# ------------------------------------------------------------------------------------------- the sites

V = "https://www.univ-valmont.example"
TEXT = ("Des habitantes et des habitants de Valmont observent les oiseaux des jardins et partagent leurs données "
        "avec les chercheuses de l'Université de Valmont, qui publient les résultats avec eux.")


def page(title, body, lang="fr", head=""):
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>{title} | Université de Valmont</title>'
            f'{head}</head><body><nav><a href="/">Accueil</a> sciences citoyennes</nav><main>{body}</main>'
            f'<footer>Université de Valmont</footer></body></html>')


def urlset(urls):
    return ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>")


VALMONT = {
    "/robots.txt": "User-agent: *\nRequest-rate: 3/1\nDisallow: /prive/\nSitemap: " + V + "/sitemap-index.xml\n",
    "/sitemap-index.xml": ('<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                           f"<sitemap><loc>{V}/sitemap-pages.xml.gz</loc><lastmod>2026-11-01</lastmod></sitemap>"
                           f"<sitemap><loc>{V}/sitemap.txt</loc><lastmod>2026-10-01</lastmod></sitemap>"
                           f"<sitemap><loc>{V}/sitemap-vaste.xml</loc><lastmod>2020-01-01</lastmod></sitemap>"
                           "</sitemapindex>"),
    "/sitemap-pages.xml.gz": gzip.compress(urlset([f"{V}/projets/jardin-citoyen", f"{V}/prive/cache",
                                                   f"{V}/formations/atelier-donnees"]).encode()),
    "/sitemap.txt": f"{V}/projets/%C3%A9t%C3%A9-citoyen\n",
    "/sitemap-vaste.xml": urlset(f"{V}/vaste/{i}" for i in range(50_000)),
    "/": page("Accueil", '<a href="/projets/">Nos projets</a> <a href="/actualites/fete">Fête</a> '
                         '<a href="/boucle/1">Archives</a> <a href="/grand">Rapport</a> <a href="/grand-flux">Flux</a> '
                         '<a href="/grand-page">Annuaire</a> <a href="/redir-out">Partenaire</a> '
                         '<a href="/redir-in">Jardin</a> <a href="/redir-a">A</a> <a href="/cours">Cours</a> '
                         '<a href="/image.jpg">Photo</a> <a href="mailto:x@univ-valmont.example">Écrire</a> '
                         '<a href="/prive/secret">Interne</a>'),
    "/projets/": page("Projets", '<a href="/projets/jardin-citoyen">Jardin</a> <a href="/projets/sans-rapport">Chimie</a>'),
    "/projets/jardin-citoyen": page("Jardin citoyen", f"<h1>Jardin citoyen</h1><p>Un projet de sciences citoyennes. {TEXT}</p>"),
    "/projets/sans-rapport": page("Catalyse", "<h1>Catalyse</h1><p>Synthèse de catalyseurs au palladium pour la "
                                              "chimie fine, mesures en laboratoire et modélisation numérique des "
                                              "réactions, sans participation du public.</p>"),
    "/formations/atelier-donnees": page("Atelier données", f"<p>Atelier de science participative. {TEXT}</p>"),
    "/cours": page("Méthodes", f"<p>Initiation à la recherche participative. {TEXT}</p>",
                   head='<script type="application/ld+json">{"@context":"https://schema.org","@type":"Course"}</script>'),
    "/actualites/fete": page("Fête de la science", f"<p>Les sciences citoyennes à l'honneur. {TEXT}</p>"
                             '<a href="https://www.ailleurs.example/projets/reseau-citoyen">Réseau</a> '
                             '<a href="https://www.facebook.com/valmont">Facebook</a> '
                             '<a href="https://blog.labo.example/valmont/billet">Billet</a>'),
}
BLOG = {
    "/valmont": page("Blog", '<a href="/valmont/billet">Notre projet</a>'),
    "/valmont/billet": page("Inventaire des mares", f"<p>Recherche participative sur les mares. Responsable du projet : "
                                                    f"Laboratoire citoyen. Financé par la commune. {TEXT}</p>"),
}
AILLEURS = {
    "/projets/reseau-citoyen": page("Réseau citoyen", "<p>Un réseau de sciences citoyennes dans une autre région, "
                                                      "avec des bénévoles qui relèvent la qualité de l'eau des rivières "
                                                      "chaque mois depuis dix ans.</p>"),
}
CITOYENS = {
    "/robots.txt": "User-agent: *\nCrawl-delay: 1\n",
    "/": page("Citoyens", '<a href="/projets/collecte">Collecte</a> <a href="/contact">Contact</a>'),
    "/projets/collecte": page("Collecte de graines", f"<p>Sciences citoyennes : collecte de graines. {TEXT}</p>"),
    "/contact": page("Contact", "<p>Écrivez-nous.</p>"),
}
CRT = json.dumps([{"name_value": "citoyens.univ-valmont.example\nmail.univ-valmont.example"},
                  {"common_name": "*.univ-valmont.example"}, {"name_value": "vpn.univ-valmont.example"},
                  {"name_value": "autre.example"}])
ETE = ('<html lang="fr"><head><meta http-equiv="content-type" content="text/html; charset=iso-8859-1">'
       "<title>Université d'été citoyenne</title></head><body><main><p>Sciences citoyennes en été. "
       + TEXT + "</p></main></body></html>").encode("latin-1")

LOG = []                          # (host, path, start, end, user agent, conditional header)
LOCK = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):              # noqa: N802
        start = time.monotonic()
        host = (self.headers.get("Host") or "").split(":")[0]
        path = self.path
        try:
            self.serve(host, path)
        except (BrokenPipeError, ConnectionResetError):
            pass
        with LOCK:
            LOG.append((host, path, start, time.monotonic(), self.headers.get("User-Agent"),
                        self.headers.get("If-None-Match")))

    def send(self, status, body=b"", ctype="text/html; charset=utf-8", headers=None):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def serve(self, host, path):
        if host == "www.univ-valmont.example":
            if path == "/projets/jardin-citoyen":
                if self.headers.get("If-None-Match") == '"v1"':
                    return self.send(304)
                return self.send(200, VALMONT[path], headers={"ETag": '"v1"'})
            if path == "/projets/%C3%A9t%C3%A9-citoyen":
                return self.send(200, ETE, ctype="text/html")
            if path == "/grand":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", "10000000")
                self.end_headers()
                return self.wfile.write(b"<html>" * 1000)
            if path == "/grand-flux":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                for _ in range(80):
                    self.wfile.write(b"<p>" + b"x" * 65536 + b"</p>")
                return
            if path == "/grand-page":
                links = "".join(f'<a href="/annuaire/{i}">Personne {i}</a> ' for i in range(20_000))
                return self.send(200, page("Annuaire", links)[:2_900_000])
            if path.startswith("/boucle/") and path.rsplit("/", 1)[1].isdigit():
                n = int(path.rsplit("/", 1)[1])
                return self.send(200, page(f"Archive {n}", f'<a href="/boucle/{n + 1}">suite</a> <a href="a/b/">x</a>'))
            if path.startswith("/vaste/") or path.startswith("/annuaire/"):
                return self.send(200, page("Page", "<p>Rien.</p>"))
            if path == "/redir-out":
                return self.send(302, headers={"Location": "https://www.ailleurs.example/ailleurs-redir"})
            if path == "/redir-in":
                return self.send(301, headers={"Location": "/projets/jardin-citoyen"})
            if path in ("/redir-a", "/redir-b"):
                return self.send(302, headers={"Location": "/redir-b" if path == "/redir-a" else "/redir-a"})
            if path == "/sitemap-pages.xml.gz":
                return self.send(200, VALMONT[path], ctype="application/x-gzip")
            if path in VALMONT:
                ctype = "text/plain" if path.endswith((".txt",)) else "application/xml" if ".xml" in path else "text/html"
                return self.send(200, VALMONT[path], ctype=ctype)
            return self.send(404, "absent")
        if host == "blog.labo.example":
            return self.send(200, BLOG[path]) if path in BLOG else self.send(404, "absent")
        if host == "www.ailleurs.example":
            return self.send(200, AILLEURS[path]) if path in AILLEURS else self.send(404, "absent")
        if host == "citoyens.univ-valmont.example":
            if path == "/robots.txt":
                return self.send(200, CITOYENS[path], ctype="text/plain")
            return self.send(200, CITOYENS[path]) if path in CITOYENS else self.send(404, "absent")
        if host == "crt.sh":
            return self.send(200, CRT, ctype="application/json")
        if host == "www.muet.example":
            self.close_connection = True
            return                                   # no answer at all
        if host == "www.panne.example":
            if path == "/sitemap.xml":
                return self.send(200, urlset(f"https://www.panne.example/p/{i}" for i in range(10)), ctype="application/xml")
            return self.send(404, "absent") if path == "/robots.txt" else self.send(500, "erreur")
        if host == "www.ferme.example":
            return self.send(200, "User-agent: *\nDisallow: /\n", ctype="text/plain") if path == "/robots.txt" \
                else self.send(200, page("Fermé", "<p>secret</p>"))
        if host == "www.refus.example":
            if path == "/robots.txt":
                return self.send(200, "User-agent: *\nAllow: /\nSitemap: https://www.refus.example/sm.xml\n",
                                 ctype="text/plain")
            if path == "/sm.xml":
                return self.send(200, urlset(f"https://www.refus.example/r/{i}" for i in range(10)), ctype="application/xml")
            return self.send(403, "interdit")
        return self.send(404, "inconnu")


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
PORT = SERVER.server_address[1]
threading.Thread(target=SERVER.serve_forever, daemon=True).start()


def connect(scheme, host, port, timeout):
    return http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)


OPTIONS = {"pages_per_site": 40, "minutes": 3, "delay": 0.2, "max_depth": 4}

# ------------------------------------------------------------------------------------------- unit checks
from harvest import crawl  # noqa: E402
from instance import runtime as rt  # noqa: E402

crawl.CONNECT = connect
n = crawl.normalise
check("normalise: fragment, tracking, default port, dot segments and percent spelling",
      [n("HTTPS://WWW.Univ-Valmont.example:443/a/./b/../c?utm_source=x&id=2#top"),
       n("https://www.univ-valmont.example/été"), n("https://www.univ-valmont.example/%C3%A9t%C3%A9")]
      == ["https://www.univ-valmont.example/a/c?id=2", "https://www.univ-valmont.example/%C3%A9t%C3%A9",
          "https://www.univ-valmont.example/%C3%A9t%C3%A9"],
      [n("HTTPS://WWW.Univ-Valmont.example:443/a/./b/../c?utm_source=x&id=2#top"), n("https://www.univ-valmont.example/été")])
check("normalise: files, mail, loops of relative links and long queries are not pages",
      [n(u) for u in ("https://x.example/r.PDF", "mailto:a@b.example", "https://x.example/a/b/a/b/a/b/",
                      "https://x.example/s?a=1&b=2&c=3&d=4", "ftp://x.example/")] == [None] * 5)
pg = crawl.read_page(VALMONT["/projets/jardin-citoyen"], V + "/projets/jardin-citoyen")
check("page: title without the site's name, text of <main> only, language",
      (pg.title, "Accueil" in pg.text, pg.lang) == ("Jardin citoyen", False, "fr"), (pg.title, pg.text[:80], pg.lang))
check("kind: an overview is not a project, a page under it is",
      (crawl.page_kind(V + "/projets/", pg)[0], crawl.page_kind(V + "/projets/jardin-citoyen", pg)[0]) == ("", "project"))
check("kind: nofollow and noindex are read",
      (lambda p: (p.index, p.follow))(crawl.read_page('<meta name="robots" content="noindex, nofollow"><a href="/x">x</a>', V))
      == (False, False))
alt = crawl.read_page('<html lang="de"><head><link rel="alternate" hreflang="en" href="/en/projects/garden">'
                      "<link href='/de/projekte/garten' rel='canonical'><link rel=alternate hreflang=fr "
                      'href="https://www.univ-valmont.example/fr/projets/jardin"><link rel="stylesheet" href="/s.css">'
                      "</head><body><h1>Garten</h1></body></html>", V + "/de/projekte/garten")
check("page: its other language versions and its canonical address are read, not its other links",
      alt.alternates == [V + "/en/projects/garden", V + "/fr/projets/jardin"], alt.alternates)
check("score: an address naming the vocabulary comes first, also written as one word",
      crawl.link_score("https://citoyens.example/sciencescitoyennes/") > crawl.link_score("https://citoyens.example/contact/")
      and crawl.link_score(V + "/x", "Sciences citoyennes") > crawl.link_score(V + "/x", "Contact"))

# ------------------------------------------------------------------------------------------- first run

LOG.clear()
items = crawl.run(**OPTIONS)
report = json.loads(crawl.report_path().read_text("utf-8"))
log = list(LOG)
paths = lambda host: [p for h, p, *_ in log if h == host]          # noqa: E731
urls = {i["url"]: i for i in items}

check("robots.txt read before any page of a host",
      all(paths(h)[0] == "/robots.txt" for h in {h for h, *_ in log} - {"crt.sh"}),
      {h: paths(h)[:2] for h in {h for h, *_ in log}})
check("robots.txt: a disallowed path is never asked for", not [p for p in paths("www.univ-valmont.example")
                                                               if p.startswith("/prive/")])
check("robots.txt « Disallow: / »: nothing but robots.txt is asked, and the report says so",
      paths("www.ferme.example") == ["/robots.txt"]
      and report["organisations"].get("institut-ferme", {}).get("disallowed by robots.txt") == 1,
      (paths("www.ferme.example"), report["organisations"].get("institut-ferme")))


def gaps(host):
    t = sorted((s, e) for h, _p, s, e, *_ in log if h == host)
    return [b[0] - a[1] for a, b in zip(t, t[1:])]


check("delay: Request-rate 3/1 gives at least 1/3 s between two requests to the host",
      min(gaps("www.univ-valmont.example")) >= 0.32, min(gaps("www.univ-valmont.example")))
check("delay: Crawl-delay 1 gives at least 1 s", len(gaps("citoyens.univ-valmont.example")) >= 2
      and min(gaps("citoyens.univ-valmont.example")) >= 0.98, gaps("citoyens.univ-valmont.example"))
check("delay: the instance's delay elsewhere", min(gaps("blog.labo.example")) >= 0.19, gaps("blog.labo.example"))
spans = sorted((s, e) for _h, _p, s, e, *_ in log)
check("one request at a time", all(b[0] >= a[1] - 0.005 for a, b in zip(spans, spans[1:])))
check("honest User-Agent on every request, with the instance's contact",
      {ua for *_, ua, _c in log} == {rt.INST.user_agent} and "carte@univ-valmont.example" in rt.INST.user_agent,
      {ua for *_, ua, _c in log})

check("loops: links leading ever deeper stop at the depth limit",
      max(int(p.rsplit("/", 1)[1]) for p in paths("www.univ-valmont.example")
          if p.startswith("/boucle/") and p.rsplit("/", 1)[1].isdigit()) <= 4)
check("loops: a redirect loop asks each address once",
      sorted(p for p in paths("www.univ-valmont.example") if p.startswith("/redir-")) == ["/redir-a", "/redir-b", "/redir-in", "/redir-out"],
      sorted(p for p in paths("www.univ-valmont.example") if p.startswith("/redir-")))
check("no address asked twice in a run", len({(h, p) for h, p, *_ in log}) == len(log),
      [x for x in {(h, p) for h, p, *_ in log} if sum(1 for h, p, *_ in log if (h, p) == x) > 1])
check("redirect leaving the lists: not followed, counted",
      "/ailleurs-redir" not in paths("www.ailleurs.example")
      and report["organisations"]["uvm"].get("redirected outside the lists") == 1, report["organisations"]["uvm"])
check("huge files: a declared size and a stream beyond the limit are both dropped",
      report["organisations"]["uvm"].get("too large") == 2, report["organisations"]["uvm"])
check("files that are not pages are not asked for", "/image.jpg" not in paths("www.univ-valmont.example"))

expected = {V + "/projets/jardin-citoyen": ("project", "uvm"), V + "/formations/atelier-donnees": ("training", "uvm"),
            V + "/cours": ("training", "uvm"), V + "/projets/%C3%A9t%C3%A9-citoyen": ("project", "uvm"),
            "https://blog.labo.example/valmont/billet": ("project", "blog-du-laboratoire-citoyen"),
            "https://citoyens.univ-valmont.example/projets/collecte": ("project", "uvm"),
            "https://www.ailleurs.example/projets/reseau-citoyen": ("project", "")}
check("candidates: project and training pages about participation, nothing else",
      {u: (i["type"], i["crawl"]["organisation"]) for u, i in urls.items()} == expected,
      sorted((u, i["type"], i["crawl"]["organisation"]) for u, i in urls.items()))
check("kinds found by section, structured data and wording",
      [urls[u]["crawl"]["kind"].split(":")[0] for u in (V + "/projets/jardin-citoyen", V + "/cours",
                                                        "https://blog.labo.example/valmont/billet")]
      == ["address section /projets/", "structured data", "wording"],
      [urls[u]["crawl"]["kind"] for u in urls])
ete = urls.get(V + "/projets/%C3%A9t%C3%A9-citoyen", {})
check("accents: an ISO-8859-1 page found through a text sitemap keeps its title", ete.get("title") == "Université d'été citoyenne",
      (ete.get("title"), __import__("sqlite3").connect(crawl.db_path()).execute(
          "SELECT url, state, http, note, score, kind, verdict FROM pages WHERE url LIKE '%t%C3%A9-%' OR url LIKE '%sitemap.txt'").fetchall()))
out = urls.get("https://www.ailleurs.example/projets/reseau-citoyen", {})
check("outgoing: one step from a strong page; an unlisted organisation goes to review",
      out.get("crawl", {}).get("outside_lists") is True and out.get("institutions") == [] and out["crawl"]["verdict"] == "limite"
      and not paths("www.facebook.com"), out.get("crawl"))
check("listed pages carry their organisation and the page text",
      urls[V + "/projets/jardin-citoyen"]["institutions"] == ["uvm"] and len(urls[V + "/projets/jardin-citoyen"]["abstract"]) > 120)
check("subdomains from certificate logs, without the technical ones",
      "/" in paths("citoyens.univ-valmont.example") and not paths("mail.univ-valmont.example")
      and not paths("vpn.univ-valmont.example") and not paths("autre.example"))
check("a host that never answers is left alone after its robots.txt",
      len(paths("www.muet.example")) == 1 and "robots.txt unreachable" in report["hosts_stopped"].get("www.muet.example", ""),
      (paths("www.muet.example"), report["hosts_stopped"]))
check("server errors: five in a row, then the host is left alone",
      len([p for p in paths("www.panne.example") if p.startswith("/p/")]) == 5
      and "server errors" in report["hosts_stopped"].get("www.panne.example", ""),
      (paths("www.panne.example"), report["hosts_stopped"]))
check("refusals: five in a row, then the host is left alone and the report asks about the User-Agent",
      len([p for p in paths("www.refus.example") if p.startswith("/r/")]) == 5
      and "User-Agent" in report["hosts_stopped"].get("www.refus.example", ""), report["hosts_stopped"])
check("budget: at most pages_per_site requests per organisation",
      report["organisations"]["uvm"]["requests"] <= 40 and report["pages_left"] > 40_000, report["organisations"]["uvm"])
check("a failing listed site is reported to the harvest loop (its previous results stay)",
      sorted(crawl.common.SOUS_SOURCES_EN_ECHEC.get("crawl", [])) == ["Site muet.example", "Site panne.example", "Site refus.example"],
      crawl.common.SOUS_SOURCES_EN_ECHEC.get("crawl"))

# ------------------------------------------------------------------------------------------- second run

import sqlite3  # noqa: E402

db = sqlite3.connect(crawl.db_path())
db.execute("UPDATE pages SET fetched = fetched - 8 * 86400 WHERE state != 'todo'")
db.execute("UPDATE domains SET at = at")
db.commit()
db.close()
LOG.clear()
items2 = crawl.run(**OPTIONS)
cond = [c for h, p, _s, _e, _ua, c in LOG if p == "/projets/jardin-citoyen"]
check("second run: conditional request, 304, the candidate stays", cond == ['"v1"']
      and V + "/projets/jardin-citoyen" in {i["url"] for i in items2}, cond)
check("second run: certificate logs not asked again within 30 days", not [1 for h, *_ in LOG if h == "crt.sh"])

# ------------------------------------------------------------------------------------------- focused run
# « Crawl this site now » in the admin view: SCP_CRAWL_FOCUS=<id> reads that site only, and keeps the others' results.
by_org = {}
for it in items2:
    o = crawl.rt.INST.matcher.by_url(it["url"])
    if o:
        by_org.setdefault(o.id, []).append(it["url"])
FOCUS = next(iter(by_org))
LOG.clear()
os.environ["SCP_CRAWL_FOCUS"] = FOCUS
try:
    items3 = crawl.run(**OPTIONS)
finally:
    del os.environ["SCP_CRAWL_FOCUS"]
owner = {}
for h, p, *_ in LOG:
    o = crawl.rt.INST.matcher.by_url(f"https://{h}{p}")
    owner.setdefault(h, o.id if o else "outside the lists")
report3 = json.loads(crawl.report_path().read_text("utf-8"))
check("focused run: only the focused site is read (and links leaving it)",
      FOCUS in owner.values() and set(owner.values()) <= {FOCUS, "outside the lists"}, (FOCUS, owner))
check("focused run: the other sites' candidates stay in the output",
      {u for us in by_org.values() for u in us} <= {i["url"] for i in items3}, len(items3))
check("focused run: the report keeps the other sites' last lines", set(report3["organisations"]) >= set(report["organisations"])
      and report3.get("focus") == [FOCUS], list(report3["organisations"]))

# ------------------------------------------------------------------------------------------- kill and resume

DRIVER = ROOT / "driver.py"
DRIVER.write_text(f'''
import http.client, json, resource, sys
sys.path.insert(0, {str(instances.DEPOT / "scp-harvest")!r})
from harvest import crawl
crawl.CONNECT = lambda s, h, p, t: http.client.HTTPConnection("127.0.0.1", {PORT}, timeout=t)
items = crawl.run(**json.loads(sys.argv[1]))
r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print("RESULT " + json.dumps({{"items": sorted(i["url"] for i in items),
                              "mb": r / (1 << 20) if sys.platform == "darwin" else r / 1024}}))
''', "utf-8")
env = dict(os.environ, SCP_DATA=str(ROOT / "data2"))
LOG.clear()
proc = subprocess.Popen([sys.executable, str(DRIVER), json.dumps(OPTIONS)], env=env, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
limit = time.monotonic() + 60
while time.monotonic() < limit and len([1 for h, *_ in LOG if h == "www.univ-valmont.example"]) < 12:
    time.sleep(0.05)
proc.send_signal(signal.SIGKILL)
proc.wait()
before = list(LOG)
LOG.clear()
res = subprocess.run([sys.executable, str(DRIVER), json.dumps(OPTIONS)], env=env, capture_output=True, text=True, timeout=300)
after = list(LOG)
result = json.loads(next((line[7:] for line in res.stdout.splitlines() if line.startswith("RESULT ")), "{}") or "{}")
steady = ("www.univ-valmont.example", "blog.labo.example", "www.ailleurs.example", "citoyens.univ-valmont.example")
again = [(h, p) for h, p, *_ in after if h in steady and (h, p) in {(h2, p2) for h2, p2, *_ in before}]
check("killed run: some pages were read before the kill", len([1 for h, *_ in before if h in steady]) >= 12)
check("resume: what was read before the kill is not asked again (at most the page in flight)", len(again) <= 1, again)
check("resume: the same candidates as an uninterrupted run", set(result.get("items", [])) == set(expected),
      (res.returncode, res.stderr[-2000:], sorted(set(result.get("items", [])) ^ set(expected))))
check("memory: under 250 MB with a 50,000-address sitemap and a 3 MB page of 20,000 links",
      0 < result.get("mb", 0) < 250, result.get("mb"))

SERVER.shutdown()
# links whose address is not a host name (seen on real sites): « https://https://… », a person's name in href
check("addresses whose host is not a host name are never requested",
      [crawl.normalise(u) for u in ("https://https://www.uzh.ch/x", "https://Dr. Urs Müller | ZHAW/", "http://10.0.0.1/")]
      == [None, None, None] and crawl.normalise("https://www.zürich.ch/a") == "https://www.xn--zrich-kva.ch/a")

print(f"\n{'ALL OK' if not KO else f'{len(KO)} FAILED'}")
sys.exit(1 if KO else 0)
