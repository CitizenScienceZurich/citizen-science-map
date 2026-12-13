#!/usr/bin/env python3
"""Rejuge le stock de candidats SANS relancer la moisson.

Quand le lexique de `scp_pertinence` bouge, il faut réappliquer le critère au
fichier de candidats déjà produit — les résumés y sont conservés, donc aucune
requête réseau n'est nécessaire. Un item qui redescend sous le seuil est retiré des
candidats et versé aux écartés, avec son motif ; l'inverse ne peut pas se produire
ici (les items déjà écartés ne sont plus dans ce fichier).

Usage : python3 rejuger_candidats.py [--dry]
"""
from __future__ import annotations
import argparse, collections, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
import sys
sys.path.insert(0, str(HERE))
import scp_pertinence as P
import scp_perimetre as perimetre

MAP = {"fort": "strong", "limite": "medium2", "sans_resume": "query"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    fp = DATA / "cs_allsources_candidats.json"
    d = json.loads(fp.read_text("utf-8"))
    avant = collections.Counter()
    apres = collections.Counter()
    tombes = []
    for bucket, items in d["candidats"].items():
        gardes = []
        for it in items:
            avant[it.get("scp_verdict")] += 1
            # mêmes entrées que la moisson (harvest_allsources_cs.scp_evidence) : mots-clés d'auteur d'abord
            v = P.juger(it.get("title", ""), (it.get("abstract") or it.get("snippet") or "").strip(),
                        lane=it.get("harvest_lane") or "", institutions=it.get("institutions") or [],
                        affiliation=it.get("affiliation") or "",
                        mots_cles=(it.get("mots_cles_auteur") or []) + (it.get("keywords") or []))
            it["scp_verdict"] = v.verdict
            it["scp_score"] = round(v.score, 3)
            it["scp_motif"] = v.motif
            it["scp_core"] = v.core[:5]
            it["scp_context"] = v.context[:5]
            it["scp_exclusions"] = v.exclusions[:3]
            # Le garde-fou de périmètre posé par la moisson reste valable : une publication redevenue `fort`
            # mais au rattachement non attesté reste `limite` (elle ne doit pas être intégrée sans relecture).
            if (v.verdict == "fort" and perimetre.soumis_au_garde_fou(it, bucket)
                    and not perimetre.est_atteste(it)):
                it["scp_verdict"] = "limite"
                it["scp_motif"] = f"{v.motif} ; {perimetre.motif_non_atteste(it)}"
            v_verdict = it["scp_verdict"]
            apres[v_verdict] += 1
            if v_verdict == "ecarte":
                tombes.append({"vid": it.get("id"), "title": it.get("title"), "url": it.get("url"),
                               "doi": it.get("doi"), "source": it.get("source"),
                               "lane": it.get("harvest_lane"), "raison": f"re-tri v2 : {v.motif}"})
            else:
                it["scp_evidence"] = MAP[v_verdict]
                gardes.append(it)
        d["candidats"][bucket] = gardes
    d["stats"]["par_verdict"] = dict(apres)
    d["stats"]["frais"] = sum(len(v) for v in d["candidats"].values())
    d["stats"]["par_bucket"] = {k: len(v) for k, v in d["candidats"].items()}
    print("avant :", dict(avant))
    print("après :", dict(apres))
    print(f"{len(tombes)} items retirés des candidats")
    if a.dry:
        return
    fp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    ep = DATA / "cs_allsources_ecartes.json"
    ec = json.loads(ep.read_text("utf-8"))
    connus = {(x.get("url") or "") + (x.get("title") or "") for x in ec["items"]}
    neufs = [t for t in tombes if (t.get("url") or "") + (t.get("title") or "") not in connus]
    ec["items"] += neufs
    ec["n"] = len(ec["items"])
    ep.write_text(json.dumps(ec, ensure_ascii=False, indent=1), "utf-8")
    print(f"écartés : +{len(neufs)} → {ec['n']}")


if __name__ == "__main__":
    main()
