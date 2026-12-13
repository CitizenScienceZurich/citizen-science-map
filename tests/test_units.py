#!/usr/bin/env python3
"""Units of an institution come from its instance.toml (scp-harvest/units.py), offline: the build of a French-speaking
institution that is not the pilot, with its own faculties, a hospital and a centre, attributes its cards to them.

  1. meta.poles: the institution's units in order, then external partners and « <short name> – rattachement non
     identifié », each with its key;
  2. a faculty named in the unit field leads; a field word alone counts only when nothing precise is named;
  3. medicine–hospital rule: the faculty of medicine named as a whole with the hospital → the hospital leads, the
     faculty is a partner;
  4. the institution's own name is never an external organisation; another university is (« External partners »);
  5. the perimeter is the institution's short name, or « Hôpital universitaire » for a card of its hospital;
  6. a card with no clue falls back on « <short name> – rattachement non identifié ».

A few seconds. Exit code 1 if a check fails.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import instances  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-units.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context", "valmont")
from instance import xlsx  # noqa: E402

V = ROOT / "context" / "valmont"
xlsx.write(V / "liste.xlsx", [{"name": "Liste", "header": ["Structure", "Lien"], "rows": [
    ["Université de Valmont", "https://www.univ-valmont.example"],
    ["Hôpital universitaire de Valmont", "https://www.huv.example"],
    ["Blog du Laboratoire citoyen", "https://blog.labo.example/valmont"]]}])
toml = (V / "instance.toml").read_text("utf-8")
toml = toml.replace('[recognition]', '''[[organisations]]
match = "Hôpital universitaire de Valmont"
id = "huv"
names = ["Hôpital universitaire de Valmont", "HUV"]
unit = "hospital"
[recognition]''', 1)
toml += '''
[[units]]
id = "science"
label = { fr = "Faculté des sciences", en = "Faculty of Science" }
terms = ["Faculté des sciences", "Institut des sciences de l'environnement", "ISEV"]
weak_terms = ["biolog"]
[[units]]
id = "medicine"
label = { fr = "Faculté de médecine", en = "Faculty of Medicine" }
terms = ["Faculté de médecine", "Institut de santé publique"]
weak_terms = ["médecine"]
faculty_names = ["Faculté de médecine"]
[[units]]
id = "lab"
label = { fr = "Laboratoire citoyen", en = "Citizen lab" }
kind = "centre"
terms = ["Laboratoire citoyen"]
[[units]]
id = "hospital"
label = { fr = "Hôpital universitaire", en = "University hospital" }
academic_home = "medicine"
terms = ["Hôpital universitaire de Valmont", "HUV"]
'''
(V / "instance.toml").write_text(toml, "utf-8")

H = instances.DEPOT / "scp-harvest"
D = ROOT / "data"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
ENV.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", SCP_CONTEXT=os.environ["SCP_CONTEXT"],
           SCP_INSTANCE="valmont", SCP_DATA=str(D))
KO = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  →  {str(detail)[-900:]}"))
    if not ok:
        KO.append(label)


def run(*args):
    r = subprocess.run([sys.executable, *args], cwd=H, env=ENV, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr


code, out = run("-m", "instance", "check")
check("0 the configuration with units is valid", code == 0, out)
run("-m", "instance", "init")
CARD = {"type": "projet", "confidence": 0.85, "source_run": "test", "people": [], "evidence": "test", "theme": "formes",
        "url": "https://www.univ-valmont.example/projets/"}
ents = [
    dict(CARD, id="csp-001", name="Abeilles des toits", institution="uvm",
         faculty="Institut des sciences de l'environnement", affiliation="Université de Valmont",
         description="Des habitant·es comptent les abeilles.", url=CARD["url"] + "abeilles"),
    dict(CARD, id="csp-002", name="Patients partenaires", institution="huv",
         affiliation="Faculté de médecine ; Hôpital universitaire de Valmont",
         description="Recherche avec des patient·es.", url=CARD["url"] + "patients"),
    dict(CARD, id="csp-003", name="Mémoires de quartier", institution="uvm", faculty="Laboratoire citoyen",
         affiliation="Université de Valmont ; Université de Montbrison",
         description="Un projet mené avec l'Université de Montbrison.", url=CARD["url"] + "memoires"),
    dict(CARD, id="csp-004", name="Atelier ouvert", institution="uvm", description="Un atelier ouvert à toutes et tous.",
         url=CARD["url"] + "atelier"),
    dict(CARD, id="csp-005", name="Biologie de la rue", institution="uvm", affiliation="Biologie urbaine, Université de Valmont",
         description="Observations de biologie urbaine.", url=CARD["url"] + "rue"),
]
(D / "cartographie_donnees.json").write_text(json.dumps({"meta": {}, "entities": ents}, ensure_ascii=False), "utf-8")
code, out = run("build_cartographie.py")
web = D / "web" / "data" / "cartographie.json"
check("0 the build runs", code == 0 and web.exists(), out[-1500:])
if web.exists():
    d = json.loads(web.read_text("utf-8"))
    poles = [(p["label"], p.get("key")) for p in d["meta"]["poles"]]
    check("1 meta.poles: the institution's units in order, then external partners and the fallback, with keys",
          poles == [("Faculté des sciences", "science"), ("Faculté de médecine", "medicine"), ("Laboratoire citoyen", "lab"),
                    ("Hôpital universitaire", "hospital"), ("Partenaires externes", "external"),
                    ("UVM – rattachement non identifié", "unidentified")], poles)
    by = {e["name"]: e for e in d["entities"]}
    a = by.get("Abeilles des toits", {})
    check("2 an institute named in the unit field: its faculty leads", a.get("pole") == "Faculté des sciences",
          {k: a.get(k) for k in ("pole", "poles", "pole_basis")})
    b = by.get("Patients partenaires", {})
    check("3 the faculty named as a whole with the hospital: the hospital leads, the faculty is a partner",
          b.get("pole") == "Hôpital universitaire" and "Faculté de médecine" in (b.get("poles") or []),
          {k: b.get(k) for k in ("pole", "poles", "pole_basis")})
    c = by.get("Mémoires de quartier", {})
    check("4 the centre leads; another university is an external partner",
          c.get("pole") == "Laboratoire citoyen" and "Partenaires externes" in (c.get("poles") or []),
          {k: c.get(k) for k in ("pole", "poles", "pole_basis")})
    check("4 the institution's own name is never external",
          "Partenaires externes" not in (a.get("poles") or []) and "Partenaires externes" not in
          (by.get("Biologie de la rue", {}).get("poles") or []), (a.get("poles"), by.get("Biologie de la rue", {}).get("poles")))
    check("5 perimeter: the institution's short name, or the hospital",
          a.get("institution") == "UVM" and b.get("institution") == "Hôpital universitaire", (a.get("institution"),
                                                                                              b.get("institution")))
    n = by.get("Atelier ouvert", {})
    check("6 no clue: « UVM – rattachement non identifié », and the explanation names UVM",
          n.get("pole") == "UVM – rattachement non identifié" and "UZH" not in json.dumps(n, ensure_ascii=False)
          and "rattachement UVM non identifié" in n.get("pole_basis", ""), {k: n.get(k) for k in ("pole", "pole_basis")})
    r = by.get("Biologie de la rue", {})
    check("2 a field word alone (in the affiliation) counts when nothing precise is named", r.get("pole") == "Faculté des sciences",
          {k: r.get(k) for k in ("pole", "pole_basis")})

print(f"\n{'FAILED: ' + ', '.join(KO) if KO else 'all unit checks passed'}")
sys.exit(1 if KO else 0)
