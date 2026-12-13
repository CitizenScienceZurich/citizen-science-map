#!/usr/bin/env python3
"""Publication rule and review file (scp-harvest/connection.py, integrate_daily_det.py, review.py), offline.

  1. the cron publishes a strong project found on a listed site, with its proof; it leaves the rest for review;
  2. `review.py export` writes a workbook with what is left to decide and what the cron published;
  3. a filled-in file is refused whole when one decision is unknown or one row cannot be found again, and a dry run
     writes nothing;
  4. `review.py import` applies the decisions: published, published as borderline, rejected (not asked again), removal
     of a card the cron published (traced correction, the source is untouched), undecided rows asked again;
  5. the build publishes the new cards and lists the removal;
  6. duplicates: the same page in another language is never a second card nor a second row (address without its
     language part, or the language versions a page announces), and a similar title is flagged, not decided.

The code is run from the repository; the data live in a temporary folder. About twenty seconds. Exit code 1 if a check
fails.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import instances  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-review.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context")
from instance import xlsx  # noqa: E402

H = instances.DEPOT / "scp-harvest"
D = ROOT / "data"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
ENV.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", SCP_CONTEXT=os.environ["SCP_CONTEXT"],
           SCP_INSTANCE=os.environ["SCP_INSTANCE"], SCP_DATA=str(D))
KO = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  →  {str(detail)[-600:]}"))
    if not ok:
        KO.append(label)


def run(*args):
    r = subprocess.run([sys.executable, *args], cwd=H, env=ENV, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr


def read(name):
    return json.loads((D / name).read_text("utf-8"))


def fingerprint():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(D.glob("*.json"))}


code, out = run("-m", "instance", "init")
if code:
    print(out)
    sys.exit(2)
for f in (instances.DEPOT / "tests" / "fixtures" / "uzh").glob("*.json"):
    shutil.copyfile(f, D / f.name)

# ------------------------------------------------------------------------------------------- 1. the daily rule
FORT = {"scp_verdict": "fort", "scp_evidence": "strong", "scp_motif": "terme cœur : Citizen Science", "scp_score": 0.9}
UZH = {"organisation": "UZH", "outside_lists": False, "found_via": "sitemap-page"}
CANDIDATES = {"candidats": {
    "project": [
        dict(FORT, id="p-auto", type="project", title="Stadtnatur zählen", url="https://www.uzh.ch/projekte/stadtnatur",
             abstract="Freiwillige zählen Tiere in der Stadt.", source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="p-auto-en", type="project", title="Counting urban nature",
             url="https://www.uzh.ch/en/projekte/stadtnatur/", source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="p-de", type="project", title="Akademie Digital Citizen", url="https://www.uzh.ch/de/projekte/akademie",
             scp_verdict="limite", scp_score=0.5, source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="p-en", type="project", title="Digital Citizen Academy", url="https://www.uzh.ch/en/projekte/akademie.html",
             scp_verdict="limite", scp_score=0.45, source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="t-en", type="training", title="Course in citizen science", url="https://www.uzh.ch/en/courses/cs",
             scp_verdict="limite", scp_score=0.35, source="Site uzh.ch",
             crawl=dict(UZH, alternates=["https://www.uzh.ch/kurse/bw"])),
        dict(FORT, id="p-sim", type="project", title="Stadtnatur zählen – Freiwillige in Zürich",
             url="https://registry.example/stadtnatur", scp_verdict="limite", scp_score=0.2, source="Schweiz forscht"),
        dict(FORT, id="p-out", type="project", title="Seeufer beobachten", url="https://seeufer.example/projekt",
             snippet="Mit der Universität Zürich.", source="Site seeufer.example",
             crawl={"organisation": "", "outside_lists": True, "found_via": "outgoing"}),
        dict(FORT, id="t-lim", type="training", title="Kurs Bürgerwissenschaft", url="https://www.uzh.ch/kurse/bw",
             scp_verdict="limite", scp_score=0.4, source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="p-open", type="project", title="Vogelzug am Abend", url="https://registry.example/vogelzug",
             scp_verdict="limite", scp_score=0.3, source="Schweiz forscht")],
    "corpus": [
        dict(FORT, id="d-lim", type="publication", title="Participatory mapping in Zurich", url="https://doi.org/10.9/pm",
             doi="10.9/pm", scp_verdict="limite", source="OpenAlex", year=2031,
             scp_perimetre={"statut": "inconnu", "raison": "OpenAlex n'a pas répondu"})],
    "media": [
        dict(FORT, id="m-anon", type="news", title="Bürger messen Luft", url="https://news.example/luft", source="News")]},
    "stats": {"frais": 6}}
(D / "cs_allsources_candidats.json").write_text(json.dumps(CANDIDATES, ensure_ascii=False), "utf-8")
code, out = run("integrate_daily_det.py", "--run", "daily_2031-03-02")
ents = {e["name"]: e for e in read("cartographie_donnees.json")["entities"]}
check("1 the cron publishes the strong project of a listed site, nothing else",
      code == 0 and "+1 projets" in out and "Stadtnatur zählen" in ents and "Seeufer beobachten" not in ents, out)
auto = ents.get("Stadtnatur zählen", {})
check("1 its card carries the proof", "page on uzh.ch, a site of the list" in auto.get("evidence", ""), auto)

# ------------------------------------------------------------------------------------------- 2. export
code, out = run("review.py", "export", "--out", str(ROOT / "review.xlsx"))
# (the 5 organisations of the lists are also proposed as structures, once: structures.py, tests/test_structures.py)
check("2 export runs", code == 0 and "12 candidates to decide, 1 cards published automatically" in out
      and "5 are structures" in out
      and "2 other versions merged" in out, out)
book = {s.name: s for s in xlsx.read(ROOT / "review.xlsx")}
decide, published = book.get("To decide"), book.get("Published automatically")
check("2 three sheets", set(book) == {"To decide", "Published automatically", "Read me"}, list(book))
header = [decide.rows[0].cells.get(i) for i in range(15)]
rows = {r.cells.get(3): r for r in decide.rows[1:] if r.cells.get(2) != "structure"}
check("2 the candidates left to decide, projects first, the published one not among them",
      list(rows) == ["Seeufer beobachten", "Akademie Digital Citizen", "Kurs Bürgerwissenschaft", "Vogelzug am Abend",
                     "Stadtnatur zählen – Freiwillige in Zürich", "Participatory mapping in Zurich", "Bürger messen Luft"],
      list(rows))
col = {h: i for i, h in enumerate(header)}
check("2 each row says why it was not published",
      "page outside the lists" in rows["Seeufer beobachten"].cells.get(col["Connection"], "")
      and "proof: page on uzh.ch" in rows["Kurs Bürgerwissenschaft"].cells.get(col["Connection"], "")
      and "affiliation inconnu" in rows["Participatory mapping in Zurich"].cells.get(col["Connection"], "")
      and rows["Kurs Bürgerwissenschaft"].cells.get(col["Verdict"]) == "borderline",
      {k: r.cells.get(col["Connection"]) for k, r in rows.items()})
check("2 the published card is listed to keep or remove",
      [r.cells.get(3) for r in published.rows[1:]] == ["Stadtnatur zählen"]
      and published.rows[1].cells.get(8) == auto.get("id"), [r.cells for r in published.rows])
check("2 the frozen copy of the candidates is named in the file",
      any(r.cells.get(0, "").startswith("candidates: review/candidats-") for r in book["Read me"].rows))
check("2 the decision columns offer a list", b"<dataValidation" in __import__("zipfile").ZipFile(ROOT / "review.xlsx")
      .read("xl/worksheets/sheet1.xml"))


def filled(path, decisions, removals, rename=None):
    """Rewrites the workbook as a person would: decisions typed in, everything else as exported."""
    out = []
    for s in xlsx.read(ROOT / "review.xlsx"):
        width = max((max(r.cells) + 1 for r in s.rows if r.cells), default=1)
        table = [[r.cells.get(i, "") for i in range(width)] for r in s.rows]
        for line in table[1:]:
            title = line[3] if len(line) > 3 else ""
            if s.name == "To decide" and title in decisions:
                line[0], line[1] = decisions[title]
            if s.name == "Published automatically" and title in removals:
                line[0], line[1] = removals[title]
        out.append({"name": (rename or {}).get(s.name, s.name), "header": table[0], "rows": table[1:]})
    xlsx.write(path, out)


DECISIONS = {"Seeufer beobachten": ("Publish", "Partner project of the Zurich lab"),
             "Akademie Digital Citizen": ("publish", ""),
             "Kurs Bürgerwissenschaft": ("borderline", ""),
             "Participatory mapping in Zurich": ("publish", ""),
             "Bürger messen Luft": ("Reject", "No institution involved")}
REMOVALS = {"Stadtnatur zählen": ("remove", "Event page, not a project")}

# ------------------------------------------------------------------------------------------- 3. refusals
before = fingerprint()
filled(ROOT / "bad.xlsx", dict(DECISIONS, **{"Vogelzug am Abend": ("maybe", "")}), REMOVALS)
code, out = run("review.py", "import", str(ROOT / "bad.xlsx"))
check("3 an unknown decision refuses the whole file", code == 1 and "REFUSED" in out and "« maybe »" in out, out)
filled(ROOT / "other.xlsx", DECISIONS, REMOVALS, rename={"Read me": "Notes"})
code, out = run("review.py", "import", str(ROOT / "other.xlsx"))
check("3 a workbook that is not a review file is refused", code == 1 and "not a review file" in out, out)
filled(ROOT / "good.xlsx", DECISIONS, REMOVALS)
code, out = run("review.py", "import", str(ROOT / "good.xlsx"), "--dry")
check("3 a dry run shows what would change", code == 0 and "[à blanc]" in out, out)
check("3 nothing was written by the refusals and the dry run", fingerprint() == before)

# ------------------------------------------------------------------------------------------- 4. import
code, out = run("review.py", "import", str(ROOT / "good.xlsx"))
check("4 import runs", code == 0 and "[appliqué]" in out and "7 rows left undecided" in out, out)
ents = {e["name"]: e for e in read("cartographie_donnees.json")["entities"]}
p, t = ents.get("Seeufer beobachten", {}), ents.get("Kurs Bürgerwissenschaft", {})
check("4 the project from outside the lists is published, with the reviewer's note as evidence",
      p.get("type") == "projet" and p.get("confidence") == 0.85 and "Partner project" in p.get("evidence", ""), p)
check("4 the borderline training is published as a training, marked less certain, with its proof",
      t.get("type") == "formation" and t.get("confidence") == 0.6 and "page on uzh.ch" in t.get("evidence", ""), t)
pubs = [x["title"] for x in read("cs_corpus_publications.json")["publications"]]
check("4 the publication is in the corpus", "Participatory mapping in Zurich" in pubs, pubs[-3:])
check("4 the rejected media item is remembered", any(x.get("url") == "https://news.example/luft"
                                                     for x in read("cs_allsources_ecartes.json")["items"]))
excl = read("retours_scp_overrides.json").get("exclusions", {})
check("4 the removal is a traced correction, the source keeps the card",
      "Event page" in str(excl.get(auto.get("id"), {}).get("motif")) and "Stadtnatur zählen" in ents, excl)
check("4 copies of the changed files were made", any((D / "backups").glob("cartographie_donnees.json.avant-jugements-*")))

code, out = run("review.py", "export", "--out", str(ROOT / "review2.xlsx"))
book = {s.name: s for s in xlsx.read(ROOT / "review2.xlsx")}
check("4 the next file asks only the undecided rows again, and no removed card",
      [r.cells.get(3) for r in book["To decide"].rows[1:] if r.cells.get(2) != "structure"] == ["Vogelzug am Abend", "Stadtnatur zählen – Freiwillige in Zürich"]
      and len(book["Published automatically"].rows) <= 1, out)

# ------------------------------------------------------------------------------------------- 6. duplicates
check("6 the cron adds one card for a page and its other language version",
      "Counting urban nature" not in ents and "Stadtnatur zählen" in ents, list(ents))
first = {r.cells.get(3): r for r in xlsx.read(ROOT / "review.xlsx")[0].rows[1:]}
check("6 language versions make one row, the others listed in « Other versions »",
      first["Akademie Digital Citizen"].cells.get(col["Other versions"]) == "https://www.uzh.ch/en/projekte/akademie.html"
      and first["Kurs Bürgerwissenschaft"].cells.get(col["Other versions"]) == "https://www.uzh.ch/en/courses/cs"
      and "Digital Citizen Academy" not in first and "Course in citizen science" not in first,
      {k: r.cells.get(col["Other versions"]) for k, r in first.items()})
check("6 a similar title is flagged, not decided",
      "published: « Stadtnatur zählen »" in first["Stadtnatur zählen – Freiwillige in Zürich"].cells.get(
          col["Possible duplicate of"], ""), first["Stadtnatur zählen – Freiwillige in Zürich"].cells)
a = ents.get("Akademie Digital Citizen", {})
check("6 the decision of a row applies to its other versions: one card that knows them, the others not asked again",
      a.get("type") == "projet" and "https://www.uzh.ch/en/projekte/akademie.html" in a.get("alternates", [])
      and "Digital Citizen Academy" not in ents and "Course in citizen science" not in ents
      and {"https://www.uzh.ch/en/projekte/akademie.html", "https://www.uzh.ch/en/courses/cs"}
      <= {x.get("url") for x in read("cs_allsources_ecartes.json")["items"]}, a)
filled(ROOT / "ghost.xlsx", DECISIONS, {})
book_g = xlsx.read(ROOT / "ghost.xlsx")
tbl = [[r.cells.get(i, "") for i in range(15)] for r in book_g[0].rows]
for line in tbl[1:]:
    if line[3] == "Vogelzug am Abend":
        line[0], line[13] = "publish", "https://nowhere.example/x"
xlsx.write(ROOT / "ghost.xlsx", [{"name": "To decide", "header": tbl[0], "rows": tbl[1:]}]
           + [{"name": sh.name, "header": [sh.rows[0].cells.get(i, "") for i in range(max(sh.rows[0].cells) + 1)],
               "rows": [[r.cells.get(i, "") for i in range(max(sh.rows[0].cells) + 1)] for r in sh.rows[1:]]}
              for sh in book_g[1:]])
before = fingerprint()
code, out = run("review.py", "import", str(ROOT / "ghost.xlsx"))
check("6 an other version that is not in the candidates refuses the whole file",
      code == 1 and "nowhere.example" in out and fingerprint() == before, out)

# ------------------------------------------------------------------------------------------- 5. build
code, out = run("build_cartographie.py")
carte = next(D.rglob("cartographie.json"), None)
excl_pub = next(D.rglob("exclusions.json"), None)
text = carte.read_text("utf-8") if carte else ""
check("5 the build publishes the reviewed project and training", code == 0 and "Seeufer beobachten" in text
      and "Kurs Bürgerwissenschaft" in text, out[-800:])
check("5 the removed card is listed among the removals, not on the map",
      excl_pub is not None and auto.get("id", "?") in excl_pub.read_text("utf-8")
      and f'"id": "{auto.get("id")}"' not in text.replace('":"', '": "'), out[-300:])

print(f"\n{'FAILED: ' + ', '.join(KO) if KO else 'all review checks passed'}")
sys.exit(1 if KO else 0)
