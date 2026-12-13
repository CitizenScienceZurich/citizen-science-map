#!/usr/bin/env python3
"""Registres de sciences citoyennes : tout ce qu'ils contiennent est participatif par construction ; le seul filtre est le
PÉRIMÈTRE.

  * `schweizforscht`    — Schweiz forscht, le registre suisse
  * `citizenscience_eu` — EU-Citizen.Science, la plateforme européenne (ECSA)

Les items sortent en `type="project"`, jamais intégrés automatiquement : la passe « lance » les instruit.
Essai :  python3 harvest_registres_scp.py schweizforscht
"""
from __future__ import annotations

import html as _html
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from harvest import common  # noqa: E402

from instance import runtime as rt  # noqa: E402


def _texte(html: str) -> str:
    """Texte visible d'une page : sans scripts ni balises, ENTITÉS DÉSÉCHAPPÉES.
    Sans `unescape`, les titres sortaient en « Les locations de courte dur&eacute;e »
    et se retrouvaient tels quels sur les fiches."""
    html = re.sub(r"(?is)<(script|style|nav|footer)[^>]*>.*?</\1>", " ", html)
    return _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))).strip()


def _dans_perimetre(txt: str) -> bool:
    """Ces registres sont nationaux ou européens : une organisation de l'institution, ou son lieu, doit être nommée (noms
    des institutions voisines retirés d'abord)."""
    return rt.INST.matcher.near(txt)


# --------------------------------------------------------------------------- #
# Schweiz forscht (Science et Cité)
# --------------------------------------------------------------------------- #

SF_BASE = rt.endpoint("schweizforscht")
SF_LISTE = SF_BASE + "/projekte"


def _sf_liens(max_pages: int = 12) -> list[str]:
    vus: list[str] = []
    connu: set[str] = set()
    for i in range(max_pages):
        url = SF_LISTE if i == 0 else f"{SF_LISTE}?start={i * 24}"
        html = common.http_get(url, timeout=30, throttle=0.3) or ""
        liens = set(re.findall(r'href="(/projekte/\d+-[^"#?]+)"', html))
        neuf = liens - connu
        if not neuf:
            break
        connu |= liens
        vus += sorted(neuf)
    return vus


# Filtre « Ort » de schweizforscht.ch, répété sur CHAQUE fiche : « Ort Aargau Alle … Weltweit ». Sans ce retrait, le
# lieu de l'institution y serait lu partout (101 fiches sur 108 au premier essai). Une suite d'au moins
# quatre noms de régions est retirée ; le lieu propre au projet (« Ort: … » dans sa fiche) reste lu.
_REGIONS = "|".join(re.escape(r) for r in sorted(rt.endpoint("schweizforscht", "regions"), key=len, reverse=True))
_RX_FILTRE_REGIONS = re.compile(r"\bOrt\s+(?:(?:" + _REGIONS + r")\s+){3,}(?:" + _REGIONS + r")\b")


def run_schweizforscht(keywords=None, matcher=None, sources_cfg=None, max_fiches: int = 200):
    """Projets du registre suisse dont la fiche mentionne le périmètre."""
    matcher = matcher or common.KeywordMatcher([])
    items, liens = [], _sf_liens()
    print(f"  [schweizforscht] {len(liens)} projets listés", flush=True)
    for slug in liens[:max_fiches]:
        url = SF_BASE + slug
        html = common.http_get(url, timeout=30, throttle=0.25)
        if not html:
            continue
        txt = _RX_FILTRE_REGIONS.sub(" ", _texte(html))
        if not _dans_perimetre(txt):
            continue
        m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
        titre = _texte(m.group(1)) if m else slug.rsplit("/", 1)[-1].replace("-", " ")
        corps = txt[:6000]
        it = common.build_item(
            matcher, type="project", source="Schweiz forscht", source_type="registry",
            title=titre[:300], url=url, snippet=corps,
            extra_inst=common.detect_institutions(corps),
            text_for_match=f"{titre} {corps}")
        if it:
            it["abstract"] = corps
            items.append(it)
    print(f"  [schweizforscht] → {len(items)} projets du périmètre", flush=True)
    return items


# --------------------------------------------------------------------------- #
# EU-Citizen.Science (ECSA)
# --------------------------------------------------------------------------- #

EU_BASE = rt.endpoint("citizenscience_eu")


def _eu_ids(max_pages: int = 30) -> list[str]:
    ids: list[str] = []
    connu: set[str] = set()
    for p in range(1, max_pages + 1):
        url = f"{EU_BASE}/projects" + ("" if p == 1 else f"?page={p}")
        html = common.http_get(url, timeout=30, throttle=0.3) or ""
        trouves = set(re.findall(r'href="/project/(\d+)"', html))
        neuf = trouves - connu
        if not neuf:
            break
        connu |= trouves
        ids += sorted(neuf)
    return ids


def run_citizenscience_eu(keywords=None, matcher=None, sources_cfg=None, max_fiches: int = 600):
    """Projets de la plateforme européenne dont la fiche mentionne le périmètre."""
    matcher = matcher or common.KeywordMatcher([])
    items, ids = [], _eu_ids()
    print(f"  [citizenscience_eu] {len(ids)} projets listés", flush=True)
    for pid in ids[:max_fiches]:
        url = f"{EU_BASE}/project/{pid}"
        html = common.http_get(url, timeout=30, throttle=0.2)
        if not html:
            continue
        txt = _texte(html)
        if not _dans_perimetre(txt):
            continue
        m = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
        titre = (_texte(m.group(1)) if m else f"Projet {pid}")
        titre = re.sub(r"^\s*European Citizen Science Platform\s*::\s*", "", titre)
        corps = txt[:6000]
        it = common.build_item(
            matcher, type="project", source="EU-Citizen.Science", source_type="registry",
            title=titre[:300], url=url, snippet=corps,
            extra_inst=common.detect_institutions(corps),
            text_for_match=f"{titre} {corps}")
        if it:
            it["abstract"] = corps
            items.append(it)
    print(f"  [citizenscience_eu] → {len(items)} projets du périmètre", flush=True)
    return items


LANES = {
    "schweizforscht": run_schweizforscht,
    "citizenscience_eu": run_citizenscience_eu,
}


if __name__ == "__main__":
    quoi = sys.argv[1] if len(sys.argv) > 1 else "schweizforscht"
    t0 = time.time()
    got = LANES[quoi]()
    print(f"\n{quoi} : {len(got)} items en {time.time() - t0:.0f}s")
    for g in got[:15]:
        print(" -", g["title"][:95], "|", g["url"])
