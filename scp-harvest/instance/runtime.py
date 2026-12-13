"""What the harvest asks about the institution being run (chosen by SCP_INSTANCE): one place, read once.

    from instance import runtime as rt
    rt.INST.matcher.in_text(...)      rt.rors()      rt.names()      rt.endpoint("zenodo")      rt.medium()
"""
from __future__ import annotations

import re
from itertools import zip_longest

from . import config
from .text import norm, variants

INST = config.load()
CATALOGUE = {s["id"]: s for s in config.catalogue()}
LANGS = INST.meta["content_languages"]
# one-word compounds distinctive enough for a search on their own; other single words bring too much noise
_COMPOUND = re.compile(r"wissenschaft|forsch|beteiligung|reallabor")
# short searches: the terms that bring most; the long list goes only to services that accept many requests
_PRODUCTIVE = re.compile(r"participat|partizipa|citizen|citoyen|burger|buerger|mitmach|laienforsch|reallabor|patient|crowdsourc|"
                         r"photovoice|science shop|boutique des sciences|co production of knowledge|knowledge co production|"
                         r"community advisory|lay expertise|deliberative democracy|democratie deliberative|"
                         r"living knowledge|volunteered geographic")


def active_sources() -> list[dict]:
    off = set(INST.data.get("sources", {}).get("disabled", []))
    return [s for s in CATALOGUE.values()
            if s["id"] not in off and (not s.get("languages") or set(s["languages"]) & set(LANGS))]


def endpoint(source: str, key: str = "url") -> str:
    return CATALOGUE[source][key]


def scoped() -> set[str]:
    """Sources whose request is itself limited to the institution's organisations."""
    return {s["id"] for s in CATALOGUE.values() if s.get("scoped")}


# ------------------------------------------------------------------------------------------- organisations

def rors() -> list[str]:
    return [f"https://ror.org/{o.ror}" for o in INST.organisations if o.ror]


def names(per_organisation: int | None = None) -> list[str]:
    """Full names, in order of importance."""
    return list(dict.fromkeys(n for o in INST.organisations for n in o.names[:per_organisation]))


def chunks(values: list, n: int) -> list[list]:
    return [values[i:i + n] for i in range(0, len(values), n)]


def ids_in(text: str) -> list[str]:
    return [o.id for o in INST.matcher.in_text(text)]


def place_slugs() -> list[str]:
    """Names and places as they are written in web addresses."""
    terms = names() + INST.data.get("recognition", {}).get("context_terms", [])
    return sorted({v.replace(" ", "-") for t in terms for v in variants(t) if len(v) > 2})


# ------------------------------------------------------------------------------------------- searches

def by_language(*lists: str) -> dict[str, list[str]]:
    """Phrases that can be sent as searches, for each language of the institution."""
    out = {}
    for lang in LANGS:
        out[lang] = [t for t in INST.vocabulary(*lists, languages=[lang])
                     if len(t) >= 9 and (" " in t or "-" in t or (lang == "de" and _COMPOUND.search(norm(t))))]
    return out


def interleave(groups: dict[str, list[str]]) -> list[str]:
    """One phrase of each language in turn, so that a shortened list keeps every language."""
    out = [t for row in zip_longest(*groups.values()) for t in row if t]
    first = {}
    for t in out:
        first.setdefault(norm(t), t)
    return list(first.values())


def lead() -> dict[str, list[str]]:
    """The phrases sent first, for each language: the institution's own, then the shared ones."""
    return {lang: INST.vocabulary("search", languages=[lang]) for lang in LANGS}


def _needed(phrases: list[str], inflections: bool) -> list[str]:
    """Without the phrases a shorter one of the list already finds (« biodiversity citizen science » contains « citizen
    science »), and, unless `inflections`, without the other forms and spellings of a word already there."""
    out, kept = [], []
    for p in sorted(phrases, key=lambda x: len(norm(x))) if inflections else phrases:
        n = norm(p)
        forms = variants(p)
        if any(f" {k} " in f" {f} " for f in forms for k in kept):
            continue
        if not inflections and any(f.startswith(k) for f in forms for k in kept):
            continue
        out.append(p)
        kept += sorted({n, *forms})
    order = {p: i for i, p in enumerate(phrases)}
    return sorted(out, key=order.get)


def large() -> list[str]:
    """Every core phrase, the lead phrases first."""
    core = by_language("core")
    return _needed(interleave({k: lead()[k] + core[k] for k in LANGS}), inflections=True)


def medium(limit: int = 48) -> list[str]:
    """The lead phrases, then the most productive core phrases; each language in turn."""
    core = by_language("core")
    return _needed(interleave({k: lead()[k] + [t for t in core[k] if _PRODUCTIVE.search(norm(t))] for k in LANGS}),
                   inflections=False)[:limit]


def quoted(terms: list[str], prefix: str = "") -> str:
    return "(" + " OR ".join(f'{prefix}"{t}"' for t in terms) + ")"
