#!/usr/bin/env python3
"""Admin view in the browser (admin/, scp-harvest/admin_server.py --site), Playwright, on temporary data.

  1. the page opens in the three languages, every text translated, no horizontal scroll at 390 px, no console error;
  2. a new review shows the rows; a decision taken by click or keyboard is saved, shown with who took it, and kept
     after a reload; search, filters and a decision for all filtered rows;
  3. preview, then « Apply and publish »: the job is shown in Runs with its log, the map is published with the card,
     the review then takes no more decisions;
  4. Runs: the four jobs offered; « Publish the map » runs and ends well;
  5. Sites: the lists' sites shown; a site added, refused when its name is taken, changed, removed.

The server is started with --dev-user (no nginx here) and serves the page and the site. About a minute.
"""
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.dont_write_bytecode = True
import instances  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="scp-admin-site.", delete=not os.environ.get("SCP_GARDER"))
ROOT = pathlib.Path(TMP.name)
instances.use(ROOT / "context")
H = instances.DEPOT / "scp-harvest"
D, SITE = ROOT / "data", ROOT / "site"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
ENV.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", SCP_CONTEXT=os.environ["SCP_CONTEXT"],
           SCP_INSTANCE=os.environ["SCP_INSTANCE"], SCP_DATA=str(D), SCP_SITE=str(SITE))
PY = os.environ.get("SCP_PYTHON_BUILD") or sys.executable
KO = []
CAPTURES = pathlib.Path(os.environ["SCP_CAPTURES"]) if os.environ.get("SCP_CAPTURES") else None


def capture(page, name):
    if CAPTURES:
        CAPTURES.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(CAPTURES / f"admin-{name}.png"), full_page=True)


def check(label, ok, detail=""):
    print(("OK   " if ok else "KO   ") + label + ("" if ok else f"  →  {str(detail)[-500:]}"))
    if not ok:
        KO.append(label)


def run(*args):
    r = subprocess.run([PY, *args], cwd=H, env=ENV, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr


code, out = run("-m", "instance", "init")
for f in (instances.DEPOT / "tests" / "fixtures" / "uzh").glob("*.json"):
    shutil.copyfile(f, D / f.name)
shutil.copytree(instances.DEPOT / "scp", SITE, ignore=shutil.ignore_patterns("data"))
(SITE / "data").mkdir()
L = {"scp_verdict": "limite", "scp_evidence": "strong", "scp_motif": "terme cœur", "scp_score": 0.5}
(D / "cs_allsources_candidats.json").write_text(json.dumps({"candidats": {
    "project": [dict(L, id="p-a", type="project", title="Akademie Digital Citizen", url="https://www.uzh.ch/de/projekte/akademie",
                     source="Site uzh.ch", abstract="Bürgerinnen forschen mit.",
                     crawl={"organisation": "UZH", "outside_lists": False, "found_via": "sitemap-page"}),
                dict(L, id="p-b", type="project", title="Vogelzug am Abend", url="https://registry.example/vogelzug",
                     source="Schweiz forscht")],
    "media": [dict(L, id="m-a", type="news", title="Bürger messen Luft", url="https://news.example/luft", source="News"),
              dict(L, id="m-b", type="news", title="Luft in der Stadt", url="https://news.example/luft2", source="News")]},
    "stats": {}}, ensure_ascii=False), "utf-8")
c1, o1 = run("build_cartographie.py")
c2, o2 = run("publier.py")
if c1 or c2:
    print(o1 + o2)
    sys.exit(2)

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
SRV = subprocess.Popen([PY, str(H / "admin_server.py"), "--port", str(PORT), "--dev-user", "tester", "--site", str(SITE)],
                       cwd=H, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
URL = f"http://127.0.0.1:{PORT}/admin/"
for _ in range(100):
    try:
        urllib.request.urlopen(URL + "api/status", timeout=2)
        break
    except OSError:
        time.sleep(0.1)

errors = []
try:
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        page = br.new_page(viewport={"width": 1280, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ------------------------------------------------------------------------------------- 1. languages
        for lang, tab in (("de", "Zu entscheiden"), ("en", "To decide"), ("fr", "À décider")):
            page.goto(URL + f"?lang={lang}")
            page.wait_for_selector("#instName:not(:empty)")
            body = page.inner_text("body")
            check(f"1 {lang}: the page opens translated", tab in page.inner_text("#tab-decide")
                  and not re.search(r"\badmin\.[a-z]", body), body[:400])
        page.set_viewport_size({"width": 390, "height": 800})
        page.reload()
        page.wait_for_selector("#instName:not(:empty)")
        check("1 no horizontal scroll at 390 px", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(URL + "?lang=en")
        page.wait_for_selector("#instName:not(:empty)")
        check("1 who is signed in, what is live", "tester" in page.inner_text("#who")
              and "cards" in page.inner_text("#liveLine"), page.inner_text("header"))

        # ------------------------------------------------------------------------------------- 2. review
        check("2 no review yet", "No review yet" in page.inner_text("#rowsDecide"))
        page.click("#btnNew")
        page.click("#dlgOk")
        page.wait_for_selector("#rowsDecide .row")
        titles = page.locator("#rowsDecide .row .title").all_inner_texts()
        check("2 « Show more » only when rows are left", not page.is_visible("#moreDecide"))
        check("2 a new review shows the rows", {"Akademie Digital Citizen", "Vogelzug am Abend", "Bürger messen Luft"}
              <= set(titles), titles)
        row = page.locator("#rowsDecide .row", has_text="Akademie Digital Citizen")
        row.locator("button[data-w=publish]").click()
        page.wait_for_function("document.getElementById('saved').textContent==='Saved'")
        row = page.locator("#rowsDecide .row", has_text="Akademie Digital Citizen")
        check("2 a click decides, shown with who decided", row.locator("button[data-w=publish]").get_attribute("aria-pressed") == "true"
              and "Decided by tester" in row.inner_text())
        row.locator("summary").click()
        row.locator(".note").fill("Projekt der UZH")
        row.locator(".note").press("Tab")
        page.wait_for_function("document.getElementById('saved').textContent==='Saved'")
        page.fill("#q", "vogel")
        check("2 search filters the rows", page.locator("#rowsDecide .row").count() == 1)
        page.click("body", position={"x": 5, "y": 5})
        page.keyboard.press("j")
        page.keyboard.press("3")
        page.wait_for_function("document.getElementById('saved').textContent==='Saved'")
        check("2 keyboard: j then 3 rejects", page.locator("#rowsDecide .row button[data-w=reject]").get_attribute("aria-pressed") == "true")
        page.fill("#q", "luft")
        page.select_option("#bulkWord", "borderline")
        page.click("#bulkGo")
        page.click("#dlgOk")
        page.wait_for_function("[...document.querySelectorAll('#rowsDecide .row')].every(r=>r.classList.contains('d-borderline'))")
        check("2 a decision for all filtered rows", page.locator("#rowsDecide .row.d-borderline").count() == 2)
        page.reload()
        page.wait_for_selector("#rowsDecide .row")
        page.select_option("#fState", "done")
        capture(page, "review")
        check("2 the decisions are kept after a reload", page.locator("#rowsDecide .row").count() == 4
              and "Projekt der UZH" in page.locator("#rowsDecide .row", has_text="Akademie").locator(".note").input_value())

        # ------------------------------------------------------------------------------------- 3. apply
        page.click("#btnPreview")
        page.wait_for_selector("#dlg[open]")
        txt = page.inner_text("#dlgText")
        check("3 the preview says what would change", "2 projects" in txt and "2 publications and media" in txt, txt)
        page.click("#dlgCancel")
        page.click("#btnApply")
        page.wait_for_selector("#dlg[open]")
        page.click("#dlgOk")
        page.wait_for_selector("#pane-runs:not([hidden])")
        page.wait_for_function("/done|failed/.test(document.getElementById('logTitle').textContent)", timeout=300000)
        check("3 the apply job runs and ends well, with its log", "done" in page.inner_text("#logTitle")
              and "publication" in page.inner_text("#logText"), page.inner_text("#logText")[-800:])
        live = json.loads((SITE / "data" / "cartographie.json").read_text("utf-8"))
        names = {e["name"] for e in live["entities"]}
        check("3 the map is published with the decided card", "Akademie Digital Citizen" in names
              and "Vogelzug am Abend" not in names)
        page.click("#tab-decide")
        check("3 the applied review takes no more decisions", page.is_disabled("#btnApply")
              and "were applied" in page.inner_text("#banner"), page.inner_text("#banner"))

        # ------------------------------------------------------------------------------------- 4. runs
        page.click("#tab-runs")
        jobs = page.locator("#jobs .job strong").all_inner_texts()
        check("4 the four jobs are offered", jobs == ["Daily update", "Crawl of the sites", "Weekly update", "Publish the map"], jobs)
        page.locator("#jobs button[data-job=publish]").click()
        page.click("#dlgOk")
        page.wait_for_function("/Publish the map — (done|failed)/.test(document.getElementById('logTitle').textContent)",
                               timeout=300000)
        check("4 « Publish the map » runs and ends well", "done" in page.inner_text("#logTitle"), page.inner_text("#logText")[-600:])
        check("4 no Stop button on a finished run", not page.is_visible("#btnStop"))
        capture(page, "runs")
        check("4 the history lists both runs", page.locator("#runsBody tr").count() == 2)

        # ------------------------------------------------------------------------------------- 5. sites
        page.click("#tab-sites")
        page.wait_for_selector("#sitesBody tr[data-id]")
        n_list = page.locator("#sitesBody tr[data-id]").count()
        check("5 the lists' sites are shown with their row", n_list >= 3 and "Excel list" in page.inner_text("#sitesBody"))
        page.fill("#siteName", "Labor Stadtnatur")
        page.fill("#siteUrl", "stadtnatur.example.ch/labor")
        page.fill("#siteComment", "von Hand")
        page.click("#siteForm button[type=submit]")
        page.wait_for_selector("#sitesBody tr.mine")
        mine = page.locator("#sitesBody tr.mine")
        check("5 a site is added and shown with who added it", "is added" in page.inner_text("#banner")
              and "Added by tester" in mine.inner_text() and "https://stadtnatur.example.ch/labor" in mine.inner_text(),
              mine.inner_text())
        page.fill("#siteName", "Labor Stadtnatur")
        page.fill("#siteUrl", "anders.example.ch")
        page.click("#siteForm button[type=submit]")
        page.wait_for_function("document.getElementById('banner').textContent.includes('not added')")
        check("5 a name already taken is refused, in words", "already have" in page.inner_text("#banner"),
              page.inner_text("#banner"))
        mine.locator("button[data-act=edit]").click()
        page.fill("#dlg-comment", "geprüft")
        page.click("#dlgOk")
        page.wait_for_function("document.querySelector('#sitesBody tr.mine').textContent.includes('geprüft')")
        check("5 an added site can be changed", "geprüft" in page.locator("#sitesBody tr.mine").inner_text())
        page.locator("#sitesBody tr.mine button[data-act=remove]").click()
        page.click("#dlgOk")
        page.wait_for_function("!document.querySelector('#sitesBody tr.mine')")
        check("5 an added site can be removed; the lists' sites have no remove button",
              page.locator("#sitesBody tr[data-id]").count() == n_list
              and page.locator("#sitesBody button[data-act=remove]").count() == 0)
        capture(page, "sites")
        # (the refused site above answers 400 on purpose: Chromium logs it, the page shows the reason)
        errors = [e for e in errors if "status of 400" not in e]
        check("1 no console error", not errors, errors)
        br.close()
finally:
    SRV.terminate()
    SRV.wait()

print()
print(f"BILAN test_admin_site : {'tout passe' if not KO else f'{len(KO)} KO'}")
sys.exit(1 if KO else 0)
