#!/usr/bin/env python3
"""Complète l'année et les auteur·es manquants des publications du corpus, d'après leur DOI.

Une publication repêchée dans le réservoir des écartés (appliquer_jugements.py, section « repechages »)
entre sans année ni auteur·es : le réservoir n'en garde pas la trace. Sur le site, la fiche n'a alors ni
date ni personnes. Ce script retrouve ces deux champs — OpenAlex par lots de DOI, puis Crossref pour ce
qu'OpenAlex ne connaît pas — et ne touche à rien d'autre : un champ déjà rempli n'est jamais remplacé.

Usage (dans scp-harvest/) :
    python3 completer_metadonnees.py --dry     # ce qui serait complété
    python3 completer_metadonnees.py
Avant d'écrire, copie cs_corpus_publications.json dans backups/ (non suivi par git).
Bibliothèque standard, Python 3.9.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402

from harvest import common  # noqa: E402
from instance import runtime as rt  # noqa: E402

CORPUS = DATA / "cs_corpus_publications.json"
AN_MAX = datetime.date.today().year + 1


def norm_doi(d: str | None) -> str:
    return (d or "").lower().replace("https://doi.org/", "").replace("http://doi.org/", "").strip()


def via_openalex(dois: list[str]) -> dict:
    """{doi: (année | None, [auteur·es])} pour les DOI connus d'OpenAlex."""
    out = {}
    propres = [d for d in dois if d and not any(c in d for c in "|, ")]
    for i in range(0, len(propres), 40):
        data = common.http_get_json(
            rt.endpoint("openalex"),
            params={"filter": "doi:" + "|".join(propres[i:i + 40]), "per-page": 100, "mailto": common.CONTACT,
                    "select": "doi,publication_year,authorships"}, timeout=45)
        for w in (data or {}).get("results", []) if isinstance(data, dict) else []:
            noms = [(a.get("author") or {}).get("display_name") for a in (w.get("authorships") or [])]
            out[norm_doi(w.get("doi"))] = (w.get("publication_year"), [n for n in noms if n][:12])
        time.sleep(0.2)
    return out


def via_crossref(doi: str):
    """(année | None, [auteur·es]) d'après Crossref, ou (None, [])."""
    d = common.http_get_json(rt.endpoint("crossref_ppr") + "/" + urllib.parse.quote(doi),
                             params={"mailto": common.CONTACT}, timeout=25, throttle=0.3)
    m = (d or {}).get("message") or {} if isinstance(d, dict) else {}
    annee = None
    for cle in ("issued", "published-print", "published-online", "created"):
        parts = (m.get(cle) or {}).get("date-parts")
        if parts and parts[0] and parts[0][0]:
            annee = int(parts[0][0])
            break
    noms = [" ".join(x for x in (a.get("given"), a.get("family")) if x) for a in (m.get("author") or [])]
    return annee, [n for n in noms if n][:12]


def main() -> int:
    ap = argparse.ArgumentParser(description="Complète l'année et les auteur·es manquants des publications à DOI.")
    ap.add_argument("--dry", action="store_true", help="n'écrit rien")
    a = ap.parse_args()
    corpus = json.loads(CORPUS.read_text("utf-8"))
    cibles = [p for p in corpus["publications"] if p.get("doi") and (not p.get("year") or not p.get("authors"))]
    print(f"{len(cibles)} publication(s) à DOI sans année ou sans auteur·es")
    if not cibles:
        return 0
    connus = via_openalex([norm_doi(p["doi"]) for p in cibles])
    n_an = n_aut = 0
    for p in cibles:
        doi = norm_doi(p["doi"])
        annee, auteurs = connus.get(doi, (None, []))
        if (not p.get("year") and not annee) or (not p.get("authors") and not auteurs):
            an2, aut2 = via_crossref(doi)
            annee, auteurs = annee or an2, auteurs or aut2
        ajouts = []
        if not p.get("year") and isinstance(annee, int) and 1900 <= annee <= AN_MAX:
            p["year"] = annee
            n_an += 1
            ajouts.append(str(annee))
        if not p.get("authors") and auteurs:
            p["authors"] = auteurs
            n_aut += 1
            ajouts.append(f"{len(auteurs)} auteur·es")
        print(f"  {p.get('id')}  {' + '.join(ajouts) or 'rien trouvé':22}  {str(p.get('title') or '')[:70]}")
    print(f"années complétées : {n_an} ; listes d'auteur·es complétées : {n_aut}")
    if a.dry or not (n_an or n_aut):
        print("(rien n'a été écrit)")
        return 0
    (DATA / "backups").mkdir(exist_ok=True)
    shutil.copyfile(CORPUS, DATA / "backups" / f"{CORPUS.name}.avant-metadonnees-{datetime.date.today():%Y%m%d}")
    tmp = CORPUS.with_name(CORPUS.name + ".tmp")
    tmp.write_text(json.dumps(corpus, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, CORPUS)
    print(f"→ {CORPUS.name} écrit. Reconstruire : python3 build_cartographie.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
