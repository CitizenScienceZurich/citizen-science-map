#!/usr/bin/env python3
"""Backend of the admin view (admin/ next to scp/): the review in the browser, and the runs started by hand.

    python3 admin_server.py [--port 8765]                    on the server (systemd unit scp-admin.service)
    python3 admin_server.py --dev-user me --site ../scp       on a workstation: also serves admin/ and the site

It listens on 127.0.0.1 only. nginx asks the admin password (its own file, not the site's) and passes the user name
in X-Remote-User; a request without it is refused. Requests that change something must carry « X-SCP-Admin: 1 »
(a page of another site cannot send it without a preflight, which is never answered) and come from the same origin.

What it does, and nothing else:
  sites     the sites of the lists (read only) and those added here (data/<id>/sites.json): add, rename, remove;
            a crawl of one site now.
  review    the current review (review.py snapshot): rows, decisions saved so far, who decided; a new review; one
            decision saved per row (review/draft-<id>.json); a preview of what applying would change (review.py,
            appliquer_jugements.py --dry); the workbook to download; a filled workbook uploaded and checked.
  runs      a fixed list of jobs, never a command from the request: daily (run_daily_vm.sh), weekly
            (run_snapshots_vm.sh), crawl, publish, apply, import (run_job_vm.sh). One at a time, refused while
            another run holds logs/.passage.verrou or a deployment is in progress; daily, weekly and crawl at most once
            an hour (they call outside services). Detached: a restart of this server does not stop them.
Every action is written to logs/admin.log (who, what, when, result).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import fcntl
import io
import json
import mimetypes
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402
from instance import config, organisations as org, runtime as rt, xlsx  # noqa: E402
import review  # noqa: E402

PREFIX = "/admin/api"
LOCK = DATA / "logs" / ".passage.verrou"
DEPLOYING = DATA / "backups" / ".deploiement-en-cours"
RUNS = DATA / "logs" / "admin-runs.json"
AUDIT = DATA / "logs" / "admin.log"
SCHEDULE = DATA / "schedule.on"     # present = the cron lines (run_*_vm.sh --cron) run; absent = they exit at once
UPLOADS = DATA / review.FOLDER / "uploads"
MAX_BODY = 10 * 1024 * 1024
HOURLY = 3600
# The only things that can be started. {date}: the day the job starts (the scripts' own log of that day).
JOBS = {
    "daily": {"script": "run_daily_vm.sh", "log": "logs/daily_{date}.log", "hourly": True},
    "weekly": {"script": "run_snapshots_vm.sh", "log": "logs/snapshots_{date}.log", "hourly": True},
    "crawl": {"script": "run_job_vm.sh", "args": ["crawl"], "hourly": True, "arg": "site?"},
    "publish": {"script": "run_job_vm.sh", "args": ["publish"]},
    "apply": {"script": "run_job_vm.sh", "args": ["apply"], "arg": "review"},
    "import": {"script": "run_job_vm.sh", "args": ["import"], "arg": "upload"},
}
SCRIPTS = Path(os.environ.get("SCP_ADMIN_SCRIPTS") or HERE)    # where the run_*.sh scripts are (another folder: tests)
_state = threading.Lock()          # runs file, drafts, snapshots: one writer at a time


class Problem(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def audit(user: str, action: str, detail: str, result: str) -> None:
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": _now(), "user": user, "action": action, "detail": detail, "result": result},
                           ensure_ascii=False) + "\n")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)


def lock_held() -> bool:
    """True if a run (cron, deployment script, a job of this server) holds the run lock."""
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
    return False


def _tail(path: Path, size: int = 12000) -> str:
    try:
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            n = f.tell()
            f.seek(max(0, n - size))
            text = f.read().decode("utf-8", "replace")
        return text if n <= size else "…" + text[text.find("\n") + 1:]
    except OSError:
        return ""


# ------------------------------------------------------------------------------------------------------------ runs
def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _refresh(run: dict) -> dict:
    """State of a run from its exit file and process: running, done (with its code), stopped or lost."""
    if run.get("state") in ("done", "stopped", "lost"):
        return run
    code = (DATA / run["exit"]).read_text().strip() if (DATA / run["exit"]).exists() else ""
    if code:
        run.update(state="done", code=int(code) if code.lstrip("-").isdigit() else -1,
                   ended=datetime.datetime.fromtimestamp((DATA / run["exit"]).stat().st_mtime).isoformat(timespec="seconds"))
    elif not _alive(run["pid"]):
        run.update(state="stopped" if run.get("stop_asked") else "lost", ended=_now())
    return run


def runs() -> list[dict]:
    with _state:
        items = [_refresh(r) for r in _read_json(RUNS, [])]
        _write_json(RUNS, items)
    return items


def start(job: str, user: str, arg: str = "") -> dict:
    spec = JOBS.get(job)
    if not spec:
        raise Problem(400, f"unknown job « {job} »")
    cmd = ["bash", str(SCRIPTS / spec["script"]), *spec.get("args", [])]
    if spec.get("arg") == "review":
        if not review.load(arg):
            raise Problem(404, f"review « {arg} » is unknown")
        cmd.append(arg)
    elif spec.get("arg") == "site?" and arg:
        if arg not in {o.id for o in config.load().organisations}:
            raise Problem(404, f"site « {arg} » is not in the lists")
        cmd.append(arg)
    elif spec.get("arg") == "upload":
        path = UPLOADS / Path(arg).name
        if not arg or not path.is_file() or path.suffix != ".xlsx":
            raise Problem(404, f"uploaded workbook « {arg} » is unknown")
        cmd.append(str(path))
    with _state:
        items = [_refresh(r) for r in _read_json(RUNS, [])]
        running = next((r for r in items if r["state"] == "running"), None)
        if running:
            raise Problem(409, f"a job is running: {running['job']} started by {running['user']} at {running['started']}")
        if lock_held():
            raise Problem(409, "another run holds the lock (the daily or weekly run, or a deployment script): try later")
        if DEPLOYING.exists():
            raise Problem(409, "a deployment is in progress or was interrupted (backups/.deploiement-en-cours)")
        if spec.get("hourly"):
            last = next((r for r in reversed(items) if r["job"] == job and (r.get("arg") or "") == arg), None)
            if last and time.time() - datetime.datetime.fromisoformat(last["started"]).timestamp() < HOURLY:
                raise Problem(429, f"{job}{' ' + arg if arg else ''} was started less than an hour ago "
                                   f"({last['started']}): it calls outside services, wait a little")
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        rid = f"{stamp}-{job}"
        log, exit_file = f"logs/admin-{rid}.log", f"logs/admin-{rid}.exit"
        env = {**os.environ, "SCP_DATA": str(DATA), "SCP_INSTANCE": rt.INST.id, "PYTHONUNBUFFERED": "1"}
        with open(DATA / log, "ab") as out:
            p = subprocess.Popen(["bash", "-c", 'cd "$1" && shift 2 && "$@"; echo $? > "$0"', str(DATA / exit_file),
                                  str(HERE), "--", *cmd], stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 env=env, start_new_session=True)
        run = {"id": rid, "job": job, "arg": arg, "user": user, "started": _now(), "pid": p.pid, "state": "running",
               "log": log, "exit": exit_file,
               "own_log": spec["log"].format(date=datetime.date.today().isoformat()) if spec.get("log") else ""}
        items.append(run)
        _write_json(RUNS, items[-60:])
    threading.Thread(target=p.wait, daemon=True).start()       # reaps the child; state comes from the exit file
    return run


def stop(rid: str, user: str) -> dict:
    with _state:
        items = [_refresh(r) for r in _read_json(RUNS, [])]
        run = next((r for r in items if r["id"] == rid), None)
        if not run:
            raise Problem(404, f"run « {rid} » is unknown")
        if run["state"] != "running":
            raise Problem(409, f"run « {rid} » is not running")
        with contextlib.suppress(ProcessLookupError):
            os.killpg(run["pid"], signal.SIGTERM)
        run["stop_asked"] = user
        _write_json(RUNS, items)
    return run


def run_log(rid: str) -> dict:
    run = next((r for r in runs() if r["id"] == rid), None)
    if not run:
        raise Problem(404, f"run « {rid} » is unknown")
    return {"run": run, "log": _tail(DATA / run["log"]), "own_log": _tail(DATA / run["own_log"]) if run["own_log"] else ""}


# ---------------------------------------------------------------------------------------------------------- review
def _review_view(r: dict) -> dict:
    d = review.draft(r["id"])
    return {"id": r["id"], "made": r["made"], "decide": r["decide"], "published": r["published"], "draft": d,
            "merged": r.get("merged", 0)}


def current_review() -> dict:
    r = review.latest()
    return _review_view(r) if r else {"id": "", "decide": [], "published": [], "draft": {}}


def new_review(user: str) -> dict:
    if lock_held():         # a run is rewriting the candidates the snapshot reads
        raise Problem(409, "a run is in progress: start the new review when it has ended")
    with _state:
        old = review.latest()
        with contextlib.redirect_stdout(io.StringIO()):
            r = review.snapshot()
        kept = review.carry_over(old["id"], r) if old else 0
    audit(user, "new review", r["id"], f"{len(r['decide'])} to decide, {len(r['published'])} published, {kept} decisions kept")
    return {**_review_view(r), "kept": kept}


def save_decisions(review_id: str, user: str, changes: list) -> dict:
    r = review.load(review_id)
    if not r:
        raise Problem(404, f"review « {review_id} » is unknown")
    keys = {x.get("Key") for x in r["decide"]}
    links = {x.get("Link") for x in r["published"]}
    allowed = {"decide": set(review.DECIDE_CHOICES), "published": set(review.PUBLISHED_CHOICES)}
    if any(x["state"] == "running" and x["job"] == "apply" and x["arg"] == review_id for x in runs()):
        raise Problem(409, "the decisions of this review are being applied: wait for the end of the run")
    with _state:
        d = review.draft(review_id)
        if d["applied"]:
            raise Problem(409, f"the decisions of this review were applied on {d['applied']}: start a new review")
        for c in changes:
            sheet, rid = c.get("sheet"), str(c.get("id") or "")
            if sheet not in allowed or rid not in (keys if sheet == "decide" else links):
                raise Problem(400, f"row « {rid} » of « {sheet} » is not in this review")
            decision = str(c.get("decision") or "")
            if decision and decision not in allowed[sheet]:
                raise Problem(400, f"« {decision} » is not a decision ({', '.join(sorted(allowed[sheet]))})")
            note = str(c.get("note") or "")[:1000]
            if not decision and not note:
                d[sheet].pop(rid, None)
            else:
                d[sheet][rid] = {"decision": decision, "note": note, "user": user, "at": _now()}
        review.save_draft(review_id, d)
    audit(user, "decisions", review_id, f"{len(changes)} row(s)")
    return {"saved": len(changes), "draft": d}


def preview(review_id: str, user: str) -> dict:
    try:
        done = review.apply_draft(review_id, dry=True, capture=True)
    except review.Refused as exc:
        return {"ok": False, "message": str(exc)}
    audit(user, "preview", review_id, done["summary"])
    return {"ok": done["code"] == 0, "summary": done["summary"], "counts": done["counts"],
            "undecided": done["undecided"], "output": done["output"][-20000:]}


def workbook(review_id: str) -> Path:
    r = review.load(review_id)
    if not r:
        raise Problem(404, f"review « {review_id} » is unknown")
    out = DATA / review.FOLDER / f"review-{review_id}.xlsx"
    if not out.exists():
        with contextlib.redirect_stdout(io.StringIO()):
            review.export(out, r)
    return out


def upload(body: bytes, user: str) -> dict:
    if not body.startswith(b"PK"):
        raise Problem(400, "this is not an .xlsx workbook")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{re.sub(r'[^A-Za-z0-9_-]', '', user)[:30] or 'admin'}.xlsx"
    (UPLOADS / name).write_bytes(body)
    done = subprocess.run([sys.executable, str(HERE / "review.py"), "import", str(UPLOADS / name), "--dry"], cwd=HERE,
                          capture_output=True, text=True, timeout=600,
                          env={**os.environ, "SCP_DATA": str(DATA), "SCP_INSTANCE": rt.INST.id})
    out = (done.stdout + done.stderr)[-20000:]
    audit(user, "upload", name, "checked" if done.returncode == 0 else "refused")
    return {"ok": done.returncode == 0, "upload": name, "output": out}


def status() -> dict:
    live = Path(os.environ.get("SCP_SITE") or HERE.parent / "scp") / "data" / "cartographie.json"
    d = _read_json(live, {})
    meta = d.get("meta") or {} if isinstance(d, dict) else {}
    cand = _read_json(DATA / review.CANDIDATES, {}).get("candidats") or {}
    m = rt.INST.meta
    return {"instance": {"id": rt.INST.id, "name": m.get("short_name") or rt.INST.id,
                         "languages": list(m.get("languages") or ["fr"]), "default_language": m.get("default_language") or "fr"},
            "live": {"cards": len(d.get("entities") or []) if isinstance(d, dict) else 0, "date": meta.get("date") or ""},
            "queue": sum(len(v) for v in cand.values() if isinstance(v, list)),
            "lock": lock_held(), "deploying": DEPLOYING.exists(),
            "alerts": _tail(DATA / "logs" / "alertes.log", 3000),
            "jobs": {k: {"hourly": bool(v.get("hourly"))} for k, v in JOBS.items() if v.get("arg") in (None, "site?")},
            "schedule": schedule()}


def schedule() -> dict:
    d = _read_json(SCHEDULE, {})
    return {"on": SCHEDULE.exists(), "since": d.get("since", "") if isinstance(d, dict) else "",
            "by": d.get("by", "") if isinstance(d, dict) else ""}


def set_schedule(user: str, body) -> dict:
    on = body.get("on") if isinstance(body, dict) else None
    if not isinstance(on, bool):
        raise Problem(400, "« on » must be true or false")
    if on:
        _write_json(SCHEDULE, {"since": _now(), "by": user})
    else:
        SCHEDULE.unlink(missing_ok=True)
    audit(user, "schedule", "on" if on else "off", "ok")
    return schedule()



# ----------------------------------------------------------------------------------------------------------- sites
# The sites the crawler reads and whose pages prove a connection: the rows of the lists (context/<id>/, read only
# here) and the sites added in the admin view (data/<id>/sites.json, instance/config.py merges them).
def _sites_file() -> Path:
    return config.sites_path(rt.INST.folder)


def _admin_sites() -> list[dict]:
    return config.admin_sites(rt.INST.folder)


def list_sites() -> dict:
    inst = config.load()
    report = _read_json(DATA / "logs" / "crawl_report.json", {})
    last = report.get("organisations") or {}
    stopped = report.get("hosts_stopped") or {}
    admin = _admin_sites()
    rows = []
    for o in inst.organisations:
        mine = o.row.file == config.ADMIN_FILE
        a = admin[o.row.number - 1] if mine and 0 < o.row.number <= len(admin) else {}
        rows.append({"id": o.id, "name": o.name, "url": o.url, "scope": o.scope, "crawled": o.crawl,
                     "origin": "admin" if mine else "list", "where": "" if mine else o.row.where,
                     "comment": o.row.comment, "status": o.row.status, "added_by": a.get("added_by", ""),
                     "added_at": a.get("added_at", ""), "last_crawl": last.get(o.id) or {},
                     "problems": {h: why for h, why in stopped.items() if o.covers(h.removeprefix("www."), "/")}})
    skipped = [w for w in inst.warnings if "of the admin view not used" in w]
    rp = DATA / "logs" / "crawl_report.json"
    at = datetime.datetime.fromtimestamp(rp.stat().st_mtime).isoformat(timespec="seconds") if rp.exists() else ""
    return {"sites": rows, "skipped": skipped, "crawled_at": at, "focus": report.get("focus") or []}


def _check_site(name: str, url: str, sites: list[dict]) -> str:
    """The id the site gets, or Problem with the reason in words."""
    name, url = name.strip(), url.strip()
    if not 2 <= len(name) <= 120:
        raise Problem(400, "a name of 2 to 120 characters is needed")
    try:
        org.split_url(org.clean_url(url))
    except ValueError as exc:
        raise Problem(400, f"the address cannot be read: {exc}") from None
    inst = config.load(sites=sites)
    mine = [o for o in inst.organisations if o.row.file == config.ADMIN_FILE and o.row.number == len(sites)]
    if not mine:
        why = next((w.split(" not used: ", 1)[1] for w in reversed(inst.warnings)
                    if f"« {name} » of the admin view not used" in w), "it cannot be used")
        raise Problem(400, why)
    return mine[0].id


def add_site(user: str, body: dict) -> dict:
    name, url, comment = (str(body.get(k) or "").strip() for k in ("name", "url", "comment"))
    with _state:
        sites = _admin_sites()
        new = {"name": name, "url": org.clean_url(url), "comment": comment[:500], "added_by": user, "added_at": _now()}
        sid = _check_site(name, url, sites + [new])
        _write_json(_sites_file(), {"sites": sites + [new]})
    audit(user, "add site", f"{name} {new['url']}", sid)
    return {"id": sid, **new}


def _find_admin(sid: str, sites: list[dict]) -> int:
    inst = config.load(sites=sites)
    o = next((o for o in inst.organisations if o.id == sid), None)
    if not o:
        raise Problem(404, f"site « {sid} » is not in the lists")
    if o.row.file != config.ADMIN_FILE:
        raise Problem(403, f"« {o.name} » comes from {o.row.where}: change it there")
    return o.row.number - 1


def edit_site(user: str, sid: str, body: dict) -> dict:
    with _state:
        sites = _admin_sites()
        i = _find_admin(sid, sites)
        cur = dict(sites[i])
        if "name" in body:
            cur["name"] = str(body["name"] or "").strip()
        if "comment" in body:
            cur["comment"] = str(body["comment"] or "")[:500]
        trial = sites[:i] + sites[i + 1:] + [cur]          # checked as if added last
        new_id = _check_site(cur["name"], cur["url"], trial)
        sites[i] = cur
        _write_json(_sites_file(), {"sites": sites})
    audit(user, "edit site", sid, new_id)
    return {"id": new_id, **cur}


def remove_site(user: str, sid: str) -> dict:
    with _state:
        sites = _admin_sites()
        i = _find_admin(sid, sites)
        gone = sites.pop(i)
        _write_json(_sites_file(), {"sites": sites})
    audit(user, "remove site", f"{sid} {gone['url']}", "removed")
    return {"removed": sid}


def sites_workbook() -> bytes:
    rows = [[s["name"], s["url"], s["comment"], s["status"],
             s["where"] or f"admin view, {s['added_by']}, {s['added_at'][:10]}"] for s in list_sites()["sites"]]
    out = io.BytesIO()          # in memory: two downloads at once never share a file
    xlsx.write(out, [{"name": "Sites", "header": ["Name", "Web address", "Comment", "Status", "Origin"], "rows": rows,
                      "widths": [50, 50, 50, 20, 50]}])
    return out.getvalue()

# ------------------------------------------------------------------------------------------------------------ http
class Handler(BaseHTTPRequestHandler):
    server_version = "scp-admin"
    dev_user = ""
    site: Path | None = None
    admin: Path | None = None

    def log_message(self, fmt, *args):       # nginx keeps the access log
        pass

    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, value) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _user(self) -> str:
        user = (self.headers.get("X-Remote-User") or "").strip() or self.dev_user
        if not user:
            raise Problem(401, "no user: the admin view is reached through nginx, which asks the admin password")
        return user[:60]

    def _writing(self) -> None:
        if self.headers.get("X-SCP-Admin") != "1":
            raise Problem(403, "missing X-SCP-Admin header")
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != (self.headers.get("X-Forwarded-Host") or self.headers.get("Host")):
            raise Problem(403, "request from another site")

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise Problem(413, "too large")
        return self.rfile.read(n) if n else b""

    def _body_json(self):
        try:
            return json.loads(self._body() or b"{}")
        except ValueError:
            raise Problem(400, "the body is not JSON") from None

    def _static(self, path: str) -> bool:
        """Workstation only (--site): the admin page and the site, as nginx serves them on the server."""
        if not self.site:
            return False
        rel = unquote(path)
        base = self.admin if rel.startswith("/admin/") else self.site
        rel = rel[len("/admin/"):] if rel.startswith("/admin/") else rel.lstrip("/")
        f = (base / (rel or "index.html")).resolve()
        if f.is_dir():
            f = f / "index.html"
        if not f.is_relative_to(base.resolve()) or not f.is_file():
            self._json(404, {"error": "not found"})
            return True
        self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        return True

    def _route(self, method: str) -> None:
        path = urlsplit(self.path).path
        if not path.startswith(PREFIX + "/"):
            if method in ("GET", "HEAD") and self._static(path):
                return
            raise Problem(404, "not found")
        user = self._user()
        parts = [p for p in path[len(PREFIX):].split("/") if p]
        if method != "GET":
            self._writing()
        match method, parts:
            case "GET", ["status"]:
                self._json(200, {**status(), "user": user})
            case "GET", ["review"]:
                self._json(200, current_review())
            case "POST", ["review"]:
                self._json(200, new_review(user))
            case "PUT", ["review", rid, "decisions"]:
                body = self._body_json()
                self._json(200, save_decisions(rid, user, body.get("changes") if isinstance(body, dict) else []))
            case "POST", ["review", rid, "preview"]:
                self._json(200, preview(rid, user))
            case "GET", ["review", name] if name.endswith(".xlsx"):
                f = workbook(name[:-5])
                self._send(200, f.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           {"Content-Disposition": f'attachment; filename="{f.name}"'})
            case "POST", ["review", "upload"]:
                self._json(200, upload(self._body(), user))
            case "GET", ["sites"]:
                self._json(200, list_sites())
            case "GET", ["sites.xlsx"]:
                self._send(200, sites_workbook(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           {"Content-Disposition": 'attachment; filename="sites.xlsx"'})
            case "POST", ["sites"]:
                self._json(200, add_site(user, self._body_json()))
            case "PUT", ["sites", sid]:
                self._json(200, edit_site(user, sid, self._body_json()))
            case "DELETE", ["sites", sid]:
                self._json(200, remove_site(user, sid))
            case "PUT", ["schedule"]:
                self._json(200, set_schedule(user, self._body_json()))
            case "GET", ["runs"]:
                self._json(200, {"runs": list(reversed(runs()))})
            case "POST", ["runs"]:
                body = self._body_json()
                job, arg = str(body.get("job") or ""), str(body.get("arg") or "")
                try:
                    run = start(job, user, arg)
                except Problem as exc:
                    audit(user, f"start {job}", arg, f"refused: {exc}")
                    raise
                audit(user, f"start {job}", arg, run["id"])
                self._json(200, run)
            case "POST", ["runs", rid, "stop"]:
                run = stop(rid, user)
                audit(user, "stop", rid, "asked")
                self._json(200, run)
            case "GET", ["runs", rid, "log"]:
                self._json(200, run_log(rid))
            case _:
                raise Problem(404, "not found")

    def _handle(self, method: str) -> None:
        try:
            self._route(method)
        except Problem as exc:
            self._json(exc.status, {"error": str(exc)})
        except Exception as exc:          # noqa: BLE001 — answered, and the server keeps running
            self._json(500, {"error": f"{exc.__class__.__name__}: {exc}"})

    def do_GET(self):
        self._handle("GET")

    def do_HEAD(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=int(os.environ.get("SCP_ADMIN_PORT") or 8765))
    ap.add_argument("--dev-user", default="", help="workstation only: the user when no X-Remote-User is given")
    ap.add_argument("--site", type=Path, help="workstation only: also serve this site folder and admin/")
    a = ap.parse_args()
    Handler.dev_user = a.dev_user
    if a.site:
        Handler.site, Handler.admin = a.site.resolve(), HERE.parent / "admin"
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"admin server on http://127.0.0.1:{a.port}{PREFIX}/ — data {DATA}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
