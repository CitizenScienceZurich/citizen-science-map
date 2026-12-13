#!/usr/bin/env python3
"""Contrôle du DÉJÀ PUBLIÉ au critère v2.

Régler le critère ne sert à rien s'il ne s'applique qu'aux nouveautés : une partie
des 954 cartes en ligne a été admise par la règle v1 (≥1 terme fort du glossaire),
dont on a mesuré qu'elle repose sur des termes non discriminants. Ce script rejuge
le corpus et les médias publiés sur leur vrai résumé et liste ce qui ne passe plus.

Les sources ne sont pas modifiées : le script écrit seulement son rapport (cs_revue_publie.json).
"""
import json, sys, time, collections
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402
from harvest import common
from instance import runtime as rt  # noqa: E402
import scp_pertinence as P

MAILTO = common.CONTACT
def nd(d): return (d or "").lower().replace("https://doi.org/", "").strip() or None


def cache_resumes(dois):
    cache = {}
    ev = DATA / "eval_set.json"
    if ev.exists():
        for e in json.loads(ev.read_text("utf-8")):
            if e.get("doi") and e.get("abstract"):
                cache[e["doi"]] = e["abstract"]
    manque = sorted(d for d in dois if d and d not in cache)
    for i in range(0, len(manque), 40):
        data = common.http_get_json(
            rt.endpoint("openalex"),
            params={"filter": "doi:" + "|".join(manque[i:i+40]), "per-page": 100,
                    "mailto": MAILTO, "select": "doi,abstract_inverted_index"}, timeout=45)
        for w in (data or {}).get("results", []):
            inv = w.get("abstract_inverted_index")
            if not inv: continue
            pos = {}
            for word, idxs in inv.items():
                for j in idxs: pos[j] = word
            cache[nd(w.get("doi"))] = " ".join(pos[k] for k in sorted(pos))[:8000]
        time.sleep(0.2)
    return cache


if __name__ == "__main__":
    corp = json.loads((DATA / "cs_corpus_publications.json").read_text("utf-8"))["publications"]
    med  = json.loads((DATA / "cs_media_evenements.json").read_text("utf-8"))["items"]
    publies = ([{"quoi": "corpus", **p} for p in corp if p.get("scp_tier") != "ECARTER"]
               + [{"quoi": "media", **m} for m in med if m.get("scp_tier") != "ECARTER"])
    cache = cache_resumes({nd(p.get("doi")) for p in publies})
    stats, suspects = collections.Counter(), []
    for p in publies:
        ab = cache.get(nd(p.get("doi")) or "", "") or (p.get("snippet") or "")
        v = P.juger(p.get("title",""), ab, lane=p["quoi"])
        stats[(p["quoi"], v.verdict, bool(ab))] += 1
        if v.verdict == "ecarte" and ab:
            suspects.append({"quoi": p["quoi"], "id": p.get("id"), "title": p.get("title"),
                             "url": p.get("url"), "doi": p.get("doi"),
                             "tier": p.get("scp_tier"), "source": p.get("source"),
                             "phrases_v1": p.get("phrases") or [],
                             "scp": v.as_dict(), "abstract": ab[:900]})
    print(f"{len(publies)} entrées publiées (corpus+médias)")
    for k, n in sorted(stats.items()):
        print(f"  {k[0]:7} {k[1]:12} résumé={'oui' if k[2] else 'non'} : {n}")
    print(f"\n{len(suspects)} entrées que le critère v2 n'admettrait PLUS (résumé lu)")
    (DATA / "cs_revue_publie.json").write_text(
        json.dumps({"n": len(suspects), "items": suspects}, ensure_ascii=False, indent=1), "utf-8")
    for s in suspects[:20]:
        print(f"  [{s['tier']}] {s['title'][:88]}")
        print(f"        v1 avait retenu : {s['phrases_v1'][:3]} | v2 : {s['scp']['motif'][:70]}")
