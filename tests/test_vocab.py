#!/usr/bin/env python3
"""Field vocabulary out of the code (defaults/*.toml, scp-harvest/vocab.py), offline.

  1. every file is read, every expression compiles, every list a language writes (fr, en) also has German (de) or is
     shared by all languages (all);
  2. German texts are read: a project « abgeschlossen » or « läuft noch », a « Tagung », a theme (Biodiversität im Wald,
     Gesundheitsförderung), German co-production described (« Daten wurden von Freiwilligen gesammelt »), a partner
     « in Kooperation mit », a lead « ein Projekt von »;
  3. an institution adds to and removes from a list, and adds a record, with its own vocabulary file
     (instance.toml [vocabulary] file); `instance check` refuses a wrong expression in it.

A few seconds. Exit code 1 if a check fails.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import tomllib

sys.dont_write_bytecode = True
import instances  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-vocab.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context")
H = instances.DEPOT / "scp-harvest"
sys.path.insert(0, str(H))
KO = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  →  {str(detail)[-900:]}"))
    if not ok:
        KO.append(label)


import vocab  # noqa: E402

# ------------------------------------------------------------------------------------------- 1. files
check("1 the vocabulary is valid (files read, expressions compile)", vocab.check() == [], vocab.check())
missing = []
for f in vocab.FILES:
    data = tomllib.loads((instances.DEPOT / "defaults" / f"{f}.toml").read_text("utf-8"))

    def walk(d, path):
        if not isinstance(d, dict):
            return
        langs = {k for k, v in d.items() if isinstance(v, list) and k in vocab.LANGS}
        if langs & {"fr", "en"} and not langs & {"de", "all"}:
            missing.append(f"{f}: [{'.'.join(path)}]")
        for k, v in d.items():
            if isinstance(v, dict):
                walk(v, path + (k,))
    walk(data, ())
check("1 every list written in French or English also has German (or is shared)", not missing, missing)

# ------------------------------------------------------------------------------------------- 2. German texts
import build_cartographie as B  # noqa: E402
import scp_pertinence as P  # noqa: E402

check("2 status: « abgeschlossen » ended, « läuft noch » ongoing, « 2019 bis 2023 » a period",
      bool(B.RX_TERMINE.search("Das Projekt ist abgeschlossen.")) and bool(B.RX_ENCOURS.search("Das Projekt läuft noch bis 2027"))
      and bool(B.RX_RANGE.search("Laufzeit 2019 bis 2023")))
check("2 status: « nicht abgeschlossen » is negated", bool(B.RX_NEG_AVANT.search("Das Projekt ist noch nicht ")))
check("2 subtype: a « Tagung » is an event", bool(B.RX_EVENEMENT.search(B.nrm("Tagung Citizen Science Schweiz 2025"))))
th = {k: B.terms_in(B.nrm(t), B.THEME_RX[k]) for k, t in (("enviro", "Biodiversität im Wald"),
                                                          ("sante", "Gesundheitsförderung in der Gemeinde"))}
check("2 themes: German keywords of environment and health", th["enviro"] and th["sante"], th)
pad = (" Das Projekt untersucht über drei Jahre die Entwicklung der Stadtnatur in mehreren Quartieren und vergleicht "
       "die Ergebnisse mit früheren Erhebungen aus der Region.") * 2
v = P.juger("Stadtnatur zählen", "Die Daten wurden von Freiwilligen gesammelt und anschliessend ausgewertet." + pad)
check("2 relevance: co-production described in German is noticed", "non-scientifiques" in v.motif, (v.verdict, v.motif))
check("2 organisations: « in Kooperation mit » introduces partners, « ein Projekt von » a lead",
      "in kooperation mit" in vocab.alt("organisations", "partners_intro")
      and any("projekt" in x for x in vocab.terms("organisations", "carried_by")))

# ------------------------------------------------------------------------------------------- 3. institution's file
PILOT = ROOT / "context" / "pilot"
(PILOT / "vocabulary.toml").write_text('''[status.status.ended]
add = ["fertiggestellt worden"]
remove = ["clos"]
[themes.themes.sante]
add = ["Spitex"]
[[relevance.core_patterns]]
pattern = "\\\\bquartierforschung\\\\b"
label = "recherche de quartier"
''', "utf-8")
with open(PILOT / "instance.toml", "a", encoding="utf-8") as f:
    f.write('\n[vocabulary]\nfile = "vocabulary.toml"\n')
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
ENV.update(PYTHONDONTWRITEBYTECODE="1", SCP_CONTEXT=os.environ["SCP_CONTEXT"], SCP_INSTANCE="pilot")
r = subprocess.run([sys.executable, "-c", "import vocab; e = vocab.terms('status', 'status', 'ended'); "
                    "print('fertiggestellt worden' in e, 'clos' in e, 'Spitex' in vocab.terms('themes', 'themes', 'sante'), "
                    "any(x['label'] == 'recherche de quartier' for x in vocab.records('relevance', 'core_patterns')))"],
                   cwd=H, env=ENV, capture_output=True, text=True)
check("3 the institution adds and removes terms, and adds a record", r.stdout.split() == ["True", "False", "True", "True"],
      r.stdout + r.stderr)
r = subprocess.run([sys.executable, "-m", "instance", "check"], cwd=H, env=ENV, capture_output=True, text=True)
check("3 instance check names the institution's vocabulary", r.returncode == 0 and "vocabulary.toml" in r.stdout, r.stdout[-500:])
(PILOT / "vocabulary.toml").write_text('[status.status.ended]\nadd = ["(unclosed"]\n', "utf-8")
r = subprocess.run([sys.executable, "-m", "instance", "check"], cwd=H, env=ENV, capture_output=True, text=True)
check("3 a wrong expression in the institution's vocabulary is refused", r.returncode == 1 and "(unclosed" in r.stdout,
      r.stdout[-500:])
(PILOT / "vocabulary.toml").write_text('[status.status.finished]\nadd = ["fertig"]\n', "utf-8")
r = subprocess.run([sys.executable, "-m", "instance", "check"], cwd=H, env=ENV, capture_output=True, text=True)
check("3 a list the shared vocabulary does not have is refused", r.returncode == 1 and "status.finished" in r.stdout,
      r.stdout[-500:])

print(f"\n{'FAILED: ' + ', '.join(KO) if KO else 'all vocabulary checks passed'}")
sys.exit(1 if KO else 0)
