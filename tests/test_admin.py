#!/usr/bin/env python3
"""Admin view backend (scp-harvest/admin_server.py), offline, against a real server on 127.0.0.1.

  1. access: no user → refused; a change without the X-SCP-Admin header or from another site → refused;
  2. review: a new review freezes the queue; decisions saved row by row by two users, unknown rows and words refused;
     the preview writes nothing; a new review keeps the decisions not applied yet;
  3. apply: the job applies the decisions, builds and publishes (publier.py) — the same decisions file as the
     workbook import of the same decisions; the review is then closed to new decisions;
  4. runs: unknown job refused; refused while another run holds the lock; daily at most once an hour; a running job is
     shown with its log, a second one refused, and it can be stopped;
  5. workbook: download, upload of a filled one checked (dry), then imported by a job;
  6. every action is in logs/admin.log;
  7. sites: the lists' sites shown read only; a site added (address checked, name and pages new), renamed, removed;
     a later row of the lists with the same name skips the site without breaking anything; a crawl of one site.

The code is run from the repository; data and site live in a temporary folder. About a minute. Exit code 1 if a
check fails.
"""
import fcntl
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
import instances  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-admin.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context")
from instance import xlsx  # noqa: E402

H = instances.DEPOT / "scp-harvest"
D, SITE, FAKE = ROOT / "data", ROOT / "site", ROOT / "fake"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
ENV.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", SCP_CONTEXT=os.environ["SCP_CONTEXT"],
           SCP_INSTANCE=os.environ["SCP_INSTANCE"], SCP_DATA=str(D), SCP_SITE=str(SITE))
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


code, out = run("-m", "instance", "init")
if code:
    print(out)
    sys.exit(2)
for f in (instances.DEPOT / "tests" / "fixtures" / "uzh").glob("*.json"):
    shutil.copyfile(f, D / f.name)
shutil.copytree(instances.DEPOT / "scp", SITE, ignore=shutil.ignore_patterns("data"))
(SITE / "data").mkdir()

FORT = {"scp_verdict": "limite", "scp_evidence": "strong", "scp_motif": "terme cœur : Citizen Science", "scp_score": 0.5}
UZH = {"organisation": "UZH", "outside_lists": False, "found_via": "sitemap-page"}
CANDIDATES = {"candidats": {
    "project": [
        dict(FORT, id="p-a", type="project", title="Akademie Digital Citizen", url="https://www.uzh.ch/de/projekte/akademie",
             source="Site uzh.ch", crawl=UZH),
        dict(FORT, id="p-b", type="project", title="Vogelzug am Abend", url="https://registry.example/vogelzug",
             source="Schweiz forscht"),
        dict(FORT, id="p-c", type="project", title="Seeufer beobachten", url="https://seeufer.example/projekt",
             source="Site seeufer.example")],
    "media": [dict(FORT, id="m-a", type="news", title="Bürger messen Luft", url="https://news.example/luft", source="News")]},
    "stats": {"frais": 4}}
(D / "cs_allsources_candidats.json").write_text(json.dumps(CANDIDATES, ensure_ascii=False), "utf-8")
code, out = run("build_cartographie.py")
code2, out2 = run("publier.py")
check("0 the site starts with a published build", code == 0 and code2 == 0, out + out2)

# fake scripts for the long runs (the real ones call outside services); run_job_vm.sh is the real one
FAKE.mkdir()
shutil.copyfile(H / "run_job_vm.sh", FAKE / "run_job_vm.sh")
(FAKE / "run_daily_vm.sh").write_text('cd "$(dirname "$0")"; echo "fake daily run started"; sleep 30; echo end\n')
(FAKE / "run_snapshots_vm.sh").write_text('echo weekly\n')
# run_job_vm.sh cd's to its own folder: give it the code it calls
for f in H.iterdir():
    if f.name not in ("run_job_vm.sh", "run_daily_vm.sh", "run_snapshots_vm.sh", "__pycache__"):
        (FAKE / f.name).symlink_to(f)

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
SRV = subprocess.Popen([sys.executable, str(H / "admin_server.py"), "--port", str(PORT)], cwd=H,
                       env={**ENV, "SCP_ADMIN_SCRIPTS": str(FAKE)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
BASE = f"http://127.0.0.1:{PORT}/admin/api"


def call(method, path, body=None, user="anna", admin=True, origin=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if user:
        req.add_header("X-Remote-User", user)
    if admin:
        req.add_header("X-SCP-Admin", "1")
    if origin:
        req.add_header("Origin", origin)
    req.add_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            ctype = r.headers.get("Content-Type", "")
            payload = r.read()
            return r.status, json.loads(payload) if "json" in ctype else payload
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


for _ in range(100):
    try:
        if call("GET", "/status")[0] == 200:
            break
    except OSError:
        time.sleep(0.1)


def wait(rid, seconds=300):
    for _ in range(seconds * 2):
        st, r = call("GET", f"/runs/{rid}/log")
        if r["run"]["state"] != "running":
            return r
        time.sleep(0.5)
    return r


try:
    # ------------------------------------------------------------------------------------------- 1. access
    st, r = call("GET", "/status", user="")
    check("1 no user (not through nginx) → refused", st == 401, (st, r))
    st, r = call("GET", "/status")
    check("1 status: user, live cards, queue", st == 200 and r["user"] == "anna" and r["live"]["cards"] > 0
          and r["queue"] == 4 and not r["lock"], r)
    st, r = call("POST", "/review", {}, admin=False)
    check("1 a change without X-SCP-Admin → refused", st == 403, (st, r))
    st, r = call("POST", "/review", {}, origin="https://evil.example")
    check("1 a change from another site → refused", st == 403, (st, r))

    # ------------------------------------------------------------------------------------------- 2. review
    st, r = call("GET", "/review")
    check("2 no review yet", st == 200 and r["id"] == "", r)
    st, rv = call("POST", "/review", {})
    rows = {x["Title"]: x for x in rv.get("decide", [])}
    check("2 a new review freezes the queue", st == 200 and {"Akademie Digital Citizen", "Vogelzug am Abend",
                                                               "Seeufer beobachten", "Bürger messen Luft"} <= set(rows)
          and (D / "review" / f"review-{rv['id']}.json").exists(), (st, list(rows)))
    RID = rv["id"]
    k = {t: rows[t]["Key"] for t in rows}
    st, r = call("PUT", f"/review/{RID}/decisions", {"changes": [
        {"sheet": "decide", "id": k["Akademie Digital Citizen"], "decision": "publish", "note": "ok"},
        {"sheet": "decide", "id": k["Seeufer beobachten"], "decision": "reject"}]})
    st2, r2 = call("PUT", f"/review/{RID}/decisions", {"changes": [
        {"sheet": "decide", "id": k["Bürger messen Luft"], "decision": "borderline"}]}, user="beat")
    d = r2.get("draft", {}).get("decide", {})
    check("2 decisions saved row by row, with who decided", st == 200 and st2 == 200 and len(d) == 3
          and d[k["Akademie Digital Citizen"]]["user"] == "anna" and d[k["Bürger messen Luft"]]["user"] == "beat", r2)
    st, r = call("PUT", f"/review/{RID}/decisions", {"changes": [{"sheet": "decide", "id": "x:y", "decision": "publish"}]})
    st2, r2 = call("PUT", f"/review/{RID}/decisions", {"changes": [
        {"sheet": "decide", "id": k["Vogelzug am Abend"], "decision": "maybe"}]})
    check("2 an unknown row or word is refused", st == 400 and st2 == 400, (r, r2))
    before = {p.name: p.read_bytes() for p in D.glob("*.json")}
    st, r = call("POST", f"/review/{RID}/preview", {})
    check("2 the preview says what would change", st == 200 and r["ok"] and r["counts"]["projets"] == 2
          and r["counts"]["documents"] == 1 and "--dry" not in r["output"], r)
    check("2 the preview writes nothing", before == {p.name: p.read_bytes() for p in D.glob("*.json")})
    st, rv2 = call("POST", "/review", {})
    check("2 a new review keeps the decisions not applied yet", st == 200 and rv2["kept"] == 3
          and len(rv2["draft"]["decide"]) == 3, rv2.get("kept"))
    RID = rv2["id"]

    # ------------------------------------------------------------------------------------------- 3. apply
    st, run_ = call("POST", "/runs", {"job": "apply", "arg": RID})
    r = wait(run_["id"]) if st == 200 else {"run": {}, "log": run_}
    live = json.loads((SITE / "data" / "cartographie.json").read_text("utf-8"))
    names = {e["name"] for e in live["entities"]}
    check("3 the apply job applies, builds and publishes", st == 200 and r["run"].get("state") == "done"
          and r["run"].get("code") == 0 and "Akademie Digital Citizen" in names and "Seeufer beobachten" not in names,
          r.get("log"))
    gone = next((x for x in read("cs_allsources_ecartes.json")["items"] if "seeufer" in x.get("url", "")), {})
    check("3 the reason of a rejection names who decided", "(by anna)" in json.dumps(gone, ensure_ascii=False), gone)
    decisions = sorted((D / "review").glob("decisions-*.json"))[-1]
    applied = json.loads(decisions.read_text("utf-8"))
    st, r = call("PUT", f"/review/{RID}/decisions", {"changes": [
        {"sheet": "decide", "id": k["Vogelzug am Abend"], "decision": "publish"}]})
    check("3 an applied review takes no more decisions", st == 409, (st, r))
    # the same decisions through the workbook give the same decisions file (but for who decided)
    rv3 = json.loads((D / "review" / f"review-{RID}.json").read_text("utf-8"))
    st, book = call("GET", f"/review/{RID}.xlsx")
    check("5 the workbook of a review is downloaded", st == 200 and book[:2] == b"PK", st)
    (ROOT / "dl.xlsx").write_bytes(book)
    sheets = xlsx.read(ROOT / "dl.xlsx")
    dec = {k["Akademie Digital Citizen"]: "publish", k["Seeufer beobachten"]: "reject", k["Bürger messen Luft"]: "borderline"}
    filled = []
    for s in sheets:
        hdr = [s.rows[0].cells.get(i) for i in range(len(s.rows[0].cells))] if s.rows else []
        body = [[r_.cells.get(i, "") for i in range(len(hdr))] for r_ in s.rows[1:]]
        if s.name == "To decide":
            for row in body:
                row[0] = dec.get(row[hdr.index("Key")], "")
                row[1] = "ok" if row[0] == "publish" else ""
        filled.append({"name": s.name, "header": hdr, "rows": body})
    xlsx.write(ROOT / "filled.xlsx", filled)
    code, out = run("review.py", "import", str(ROOT / "filled.xlsx"), "--dry")
    via_book = json.loads(sorted((D / "review").glob("decisions-*.json"))[-1].read_text("utf-8"))
    strip = lambda j: json.dumps(j, ensure_ascii=False).replace(" (by anna)", "").replace(" (by beat)", "")  # noqa: E731
    check("3 same decisions file as the workbook import of the same decisions", code == 0 and strip(via_book) == strip(applied),
          out)

    # ------------------------------------------------------------------------------------------- 4. runs
    st, r = call("POST", "/runs", {"job": "rm -rf /"})
    check("4 an unknown job is refused", st == 400, r)
    LOCK = open(D / "logs" / ".passage.verrou", "a")
    fcntl.flock(LOCK, fcntl.LOCK_EX)
    st, r = call("POST", "/runs", {"job": "publish"})
    st2, r2 = call("POST", "/review", {})
    fcntl.flock(LOCK, fcntl.LOCK_UN)
    check("4 refused while another run holds the lock", st == 409 and "lock" in r.get("error", ""), r)
    check("4 no new review while a run holds the lock", st2 == 409, (st2, r2))
    st, daily = call("POST", "/runs", {"job": "daily"})
    time.sleep(1)
    st2, r2 = call("POST", "/runs", {"job": "publish"})
    st3, lg = call("GET", f"/runs/{daily.get('id')}/log")
    check("4 a running job is shown with its log; a second one is refused", st == 200 and st2 == 409
          and lg["run"]["state"] == "running" and "fake daily run started" in lg["log"], (daily, r2, lg))
    st, r = call("POST", f"/runs/{daily['id']}/stop", {})
    r = wait(daily["id"], 20)
    check("4 a running job can be stopped", st == 200 and r["run"]["state"] == "stopped", r["run"])
    st, r = call("POST", "/runs", {"job": "daily"})
    check("4 daily at most once an hour", st == 429, (st, r))
    st, r = call("GET", "/runs")
    check("4 the runs are listed, newest first", st == 200 and r["runs"][0]["id"] == daily["id"], r)
    st, r = call("PUT", "/schedule", {"on": True}, admin=False)
    check("4 automatic updates: no switch without X-SCP-Admin", st == 403 and not (D / "schedule.on").exists(), (st, r))
    st, r = call("PUT", "/schedule", {"on": "yes"})
    check("4 automatic updates: « on » must be true or false", st == 400, (st, r))
    st, r = call("PUT", "/schedule", {"on": True})
    st2, r2 = call("GET", "/status")
    check("4 automatic updates switched on: flag written, shown in the status with who",
          st == 200 and r["on"] and (D / "schedule.on").exists() and r2["schedule"]["on"] and r2["schedule"]["by"] == "anna", (r, r2))
    st, r = call("PUT", "/schedule", {"on": False})
    check("4 automatic updates switched off: flag removed", st == 200 and not r["on"] and not (D / "schedule.on").exists(), r)
    cron_data = pathlib.Path(TMP.name) / "cron-data"
    for script in ("run_daily_vm.sh", "run_snapshots_vm.sh"):
        p_ = subprocess.run(["bash", str(H / script), "--cron"], env={**ENV, "SCP_DATA": str(cron_data)},
                            capture_output=True, text=True, timeout=60)
        check(f"4 {script} --cron while automatic updates are off: exits at once, nothing written",
              p_.returncode == 0 and not cron_data.exists(), p_.stdout + p_.stderr)

    # ------------------------------------------------------------------------------------------- 5. upload
    st, r = call("POST", "/review/upload", raw=b"not a workbook")
    check("5 an upload that is not a workbook is refused", st == 400, r)
    st, rv4 = call("POST", "/review", {})
    k4 = {x["Title"]: x["Key"] for x in rv4["decide"]}
    with_book = []
    out_book = ROOT / "dl4.xlsx"
    out_book.write_bytes(call("GET", f"/review/{rv4['id']}.xlsx")[1])
    for s in xlsx.read(out_book):
        hdr = [s.rows[0].cells.get(i) for i in range(len(s.rows[0].cells))] if s.rows else []
        body = [[r_.cells.get(i, "") for i in range(len(hdr))] for r_ in s.rows[1:]]
        if s.name == "To decide":
            for row in body:
                row[0] = "publish" if row[hdr.index("Key")] == k4.get("Vogelzug am Abend") else ""
        with_book.append({"name": s.name, "header": hdr, "rows": body})
    xlsx.write(ROOT / "up.xlsx", with_book)
    st, up = call("POST", "/review/upload", raw=(ROOT / "up.xlsx").read_bytes())
    check("5 a filled workbook is uploaded and checked (dry)", st == 200 and up["ok"] and "1 projects" in up["output"], up)
    st, run_ = call("POST", "/runs", {"job": "import", "arg": up.get("upload")})
    r = wait(run_["id"]) if st == 200 else {"run": {}, "log": run_}
    names = {e["name"] for e in json.loads((SITE / "data" / "cartographie.json").read_text("utf-8"))["entities"]}
    check("5 the import job applies it and publishes", r["run"].get("code") == 0 and "Vogelzug am Abend" in names,
          r.get("log"))
    st, r = call("POST", "/runs", {"job": "import", "arg": "../../etc/passwd"})
    check("5 only an uploaded workbook can be imported", st == 404, r)

    # ------------------------------------------------------------------------------------------- 7. sites
    st, r = call("GET", "/sites")
    listed = r.get("sites", [])
    check("7 the lists' sites are shown, read only, with their row", st == 200 and listed
          and all(x["origin"] == "list" and "row" in x["where"] for x in listed), r)
    st, new = call("POST", "/sites", {"name": "Labor Stadtnatur", "url": "stadtnatur.example.ch/labor", "comment": "von Hand"})
    st2, r = call("GET", "/sites")
    mine = [x for x in r["sites"] if x["origin"] == "admin"]
    check("7 a site is added: an address without https is read as one, who added it is kept",
          st == 200 and len(mine) == 1 and mine[0]["url"] == "https://stadtnatur.example.ch/labor"
          and mine[0]["added_by"] == "anna" and mine[0]["scope"] == "host" and mine[0]["id"] == new["id"], (new, mine))
    code, out = run("-c", "from instance import config; print([o.id for o in config.load().organisations])")
    check("7 the harvest sees it as a listed organisation", new["id"] in out, out)
    st, r1 = call("POST", "/sites", {"name": listed[0]["name"], "url": "https://anders.example.org"})
    st2, r2 = call("POST", "/sites", {"name": "Noch einmal", "url": listed[0]["url"]})
    st3, r3 = call("POST", "/sites", {"name": "Kaputt", "url": "ftp://x.example.org"})
    st4, r4 = call("POST", "/sites", {"name": "Lokal", "url": "http://localhost:8080/"})
    check("7 refused: a name already in the lists, pages already covered, not a web address, not a public host",
          (st, st2, st3, st4) == (400, 400, 400, 400) and "already have" in r1["error"] and "same pages" in r2["error"],
          (r1, r2, r3, r4))
    st, r = call("PUT", f"/sites/{new['id']}", {"comment": "geprüft"})
    st2, r2 = call("PUT", f"/sites/{listed[0]['id']}", {"comment": "x"})
    check("7 an added site can be changed; a site of the lists only in the lists", st == 200 and r["comment"] == "geprüft"
          and st2 == 403 and "change it there" in r2["error"], (r, r2))
    st, book = call("GET", "/sites.xlsx")
    (ROOT / "sites.xlsx").write_bytes(book)
    rows = [c.cells.get(0) for c in xlsx.read(ROOT / "sites.xlsx")[0].rows]
    check("7 every site in one workbook", st == 200 and "Labor Stadtnatur" in rows and listed[0]["name"] in rows, rows)
    st, r = call("POST", "/runs", {"job": "crawl", "arg": "no-such-site"})
    check("7 a crawl of one site needs a site of the lists", st == 404, r)
    # a later row of the lists with the same name as a site of the admin view: the site is skipped, nothing breaks
    sites = read("sites.json")
    sites["sites"].append({"name": listed[1]["name"], "url": "https://spaeter.example.org", "added_by": "anna",
                           "added_at": "2026-12-06T10:00:00"})
    (D / "sites.json").write_text(json.dumps(sites), "utf-8")
    st, r = call("GET", "/sites")
    check("7 a site the lists now have is skipped with its reason, the rest works",
          st == 200 and any("already have" in w for w in r["skipped"])
          and [x["id"] for x in r["sites"] if x["origin"] == "admin"] == [new["id"]], r.get("skipped"))
    code, out = run("-m", "instance", "check")
    check("7 instance check names the skipped site as a warning, not an error", code == 0 and "admin view not used" in out, out)
    st, r = call("DELETE", f"/sites/{new['id']}", None)
    st2, r2 = call("DELETE", f"/sites/{listed[0]['id']}", None)
    st3, r3 = call("GET", "/sites")
    check("7 an added site can be removed; a site of the lists cannot", st == 200 and st2 == 403
          and new["id"] not in {x["id"] for x in r3["sites"]}, (r, r2))

    # ------------------------------------------------------------------------------------------- 6. audit
    log = [json.loads(x) for x in (D / "logs" / "admin.log").read_text("utf-8").splitlines()]
    acts = {(x["user"], x["action"]) for x in log}
    check("6 every action is in logs/admin.log", {("anna", "new review"), ("anna", "decisions"), ("beat", "decisions"),
                                                   ("anna", "preview"), ("anna", "start apply"), ("anna", "stop"),
                                                   ("anna", "upload"), ("anna", "start import"),
                                                   ("anna", "add site"), ("anna", "edit site"), ("anna", "remove site"),
                                                   ("anna", "schedule")}
          <= acts, acts)
finally:
    SRV.terminate()
    SRV.wait()

print()
print("all admin checks passed" if not KO else f"{len(KO)} admin check(s) failed")
sys.exit(1 if KO else 0)
