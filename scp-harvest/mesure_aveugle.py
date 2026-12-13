#!/usr/bin/env python3
"""Dépouillement de l'échantillon aveugle : précision ET rappel réels du critère.

L'échantillon a été tiré au hasard DANS CHAQUE classe de verdict (`ecarte`, `limite`,
`fort`) puis jugé sans que le juge voie le verdict de la machine. On repondère par la
taille réelle des classes pour estimer les quantités qui comptent, dont celle qu'aucune
mesure précédente ne donnait : **combien de vrais items le critère jette**.

Usage : python3 mesure_aveugle.py verdicts_aveugles.json
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
ECH = DATA / "echantillon_aveugle"


def nurl(u: str | None) -> str:
    u = (u or "").lower().strip().rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", u)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalle de confiance de Wilson — honnête sur 30 à 60 tirages, là où
    l'intervalle normal donnerait des bornes absurdes (négatives ou > 1)."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    e = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - e) / d), min(1.0, (c + e) / d))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("verdicts")
    a = ap.parse_args()

    cle_f = json.loads((ECH / "cle.json").read_text("utf-8"))
    cle = {nurl(u): v for u, v in cle_f["cle"].items()}
    tailles = cle_f["tailles_classes"]
    V = json.loads(Path(a.verdicts).read_text("utf-8"))
    jug = V.get("verdicts", V) if isinstance(V, dict) else V

    par_classe: dict[str, list] = collections.defaultdict(list)
    inconnus = 0
    for v in jug:
        k = cle.get(nurl(v.get("url")))
        if not k:
            inconnus += 1
            continue
        par_classe[k["verdict"]].append(v.get("tier") != "ECARTER")

    print(f"{len(jug)} verdicts humains ({inconnus} non appariés)\n")
    print("%-10s %8s %8s %10s %18s" % ("classe", "population", "tirés", "pertinents", "taux (IC 95 %)"))
    est = {}
    for c in ("fort", "limite", "ecarte"):
        ech = par_classe.get(c, [])
        n, k = len(ech), sum(ech)
        lo, hi = wilson(k, n)
        N = tailles.get(c, 0)
        est[c] = {"N": N, "n": n, "k": k, "p": (k / n if n else 0), "lo": lo, "hi": hi}
        print("%-10s %8d %8d %10d   %5.1f %% [%4.1f–%4.1f]" %
              (c, N, n, k, 100 * est[c]["p"], 100 * lo, 100 * hi))

    vp_f = est["fort"]["N"] * est["fort"]["p"]
    vp_l = est["limite"]["N"] * est["limite"]["p"]
    vp_e = est["ecarte"]["N"] * est["ecarte"]["p"]
    total_vrais = vp_f + vp_l + vp_e

    print(f"\nEstimation sur la population jugeable ({sum(tailles.get(c,0) for c in ('fort','limite','ecarte'))} items) :")
    print(f"  items réellement pertinents, au total ....... ≈ {total_vrais:.0f}")
    print(f"    · dont retenus en `fort`  .................. ≈ {vp_f:.0f}")
    print(f"    · dont retenus en `limite` ................. ≈ {vp_l:.0f}")
    print(f"    · dont JETÉS par le critère (`ecarte`) ..... ≈ {vp_e:.0f}   ← le chiffre jamais mesuré")
    print()
    prec_f = est["fort"]["p"]
    prec_fl = ((vp_f + vp_l) / (est["fort"]["N"] + est["limite"]["N"])
               if est["fort"]["N"] + est["limite"]["N"] else 0)
    rap_f = vp_f / total_vrais if total_vrais else 0
    rap_fl = (vp_f + vp_l) / total_vrais if total_vrais else 0
    lo_f, hi_f = wilson(est["fort"]["k"], est["fort"]["n"])
    lo_e, hi_e = wilson(est["ecarte"]["k"], est["ecarte"]["n"])
    print("%-34s %8s %8s" % ("", "précision", "rappel"))
    print("%-34s %7.1f %% %7.1f %%" % ("`fort` (publié sans relecture)", 100 * prec_f, 100 * rap_f))
    print("%-34s %7.1f %% %7.1f %%" % ("`fort` + `limite` (vu par un humain)", 100 * prec_fl, 100 * rap_fl))
    print()
    print(f"Précision de `fort` : IC 95 % = [{100*lo_f:.0f} – {100*hi_f:.0f}] % sur {est['fort']['n']} tirages.")
    print(f"Taux de perte dans la poubelle : [{100*lo_e:.1f} – {100*hi_e:.1f}] % des {est['ecarte']['N']} écartés,")
    print(f"  soit entre {est['ecarte']['N']*lo_e:.0f} et {est['ecarte']['N']*hi_e:.0f} items pertinents perdus par passage.")

    print("\n=== DÉSACCORDS (à corriger dans le lexique) ===")
    par_url = {nurl(v.get("url")): v for v in jug}
    fn = [(u, v) for u, v in par_url.items()
          if cle.get(u, {}).get("verdict") == "ecarte" and v.get("tier") != "ECARTER"]
    fp = [(u, v) for u, v in par_url.items()
          if cle.get(u, {}).get("verdict") == "fort" and v.get("tier") == "ECARTER"]
    print(f"\n-- {len(fn)} JETÉS À TORT (le critère écarte, l'humain garde) --")
    for u, v in fn:
        print(f" • [{v['tier']}] {v.get('titre','')[:90]}")
        print(f"   {v.get('motif','')[:190]}")
    print(f"\n-- {len(fp)} PUBLIÉS À TORT (le critère dit `fort`, l'humain écarte) --")
    for u, v in fp:
        print(f" • {v.get('titre','')[:90]}")
        print(f"   critère : {cle[u]['motif'][:80]}")
        print(f"   humain  : {v.get('motif','')[:190]}")


if __name__ == "__main__":
    main()
