#!/usr/bin/env python3
"""Offline tests of the institution configuration (scp-harvest/instance): Excel lists, instance.toml, recognition.

Two fictional institutions, built in a temporary folder: nothing depends on context/, which is not in git.
    python3 tests/test_instance.py        # exit code 0 if every check passes
Set SCP_TEST_CONTEXT=1 to also compare the real lists of context/ with openpyxl, when it is installed.
"""
import contextlib
import io
import os
import pathlib
import sys
import tempfile
import zipfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "scp-harvest"))
for k in [k for k in os.environ if k.startswith("SCP_") and k != "SCP_TEST_CONTEXT"]:
    del os.environ[k]
from instance import config, organisations as org, xlsx  # noqa: E402
from instance.__main__ import main as cli  # noqa: E402

KO = OK = 0
TMP = tempfile.TemporaryDirectory(prefix="scp-instance.")
T = pathlib.Path(TMP.name)


def check(name, got, want=True):
    global OK, KO
    if got == want:
        OK += 1
    else:
        KO += 1
        print(f"KO | {name}\n     got  {got!r}\n     want {want!r}")


def raises(name, exc, fn, *contains):
    try:
        fn()
    except exc as e:
        check(name, [c for c in contains if c not in str(e)], [])
    else:
        check(name, "no error", exc.__name__)


def book(path, *rows, sheet="Sheet1"):
    xlsx.write(path, [{"name": sheet, "header": list(rows[0]), "rows": [list(r) for r in rows[1:]]}])
    return path


def raw(path, sheet_xml, extra=None, workbook=None):
    """A workbook written part by part, to imitate what other programs produce."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    rel = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
    parts = {"xl/workbook.xml": workbook or f'<workbook {ns}><sheets><sheet name="A" sheetId="1" r:id="rId1"/></sheets></workbook>',
             "xl/_rels/workbook.xml.rels": f'<Relationships {rel}><Relationship Id="rId1" Type="w" Target="/xl/worksheets/s.xml"/></Relationships>',
             "xl/worksheets/s.xml": sheet_xml.replace("<worksheet", f"<worksheet {ns}"), **(extra or {})}
    with zipfile.ZipFile(path, "w") as z:
        for n, x in parts.items():
            z.writestr(n, x)
    return path


# ------------------------------------------------------------------------------------------- A. Excel files
p = book(T / "a.xlsx", ["Title", "Decision"], ["=1+1 <b>", ""], ["Zürich \x01 x", "keep"])
check("A a written file is read back; text is never a formula, control characters are dropped",
      [r.cells for r in xlsx.read(p)[0].rows], [{0: "Title", 1: "Decision"}, {0: "=1+1 <b>"}, {0: "Zürich x", 1: "keep"}])
p = raw(T / "b.xlsx", '<worksheet><sheetData><row r="2" hidden="1"><c r="B2" t="s"><v>0</v></c><c r="C2"><v>12.0</v></c>'
        '<c r="D2" t="b"><v>1</v></c><c r="E2" t="e"><v>#REF!</v></c><c r="F2" t="str"><f>HYPERLINK("https://x.example/","go")</f><v>go</v></c>'
        '</row><row><c t="inlineStr"><is><t>no reference</t></is></c></row></sheetData></worksheet>',
        {"xl/sharedStrings.xml": '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><r><t>Rich </t></r><r><t>text</t></r><rPh sb="0" eb="1"><t>phonetic</t></rPh></si></sst>'})
rows = xlsx.read(p)[0].rows
check("A rich text without phonetics, number, boolean, error cell, formula link, hidden row, rows without references",
      (rows[0].cells, rows[0].links, rows[0].hidden, rows[1].number, rows[1].cells),
      ({1: "Rich text", 2: "12", 3: "TRUE", 5: "go"}, {5: "https://x.example/"}, True, 3, {0: "no reference"}))
(T / "c.xlsx").write_bytes(b"not a zip")
raises("A not an Excel file", xlsx.XlsxError, lambda: xlsx.read(T / "c.xlsx"), "not a readable")
p = raw(T / "d.xlsx", '<!DOCTYPE x [<!ENTITY a "aaaa">]><worksheet><sheetData/></worksheet>')
raises("A entity expansion refused", xlsx.XlsxError, lambda: xlsx.read(p), "document type")
p = raw(T / "e.xlsx", '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>9</v></c></row></sheetData></worksheet>')
raises("A missing shared text", xlsx.XlsxError, lambda: xlsx.read(p), "A1")
p = raw(T / "f.xlsx", "<worksheet><sheetData>")
raises("A broken XML", xlsx.XlsxError, lambda: xlsx.read(p), "not valid XML")
limit, xlsx.MAX_TOTAL = xlsx.MAX_TOTAL, 10
raises("A oversized file", xlsx.XlsxError, lambda: xlsx.read(T / "a.xlsx"), "too large")
xlsx.MAX_TOTAL = limit
check("A column letters", [xlsx.column_letters(i) for i in (0, 25, 26, 701, 702)], ["A", "Z", "AA", "ZZ", "AAA"])

# ------------------------------------------------------------------------------------------- B. two institutions
NORTH, SOUTH = T / "north", T / "south"
NORTH.mkdir(), SOUTH.mkdir()
# block headers, a blank row, a status column, an address without scheme
book(NORTH / "Liste.xlsx", ["Institution", "Bemerkung", "Webseite", "Angefragt"],
     ["Uni Nord", "main", "https://www.nord.example/", "ja"], ["Zentrum für Wasser (ZFW)", "", "www.wasser.example", "nein"],
     ["", "", "", ""], ["Gemeinsam mit TU", "Bemerkung", "Webseite", "Angefragt"],
     ["Center for Maps (CFM)", "", "https://maps.tu.example/", "nein"], ["Farm", "", "https://shared.tu.example/farm.html", ""],
     sheet="Tabelle1")
book(SOUTH / "liste.xlsx", ["Institution", "URL"], ["Site de l'université", "https://www.sud.example/"], ["Archive", "https://archive.sud.example/home"])
book(NORTH / "keywords.xlsx", ["Term", "Language", "Level"], ["Bürgerwissenschaft", "de", "strong"], ["living lab", "EN", "context"])
TOML_N = '''
[instance]
id = "north"
short_name = "NORD"
site_url = "https://map.nord.example/"
contact_email = "map@nord.example"
languages = ["de", "en"]
default_language = "de"
content_languages = ["de", "en"]
[instance.name]
de = "Karte"
en = "Map"
[[lists]]
file = "Liste.xlsx"
[lists.columns]
name = ["Institution", "Gemeinsam mit TU"]
url = ["Webseite"]
comment = ["Bemerkung"]
status = ["Angefragt"]
[[organisations]]
match = "uni nord"
id = "nord"
names = ["Universität Nürnord", "Nord University", "University and TU Nord"]
ambiguous = ["UN"]
ror = "02crff812"
unit = "central"
priority_hosts = ["www.mitmachen.nord.example"]
[[organisations]]
match = "Farm"
scope = "path"
[recognition]
context_terms = ["Nürnord"]
excluded_names = ["TU Nord", "Nord University of Arts"]
[[units]]
id = "central"
label = { de = "Zentral", en = "Central" }
[keywords]
file = "keywords.xlsx"
'''
TOML_S = '''
[instance]
id = "south"
short_name = "SUD"
site_url = "https://carte.sud.example/"
contact_email = "carte@sud.example"
languages = ["fr"]
default_language = "fr"
content_languages = ["fr", "en"]
name = { fr = "Carte" }
[[lists]]
file = "liste.xlsx"
columns = { name = ["Institution"], url = ["URL"] }
[[organisations]]
match = "Site de l’université"
names = ["Université du Sud"]
'''
(NORTH / "instance.toml").write_text(TOML_N, "utf-8")
(SOUTH / "instance.toml").write_text(TOML_S, "utf-8")
os.environ["SCP_CONTEXT"] = str(T)
n, s = config.load("north"), config.load("south")
check("B rows in order, with the block each one stands in", [(o.row.group, o.name, o.row.status) for o in n.organisations],
      [("Institution", "Uni Nord", "ja"), ("Institution", "Zentrum für Wasser (ZFW)", "nein"),
       ("Gemeinsam mit TU", "Center for Maps (CFM)", "nein"), ("Gemeinsam mit TU", "Farm", "")])
check("B scope: domain, domain, single host, single page", [(o.scope, o.host) for o in n.organisations],
      [("domain", "nord.example"), ("domain", "wasser.example"), ("host", "maps.tu.example"), ("path", "shared.tu.example")])
check("B a name in brackets is an acronym", (n.organisations[1].names, n.organisations[1].ambiguous), (["Zentrum für Wasser"], ["ZFW"]))
check("B own keywords", [(k.term, k.language, k.level) for k in n.keywords], [("Bürgerwissenschaft", "de", "strong"), ("living lab", "en", "context")])
check("B the second institution loads with the same code, typographic apostrophe included",
      [(o.id, o.scope, o.names) for o in s.organisations],
      [("site-de-l-universite", "domain", ["Université du Sud"]), ("archive", "host", ["Archive"])])
check("B honest identification", s.user_agent, "south-participatory-science-map/1.0 (+https://carte.sud.example/; carte@sud.example)")
check("B defaults", (n.crawl["follow_outgoing"], n.auto_levels), (True, ["strong"]))

# ------------------------------------------------------------------------------------------- C. recognition
ids = lambda text: [o.id for o in n.matcher.in_text(text)]       # noqa: E731
for text, want in [
    ("Institut X, Universität Nürnord", ["nord"]), ("Universitaet Nuernord", ["nord"]), ("UNIVERSITAT NURNORD", ["nord"]),
    ("Dept. of Arts, Nord University of Arts", []), ("TU Nord", []), ("TU Nord; Nord University", ["nord"]),
    ("Institute, University and TU Nord", ["nord"]), ("Zentrum für Wasser, Nürnord", ["zentrum-fur-wasser"]),
    ("ZFW", []), ("ZFW, Nürnord", ["zentrum-fur-wasser"]), ("ZFW, Paris", []), ("UN, New York", []), ("CFM, TU Nord", []),
    ("CFM and Nord University", ["center-for-maps", "nord"]), ("Nord; University", []), ("Nordic Nord Universityx", []), ("", []), (None, []),
]:
    check(f"C affiliation « {text} »", ids(text), want)
by = lambda u: getattr(n.matcher.by_url(u), "id", None)           # noqa: E731
for url, want in [
    ("https://www.nord.example/x", "nord"), ("https://a.b.nord.example/", "nord"), ("http://NORD.example", "nord"),
    ("https://notnord.example/", None), ("https://nord.example.evil.example/", None), ("https://maps.tu.example/p", "center-for-maps"),
    ("https://tu.example/", None), ("https://x.maps.tu.example/", None), ("https://shared.tu.example/farm.html", "farm"),
    ("https://shared.tu.example/farm/cows", "farm"), ("https://shared.tu.example/farmers", None), ("https://shared.tu.example/", None),
    ("ftp://nord.example/", None), ("https://user:pw@nord.example/", None), ("javascript:alert(1)", None), ("", None),
]:
    check(f"C address {url}", by(url), want)
check("C the most precise organisation owns the page", [s.matcher.by_url(u).id for u in ("https://archive.sud.example/1", "https://x.sud.example/")],
      ["archive", "site-de-l-universite"])
check("C by ROR, as identifier or address", [getattr(n.matcher.by_ror(r), "id", None) for r in ("02crff812", "https://ror.org/02CRFF812", "", None, "05a28rw58")],
      ["nord", "nord", None, None, None])

# ------------------------------------------------------------------------------------------- D. mistakes are reported
def variant(*pairs, toml=TOML_N):
    for a, b in pairs:
        assert a in toml, a
        toml = toml.replace(a, b, 1)
    (NORTH / "instance.toml").write_text(toml, "utf-8")
    return lambda: config.load("north")


for name, pairs, *contains in [
    ("unknown key", [('short_name = "NORD"', 'short_name = "NORD"\nshortname = "x"')], "unknown key « shortname »"),
    ("missing key", [('short_name = "NORD"\n', "")], "instance.short_name: missing"),
    ("wrong type", [('short_name = "NORD"', "short_name = 3")], "str expected"),
    ("broken TOML", [("[instance]", "[instance")], "instance.toml"),
    ("id and folder differ", [('id = "north"', 'id = "other"')], "differs from the folder name"),
    ("unknown language", [('languages = ["de", "en"]', 'languages = ["de", "it"]')], "instance.languages"),
    ("default language not offered", [('default_language = "de"', 'default_language = "fr"')], "default_language"),
    ("name missing in an offered language", [('en = "Map"\n', "")], "instance.name.en"),
    ("address without scheme", [("https://map.nord.example/", "map.nord.example")], "instance.site_url"),
    ("contact", [("map@nord.example", "map@nörd")], "contact_email"),
    ("list not found", [("Liste.xlsx", "autre.xlsx")], "not found"),
    ("file outside the folder", [("Liste.xlsx", "../south/liste.xlsx")], "outside the instance folder"),
    ("renamed column", [('url = ["Webseite"]', 'url = ["Link"]')], "no header row"),
    ("organisation that is in no list", [('match = "Farm"', 'match = "Ferme"')], "matches no row"),
    ("bad ROR", [("02crff812", "02crff81l")], "not a ROR identifier"),
    ("unknown unit", [('unit = "central"', 'unit = "centre"')], "unknown unit"),
    ("unknown scope", [('scope = "path"', 'scope = "site"')], "scope is one of"),
    ("priority host outside", [("www.mitmachen.nord.example", "www.other.example")], "outside its scope"),
    ("unit label missing", [(', en = "Central"', "")], "label.en missing"),
    ("channel of an unknown organisation", [("[keywords]", '[[channels.bluesky]]\nhandle = "x.example"\norganisation = "nobody"\n[keywords]')], "unknown organisation"),
    ("YouTube handle instead of id", [("[keywords]", '[[channels.youtube]]\nname = "N"\nchannel_id = "@nord"\n[keywords]')], "not the @handle"),
    ("crawl too fast", [("[keywords]", "[crawl]\ndelay_seconds = 0.01\n[keywords]")], "crawl.delay_seconds"),
    ("unknown card type", [("[keywords]", '[publication]\ntypes = ["podcast"]\n[keywords]')], "unknown value « podcast »"),
]:
    raises(f"D {name}", config.ConfigError, variant(*pairs), *contains)
raises("D all problems at once", config.ConfigError, variant(("02crff812", "bad"), ('unit = "central"', 'unit = "x"'), ("map@nord.example", "x")),
       "ROR", "unknown unit", "contact_email")
variant()
book(NORTH / "keywords.xlsx", ["Term", "Language", "Level"], ["a", "it", "strong"], ["b", "de", "huge"], ["c", "de", "strong"], ["C", "de", "medium"])
raises("D keyword mistakes name their row", config.ConfigError, lambda: config.load("north"), "row 2", "row 3", "row 5")
book(NORTH / "keywords.xlsx", ["Term", "Language", "Level"], ["x", "de", "strong"])
saved = (NORTH / "Liste.xlsx").read_bytes()
book(NORTH / "Liste.xlsx", ["Institution", "Webseite"], ["Uni Nord", "https://nord.example"], ["Farm", "https://shared.tu.example/farm.html"], ["", "https://x.example"], ["Y", "no address"], ["Z", "http://127.0.0.1/"])
raises("D list rows: address without name, name without address, not a public site", config.ConfigError, lambda: config.load("north"), "row 4", "row 5", "row 6")
book(NORTH / "Liste.xlsx", ["Institution", "Webseite"], ["Uni Nord", "https://nord.example"], ["Farm", "https://shared.tu.example/farm.html"], ["New centre", "https://new.example"])
check("D a row added by the partner is enough to add an organisation", config.load("north").organisations[-1].id, "new-centre")
(NORTH / "Liste.xlsx").write_bytes(saved)
raises("D no instance chosen", config.ConfigError, lambda: config.load(), "SCP_INSTANCE")
raises("D unknown instance", config.ConfigError, lambda: config.load("nowhere"), "not found")

# ------------------------------------------------------------------------------------------- E. command line, template
out, err = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
    codes = [cli(["check", "north"]), cli(["check", str(SOUTH)]), cli(["check", "nowhere"])]
check("E check: exit codes", codes, [0, 0, 1])
check("E check: permission column reported", "nein: 2, ja: 1 (reported only)" in out.getvalue())
tpl = T / "example"
tpl.mkdir()
(tpl / "instance.toml").write_bytes((REPO / "templates/instance/instance.toml").read_bytes())
book(tpl / "organisations.xlsx", ["Institution", "URL"], ["Example website", "https://www.example.org/"])
check("E the template is valid", [o.id for o in config.load("example").organisations], ["exu"])

if os.environ.get("SCP_TEST_CONTEXT") == "1":
    import openpyxl
    for f in sorted((REPO / "context").glob("*/*.xlsx")):
        if f.name.startswith("~$"):                    # lock file: the list is open in Excel
            continue
        ours = {(sh.name, r.number, c): v for sh in xlsx.read(f) for r in sh.rows for c, v in r.cells.items()}
        ref = {(w.title, c.row, c.column - 1): " ".join(str(c.value).split()) for w in openpyxl.load_workbook(f, data_only=True)
               for r in w.iter_rows() for c in r if c.value is not None and str(c.value).strip()}
        check(f"F {f.name} read like openpyxl ({len(ref)} cells)", ours == ref)

TMP.cleanup()
print(f"BILAN instance: {OK} OK, {KO} KO")
sys.exit(1 if KO else 0)
