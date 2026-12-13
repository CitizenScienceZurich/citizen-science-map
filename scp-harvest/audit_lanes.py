#!/usr/bin/env python3
"""Audit lane par lane : bruts, preuve, tier, doublons vs existant."""
import json, sys, collections
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402
import harvest_allsources_cs as H

b = json.loads((DATA / "cs_allsources_bruts.json").read_text("utf-8"))
items = b["items"]
urls_x, names_x, dois_x = H.load_existing_keys()
rows=[]
for lane, its in items.items():
    ev=collections.Counter()
    frais=0
    for it in its:
        e=H.scp_evidence(it)
        ev[e or "aucune"]+=1
        if e:
            cu=H.common.canonical_url(it.get("url") or ""); tn=H.common.norm(it.get("title") or ""); dn=H._norm_doi(it.get("doi"))
            if not ((cu and cu in urls_x) or (dn and dn in dois_x) or (tn and tn in names_x)):
                frais+=1
    rows.append((lane, len(its), ev["strong"], ev["medium2"], ev["query"], ev["aucune"], frais))
rows.sort(key=lambda r:-r[1])
print(f"{'lane':22} {'bruts':>6} {'strong':>7} {'med2':>6} {'query':>6} {'rien':>6} {'FRAIS':>6}")
for r in rows:
    print(f"{r[0]:22} {r[1]:6d} {r[2]:7d} {r[3]:6d} {r[4]:6d} {r[5]:6d} {r[6]:6d}")
tot=[sum(r[i] for r in rows) for i in range(1,7)]
print(f"{'TOTAL':22} {tot[0]:6d} {tot[1]:7d} {tot[2]:6d} {tot[3]:6d} {tot[4]:6d} {tot[5]:6d}")
