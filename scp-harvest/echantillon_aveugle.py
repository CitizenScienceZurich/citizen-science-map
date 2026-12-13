#!/usr/bin/env python3
"""Échantillon STRATIFIÉ et AVEUGLE pour mesurer le critère sans biais.

Les deux jeux d'évaluation existants partagent un défaut de construction :
  · `eval_set.json` est fait des décisions passées de la plateforme, et il a servi
    à régler le critère — il ne mesure plus que l'absence de régression ;
  · `eval_set2.json` est fait des items que le critère avait LUI-MÊME retenus pour
    lecture. Sa population est définie par sa propre sortie : on ne peut pas en
    tirer un rappel, seulement une précision sur ce qu'il laisse passer.

Ce qu'aucun des deux ne dit : **combien de vrais items le critère jette**. Pour le
savoir il faut aller regarder dans la poubelle, ce qu'on n'a jamais fait.

D'où cet échantillon : on tire au hasard dans CHAQUE classe de verdict, y compris
`ecarte`, on fait juger à l'aveugle (le verdict du critère n'est pas montré), puis
on repondère par la taille réelle des classes pour estimer précision ET rappel.

Sortie : echantillon_aveugle/lot_NN.json (à juger) + echantillon_aveugle/cle.json
(la correspondance url → verdict du critère, à ne PAS donner aux juges).

Usage : python3 echantillon_aveugle.py [--par-classe 60,40,30] [--graine 20260809]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402
from harvest import common  # noqa: E402
import harvest_allsources_cs as H  # noqa: E402

OUT = DATA / "echantillon_aveugle"
MIN_TEXTE = 200          # sous ce seuil, un juge humain ne peut pas trancher non plus


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--par-classe", default="60,40,30",
                    help="nombre d'items tirés dans ecarte, limite, fort")
    ap.add_argument("--graine", type=int, default=20260809,
                    help="graine du tirage — le rendre REPRODUCTIBLE est le point")
    ap.add_argument("--taille-lot", type=int, default=13)
    a = ap.parse_args()
    n_ec, n_li, n_fo = (int(x) for x in a.par_classe.split(","))

    bruts = json.loads((DATA / "cs_allsources_bruts.json").read_text("utf-8"))["items"]
    urls_x, names_x, dois_x = H.load_existing_keys()

    # on rejuge tout le brut, en gardant les écartés (que le pipeline jette)
    vus, pop = set(), []
    for lane, items in bruts.items():
        for it in items:
            k = common.dedup_key(it)
            if k in vus:
                continue
            vus.add(k)
            it["harvest_lane"] = lane
            texte = (it.get("abstract") or it.get("snippet") or "").strip()
            if len(texte) < MIN_TEXTE:
                continue                      # ni la machine ni l'humain ne peuvent juger
            v = H.pertinence.juger(
                it.get("title", ""), texte, lane=lane,
                institutions=it.get("institutions") or [],
                affiliation=it.get("affiliation") or "",
                mots_cles=(it.get("mots_cles_auteur") or []) + (it.get("keywords") or []))
            cu = common.canonical_url(it.get("url") or "")
            tn = common.norm(it.get("title") or "")
            dn = (it.get("doi") or "").lower().replace("https://doi.org/", "")
            pop.append({"url": it.get("url"), "title": it.get("title"), "doi": it.get("doi"),
                        "lane": lane, "source": it.get("source"), "abstract": texte[:5000],
                        "authors": (it.get("authors") or [])[:8],
                        "_verdict": v.verdict, "_score": round(v.score, 3),
                        "_motif": v.motif,
                        "_connu": bool((cu and cu in urls_x) or (dn and dn in dois_x)
                                       or (tn and tn in names_x))})

    par_classe = {"ecarte": [], "limite": [], "fort": [], "sans_resume": []}
    for x in pop:
        par_classe.setdefault(x["_verdict"], []).append(x)
    print("population jugeable :", {k: len(v) for k, v in par_classe.items()},
          f"(total {len(pop)} sur {sum(len(v) for v in bruts.values())} bruts)")

    rnd = random.Random(a.graine)
    tirage = []
    for classe, n in (("ecarte", n_ec), ("limite", n_li), ("fort", n_fo)):
        dispo = par_classe.get(classe, [])
        pris = rnd.sample(dispo, min(n, len(dispo)))
        tirage += pris
        print(f"  {classe:12} {len(pris)} tirés sur {len(dispo)}")
    rnd.shuffle(tirage)          # mélange : le juge ne doit pas deviner la classe

    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.json"):
        f.unlink()
    cle = {x["url"]: {"verdict": x["_verdict"], "score": x["_score"], "motif": x["_motif"],
                      "connu": x["_connu"], "lane": x["lane"]} for x in tirage}
    (OUT / "cle.json").write_text(json.dumps(
        {"graine": a.graine, "tailles_classes": {k: len(v) for k, v in par_classe.items()},
         "cle": cle}, ensure_ascii=False, indent=1), "utf-8")

    aveugle = [{k: v for k, v in x.items() if not k.startswith("_")} for x in tirage]
    for i in range(0, len(aveugle), a.taille_lot):
        (OUT / f"lot_{i // a.taille_lot + 1:02d}.json").write_text(
            json.dumps(aveugle[i:i + a.taille_lot], ensure_ascii=False, indent=1), "utf-8")
    print(f"→ {len(aveugle)} items en {(len(aveugle) + a.taille_lot - 1) // a.taille_lot} lots "
          f"dans {OUT.name}/ (verdicts du critère cachés dans cle.json)")


if __name__ == "__main__":
    main()
