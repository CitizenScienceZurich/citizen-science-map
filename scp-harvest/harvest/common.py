"""Briques communes du moissonneur — bibliothèque standard seulement.

Requêtes HTTP, normalisation de texte, recherche des termes du lexique, institutions nommées (celles de la configuration
de l'instance), dates, identifiants stables pour la dédup.

Un « item » (dict) produit par une source :
  id, type (publication, preprint, news, video…), title, url, date ("YYYY-MM-DD", "YYYY" ou ""), year, source, source_type,
  lang, authors, snippet (320 caractères au plus), doi, institutions (identifiants d'organisations), keywords (termes
  trouvés), image.
"""

from __future__ import annotations

import gzip
import hashlib
import html as _html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

from instance import runtime as rt
from instance.paths import DATA



# Adresse de contact annoncée aux API et dans le User-Agent : celle de l'instance (instance.toml).
CONTACT = rt.INST.meta["contact_email"]
USER_AGENT = rt.INST.user_agent

# --------------------------------------------------------------------------- #
# Normalisation de texte
# --------------------------------------------------------------------------- #

_WS = re.compile(r"\s+")
_NONALNUM = re.compile(r"[^a-z0-9]+")


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


def norm(s: str | None) -> str:
    """Minuscule, sans accents, ponctuation → espace, espaces compressés."""
    if not s:
        return ""
    s = strip_accents(s).lower()
    s = _NONALNUM.sub(" ", s)
    return _WS.sub(" ", s).strip()


def clean_html(s: str | None, limit: int = 320) -> str:
    """Retire les balises HTML, déséchappe les entités, tronque proprement."""
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    s = _WS.sub(" ", s).strip()
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return s


# --------------------------------------------------------------------------- #
# Matching des mots-clés (compilé une fois)
# --------------------------------------------------------------------------- #

class KeywordMatcher:
    """Cherche un grand lexique avec UNE regex alternée (texte normalisé, frontières de mots, « s » final facultatif,
    la plus longue forme l'emporte)."""

    def __init__(self, keywords: list[str]):
        self.keywords = keywords
        self._canon: dict[str, str] = {}     # forme normalisée → libellé canonique
        for kw in keywords:
            if norm(kw):
                self._canon.setdefault(norm(kw), kw)
        norms = sorted(self._canon, key=len, reverse=True)
        self._re = re.compile(
            r"(?<![a-z0-9])(" + "|".join(re.escape(n) for n in norms) + r")s?(?![a-z0-9])"
        ) if norms else None

    def match(self, *texts: str | None) -> list[str]:
        """Retourne les libellés canoniques des mots-clés présents (uniques, dans l'ordre)."""
        raw = " ".join(t for t in texts if t)
        if not raw:
            return []
        seen, out = set(), []
        blob = norm(raw)
        if self._re and blob:
            for m in self._re.finditer(blob):
                kw = self._canon.get(m.group(1))
                if kw and kw not in seen:
                    seen.add(kw)
                    out.append(kw)
        return out


# --------------------------------------------------------------------------- #
# Détection d'institution
# --------------------------------------------------------------------------- #

def detect_institutions(*texts: str | None) -> list[str]:
    """Identifiants des organisations de l'instance nommées dans les textes."""
    return rt.ids_in(" ; ".join(t for t in texts if t))


# Un compte (« @nom.exemple.org ») ou une adresse web ne prouve pas que le CONTENU parle de l'organisation.
_HANDLE_URL_RE = re.compile(r"https?://\S+|www\.\S+|@[\w.\-]+", re.I)


def detect_institutions_content(*texts: str | None) -> list[str]:
    cleaned = [_HANDLE_URL_RE.sub(" ", t) for t in texts if t]
    return detect_institutions(*cleaned)


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def parse_date(raw: str | None) -> tuple[str, int | None]:
    """Renvoie ("YYYY-MM-DD"|"YYYY"|"", year|None) depuis des formats variés.

    Gère : ISO 8601, RFC 822 (RSS pubDate), GDELT (YYYYMMDDTHHMMSSZ), année seule.
    """
    if not raw:
        return "", None
    raw = raw.strip()

    # GDELT seendate : 20260115T120000Z
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T\d{6}Z?", raw)
    if m:
        y, mo, d = m.groups()
        return f"{y}-{mo}-{d}", int(y)

    # ISO 8601 (avec ou sans heure)
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        y, mo, d = m.groups()
        return f"{y}-{mo}-{d}", int(y)

    # RFC 822 : "Wed, 15 Jan 2026 12:00:00 +0000"
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})", raw)
    if m:
        d, mon, y = m.groups()
        mo = _MONTHS.get(mon.lower()[:3])
        if mo:
            return f"{y}-{mo:02d}-{int(d):02d}", int(y)

    # Année seule (ou début de chaîne)
    m = re.match(r"(\d{4})\b", raw)
    if m:
        y = int(m.group(1))
        if 1900 <= y <= 2100:
            return str(y), y

    return "", None


# --------------------------------------------------------------------------- #
# HTTP (urllib, robuste, sans dépendance)
# --------------------------------------------------------------------------- #

# Requêtes restées sans réponse exploitable : serveur en erreur (5xx), quota épuisé (429), délai dépassé, connexion
# impossible, réponse JSON vide ou illisible — pas les autres 4xx (404…), qui sont des réponses. Une lane qui capte
# les échecs de ses sous-sources compare ce compteur avant et après chacune : une panne réseau ne lève pas
# d'exception (http_get rend None), elle doit pourtant compter comme un échec.
PANNES_HTTP = 0
# Sous-sources en échec du dernier passage d'une lane : {clé de la lane : libellés `source` de leurs items}. La
# boucle des lanes (harvest_allsources_cs.py) le lit après chaque lane : avec --merge, elle garde les items
# précédents de ces sous-sources et compte la lane en échec.
SOUS_SOURCES_EN_ECHEC: dict = {}


def signaler_sous_sources_en_echec(lane: str, libelles) -> None:
    libelles = sorted({str(x) for x in libelles if x})
    if libelles:
        SOUS_SOURCES_EN_ECHEC[lane] = libelles


def _uri(url: str) -> str:
    """Adresse internationale → URI : les caractères non ASCII (« Österreichische-… ») sont encodés en %XX, sinon
    urllib lève UnicodeEncodeError. Les %XX déjà présents et les séparateurs restent tels quels."""
    if url.isascii():
        return url
    p = urllib.parse.urlsplit(url)
    hote = p.hostname.encode("idna").decode("ascii") if p.hostname and not p.hostname.isascii() else (p.hostname or "")
    netloc = p.netloc if (p.hostname or "").isascii() else p.netloc.replace(p.hostname, hote)
    garder = "/%:@!$&'()*+,;=~-._"
    return urllib.parse.urlunsplit((p.scheme, netloc, urllib.parse.quote(p.path, safe=garder),
                                    urllib.parse.quote(p.query, safe=garder + "?"), urllib.parse.quote(p.fragment, safe=garder)))


def http_get(url: str, params: dict | None = None, headers: dict | None = None,
             retries: int = 3, timeout: int = 30, throttle: float = 0.0) -> str | None:
    """GET → texte décodé, ou None. Retry backoff sur 5xx/timeout. Gère gzip."""
    if params:
        # « mailto » vide (aucun contact réglé, cf. CONTACT) : le paramètre n'est pas envoyé du tout.
        paires = params.items() if isinstance(params, dict) else params
        params = [(k, v) for k, v in paires if not (k == "mailto" and not v)]
    if params:
        sep = "&" if "?" in url else "?"
        url = url + sep + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    url = _uri(url)
    hdrs = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"}
    if headers:
        hdrs.update(headers)

    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip":
                    data = gzip.decompress(data)
                elif enc == "deflate":
                    try:
                        data = zlib.decompress(data)
                    except zlib.error:
                        data = zlib.decompress(data, -zlib.MAX_WBITS)
                charset = resp.headers.get_content_charset() or "utf-8"
                if throttle:
                    time.sleep(throttle)
                return data.decode(charset, errors="replace")
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 429:                       # rate limit (GDELT, OpenAlex…)
                ra = exc.headers.get("Retry-After")
                wait = float(ra) if (ra and str(ra).isdigit()) else 6.0 * (attempt + 1)
                time.sleep(min(wait, 30))
                continue
            if 500 <= exc.code < 600:                 # erreur serveur → retry
                time.sleep(0.6 * (2 ** attempt))
                continue
            break                                     # autre 4xx → inutile de réessayer
        except Exception as exc:  # noqa: BLE001 — timeout/connexion : retry
            last = exc
            time.sleep(0.6 * (2 ** attempt))
    print(f"  [http] abandon {url[:90]} : {last!r}")
    global PANNES_HTTP
    if not (isinstance(last, urllib.error.HTTPError) and 400 <= last.code < 500 and last.code != 429):
        PANNES_HTTP += 1
    return None


def http_get_json(url: str, params: dict | None = None, headers: dict | None = None,
                  **kw) -> dict | list | None:
    h = {"Accept": "application/json"}
    if headers:
        h.update(headers)
    global PANNES_HTTP
    txt = http_get(url, params=params, headers=h, **kw)
    if txt is None:                       # déjà compté par http_get s'il s'agit d'une panne
        return None
    try:
        if txt.strip():
            return json.loads(txt)
    except ValueError:
        pass
    PANNES_HTTP += 1                      # réponse vide ou qui n'est pas du JSON (page d'erreur, maintenance…)
    return None


def http_post_json(url: str, payload: dict, headers: dict | None = None,
                   retries: int = 3, timeout: int = 30, throttle: float = 0.0):
    """POST JSON → réponse JSON (ou None). Pour les API en POST (ex. SNSF)."""
    data = json.dumps(payload).encode("utf-8")
    hdrs = {"User-Agent": USER_AGENT, "Content-Type": "application/json",
            "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                enc = (resp.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip":
                    body = gzip.decompress(body)
                if throttle:
                    time.sleep(throttle)
                return json.loads(body.decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 429 or 500 <= exc.code < 600:
                time.sleep(0.8 * (2 ** attempt)); continue
            break
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.6 * (2 ** attempt))
    print(f"  [http] POST abandon {url[:80]} : {last!r}")
    return None


# --------------------------------------------------------------------------- #
# Identité & dédup
# --------------------------------------------------------------------------- #

def canonical_url(url: str | None) -> str:
    """Retire les paramètres de tracking et le fragment pour comparer les URLs."""
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return url.strip()
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query)
         if not k.lower().startswith(("utm_", "fbclid", "gclid"))]
    netloc = p.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = p.path.rstrip("/")
    return urllib.parse.urlunsplit((p.scheme or "https", netloc, path,
                                    urllib.parse.urlencode(q), ""))


def make_id(url: str | None, doi: str | None = None, title: str | None = None) -> str:
    key = (doi and f"doi:{doi.lower()}") or canonical_url(url) or norm(title)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def dedup_key(item: dict) -> str:
    """Clé de regroupement : DOI > URL canonique > (titre normalisé)."""
    if item.get("doi"):
        return "doi:" + item["doi"].lower()
    cu = canonical_url(item.get("url"))
    if cu:
        return "url:" + cu
    return "title:" + norm(item.get("title"))[:120]


# --------------------------------------------------------------------------- #
# Fabrique d'item (termes trouvés, organisations)
# --------------------------------------------------------------------------- #

def build_item(matcher: KeywordMatcher, *, type: str, source: str,
               source_type: str, title: str, url: str,
               date_raw: str | None = None, snippet: str = "",
               authors: list[str] | None = None, doi: str | None = None,
               lang: str = "", image: str | None = None,
               extra_inst: list[str] | None = None,
               force_keywords: list[str] | None = None,
               text_for_match: str | None = None) -> dict | None:
    """Construit un item normalisé. Retourne None si rien d'exploitable."""
    title = (title or "").strip()
    if not title or not url:
        return None

    date, year = parse_date(date_raw)
    haystack = text_for_match if text_for_match is not None else f"{title} {snippet}"
    keywords = force_keywords if force_keywords is not None else matcher.match(haystack)

    # Nommée dans le contenu, puis déduite du nom de la source ou déclarée par la lane (extra_inst).
    content_insts = detect_institutions_content(title, snippet, *(authors or []))
    channel_insts = detect_institutions(source) + list(extra_inst or [])
    insts = list(content_insts)
    for i in channel_insts:
        if i not in insts:
            insts.append(i)

    item = {
        "id": make_id(url, doi, title),
        "type": type,
        "title": title,
        "url": url.strip(),
        "date": date,
        "year": year,
        "source": source,
        "source_type": source_type,
        "lang": (lang or "").lower()[:2],
        "authors": authors or [],
        "snippet": clean_html(snippet),
        "doi": (doi or None),
        "institutions": insts,
        "keywords": keywords,
        "image": image,
    }
    return item


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
