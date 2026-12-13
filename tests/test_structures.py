#!/usr/bin/env python3
"""Structures and media proofs (scp-harvest/structures.py, connection.project_named), offline.

  1. the crawler reads a centre, lab or network page of a listed site as a structure (project pages still win);
  2. the daily integration publishes a strong structure page of a listed site as a unit or a network, with its proof;
  3. partners named in the funders' records (SNSF, CORDIS) go onto the project cards; an organisation partner of two
     published resources becomes a « partner organisation » card, linked to them; a partner of one SNSF grant waits
     for review; a partner of one CORDIS project is not proposed; an organisation of the lists is never a partner;
  4. every organisation of the lists without a card is proposed once in the review file; publish makes a unit card,
     reject is remembered;
  5. a media item naming a project of the map by its full name is proven;
  6. the build: the partner card is a « partner organisation », linked to its resources, with a translatable proof.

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

TMP = tempfile.TemporaryDirectory(prefix="scp-structures.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context")
from instance import xlsx  # noqa: E402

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


import structures  # noqa: E402
from harvest import crawl  # noqa: E402

# ------------------------------------------------------------------------------------------- 1. crawler
def kind(url, title="", text="", types=()):
    return crawl.page_kind(url, crawl.Page(title=title, text=text, lang="de", date="", types=set(types), links=[]))[0]


check("1 a centre, a lab, a network under their section are structures",
      kind("https://www.uzh.ch/zentren/citizen-science") == kind("https://www.uzh.ch/labs/urban-ecology") ==
      kind("https://www.uzh.ch/netzwerk/mitmachen/") == "structure")
check("1 a project under a centre is a project", kind("https://www.uzh.ch/zentrum/projekte/wasser") == "project")
check("1 structured data ResearchOrganization", kind("https://www.uzh.ch/x", types=["ResearchOrganization"]) == "structure")
check("1 names give the working type", (structures.work_type("Netzwerk Bürgerwissenschaft"),
                                        structures.work_type("Datenplattform Stadtnatur"),
                                        structures.work_type("Zentrum für Partizipation")) ==
      ("réseau", "infrastructure", "unité"))

# ------------------------------------------------------------------------------------------- 2-3. integration
code, out = run("-m", "instance", "init")
for f in (instances.DEPOT / "tests" / "fixtures" / "uzh").glob("*.json"):
    shutil.copyfile(f, D / f.name)
FORT = {"scp_verdict": "fort", "scp_evidence": "strong", "scp_motif": "terme cœur : Citizen Science", "scp_score": 0.9}
UZH = {"organisation": "UZH", "outside_lists": False, "found_via": "sitemap-page", "reader": 2}
SNF = {"organisation": "UZH", "proof": "SNSF grant record: Universität Zürich is the research institution or a "
                                      "participant's affiliation"}
PRO = {"name": "Verein Stadtnatur Zürich", "role": "practice partner", "how": "snsf", "country": "Switzerland"}
CAND = {"candidats": {
    "project": [
        dict(FORT, id="s-1", type="structure", title="Netzwerk Bürgerwissenschaft Zürich",
             url="https://www.uzh.ch/netzwerk/buergerwissenschaft", source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="p-1", type="project", title="Igel im Quartier", url="https://data.snf.ch/grants/grant/11",
             source="FNS/SNSF", connection=SNF, partners=[PRO, {"name": "Universität Zürich", "role": "project partner",
                                                               "how": "snsf"}]),
        dict(FORT, id="p-2", type="project", title="Fledermäuse zählen", url="https://data.snf.ch/grants/grant/12",
             source="FNS/SNSF", connection=SNF, partners=[PRO, {"name": "Naturmuseum Olten", "role": "project partner",
                                                               "how": "snsf"}]),
        dict(FORT, id="p-3", type="project", title="Open Seas Observatory", url="https://cordis.europa.eu/project/id/9",
             source="CORDIS (UE)", connection={"organisation": "UZH", "proof": "CORDIS project record: Universität "
                                                                                "Zürich is a participant"},
             partners=[{"name": "Instituto do Mar", "role": "participant", "how": "cordis", "country": "PT"}])],
    "media": [
        dict(FORT, id="m-1", type="news", title="Wie Freiwillige Fledermäuse zählen",
             snippet="Das Projekt Fledermäuse zählen sucht Helfende.", url="https://zeitung.example/fledermaus",
             source="Google News")]},
    "stats": {}}
(D / "cs_allsources_candidats.json").write_text(json.dumps(CAND, ensure_ascii=False), "utf-8")
# a grant the cron published before people and partners were read: completed from the SNSF snapshot
src = json.loads((D / "cartographie_donnees.json").read_text("utf-8"))
src["entities"].append({"id": "csp-090", "type": "projet", "name": "Alter Subside", "institution": "UZH", "people": [],
                        "url": "https://data.snf.ch/grants/grant/90", "source_run": "daily_2031-01-01"})
(D / "cartographie_donnees.json").write_text(json.dumps(src, ensure_ascii=False), "utf-8")
(D / "snapshots").mkdir(exist_ok=True)
(D / "snapshots" / "snf_grants.json").write_text(json.dumps([{
    "url": "https://data.snf.ch/grants/grant/90", "title": "Alter Subside",
    "people": [{"name": "Lina Alt", "role": "applicant", "organisation": "UZH"}],
    "partners": [{"name": "Pro Igel Schweiz", "role": "practice partner", "how": "snsf"}]}]), "utf-8")
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-02")
ents = read("cartographie_donnees.json")["entities"]
by = {e["name"]: e for e in ents}
check("2 the integration runs", code == 0, out)
net = by.get("Netzwerk Bürgerwissenschaft Zürich", {})
check("2 a strong structure page of a listed site is published as a network, with its proof",
      net.get("type") == "réseau" and "page on uzh.ch, a site of the list" in net.get("evidence", ""), net)
check("3 partners go onto the project card, never an organisation of the lists",
      [p["name"] for p in by.get("Igel im Quartier", {}).get("partners") or []] == ["Verein Stadtnatur Zürich"],
      by.get("Igel im Quartier"))
old = by.get("Alter Subside", {})
check("3 a card published before gets its people and partners from the snapshot",
      old.get("people") == ["Lina Alt"] and [p["name"] for p in old.get("partners") or []] == ["Pro Igel Schweiz"], old)
vs = by.get("Verein Stadtnatur Zürich", {})
check("3 partner of two resources: a partner organisation card, linked to both",
      vs.get("type") == "unité" and vs.get("domain") == "Partenaire externe" and len(vs.get("partner_of") or []) == 2
      and vs.get("evidence") == "Partner of 2 resources of the map in their funders' records (SNSF)", vs)
waiting = {c["name"]: c for c in read(structures.CANDIDATES)["structures"]}
check("3 partner of one SNSF grant: review; of one CORDIS project: not proposed",
      "Naturmuseum Olten" in waiting and "Instituto do Mar" not in waiting and "Instituto do Mar" not in by, list(waiting))
check("3 placeholders of the funders' data are never names; capitals are written in ordinary case",
      not structures.usable("Unassignable – NA") and structures.display("UNIVERSITEIT TWENTE") == "Universiteit Twente"
      and structures.display("VEREIN FUR ECSA EV") == "Verein fur ECSA EV")
c = structures.Candidate("x", "Consortium Member", resources={"a": {"how": "cordis"}, "b": {"how": "cordis"}})
check("3 a partner known only from CORDIS, even of two projects, waits for review", c.decision()[0] == "review",
      c.decision())
check("4 every organisation of the lists without a card is proposed",
      {c["name"] for c in waiting.values() if c["kind"] == "listed"} >= {"Universität Zürich", "Universitätsspital Zürich"},
      list(waiting))
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-03")
# (the project was published the same morning, after the media items: the item is proven the next morning)
med = [m for m in read("cs_media_evenements.json")["items"] if m.get("url") == "https://zeitung.example/fledermaus"]
check("5 a media item naming a project of the map is proven",
      med and "Fledermäuse zählen" in (med[0].get("connection") or {}).get("proof", ""), out)
again = [e for e in read("cartographie_donnees.json")["entities"] if e.get("name") == "Verein Stadtnatur Zürich"]
check("3 a second run adds nothing twice", code == 0 and len(again) == 1, out)

# ------------------------------------------------------------------------------------------- 4. review
code, out = run("review.py", "export", "--out", str(ROOT / "review.xlsx"))
sheets = {s.name: s for s in xlsx.read(ROOT / "review.xlsx")}
rows = sheets["To decide"].rows
head = {v: c for c, v in rows[0].cells.items()}
srows = {r.cells.get(head["Title"]): r for r in rows[1:] if r.cells.get(head["Type"]) == "structure"}
check("4 the review file lists the structures", code == 0 and {"Naturmuseum Olten", "Universitätsspital Zürich"} <= set(srows),
      out + str(list(srows)))
table = [[c.get(i, "") for i in range(len(rows[0].cells))] for c in (r.cells for r in rows)]
for r in table[1:]:
    if r[head["Title"]] == "Universitätsspital Zürich":
        r[head["Decision"]] = "reject"
    if r[head["Title"]] == "Universitätsklinik Balgrist":
        r[head["Decision"]] = "publish"
    if r[head["Title"]] == "Naturmuseum Olten":
        r[head["Decision"]] = "publish"
pubt = [[c.get(i, "") for i in range(len(sheets["Published automatically"].rows[0].cells))]
        for c in (r.cells for r in sheets["Published automatically"].rows)]
readme = [[r.cells.get(0, "")] for r in sheets["Read me"].rows]
xlsx.write(ROOT / "filled.xlsx", [{"name": "To decide", "header": table[0], "rows": table[1:]},
                                  {"name": "Published automatically", "header": pubt[0], "rows": pubt[1:]},
                                  {"name": "Read me", "header": readme[0], "rows": readme[1:]}])
code, out = run("review.py", "import", str(ROOT / "filled.xlsx"))
by = {e["name"]: e for e in read("cartographie_donnees.json")["entities"]}
check("4 publish: a unit card for the listed site, with the review as proof",
      code == 0 and by.get("Universitätsklinik Balgrist", {}).get("type") == "unité"
      and "confirmed at the review" in by["Universitätsklinik Balgrist"].get("evidence", ""), out[-800:])
check("4 publish: the partner of one grant becomes a partner card",
      by.get("Naturmuseum Olten", {}).get("domain") == "Partenaire externe" and by["Naturmuseum Olten"].get("partner_of"),
      by.get("Naturmuseum Olten"))
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-04")
left = {c["name"] for c in read(structures.CANDIDATES)["structures"]}
check("4 rejected or published structures are not proposed again",
      not left & {"Universitätsspital Zürich", "Universitätsklinik Balgrist", "Naturmuseum Olten"}, left)

# ------------------------------------------------------------------------------------------- 6. build
code, out = run("build_cartographie.py")
web = D / "web" / "data" / "cartographie.json"
check("6 the build runs", code == 0 and web.exists(), out[-1500:])
if web.exists():
    d = json.loads(web.read_text("utf-8"))
    cards = {e["name"]: e for e in d["entities"]}
    vs = cards.get("Verein Stadtnatur Zürich", {})
    check("6 the partner card is a partner organisation", vs.get("type") == "structure"
          and vs.get("subtype") == "organisation partenaire", {k: vs.get(k) for k in ("type", "subtype", "pole")})
    ids = {cards[n]["id"] for n in ("Igel im Quartier", "Fledermäuse zählen") if n in cards}
    check("6 it is linked to both projects", len(ids) == 2 and ids <= {x["id"] for x in vs.get("xlinks") or []},
          vs.get("xlinks"))
    ev = vs.get("i18n", {}).get("evidence") or {}
    check("6 its proof is translatable", ev.get("parts", [{}])[0].get("code") == "partnerOf", ev)
    check("6 the network page is a structure of subtype network",
          cards.get("Netzwerk Bürgerwissenschaft Zürich", {}).get("subtype") == "réseau",
          cards.get("Netzwerk Bürgerwissenschaft Zürich", {}).get("subtype"))

print(f"\n{'FAILED: ' + ', '.join(KO) if KO else 'all structure checks passed'}")
sys.exit(1 if KO else 0)
