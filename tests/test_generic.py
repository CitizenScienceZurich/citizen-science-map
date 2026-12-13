#!/usr/bin/env python3
"""The code belongs to no institution. Offline; exit code 1 if a check fails.

  1. nothing of an institution is written in the code: no name, web host, ROR identifier, account or channel of the test
     institutions, of any folder of context/ present here, nor of the institution the tool was first written for;
  2. a second, French-speaking institution changes the searches, the sources and what is recognised, without touching code;
  3. a run without an institution stops with a clear message.

Not looked at yet: scp-harvest/build_cartographie.py (rewritten in step 7). In the interface texts (scp/i18n/*.json), the
translations of the build's own reference texts (keys rule.*, subtype.*) follow the build and are looked at with it.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import instances
from instance import config
from instance.organisations import split_url

ROOT = instances.DEPOT
TMP = tempfile.TemporaryDirectory(prefix="scp-generic.")
CTX = instances.write(TMP.name)
KO = 0


def check(name, ok, detail=""):
    global KO
    KO += not ok
    if not ok:
        print(f"KO  {name} : {str(detail)[:1500]}")


# ---------------------------------------------------------------- 1. nothing hard-coded
FILES = [p for pattern in ("scp-harvest/**/*.py", "scp-harvest/**/*.sh", "defaults/*", "deploiement/*", "infra/*.sh", "templates/**/*",
                           "scp/*.js", "scp/*.html", "scp/*.css", "scp/i18n/*.json")
         for p in ROOT.glob(pattern) if p.is_file() and "__pycache__" not in p.parts
         and "backups" not in p.parts and not p.name.endswith(".env") and ".base" not in p.as_posix()]
LATER: set = set()          # no exemption: the build too takes the institution from instance.toml   # the build and the copy of its texts: step 7
# Shared list of organisations OUTSIDE an institution (other universities, institutes, public bodies): their names are
# the content of the file; each institution's own names are dropped from it when it is read (scp-harvest/units.py).
SHARED_NAMES = {"defaults/units.toml"}
FORMER = ["UNIL", "unil.ch", "Université de Lausanne", "University of Lausanne", "CHUV", "Unisanté", "Lausanne", "lausannois",
          "0183ek", "Interact (", "Citizen Science Zürich", "Universität Zürich", "University of Zurich", "UZH", "uzh.ch"]


def needles(inst) -> set:
    out = set()
    for o in inst.organisations:
        out |= {n for n in [*o.names, *o.ambiguous, o.ror, *o.priority_hosts, o.row.name] if len(n) > 2}
        out.add(o.host)
    rec = inst.data.get("recognition", {})
    out |= {n for n in rec.get("excluded_names", []) if len(n) > 2}
    for key in ("site_url", "home_url"):
        if inst.meta.get(key):
            out.add(split_url(inst.meta[key])[1])
    out |= {inst.meta["contact_email"]}
    for entries in inst.data.get("channels", {}).values():
        for c in entries:
            out |= {v for k, v in c.items() if k in ("handle", "channel_id", "url")}
    for k in inst.keywords:
        if k.level == "strong" and len(k.term.split()) > 1:
            out.add(k.term)
    return {n for n in out if n}


instances_seen = [config.load(str(CTX / i)) for i in ("pilot", "valmont")]
for toml in sorted((ROOT / "context").glob("*/instance.toml")):
    try:
        instances_seen.append(config.load(str(toml.parent)))
    except config.ConfigError as exc:
        print(f"(context/{toml.parent.name} not read: {exc.errors[0]})")
words = set(FORMER).union(*map(needles, instances_seen)) - {"example.org", "map.example.org", "contact@example.org", "info@example.org"}
rx = [(w, re.compile(r"(?<![\w.-])" + re.escape(w) + r"(?!\w)", 0 if w.isupper() or len(w) < 6 else re.I)) for w in sorted(words)]
found = []
for p in FILES:
    rel = p.relative_to(ROOT).as_posix()
    if rel in LATER or rel in SHARED_NAMES:
        continue
    try:
        text = p.read_text("utf-8")
    except UnicodeDecodeError:
        continue
    if rel.startswith("scp/i18n/"):                  # one line per key; the build's own texts are looked at in step 7
        text = "\n".join("" if re.match(r'\s*"(?:rule|subtype)\.', line) else line for line in text.splitlines())
    for n, line in enumerate(text.splitlines(), 1):
        found += [f"{rel}:{n} « {w} »" for w, r in rx if r.search(line)]
check(f"no institution in the code ({len(FILES)} files, {len(rx)} names, {len(instances_seen)} institutions)", not found,
      f"{len(found)} — " + "\n    ".join(found[:60]))
# addresses of services are in defaults/; these are identifiers and formats, not places the harvest reads
FORMAT = re.compile(r"doi\.org|ror\.org|orcid\.org|schemas\.|purl\.oclc\.org|www\.w3\.org|example|localhost")
urls = [f"{p.relative_to(ROOT).as_posix()}:{n} {line.strip()[:90]}" for p in FILES
        if p.suffix == ".py" and p.relative_to(ROOT).as_posix().startswith("scp-harvest/") and p.relative_to(ROOT).as_posix() not in LATER
        for n, line in enumerate(p.read_text("utf-8").splitlines(), 1)
        if re.search(r"""["']https?://[a-z0-9-]+\.""", line.split("  #")[0]) and not FORMAT.search(line)]
check("no service address in the code", not urls, "\n    ".join(urls))
check("the files are really read", len(FILES) > 30 and len(rx) > 40, (len(FILES), len(rx)))

# ---------------------------------------------------------------- 2. another institution, same code
PROBE = """
import json, sys
sys.path.insert(0, %r)
from instance import runtime as rt
import harvest_allsources_cs as m, harvest.googlenews as g, harvest.bluesky as b, scp_perimetre as G, scp_pertinence as P
import harvest.common as c
t = "Un projet de science citoyenne avec des habitants bénévoles"
r = "Dans ce projet de science citoyenne, des habitantes et habitants bénévoles récoltent des données avec les chercheuses et chercheurs pendant trois ans."
print(json.dumps({"sources": [s[0] for s in m.SOURCES], "weekly": sorted(m.LANES_HEBDO), "medium": rt.medium(), "large": rt.large(),
  "news": g._queries(), "bluesky": b.queries(), "ua": c.USER_AGENT, "contact": m.MAILTO, "ror": m.ROR_FILTER,
  "here": c.detect_institutions("Institut X, Université de Valmont"), "neighbour": c.detect_institutions("Haute école de Valmont"),
  "other": c.detect_institutions("University of Zurich"),
  "near": [rt.INST.matcher.near(x) for x in ("un atelier à Valmont", "la Haute école de Valmont", "ailleurs")],
  "fort": P.juger(t, r, affiliation="Université de Valmont").verdict, "limite": P.juger(t, r, affiliation="Valmont").verdict,
  "own": P.juger("La Fabrique citoyenne de Valmont", r, affiliation="Université de Valmont").core,
  "slugs": rt.place_slugs(), "openalex": m.run_openalex([], m.MATCHER)}))
""" % str(ROOT / "scp-harvest")


def probe(iid):
    env = {**os.environ, "SCP_CONTEXT": str(CTX), "SCP_INSTANCE": iid, "PYTHONDONTWRITEBYTECODE": "1"}
    code = PROBE.replace('"openalex": m.run_openalex([], m.MATCHER)', '"openalex": None') if iid == "pilot" else PROBE
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    check(f"{iid}: the harvest modules load", r.returncode == 0, r.stderr[-800:])
    return json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None


v, p = probe("valmont"), probe("pilot")
if v and p:
    german = re.compile(r"wissenschaft|forsch|beteiligung", re.I)
    check("French institution: no German search", not [x for x in v["medium"] + v["large"] if german.search(x)], v["medium"])
    check("French institution: French searches", "science citoyenne" in v["medium"][:3], v["medium"][:5])
    check("its own keyword is searched first", v["medium"][0] == "Fabrique citoyenne de Valmont", v["medium"][:3])
    check("its own keyword is a core term", "Fabrique citoyenne de Valmont" in v["own"], v["own"])
    check("German-English institution: both, in turn", "Bürgerwissenschaft" in p["medium"][:3] and "citizen science" in p["medium"][:3]
          and "science citoyenne" not in p["large"], p["medium"][:5])
    check("a source for another language, and a disabled one, are left out",
          "nau" in p["sources"] and "nau" not in v["sources"] and "arxiv" in p["sources"] and "arxiv" not in v["sources"], v["sources"])
    check("weekly sources come from the catalogue", v["weekly"] == ["citizenscience_eu", "crawl", "registries"], v["weekly"])
    check("news: its names, its press, its language", all("Valmont" in q[0] or "citoyen" in q[0].lower() for q in v["news"])
          and any("site:courrier.example" in q[0] for q in v["news"]) and {q[1] for q in v["news"]} == {"fr"}, v["news"][:2])
    check("user agent and contact are the institution's", "carte@univ-valmont.example" in v["ua"] and v["contact"] == "carte@univ-valmont.example"
          and "Mozilla/5.0 (Mac" not in v["ua"], v["ua"])
    check("recognised: its name; not a neighbour, not another institution",
          (v["here"], v["neighbour"], v["other"], p["other"]) == (["uvm"], [], [], ["UZH"]), (v["here"], v["neighbour"], v["other"], p["other"]))
    check("nearby: the place, not the neighbour's name", v["near"] == [True, False, False], v["near"])
    check("verdict: organisation named → fort, place only → limite", (v["fort"], v["limite"]) == ("fort", "limite"), (v["fort"], v["limite"]))
    check("no ROR: OpenAlex is not asked for everything", v["ror"] == "" and v["openalex"] == [], (v["ror"], v["openalex"]))
    check("ROR filter from the list", p["ror"].count("ror.org/") == 5, p["ror"])
    check("a search is never repeated", all(len(x) == len({y.lower() for y in x}) for x in (v["large"], v["medium"], p["large"], p["medium"])))
    check("a phrase contained in a longer one is searched once", "biodiversity citizen science" not in p["large"], "")

# ---------------------------------------------------------------- 3. no institution chosen
r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT / 'scp-harvest')!r}); import harvest.common"],
                   env={k: x for k, x in os.environ.items() if not k.startswith("SCP_")}, capture_output=True, text=True)
check("no institution chosen: refused, and says so", r.returncode != 0 and "SCP_INSTANCE" in r.stderr, r.stderr[-300:])

# ---------------------------------------------------------------- 4. no new word lists in the code
# Field vocabulary (themes, status, subtypes, media, organisations, relevance) lives in defaults/*.toml (vocab.py). What
# remains in the code is machinery: the build's French working texts and the patterns that read them back, internal codes,
# field and column names, technical words. Their number per file is a ceiling: a new list of five words or more, or a
# regular expression of three words or more, fails here — put it in defaults/ (or the institution's vocabulary file).
import ast  # noqa: E402

MACHINERY = {
    "scp-harvest/build_cartographie.py": 78, "scp-harvest/instance/config.py": 15, "scp-harvest/review.py": 16, "scp-harvest/admin_server.py": 7,
    "scp-harvest/people.py": 12, "scp-harvest/appliquer_jugements.py": 10, "scp-harvest/harvest/crawl.py": 9,
    "scp-harvest/structures.py": 9, "scp-harvest/harvest_allsources_cs.py": 6, "scp-harvest/harvest/nau.py": 5,
    "scp-harvest/integrate_daily_det.py": 4, "scp-harvest/tools/build_snf_grants_scp.py": 3,
    "scp-harvest/duplicates.py": 2, "scp-harvest/echantillon_aveugle.py": 2, "scp-harvest/harvest/common.py": 2,
    "scp-harvest/harvest/youtube.py": 2, "scp-harvest/harvest_registres_scp.py": 2,
    "scp-harvest/harvest_registries_cs.py": 2, "scp-harvest/instance/runtime.py": 2, "scp-harvest/publier.py": 2,
    "scp-harvest/scp_pertinence.py": 2, "scp-harvest/tools/build_cordis_scp.py": 2, "scp-harvest/archiver.py": 1,
    "scp-harvest/check_alertes.py": 1, "scp-harvest/connection.py": 1, "scp-harvest/harvest/crossref_ppr.py": 1,
    "scp-harvest/harvest/datacite.py": 1, "scp-harvest/harvest/europepmc.py": 1,
    "scp-harvest/harvest/feedparse.py": 1, "scp-harvest/harvest/zenodo.py": 1, "scp-harvest/instance/paths.py": 1,
    "scp-harvest/instance/xlsx.py": 1, "scp-harvest/mesure_aveugle.py": 1, "scp-harvest/rejuger_candidats.py": 1,
    "scp-harvest/reset_alertes.py": 1, "scp-harvest/retri_reservoir.py": 1, "scp-harvest/revue_perimetre.py": 1,
    "scp-harvest/revue_publie.py": 1, "scp-harvest/scp_perimetre.py": 1, "scp-harvest/vocab.py": 1,
}
_WORD = re.compile(r"[A-Za-zÀ-ÿ]{3,}")


def word_filters(path) -> int:
    n = 0
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, (ast.List, ast.Set, ast.Tuple, ast.Dict)):
            els = node.keys if isinstance(node, ast.Dict) else node.elts
            n += len([e for e in els if isinstance(e, ast.Constant) and isinstance(e.value, str)
                      and _WORD.search(e.value) and len(e.value) < 60]) >= 5
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == "re" and node.args:
            arg = node.args[0]
            if any(isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id in ("_vocab", "vocab", "_units",
                                                                                                    "units")
                   for x in ast.walk(arg)):
                continue                       # built from the vocabulary files
            pats = [x.value for x in ast.walk(arg) if isinstance(x, ast.Constant) and isinstance(x.value, str)]
            n += len({w for w in _WORD.findall(" ".join(pats)) if len(w) >= 4}) >= 3
    return n


over = []
for p in sorted(ROOT.glob("scp-harvest/**/*.py")):
    if "__pycache__" in p.parts:
        continue
    rel = p.relative_to(ROOT).as_posix()
    n, ceiling = word_filters(p), MACHINERY.get(rel, 0)
    if n > ceiling:
        over.append(f"{rel}: {n} word lists or patterns (ceiling {ceiling})")
check("no new word list or word pattern in the code (vocabulary belongs to defaults/)", not over, over)

print("test_generic: " + ("OK" if not KO else f"{KO} check(s) failed"))
sys.exit(1 if KO else 0)
