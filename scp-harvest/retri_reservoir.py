#!/usr/bin/env python3
"""Re-tri du RÉSERVOIR d'écartés au critère v2.

`load_existing_keys` bloque définitivement tout ce qui figure dans les fichiers
d'écartés : un item mal écarté ne peut plus jamais revenir par la moisson. Or 1063
d'entre eux l'ont été par une RÈGLE AUTOMATIQUE (« phrase forte absente du
titre+abstract ») avec l'ancien lexique. Ce script les rejuge sur leur vrai résumé.

Sortie : cs_reservoir_repeches.json — candidats à réexaminer, jamais intégrés d'office.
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
AUTO = ("phrase forte absente",)          # rejets purement automatiques


def norm_doi(d): return (d or "").lower().replace("https://doi.org/", "").strip() or None


def charger():
    rows = []
    triage = DATA / "cs_allsources_triage_rejets.json"       # absent d'une instance neuve
    for r in (json.loads(triage.read_text("utf-8")).get("items") or []) if triage.exists() else []:
        rows.append({**r, "fichier": "triage_rejets", "auto": True})
    ecartes = DATA / "cs_allsources_ecartes.json"
    for r in (json.loads(ecartes.read_text("utf-8")).get("items") or []) if ecartes.exists() else []:
        rows.append({**r, "fichier": "ecartes",
                     "auto": any(a in (r.get("raison") or "") for a in AUTO)})
    for r in rows:
        r["doi"] = norm_doi(r.get("doi"))
    return rows


def resumes(rows):
    """Réutilise les résumés déjà rapatriés, complète le reste par OpenAlex."""
    cache = {}
    ev = DATA / "eval_set.json"
    if ev.exists():
        for e in json.loads(ev.read_text("utf-8")):
            if e.get("doi") and e.get("abstract"):
                cache[e["doi"]] = e["abstract"]
    manque = sorted({r["doi"] for r in rows if r["doi"] and r["doi"] not in cache})
    print(f"  résumés en cache : {len(cache)} | à rapatrier : {len(manque)}", flush=True)
    for i in range(0, len(manque), 40):
        data = common.http_get_json(
            rt.endpoint("openalex"),
            params={"filter": "doi:" + "|".join(manque[i:i + 40]), "per-page": 100,
                    "mailto": MAILTO, "select": "doi,abstract_inverted_index"}, timeout=45)
        for w in (data or {}).get("results", []):
            inv = w.get("abstract_inverted_index")
            if not inv:
                continue
            pos = {}
            for word, idxs in inv.items():
                for j in idxs:
                    pos[j] = word
            cache[norm_doi(w.get("doi"))] = " ".join(pos[k] for k in sorted(pos))[:8000]
        time.sleep(0.2)
    return cache


if __name__ == "__main__":
    rows = charger()
    print(f"{len(rows)} écartés ({sum(1 for r in rows if r['auto'])} par règle automatique)")
    cache = resumes(rows)
    stats, repeches = collections.Counter(), []
    for r in rows:
        ab = cache.get(r["doi"] or "", "")
        v = P.juger(r.get("title", ""), ab, lane=r.get("lane") or "corpus")
        stats[(r["auto"], v.verdict)] += 1
        if v.verdict in ("fort", "limite") and r["auto"]:
            repeches.append({**{k: r[k] for k in ("title", "url", "doi", "source", "lane",
                                                  "raison", "fichier") if k in r},
                             "scp": v.as_dict(), "abstract": ab[:1200]})
    print("\nverdicts v2 (rejet automatique, verdict) :")
    for k, n in sorted(stats.items(), key=lambda x: -x[1]):
        print(f"  auto={k[0]!s:5} {k[1]:12} {n}")
    repeches.sort(key=lambda x: -x["scp"]["score"])
    (DATA / "cs_reservoir_repeches.json").write_text(
        json.dumps({"n": len(repeches), "items": repeches}, ensure_ascii=False, indent=1), "utf-8")
    print(f"\n→ {len(repeches)} repêchages proposés (cs_reservoir_repeches.json) "
          f"— dont {sum(1 for x in repeches if x['scp']['verdict']=='fort')} `fort`")
    for x in repeches[:25]:
        print(f"  [{x['scp']['score']:.2f}] {x['title'][:88]}")
        print(f"        cœur={x['scp']['core'][:3]}")
