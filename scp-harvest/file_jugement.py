#!/usr/bin/env python3
"""File de jugement de la passe « lance » : les candidats `limite` et `sans_resume`,
classés par score, avec leur vrai résumé — de quoi trancher sans re-requêter.

Usage :
    python3 file_jugement.py                # tout, par score décroissant
    python3 file_jugement.py --bucket project --n 40
    python3 file_jugement.py --verdict fort # revoir aussi ce qui a été auto-intégré
"""
from __future__ import annotations
import argparse, json, collections
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fichier", default="cs_allsources_candidats.json")
    ap.add_argument("--bucket", nargs="*", default=None)
    ap.add_argument("--verdict", nargs="*", default=["limite", "sans_resume"])
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--resume", type=int, default=420, help="caractères de résumé affichés")
    a = ap.parse_args()

    cand = json.loads((DATA / a.fichier).read_text("utf-8"))
    stats = cand.get("stats", {})
    print(f"moisson {cand.get('date','?')} — bruts {stats.get('bruts')}, "
          f"inédits {stats.get('inedits')}, verdicts {stats.get('par_verdict')}")
    rows = []
    for bucket, items in cand.get("candidats", {}).items():
        if a.bucket and bucket not in a.bucket:
            continue
        for it in items:
            if it.get("scp_verdict") in a.verdict:
                rows.append((bucket, it))
    rows.sort(key=lambda r: -(r[1].get("scp_score") or 0))
    print(f"{len(rows)} items en file ({collections.Counter(b for b, _ in rows)})\n")
    for bucket, it in rows[:a.n]:
        txt = (it.get("abstract") or it.get("snippet") or "").strip()
        print(f"[{it.get('scp_score'):.2f}] {bucket}/{it.get('harvest_lane')} · {it.get('source')}")
        print(f"  {it.get('title','')[:150]}")
        print(f"  {it.get('url','')}")
        print(f"  motif : {it.get('scp_motif','')}")
        per = it.get("scp_perimetre") or {}
        if per:                                   # publications : ce que le garde-fou de périmètre a trouvé
            detail = per.get("preuve") or ", ".join(per.get("institutions") or []) or per.get("raison") or ""
            print(f"  périmètre : {per.get('statut')}" + (f" — {detail}" if detail else ""))
        if it.get("scp_core"):
            print(f"  cœur : {it['scp_core']}")
        if it.get("scp_context"):
            print(f"  contexte : {it['scp_context'][:5]}")
        if it.get("scp_exclusions"):
            print(f"  exclusions : {it['scp_exclusions']}")
        print(f"  résumé : {txt[:a.resume]}")
        print()


if __name__ == "__main__":
    main()
