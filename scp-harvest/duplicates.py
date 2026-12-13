"""Duplicates: when are two candidates or cards the same thing?

Two kinds, treated differently:

  certain    the same page in another language, or another address of the same record. They share a key: the address
             without its language part (« /de/projekte/x/ » and « /en/projekte/x/ », « page.de.html », « /site/de.html », « ?lang=en »),
             the other language versions and the canonical address a crawled page announces itself (hreflang,
             rel=canonical), the DOI without its version suffix (« …/v2 »). The daily integration adds only one of
             them; the review file shows them as one row and applies the decision to all of them.
  possible   different addresses whose titles look alike: the same title, the same name before a dash or colon, the
             same acronym in brackets, or (projects and trainings) a close name. Only flagged in the review file, for
             people to decide: successive grants of one project, or a preprint and its article, are not errors.
"""
from __future__ import annotations

import difflib
import re
import urllib.parse

from appliquer_jugements import ndoi, nrm

SEQUENCE, JACCARD = 0.6, 0.4          # a « close name », as appliquer_jugements.proche
CLOSE_MIN = 12                        # … for names this long: « ZüriCats » and « Zürich lernt » are not close
LANGS = {"de", "en", "fr", "it", "rm", "es", "pt", "nl"}
_LANG_SEGMENT = re.compile(r"^([a-z]{2})(?:[-_][a-z]{2})?$")
_LANG_AFFIX = re.compile(r"^(?:([a-z]{2})[_-](?=.))?(.*?)(?:[._-]([a-z]{2}))?$")
_LANG_PARAMS = {"lang", "language", "locale", "hl", "sprache", "langue", "l"}
_EXTENSIONS = re.compile(r"\.(?:s?html?|php|aspx?|jsp)$")
_INDEX = {"index", "default", "home", "start"}
_DOI_VERSION = re.compile(r"(?:/|\.)v\d+$")
_SPLIT_HEAD = re.compile(r"\s+[–—-]\s+|:\s+")
_BRACKETS = re.compile(r"\(([^()]{3,40})\)")


def url_key(url: str | None) -> str:
    """The address without scheme, « www. », language part, extension, index page, tracking and fragment."""
    u = (url or "").strip()
    if not u:
        return ""
    parts = urllib.parse.urlsplit(u if "://" in u else "http://" + u)
    host = (parts.hostname or "").lower().removeprefix("www.")
    segments = [urllib.parse.unquote(s).lower() for s in parts.path.split("/") if s]
    out = []
    for i, s in enumerate(segments):
        m = _LANG_SEGMENT.match(s)
        if i < 2 and m and m.group(1) in LANGS:          # « /de/… », « /en-us/… », « /site/fr/… »
            continue
        out.append(s)
    if out:
        last = _EXTENSIONS.sub("", out[-1])
        m = _LANG_AFFIX.match(last)
        if m:                                            # « DE_projekt », « projekt_en », « projekt.de »
            pre, core, suf = m.group(1), m.group(2), m.group(3)
            if pre and pre in LANGS and core:
                last = core
            elif suf and suf in LANGS and core:
                last = core
            else:
                last = m.group(0)
        out[-1] = last
        if out[-1] in _INDEX or out[-1] in LANGS:        # « /index.html », a site whose pages are « /de.html » and « /en.html »
            out.pop()
    query = sorted((k.lower(), v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=False)
                   if k.lower() not in _LANG_PARAMS and not k.lower().startswith("utm_"))
    q = urllib.parse.urlencode(query)
    return host + "/" + "/".join(out) + (f"?{q}" if q else "")


def doi_key(doi: str | None) -> str:
    d = ndoi(doi).removeprefix("doi:").strip()
    return "doi:" + _DOI_VERSION.sub("", d) if d else ""


def keys(item: dict) -> set[str]:
    """Everything that identifies a candidate or a card: same key, same thing."""
    out = {url_key(item.get("url"))}
    for a in [*((item.get("crawl") or {}).get("alternates") or []), *(item.get("alternates") or [])]:
        out.add(url_key(a))
    if item.get("doi"):
        out.add(doi_key(item["doi"]))
    out.discard("")
    return out


class Index:
    """Keys of what is already there: `find(item)` tells whether a new item is one of them."""

    def __init__(self, items=()):
        self.seen: dict[str, object] = {}
        for it in items:
            self.add(it)

    def add(self, item: dict, ref=None) -> None:
        for k in keys(item):
            self.seen.setdefault(k, ref if ref is not None else item)

    def find(self, item: dict):
        return next((self.seen[k] for k in keys(item) if k in self.seen), None)


def groups(items: list[dict]) -> list[list[int]]:
    """Positions of `items` grouped by shared key (union of keys), in the order of their first member."""
    parent = list(range(len(items)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[str, int] = {}
    for i, it in enumerate(items):
        for k in keys(it):
            if k in owner:
                a, b = root(owner[k]), root(i)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            else:
                owner[k] = i
    out: dict[int, list[int]] = {}
    for i in range(len(items)):
        out.setdefault(root(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])


_GENERIC_HEADS = {"editorial", "introduction", "preface", "foreword", "vorwort", "einleitung", "avant propos",
                  "review", "book review", "rezension", "conference", "konferenz", "workshop", "webinar", "keynote",
                  "interview", "erratum", "correction", "author correction", "corrigendum", "supplementary material",
                  "dataset", "data", "poster", "abstract", "projects", "projekte", "projets", "news", "aktuell"}
_generic: set[str] | None = None


def _is_generic(name: str) -> bool:
    """A head that names a field or a genre, not a thing: « Citizen Science – … », « Editorial: … »."""
    global _generic
    if _generic is None:
        from instance import runtime as rt
        _generic = _GENERIC_HEADS | {nrm(t) for t in rt.INST.vocabulary("core", "core-soft", "strong", "medium")}
    return name in _generic


def _acronym(s: str) -> bool:
    """« (HMI4D) », « (CrowdWater II) », « (TGP*Repro) »: a short name, not a list of words in brackets."""
    words = s.split()
    return len(words) <= 2 and any(c.isupper() or c.isdigit() for w in words for c in w[1:])


def names(title: str | None) -> set[str]:
    """The ways a title names its thing: whole, the part before a dash or colon (unless it names a field or a genre),
    a short name in brackets."""
    t = (title or "").strip()
    out = {nrm(t)}
    head = nrm(_SPLIT_HEAD.split(t, maxsplit=1)[0])
    if not _is_generic(head):
        out.add(head)
    out.update(nrm(m) for m in _BRACKETS.findall(t) if _acronym(m))
    return {n for n in out if len(n.replace(" ", "")) >= 5}


class Similar:
    """Titles that may name the same thing (« possible » duplicates): `match(title)` gives the labels of the ones
    added before. `close`: also a close name, for projects and trainings, whose names are short and reworded from one
    source to the next (slower: compared one by one)."""

    def __init__(self):
        self.by_name: dict[str, list[str]] = {}
        self.titles: list[tuple[str, set[str], str]] = []       # (normalised title, its words, label)

    def add(self, title: str, label: str, close: bool = False) -> None:
        """`close`: a project or a training, compared by close name too."""
        for n in names(title):
            self.by_name.setdefault(n, []).append(label)
        a = nrm(title)
        if a and close:
            self.titles.append((a, set(a.split()), label))

    def match(self, title: str, close: bool = False) -> list[str]:
        hits = [lab for n in names(title) for lab in self.by_name.get(n, [])]
        a = nrm(title)
        if close and len(a) >= CLOSE_MIN:   # the thresholds of appliquer_jugements.proche, cheap bounds first
            ta = set(a.split())
            sm = difflib.SequenceMatcher(None, "", a)          # `a` indexed once, the others compared to it
            for b, tb, lab in self.titles:
                if len(b) < CLOSE_MIN:
                    continue
                if tb and len(ta & tb) / len(ta | tb) >= JACCARD:
                    hits.append(lab)
                    continue
                sm.set_seq1(b)
                if sm.real_quick_ratio() >= SEQUENCE and sm.quick_ratio() >= SEQUENCE and sm.ratio() >= SEQUENCE:
                    hits.append(lab)
        return list(dict.fromkeys(hits))
