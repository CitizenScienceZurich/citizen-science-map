#!/usr/bin/env python3
"""Lane hebdomadaire « registries » : registres et dépôts ouverts, et rebond de citations.

  opendataswiss : CKAN opendata.swiss (jeux de données participatifs proches de l'institution)
  envidat       : CKAN EnviDat (données environnementales suisses)
  osf           : Open Science Framework (projets et préprints)
  zooniverse    : registre Zooniverse (projets de crowdsourcing)
  snowball2     : références et citations des publications récentes du corpus (OpenAlex), bornées au périmètre

Appelé par `run_registries()` de harvest_allsources_cs.py, qui parcourt `LANES`. Ce module ne se lance pas seul.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
from harvest import common  # noqa: E402
import scp_perimetre as perimetre  # noqa: E402
from instance import runtime as rt  # noqa: E402

from harvest_allsources_cs import (  # noqa: E402
    MATCHER, MAILTO, OPENALEX, ROR_FILTER, STRONG_NORM, _norm_doi,
)

# Périmètre du rebond de citations : les organisations du garde-fou (scp_perimetre.ROR_PERIMETRE).
PERIM_ROR = {f"https://ror.org/{r}" for r in perimetre.ROR_PERIMETRE}
SELECT = ("id,doi,display_name,abstract_inverted_index,authorships,"
          "publication_date,primary_location")


def invert(inv):
    """Résumé d'OpenAlex (index inversé) → texte."""
    if not inv:
        return ""
    pos = []
    for w, idxs in inv.items():
        pos += [(i, w) for i in idxs]
    return " ".join(w for _, w in sorted(pos))


def strong_match(title: str, abstract: str) -> bool:
    norms = {common.norm(m) for m in MATCHER.match(title, abstract)}
    return bool(norms & STRONG_NORM)


def in_perimeter(work: dict) -> bool:
    for a in work.get("authorships") or []:
        for i in a.get("institutions") or []:
            if (i.get("ror") or "") in PERIM_ROR:
                return True
    return False


def oa_to_item(w: dict, source: str) -> dict | None:
    title = w.get("display_name") or ""
    doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
    url = w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or w.get("id")
    authors = [a.get("author", {}).get("display_name", "")
               for a in (w.get("authorships") or [])][:12]
    abstract = invert(w.get("abstract_inverted_index"))
    it = common.build_item(
        MATCHER, type="publication", source=source, source_type="api",
        title=title, url=url or "", doi=doi, date_raw=w.get("publication_date"),
        authors=[a for a in authors if a], snippet=abstract[:400],
        text_for_match=f"{title} {abstract}")
    if it:
        # affiliations de la notice : preuve de rattachement lue par scp_perimetre, sans requête de plus
        it["affiliation_ror"] = sorted({str(i.get("ror") or "").rsplit("/", 1)[-1]
                                        for a in (w.get("authorships") or []) for i in (a.get("institutions") or [])
                                        if isinstance(i, dict) and i.get("ror")})
    return it


def near_perimeter(*texts: str) -> bool:
    return rt.INST.matcher.near(" ; ".join(t for t in texts if t))


def _langue(v) -> str:
    """Texte d'un champ multilingue (dict) dans la première langue disponible de l'institution, sinon en anglais."""
    if not isinstance(v, dict):
        return str(v or "")
    return next((v[x] for x in (*rt.LANGS, "en", *v) if v.get(x)), "")


# --------------------------------------------------------------------------- #
def lane_opendataswiss():
    items = []
    for q in [f'"{t}"' for t in rt.medium(12)]:
        start = 0
        while start < 300:
            data = common.http_get_json(
                rt.endpoint("registries", "opendataswiss"),
                params={"q": q, "rows": 100, "start": start}, timeout=30)
            res = (data or {}).get("result", {})
            rows = res.get("results", [])
            if not rows:
                break
            for p in rows:
                title, notes = _langue(p.get("title")), _langue(p.get("notes"))
                org = _langue((p.get("organization") or {}).get("title"))
                if not near_perimeter(title, notes, org):
                    continue
                it = common.build_item(
                    MATCHER, type="dataset", source="opendata.swiss",
                    source_type="repository", title=title,
                    url=f"{rt.endpoint('registries', 'opendataswiss_page') % rt.LANGS[0]}{p.get('name')}",
                    date_raw=p.get("metadata_modified"), snippet=notes[:400],
                    text_for_match=f"{title} {notes} {org}")
                if it:
                    it["snippet"] = f"[{org}] " + (it.get("snippet") or "")
                    items.append(it)
            start += 100
        time.sleep(0.3)
    print(f"  [opendataswiss] → {len(items)}", flush=True)
    return items


def lane_envidat():
    items = []
    for q in rt.medium(10):
        data = common.http_get_json(
            rt.endpoint("registries", "envidat"),
            params={"q": f'"{q}"', "rows": 100}, timeout=30)
        for p in ((data or {}).get("result", {}) or {}).get("results", []):
            title = p.get("title") or ""
            notes = p.get("notes") or ""
            authors = p.get("author") or ""
            if not near_perimeter(title, notes, str(authors)):
                continue
            it = common.build_item(
                MATCHER, type="dataset", source="EnviDat",
                source_type="repository", title=title,
                url=rt.endpoint("registries", "envidat_page") + str(p.get("name")),
                date_raw=p.get("metadata_modified"), snippet=notes[:400],
                text_for_match=f"{title} {notes}")
            if it:
                items.append(it)
        time.sleep(0.3)
    print(f"  [envidat] → {len(items)}", flush=True)
    return items


def lane_osf():
    items = []
    seen = set()
    queries = rt.medium(10)               # le lieu est vérifié localement par near_perimeter
    for kind in ("nodes", "preprints", "registrations"):
        for q in queries:
            data = common.http_get_json(
                f"{rt.endpoint('registries', 'osf')}{kind}/",
                params={"filter[title]": q, "page[size]": 100}, timeout=30)
            # le filtre titre OSF est un AND de tokens ; on re-filtre périmètre+phrase localement
            for n in (data or {}).get("data", []):
                a = n.get("attributes", {})
                title = a.get("title") or ""
                desc = a.get("description") or ""
                nid = n.get("id")
                if nid in seen or not near_perimeter(title, desc):
                    continue
                seen.add(nid)
                it = common.build_item(
                    MATCHER, type="project" if kind != "preprints" else "preprint",
                    source="OSF", source_type="repository", title=title,
                    url=f"{rt.endpoint('registries', 'osf_page')}{nid}/",
                    date_raw=a.get("date_created"), snippet=desc[:400],
                    text_for_match=f"{title} {desc}")
                if it:
                    items.append(it)
            time.sleep(0.3)
    print(f"  [osf] → {len(items)}", flush=True)
    return items


def lane_zooniverse():
    items = []
    for q in list(dict.fromkeys(rt.INST.data.get("recognition", {}).get("context_terms", []) + rt.names(1)))[:10]:
        data = common.http_get_json(
            rt.endpoint("registries", "zooniverse"),
            params={"search": q, "page_size": 50},
            headers={"Accept": "application/vnd.api+json; version=1"}, timeout=30)
        for p in (data or {}).get("projects", []):
            title = p.get("display_name") or ""
            desc = f"{p.get('description') or ''} {p.get('introduction') or ''}"
            if not near_perimeter(title, desc):
                continue
            it = common.build_item(
                MATCHER, type="project", source="Zooniverse",
                source_type="repository", title=title,
                url=rt.endpoint("registries", "zooniverse_page") + str(p.get("slug")),
                snippet=(p.get("description") or "")[:400],
                text_for_match=f"{title} {desc}")
            if it:
                items.append(it)
        time.sleep(0.3)
    print(f"  [zooniverse] → {len(items)}", flush=True)
    return items


def lane_snowball2():
    corpus = json.loads((DATA / "cs_corpus_publications.json").read_text("utf-8"))["publications"]
    new = [p for p in corpus if "(toutes-sources)" in (p.get("source") or "")
           or "Semantic Scholar" in (p.get("source") or "")
           or "référence" in (p.get("source") or "") or "citation" in (p.get("source") or "")]
    dois = sorted({_norm_doi(p.get("doi")) for p in new if p.get("doi")})
    print(f"  [snowball2] {len(dois)} DOIs des nouvelles publications", flush=True)
    work_ids, ref_ids = [], set()
    for i in range(0, len(dois), 50):
        data = common.http_get_json(
            OPENALEX,
            params={"filter": "doi:" + "|".join(dois[i:i + 50]),
                    "per-page": 50, "select": "id,referenced_works", "mailto": MAILTO},
            timeout=40)
        for w in (data or {}).get("results", []):
            wid = (w.get("id") or "").rsplit("/", 1)[-1]
            if wid:
                work_ids.append(wid)
            ref_ids.update((r or "").rsplit("/", 1)[-1] for r in w.get("referenced_works") or [])
        time.sleep(0.12)
    ref_ids.discard("")
    items = []
    refs = sorted(ref_ids)
    for i in range(0, len(refs), 90):
        data = common.http_get_json(
            OPENALEX,
            params={"filter": "ids.openalex:" + "|".join(refs[i:i + 90]),
                    "per-page": 100, "select": SELECT, "mailto": MAILTO}, timeout=40)
        for w in (data or {}).get("results", []):
            if in_perimeter(w) and strong_match(w.get("display_name") or "",
                                                invert(w.get("abstract_inverted_index"))):
                it = oa_to_item(w, "OpenAlex (référence n2)")
                if it:
                    items.append(it)
        time.sleep(0.12)
    for wid in work_ids if ROR_FILTER else []:
        data = common.http_get_json(
            OPENALEX,
            params={"filter": f"cites:{wid},{ROR_FILTER}",
                    "per-page": 100, "select": SELECT, "mailto": MAILTO}, timeout=40)
        for w in (data or {}).get("results", []):
            if strong_match(w.get("display_name") or "",
                            invert(w.get("abstract_inverted_index"))):
                it = oa_to_item(w, "OpenAlex (citation n2)")
                if it:
                    items.append(it)
        time.sleep(0.12)
    print(f"  [snowball2] → {len(items)}", flush=True)
    return items


LANES = {"opendataswiss": lane_opendataswiss, "envidat": lane_envidat,
         "osf": lane_osf, "zooniverse": lane_zooniverse, "snowball2": lane_snowball2}
# libellés `source` des items de chaque sous-source : quand elle est en échec, la boucle des lanes garde ses items
# précédents (voir common.SOUS_SOURCES_EN_ECHEC)
LIBELLES = {"opendataswiss": ["opendata.swiss"], "envidat": ["EnviDat"], "osf": ["OSF"], "zooniverse": ["Zooniverse"],
            "snowball2": ["OpenAlex (référence n2)", "OpenAlex (citation n2)"]}
