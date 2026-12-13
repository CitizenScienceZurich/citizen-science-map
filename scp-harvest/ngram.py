#!/usr/bin/env python3
"""n-grammes discriminants : fréquents chez les POS, rares chez les NEG.
Sert à choisir les phrases CORE/CONTEXT sur des données plutôt qu'au jugé."""
import json, sys, collections, math
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0,str(HERE))
from instance.paths import DATA  # noqa: E402
import scp_pertinence as P

rows=[r for r in json.loads((DATA / "eval_set.json").read_text("utf-8")) if r.get("abstract")]
pos=[r for r in rows if r["label"]=="POS"]; neg=[r for r in rows if r["label"]=="NEG"]

def grams(r, nmax=4):
    w=P.norm(f"{r['title']} {r['abstract']}").split()
    out=set()
    for n in range(1,nmax+1):
        for i in range(len(w)-n+1):
            out.add(" ".join(w[i:i+n]))
    return out

cp=collections.Counter(); cn=collections.Counter()
for r in pos: cp.update(grams(r))
for r in neg: cn.update(grams(r))
NP,NN=len(pos),len(neg)
cand=[]
for g,c in cp.items():
    if c<4 or len(g)<6: continue
    fp=c/NP; fn=cn.get(g,0)/NN
    if fp > 6*fn and fp>0.02:
        cand.append((fp/(fn+1e-4), c, cn.get(g,0), g))
cand.sort(reverse=True)
print("=== n-grammes discriminants (ratio, #POS, #NEG, phrase) ===")
seen=set()
for ratio,c,n,g in cand[:120]:
    if any(g!=s and g in s for s in seen): continue
    seen.add(g)
    print(f"{ratio:8.1f}  {c:4d}  {n:4d}  {g}")
