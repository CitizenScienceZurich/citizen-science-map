#!/usr/bin/env python3
"""People (scp-harvest/people.py), offline: who becomes a person card, on what proof, and what waits for review.

  1. names: « Muster, Anna » = « Prof. Dr. Anna Muster »; words that start a sentence or name an organisation are not
     names;
  2. pages: the name after a label (project lead, team, contact), structured data; a menu entry « Kontakt » without a
     colon is not a label; a name is confirmed by the person's e-mail address or a link to their profile;
  3. OpenAlex: only authors whose own affiliation is a listed organisation are tied, with the department as printed
     (no e-mail address);
  4. the researcher list (instance.toml [people] file) is read and checked: a wrong ORCID or an organisation outside
     the lists refuses the configuration, with the row;
  5. the daily integration: SNSF people and people named on a listed site go onto the project card; a person tied on
     two resources becomes a card with its proof; one resource or unconfirmed pages wait for review; nothing twice;
  6. the review file lists those people; publish makes a card, reject is remembered (never proposed again) without
     hiding any page; the build shows the cards, linked to their resources, with a translatable proof.

About fifteen seconds. Exit code 1 if a check fails.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import instances  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-people.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context")
from instance import xlsx  # noqa: E402

PILOT = ROOT / "context" / "pilot"
xlsx.write(PILOT / "researchers.xlsx", [{"name": "People", "header": ["Name", "ORCID", "Organisation", "Profile"],
                                         "rows": [["Rosa Liste", "0000-0001-0000-0001", "Universität Zürich",
                                                   "https://www.uzh.ch/people/rosa-liste"]]}])
with open(PILOT / "instance.toml", "a", encoding="utf-8") as f:
    f.write('\n[people]\nfile = "researchers.xlsx"\n')

H = instances.DEPOT / "scp-harvest"
sys.path.insert(0, str(H))
D = ROOT / "data"
os.environ["SCP_DATA"] = str(D)
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
ENV.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", SCP_CONTEXT=os.environ["SCP_CONTEXT"],
           SCP_INSTANCE="pilot", SCP_DATA=str(D))
KO = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  →  {str(detail)[-900:]}"))
    if not ok:
        KO.append(label)


def run(*args):
    r = subprocess.run([sys.executable, *args], cwd=H, env=ENV, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr


def read(name):
    return json.loads((D / name).read_text("utf-8"))


import people  # noqa: E402

# ------------------------------------------------------------------------------------------- 1. names
check("1 « Muster, Anna » and « Prof. Dr. Anna Muster » are one person",
      people.key("Muster, Anna") == people.key("Prof. Dr. Anna Muster") == people.key("anna MUSTER"))
check("1 display form drops titles and turns « Last, First »",
      people.clean("Muster, Anna") == "Anna Muster" and people.clean("Prof. Dr. Anna Muster") == "Anna Muster",
      (people.clean("Muster, Anna"), people.clean("Prof. Dr. Anna Muster")))
check("1 not names: menu words, organisations, one word, digits",
      not any(people.plausible(n) for n in ("Impressum Datenschutz", "Universität Zürich", "Muster", "Raum 2.14 Nord")),
      [n for n in ("Impressum Datenschutz", "Universität Zürich", "Muster", "Raum 2.14 Nord") if people.plausible(n)])
check("1 names: particles, hyphens, apostrophes",
      all(people.plausible(n) for n in ("Hans von Matt", "Marie-Claire O'Neill", "Émilie Dupraz-Évêque", "Li Wei")))

# ------------------------------------------------------------------------------------------- 2. pages
HTML = '''<html><head><script type="application/ld+json">{"@type":"ResearchProject","member":[{"@type":"Person",
"name":"Beat Beispiel","sameAs":"https://orcid.org/0000-0001-2345-6789"}]}</script></head><body>
Kontakt Impressum Datenschutz. Projektleitung: Prof. Dr. Anna Muster (Institut für Epidemiologie), Dr. Hans von Matt
und Lea Meier. Laufzeit 2022–2024. Kontakt: Sarah Kühne, Universität Zürich.
<a href="mailto:sarah.kuehne@example.org">E-Mail</a> Responsable du projet : Pr Émilie Dupraz-Évêque.
This can lead to Better Outcomes.</body></html>'''
import re  # noqa: E402
TEXT = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", HTML))
blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', HTML, re.S)]
found = {p["name"]: p for p in people.on_page(TEXT, HTML, [("https://www.uzh.ch/de/people/anna-muster", "Anna Muster")], blocks)}
check("2 leads after « Projektleitung: », titles and brackets skipped",
      {"Anna Muster", "Hans von Matt", "Lea Meier"} <= set(found) and found["Anna Muster"]["role"] == "lead", found)
check("2 « Kontakt: » with a colon is a label, the menu entry is not",
      found.get("Sarah Kühne", {}).get("role") == "contact" and "Impressum Datenschutz" not in found, found)
check("2 French label, accents", "Émilie Dupraz-Évêque" in found, found)
check("2 structured data: a sure name with its ORCID",
      found.get("Beat Beispiel", {}).get("sure") and found["Beat Beispiel"].get("orcid") == "0000-0001-2345-6789", found)
check("2 confirmed by a profile link or the e-mail address (ü written ue), not otherwise",
      found["Anna Muster"]["sure"] and found["Sarah Kühne"]["sure"] and not found["Lea Meier"]["sure"], found)
check("2 an ordinary sentence gives no name", "Better Outcomes" not in found, found)

# ------------------------------------------------------------------------------------------- 3. OpenAlex
WORK = {"authorships": [
    {"author": {"display_name": "Anna Muster", "orcid": "https://orcid.org/0000-0002-1111-2222", "id": "https://openalex.org/A1"},
     "institutions": [{"ror": "https://ror.org/02crff812", "display_name": "University of Zurich"}],
     "raw_affiliation_strings": ["Department of Geography, University of Zurich, Switzerland (anna.muster@uzh.ch)"]},
    {"author": {"display_name": "Otto Anderswo", "id": "https://openalex.org/A2"},
     "institutions": [{"ror": "https://ror.org/05a28rw58", "display_name": "ETH Zurich"}]},
    {"author": {"display_name": "Nora Klinger", "id": "https://openalex.org/A3"},
     "institutions": [{"display_name": "University Hospital Zurich"}]}]}
tied = {a["name"]: a for a in people.from_openalex(WORK)}
check("3 authors of listed organisations only (by ROR, or by name without ROR)",
      set(tied) == {"Anna Muster", "Nora Klinger"} and tied["Nora Klinger"]["organisations"] == ["USZ"], tied)
check("3 ORCID, OpenAlex id and the department as printed, without e-mail",
      tied["Anna Muster"]["orcid"] == "0000-0002-1111-2222" and tied["Anna Muster"]["openalex"] == "A1"
      and tied["Anna Muster"]["affiliation"] == "Department of Geography, University of Zurich, Switzerland", tied)

# ------------------------------------------------------------------------------------------- 4. researcher list
code, out = run("-m", "instance", "check")
check("4 the researcher list is read", code == 0 and "researcher list: 1 people" in out, out)
from instance import config  # noqa: E402
xlsx.write(PILOT / "bad.xlsx", [{"name": "People", "header": ["Name", "ORCID", "Organisation"],
                                 "rows": [["Ada Fehler", "1234", "UZH"], ["Bea Fremd", "", "Musterbank AG"]]}])
try:
    config.read_people(PILOT / "bad.xlsx", "", config.load("pilot").organisations)
    check("4 a wrong ORCID and an unknown organisation are refused, with the row", False, "accepted")
except Exception as exc:  # noqa: BLE001
    check("4 a wrong ORCID and an unknown organisation are refused, with the row",
          "row 2" in str(exc) and "ORCID" in str(exc) and "row 3" in str(exc) and "Musterbank" in str(exc), exc)

# ------------------------------------------------------------------------------------------- 5. daily integration
code, out = run("-m", "instance", "init")
for f in (instances.DEPOT / "tests" / "fixtures" / "uzh").glob("*.json"):
    shutil.copyfile(f, D / f.name)
FORT = {"scp_verdict": "fort", "scp_evidence": "strong", "scp_motif": "terme cœur : Citizen Science", "scp_score": 0.9}
UZH = {"organisation": "UZH", "outside_lists": False, "found_via": "sitemap-page", "reader": 2}
ATT = {"statut": "atteste", "preuve": "OpenAlex : auteur·e rattaché·e à Universität Zürich"}
MUSTER = {"name": "Mara Quelle", "orcid": "0000-0002-3333-4444", "openalex": "A7", "organisations": ["UZH"],
          "affiliation": "Department of Geography, University of Zurich"}
CAND = {"candidats": {
    "project": [
        dict(FORT, id="p-snf", type="project", title="Wasser zählen", url="https://data.snf.ch/grants/grant/1",
             source="FNS/SNSF", connection={"organisation": "UZH", "proof": "SNSF grant record: Universität Zürich is "
                                                                         "the research institution or a participant's affiliation"},
             persons=[{"name": "Mara Quelle", "role": "applicant", "organisation": "UZH", "orcid": "0000-0002-3333-4444",
                       "how": "snsf", "sure": True},
                      {"name": "Carla Einmal", "role": "co-applicant", "organisation": "UZH", "how": "snsf", "sure": True}]),
        dict(FORT, id="p-page", type="project", title="Stadtvögel melden", url="https://www.uzh.ch/projekte/stadtvoegel",
             source="Site uzh.ch", crawl=dict(UZH, people=[{"name": "Lea Meier", "role": "lead", "sure": False}])),
        dict(FORT, id="p-page2", type="project", title="Flechten am Baum", url="https://www.uzh.ch/projekte/flechten",
             source="Site uzh.ch", crawl=dict(UZH, people=[{"name": "Lea Meier", "role": "contact", "sure": False}]))],
    "corpus": [
        dict(FORT, id="d-1", type="publication", title="Counting water with volunteers", url="https://doi.org/10.9/w1",
             doi="10.9/w1", source="OpenAlex", year=2030, scp_perimetre=dict(ATT, auteurs_lies=[MUSTER])),
        dict(FORT, id="d-2", type="publication", title="Citizen hydrology at scale", url="https://doi.org/10.9/w2",
             doi="10.9/w2", source="OpenAlex", year=2031, scp_perimetre=ATT, authorships=[MUSTER])]},
    "stats": {}}
(D / "cs_allsources_candidats.json").write_text(json.dumps(CAND, ensure_ascii=False), "utf-8")
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-02")
ents = read("cartographie_donnees.json")["entities"]
by = {e["name"]: e for e in ents}
check("5 the integration runs", code == 0, out)
snf = by.get("Wasser zählen", {})
check("5 SNSF applicants go onto the project card (names and ties)",
      snf.get("people") == ["Mara Quelle", "Carla Einmal"] and len(snf.get("persons") or []) == 2, snf)
check("5 a person named on a listed site goes onto the card", by.get("Stadtvögel melden", {}).get("people") == ["Lea Meier"],
      by.get("Stadtvögel melden"))
pubs = read("cs_corpus_publications.json")["publications"]
check("5 publications keep their tied authors", sum(1 for p in pubs if p.get("authorships")) == 2, pubs)
cards = [e for e in ents if e.get("type") == "personne"]
names = {e["name"] for e in cards}
check("5 a person tied on three resources (SNSF + two publications) is a card", "Mara Quelle" in names, names)
check("5 the researcher list is published, with its profile",
      by.get("Rosa Liste", {}).get("url") == "https://www.uzh.ch/people/rosa-liste", by.get("Rosa Liste"))
check("5 one resource, or pages never confirmed: not published", not names & {"Carla Einmal", "Lea Meier"}, names)
am = by.get("Mara Quelle", {})
check("5 the card: proof, ORCID, OpenAlex, organisation, printed department",
      am.get("evidence") == "Tied to Universität Zürich on 3 resources of the map" and am.get("orcid") == "0000-0002-3333-4444"
      and am.get("oa_id") == "A7" and am.get("institution") == "UZH"
      and am.get("affiliation") == "Department of Geography, University of Zurich", am)
waiting = {c["name"]: c for c in read(people.CANDIDATES)["people"]}
check("5 the others wait for the review file, with the reason",
      set(waiting) == {"Carla Einmal", "Lea Meier"} and "one resource" in waiting["Carla Einmal"]["why"]
      and "never confirmed" in waiting["Lea Meier"]["why"], waiting)
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-03")
again = [e for e in read("cartographie_donnees.json")["entities"] if e.get("type") == "personne"]
check("5 a second run adds nobody twice", code == 0 and len(again) == len(cards), [e["name"] for e in again])

# ------------------------------------------------------------------------------------------- 6. review and build
code, out = run("review.py", "export", "--out", str(ROOT / "review.xlsx"))
sheets = {s.name: s for s in xlsx.read(ROOT / "review.xlsx")}
rows = sheets["To decide"].rows
head = {v: c for c, v in rows[0].cells.items()}
prow = {r.cells.get(head["Title"]): r for r in rows[1:] if r.cells.get(head["Type"]) == "person"}
check("6 the review file lists the waiting people", code == 0 and set(prow) == {"Carla Einmal", "Lea Meier"}, out)
check("6 a person row says where the person was found",
      "Wasser zählen" in prow["Carla Einmal"].cells.get(head["Summary"], ""), prow["Carla Einmal"].cells)
pub_rows = {r.cells.get(3): r for r in sheets["Published automatically"].rows[1:]}
check("6 the person cards the cron published are listed for checking",
      pub_rows.get("Mara Quelle") is not None and pub_rows["Mara Quelle"].cells.get(2) == "person", list(pub_rows))
table = [[c.get(i, "") for i in range(len(rows[0].cells))] for c in (r.cells for r in rows)]
for r in table[1:]:
    if r[head["Title"]] == "Carla Einmal":
        r[head["Decision"]] = "publish"
    if r[head["Title"]] == "Lea Meier":
        r[head["Decision"]] = "reject"
        r[head["Note"]] = "Sekretariat, nicht Projektleitung"
pubt = [[c.get(i, "") for i in range(len(sheets["Published automatically"].rows[0].cells))]
        for c in (r.cells for r in sheets["Published automatically"].rows)]
readme = [[r.cells.get(0, "")] for r in sheets["Read me"].rows]
xlsx.write(ROOT / "filled.xlsx", [{"name": "To decide", "header": table[0], "rows": table[1:]},
                                  {"name": "Published automatically", "header": pubt[0], "rows": pubt[1:]},
                                  {"name": "Read me", "header": readme[0], "rows": readme[1:]}])
code, out = run("review.py", "import", str(ROOT / "filled.xlsx"))
ents = read("cartographie_donnees.json")["entities"]
by = {e["name"]: e for e in ents}
check("6 publish: a person card with the review as proof",
      code == 0 and by.get("Carla Einmal", {}).get("type") == "personne"
      and by["Carla Einmal"].get("evidence", "").startswith("Published at the review of"), out[-800:])
ec = read("cs_allsources_ecartes.json")["items"]
check("6 reject: remembered by the person's key, without an address that would hide a page",
      any(x.get("person_key") == people.key("Lea Meier") and not x.get("url") for x in ec), ec)
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-04")
check("6 a rejected person is not proposed again",
      "Lea Meier" not in {c["name"] for c in read(people.CANDIDATES)["people"]}, read(people.CANDIDATES))
code, out = run("build_cartographie.py")
web = D / "web" / "data" / "cartographie.json"
check("6 the build runs", code == 0 and web.exists(), out[-1500:])
if web.exists():
    d = json.loads(web.read_text("utf-8"))
    cards = {e["name"]: e for e in d["entities"] if e["type"] == "personne"}
    check("6 the person cards are published", {"Mara Quelle", "Carla Einmal", "Rosa Liste"} <= set(cards), list(cards))
    linked = [e for e in d["entities"] if e["type"] != "personne" and "Mara Quelle" in (e.get("people") or [])]
    check("6 the person is linked to the grant and to both publications",
          {e["name"] for e in linked} >= {"Wasser zählen", "Counting water with volunteers", "Citizen hydrology at scale"},
          [e["name"] for e in linked])
    ev = (cards.get("Mara Quelle") or {}).get("i18n", {}).get("evidence") or {}
    check("6 the proof is translatable (code personTied, written in English)",
          ev.get("lang") == "en" and ev.get("parts", [{}])[0].get("code") == "personTied", ev)
    check("6 a person's profile link: ORCID or OpenAlex when the list gives none",
          (cards.get("Mara Quelle") or {}).get("url") in ("https://openalex.org/A7", "https://orcid.org/0000-0002-3333-4444"),
          cards.get("Mara Quelle"))

print(f"\n{'FAILED: ' + ', '.join(KO) if KO else 'all people checks passed'}")
sys.exit(1 if KO else 0)
