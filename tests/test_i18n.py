#!/usr/bin/env python3
"""Interface in French, German and English (scp/i18n.js, scp/i18n/*.json), offline. Exit code 1 if a check fails.

  1. the three dictionaries have the same keys, the same placeholders ({n}, {inst}…) and well-formed plurals;
  2. every key the page uses (scp/app.js, scp/index.html) exists;
  3. the build's own French texts (types, subtypes, reliability, statuses, removals, themes, rules) are those the
     German and English were translated from (scp/i18n/build-fr.json, tools/textes_build.py), and are translated;
  4. every code the build can attach to a card text (code_texte, the tables POLE_BASIS_CODES, STATUT_SOURCE_CODES,
     EVIDENCE_CODES, RETRAIT_CODES) has its text in the three languages;
  5. the build run on the test institution publishes meta.instance (names, languages, units) and unit keys, and every
     code of its cards has its text.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import instances  # noqa: E402

ROOT = instances.DEPOT
I18N = ROOT / "scp" / "i18n"
KO = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  →  {str(detail)[:1500]}"))
    if not ok:
        KO.append(label)


D = {lang: json.loads((I18N / f"{lang}.json").read_text("utf-8")) for lang in ("fr", "de", "en")}
BUILD = json.loads((I18N / "build-fr.json").read_text("utf-8"))


def placeholders(v):
    vals = v.values() if isinstance(v, dict) else [v]
    return {x for s in vals for x in re.findall(r"\{(\w+)\}", str(s))}


# ------------------------------------------------------------------------------------------- 1. same keys
need = set(D["fr"]) | set(BUILD)
for lang in ("de", "en"):
    check(f"1 {lang}: every key of the interface and of the build is translated", need <= set(D[lang]),
          sorted(need - set(D[lang]))[:20])
    check(f"1 {lang}: no key that the French does not have", set(D[lang]) <= need, sorted(set(D[lang]) - need)[:20])
    bad = [k for k in need & set(D[lang]) if placeholders(D["fr"].get(k, BUILD.get(k))) != placeholders(D[lang][k])]
    check(f"1 {lang}: same placeholders as the French", not bad, bad[:20])
plur = [f"{lang}:{k}" for lang, d in D.items() for k, v in d.items()
        if isinstance(v, dict) and not ({"one", "other"} <= set(v) and set(v) <= {"zero", "one", "two", "few", "many", "other"})]
check("1 plurals have the forms one and other", not plur, plur[:10])
empty = [f"{lang}:{k}" for lang, d in D.items() for k, v in d.items() if v == "" or v == {}]
check("1 no empty text", not empty, empty)

# ------------------------------------------------------------------------------------------- 2. keys used
src = (ROOT / "scp" / "app.js").read_text("utf-8") + (ROOT / "scp" / "i18n.js").read_text("utf-8")
html = (ROOT / "scp" / "index.html").read_text("utf-8")
used = set(re.findall(r"""\b(?:t|th|tOr|hasKey)\(\s*['"]([^'"$`]+)['"]""", src))
used |= set(re.findall(r"""data-i18n(?:-html|-title|-aria|-placeholder)?=["']([^"'$]+)["']""", src + html))
used = {k for k in used if not k.endswith(".") and "." in k}
# keys built from a fixed list in the code
dyn = set()
for k in re.findall(r"const AIDE_SECS=\[([^\]]+)\]", src)[0].replace("'", "").split(","):
    dyn |= {f"help.sec.{k.strip()}", f"help.sec.{k.strip()}.title"}
for k in re.findall(r"const XLSX_COLS=\[([^\]]+)\]", src, re.S)[0].replace("'", "").replace("\n", "").split(","):
    dyn.add(f"xlsx.col.{k.strip()}")
dyn |= {f"ana.{k}" for k in ("acteurs", "publications", "medias", "toutes")}
dyn |= {f"tl.title.{k}" for k in ("acteurs", "publications", "medias", "toutes")}
dyn |= {f"fiab.{k}" for k in ("usage", "haute", "moyenne", "faible")} | {f"fiab.level.{k}" for k in ("haute", "moyenne", "faible")}
dyn |= {f"statut.{k}.{f}" for k in ("ongoing", "upcoming", "ended", "nd") for f in ("label", "desc")}
dyn |= {f"lang.name.{k}" for k in ("fr", "de", "en")}
dyn |= {f"help.poles.step.{k}" for k in ("manual", "unit", "external", "openalex", "declared", "persons", "fallback")}
dyn |= {f"help.themes.fb.{k}" for k in ("manual", "titleForms", "domain", "forms", "other")}
dyn |= {f"help.recense.{k}" for k in ("cards", "persons", "pubs", "none")}
dyn |= {f"rx.origin.{k}" for k in ("tri", "manual", "auto")} | {f"pole.{k}.{f}" for k in ("external", "unidentified")
                                                                  for f in ("label", "short", "description")}
dyn |= {f"type.{k}.{f}" for k in ("projet", "structure", "personne", "publication", "média", "formation")
        for f in ("label", "plural", "description")}
dyn |= {f"theme.{k}.{f}" for k in ("formes", "sante", "enviro", "democratie", "humanites", "sts", "autres")
        for f in ("label", "description")}
missing = sorted(k for k in used | dyn if k not in D["fr"] and k not in BUILD)
check(f"2 every key the page uses exists ({len(used | dyn)} keys)", not missing, missing)
check("2 the page loads the texts before the code", html.index("i18n.js") < html.index("app.js"))

# ------------------------------------------------------------------------------------------- 2b. admin view
A = {lang: json.loads((ROOT / "admin" / "i18n" / f"{lang}.json").read_text("utf-8")) for lang in ("fr", "de", "en")}
for lang in ("de", "en"):
    check(f"2b admin {lang}: same keys as the French", set(A[lang]) == set(A["fr"]),
          sorted(set(A[lang]) ^ set(A["fr"]))[:20])
    bad = [k for k in set(A["fr"]) & set(A[lang]) if placeholders(A["fr"][k]) != placeholders(A[lang][k])]
    check(f"2b admin {lang}: same placeholders as the French", not bad, bad)
asrc = (ROOT / "admin" / "admin.js").read_text("utf-8") + (ROOT / "admin" / "index.html").read_text("utf-8")
aused = set(re.findall(r"""\bt\(\s*['"](admin\.[^'"$`]+)['"]""", asrc))
aused |= set(re.findall(r"""data-i18n(?:-title|-aria|-placeholder)?=["'](admin\.[^"'$]+)["']""", asrc))
aused |= {"admin.col.connection", "admin.col.proof", "admin.none"}
for j in ("daily", "crawl", "weekly", "publish"):
    aused |= {f"admin.job.{j}", f"admin.job.{j}.text"}
aused |= {f"admin.sites.scope.{x}" for x in ("domain", "host", "path")}
aused |= {"admin.job.apply", "admin.job.import"} | {f"admin.state.{x}" for x in ("running", "stopped", "lost")}
for w in ("publish", "borderline", "reject", "keep", "remove"):
    aused |= {f"admin.word.{w}", f"admin.word.{w}.hint"}
check(f"2b admin: every key the page uses exists ({len(aused)} keys)", aused <= set(A["fr"]), sorted(aused - set(A["fr"])))
check("2b admin: no key left unused", set(A["fr"]) <= aused, sorted(set(A["fr"]) - aused))

# ------------------------------------------------------------------------------------------- 3. build texts
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
TMP = tempfile.TemporaryDirectory(prefix="scp-i18n.", delete=not os.environ.get("SCP_GARDER"))
ctx = instances.write(os.path.join(TMP.name, "context"))
data = os.path.join(TMP.name, "data")
ENV.update(PYTHONDONTWRITEBYTECODE="1", SCP_CONTEXT=str(ctx), SCP_INSTANCE="pilot", SCP_DATA=data)
H = ROOT / "scp-harvest"
r = subprocess.run([sys.executable, "tools/textes_build.py"], cwd=H, env=ENV, capture_output=True, text=True)
check("3 the build's French texts are those that were translated (else: update de/en, then tools/textes_build.py --write)",
      r.returncode == 0, r.stdout[-1200:] + r.stderr[-600:])

# ------------------------------------------------------------------------------------------- 4. codes of the build
b = (H / "build_cartographie.py").read_text("utf-8")
codes = set()
for table, field in (("POLE_BASIS_CODES", "pole_basis"), ("STATUT_SOURCE_CODES", "statut_source"),
                     ("EVIDENCE_CODES", "evidence")):
    block = b[b.index(f"{table} = "):]
    block = block[:block.index(")]")]
    codes |= {f"ct.{field}.{c}" for c in re.findall(r'^\s*\(r"(?:[^"\\]|\\.)*",\s*"(\w+)"', block, re.M)}
block = b[b.index("RETRAIT_CODES = "):]
codes |= {f"rx.code.{c}" for c in re.findall(r'^\s*\(r".*",\s*"(\w+)"\)', block[:block.index(")]")], re.M)}
for field, body in re.findall(r'code_texte\(e, "(\w+)",((?:[^()]|\([^()]*(?:\([^()]*\)[^()]*)*\))*)\)', b):
    for c in re.findall(r'\(\s*"(\w+)"\s*(?:\+[^,]*)?,', body):
        codes.add(f"ct.{field}.{c}")
codes |= {f"ct.confidence_reason.verified.{n}" for n in ("haute", "moyenne", "faible")}
codes |= {"ct.pole_basis.partners", "ct.pole_basis.others", "ct.pole_basis.extCited", "ct.statut_source.auto"}
codes = {c for c in codes if not c.endswith(".verified")}
check(f"4 the build's codes were read ({len(codes)})", len(codes) > 40, sorted(codes))
for lang in ("fr", "de", "en"):
    miss = sorted(c for c in codes if c not in D[lang])
    check(f"4 {lang}: every code of the build has its text", not miss, miss)

# ------------------------------------------------------------------------------------------- 5. build output
r = subprocess.run([sys.executable, "-m", "instance", "init"], cwd=H, env=ENV, capture_output=True, text=True)
for f in (ROOT / "tests" / "fixtures" / "uzh").glob("*.json"):
    (pathlib.Path(data) / f.name).write_bytes(f.read_bytes())
r = subprocess.run([sys.executable, "build_cartographie.py"], cwd=H, env=ENV, capture_output=True, text=True)
out = pathlib.Path(data) / "web" / "data" / "cartographie.json"
check("5 the build runs", r.returncode == 0 and out.exists(), r.stdout[-800:] + r.stderr[-800:])
if out.exists():
    d = json.loads(out.read_text("utf-8"))
    inst = d["meta"].get("instance") or {}
    check("5 meta.instance: names by language, languages, default language, units",
          inst.get("short_name") and isinstance(inst.get("name"), dict) and inst.get("languages")
          and inst.get("default_language") and isinstance(inst.get("units"), list), inst)
    check("5 every unit has a key", all(p.get("key") for p in d["meta"]["poles"]), d["meta"]["poles"])
    seen = set()
    for e in d["entities"]:
        for f, c in (e.get("i18n") or {}).items():
            parts = c["parts"] if isinstance(c, dict) else c
            seen |= {f"ct.{f}.{x['code']}" for x in parts}
    seen |= {f"rx.code.{c['code']}" for c in d["meta"].get("retraits_codes", {}).values()}
    for lang in ("fr", "de", "en"):
        miss = sorted(c for c in seen if c not in D[lang])
        check(f"5 {lang}: every code on the cards has its text ({len(seen)} codes)", not miss, miss)
    texts = [e for e in d["entities"] if e.get("confidence_reason")]
    coded = [e for e in texts if (e.get("i18n") or {}).get("confidence_reason")]
    check("5 the reliability explanation of every card has a code", len(coded) == len(texts), (len(coded), len(texts)))

print(f"\n{'FAILED: ' + ', '.join(KO) if KO else 'all interface language checks passed'}")
sys.exit(1 if KO else 0)
