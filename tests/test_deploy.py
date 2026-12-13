#!/usr/bin/env python3
"""Deployment, backup and rollback scripts (deploiement/), run for real against a simulated server.

The « server » is a temporary folder: `ssh` is replaced by a script that runs the command there with an empty
environment, and a local web server serves its scp/ folder. The repository is copied, never touched. Not covered: the
real ssh, flock and /proc (Linux). One line per check; exit code 1 if one fails.
"""
import functools
import hashlib
import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading

sys.dont_write_bytecode = True
import instances

ROOT = instances.DEPOT
TMP = pathlib.Path(tempfile.mkdtemp(prefix="scp-deploy."))
REPO, SRV, BIN = TMP / "repo", TMP / "server", TMP / "bin"
KO = N = 0


def check(name, ok, detail=""):
    global KO, N
    N += 1
    KO += not ok
    print(f"{'OK' if ok else 'KO':<4} | {name}" + (f" | {' '.join(str(detail).split())[-700:]}" if detail and not ok else ""), flush=True)


def run(*cmd, env=None, cwd=REPO):
    r = subprocess.run(list(cmd), cwd=cwd, env=env or ENV, capture_output=True, text=True, errors="replace", timeout=300)
    return r.returncode, r.stdout + r.stderr


def tree(folder, skip=("__pycache__",)):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*"))
            if p.is_file() and not any(x in p.parts for x in skip)}


def commit(msg="change"):
    subprocess.run("git add -A && git -c user.name=t -c user.email=t@example.org commit -qm '%s'" % msg, shell=True, cwd=REPO, check=True,
                   capture_output=True)


def deploy(*args, **env):
    return run("bash", "deploiement/deployer.sh", *args, env={**ENV, **env})


# ---------------------------------------------------------------- a repository, a server, a web server
REPO.mkdir(); SRV.mkdir(); BIN.mkdir()
for f in subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines():
    if (ROOT / f).is_file():
        (REPO / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, REPO / f)
subprocess.run(["git", "init", "-q"], cwd=REPO, check=True)
instances.write(REPO / "context")
for i in ("pilot", "valmont"):
    (REPO / "context" / i / ".gitignore").write_text("*\n!.gitignore\n")
(REPO / "context" / "pilot" / "~$list.xlsx").write_text("Excel lock")
(REPO / "context" / "pilot" / "Liste für später.txt").write_text("an accented name with spaces")
(BIN / "ssh").write_text(f'''#!/bin/bash
shift 5
[ -f "{TMP}/ssh-down" ] && exit 255
cd "{SRV}" && exec env -i HOME="{SRV}" PATH="{BIN}/remote:{os.environ['PATH']}" LANG=C.UTF-8 bash -c "$*"
''')
(BIN / "remote").mkdir()
(BIN / "remote" / "date").write_text('#!/bin/bash\n[ "$1" = "+%u %H%M" ] && { cat "' + str(TMP) + '/clock" 2>/dev/null || echo "3 1200"; exit; }\nexec /bin/date "$@"\n')
(BIN / "remote" / "python3").write_text(f'#!/bin/bash\n[ -n "$FAKE" ] || true\nexec "{sys.executable}" "$@"\n')
for p in (BIN / "ssh", BIN / "remote" / "date", BIN / "remote" / "python3"):
    p.chmod(0o755)
(SRV / "scp").mkdir()                                  # as infra/setup_server.sh leaves it: an empty served folder


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SRV / "scp")))
threading.Thread(target=httpd.serve_forever, daemon=True).start()
open_httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SRV)))   # badly configured
threading.Thread(target=open_httpd.serve_forever, daemon=True).start()
(REPO / "deploiement" / "config.env").write_text(f"SCP_SERVEUR=scp@server\nSCP_RACINE=.\nSCP_URL=http://127.0.0.1:{httpd.server_port}/\nSCP_INSTANCE=pilot\n")
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("SCP_")}, "PATH": f"{BIN}:{os.environ['PATH']}", "PYTHON": sys.executable}
commit("initial")
DATA = SRV / "data" / "pilot"
try:
    # -------------------------------------------------------- installation
    code, out = deploy()
    check("normal deployment on an empty server: refused", code == 1 and "--installation" in out, out)
    code, out = deploy("--a-blanc")
    check("dry run without an installation: refused, nothing written", code == 1 and tree(SRV) == {}, out)
    check("too many arguments: refused", deploy("--installation", "--x")[0] == 1 and tree(SRV) == {})
    code, out = deploy("--installation")
    check("installation: code 0", code == 0 and "Installation faite (0 fiches)" in out, out)
    check("installation: code, shared tables and this institution only",
          all((SRV / p).exists() for p in ("scp/index.html", "scp-harvest/publier.py", "defaults/sources.toml", "context/pilot/instance.toml",
                                            "context/pilot/Liste für später.txt"))
          and not any((SRV / p).exists() for p in ("context/valmont", "tests", "deploiement", "docs", "context/pilot/~$list.xlsx", "context/pilot/.gitignore")),
          sorted(p.name for p in SRV.iterdir()))
    check("installation: empty data created, institution recorded", json.loads((DATA / "cs_corpus_publications.json").read_text())["n"] == 0
          and (SRV / ".instance").read_text().strip() == "pilot")
    check("installation: configuration and data closed to other accounts", (SRV / "context").stat().st_mode & 0o077 == 0
          and (SRV / "data").stat().st_mode & 0o077 == 0)
    check("installation: no lock and no working file left", not (DATA / "backups" / ".deploiement-en-cours").exists()
          and not list((DATA / "backups").glob(".envoyes*")) and not list((SRV / "context").glob(".recu*")))
    code, out = deploy("--installation")
    check("second installation: refused", code == 1 and "pas une première installation" in out, out)

    # -------------------------------------------------------- the server works, then a new version arrives
    for f in ("cartographie_donnees.json", "cs_corpus_publications.json", "cs_media_evenements.json"):
        shutil.copyfile(ROOT / "tests" / "fixtures" / "uzh" / f, DATA / f)
    (DATA / "cs_allsources_bruts.json").write_text('{"items": {}}')
    before = {k: v for k, v in tree(DATA).items() if "/" not in k}
    (REPO / "scp" / "style.css").write_text((REPO / "scp" / "style.css").read_text() + "\n/* marque-2 */\n")
    (REPO / "scp-harvest" / "nouveau.py").write_text("X = 1\n")
    code, out = deploy()
    check("uncommitted changes: refused", code == 1 and "modifications non validées" in out, out)
    commit("v2")
    snapshot = tree(SRV)
    code, out = deploy("--a-blanc")
    check("dry run: an accented file name is not taken for an unknown file", "später" not in out, out)
    check("dry run: all checks, nothing written", code == 0 and tree(SRV) == snapshot, out)
    code, out = deploy()
    check("deployment: code 0, new code in place", code == 0 and "marque-2" in (SRV / "scp/style.css").read_text() and (SRV / "scp-harvest/nouveau.py").exists(), out)
    check("deployment: the data are untouched, byte for byte", {k: v for k, v in tree(DATA).items() if "/" not in k} == before)
    published = json.loads((SRV / "scp/data/cartographie.json").read_text())["entities"]
    check("deployment: the server's cards are published", len(published) > 0, out)
    rollback_v2 = sorted((DATA / "backups").glob("avant-*.restaurer.sh"))[-1]
    check("deployment: backups readable by the service account only", all(p.stat().st_mode & 0o077 == 0 for p in (DATA / "backups").glob("*.tgz")))

    # -------------------------------------------------------- configuration
    (REPO / "context/pilot/Liste für später.txt").unlink()
    toml = REPO / "context/pilot/instance.toml"
    good = toml.read_text()
    toml.write_text(good + "\n[unknown]\nx = 1\n")
    snapshot = tree(SRV)
    code, out = deploy()
    check("invalid configuration: refused before anything is sent", code == 1 and "invalide" in out and tree(SRV) == snapshot, out)
    toml.write_text(good.replace('default_language = "de"', 'default_language = "en"'))
    code, out = deploy()
    check("configuration changed: sent; a file removed here disappears there", code == 0 and 'default_language = "en"' in (SRV / "context/pilot/instance.toml").read_text()
          and not (SRV / "context/pilot/Liste für später.txt").exists(), out)
    cfg = REPO / "deploiement/config.env"
    mine = cfg.read_text()
    cfg.write_text(mine.replace("SCP_INSTANCE=pilot", "SCP_INSTANCE=valmont"))
    snapshot = tree(SRV)
    code, out = deploy()
    check("another institution on the same server: refused", code == 1 and "« pilot »" in out and tree(SRV) == snapshot, out)
    cfg.write_text(mine.replace("SCP_INSTANCE=pilot", "SCP_INSTANCE=../pilot"))
    check("institution given as a path: refused", deploy()[0] == 1 and tree(SRV) == snapshot)
    cfg.write_text(mine.replace("SCP_INSTANCE=pilot\n", ""))
    check("no institution in config.env: refused", deploy()[0] != 0 and tree(SRV) == snapshot)
    cfg.write_text(mine)

    # -------------------------------------------------------- refusals
    for f in ("scp-harvest/publier.py", "context/pilot/instance.toml"):
        original = (SRV / f).read_bytes()
        (SRV / f).write_bytes(original + b"\n# edited on the server\n")
        code, out = deploy()
        check(f"{f} edited on the server: refused", code == 1 and "modifiés" in out, out)
        (SRV / f).write_bytes(original)
    (DATA / "backups/.deploiement-en-cours").mkdir()
    (DATA / "backups/.deploiement-en-cours/depuis").write_text("2031-01-01 05:00:00")
    code, out = deploy()
    check("another deployment holds the lock: refused, lock kept", code == 1 and "2031-01-01" in out and (DATA / "backups/.deploiement-en-cours").exists(), out)
    shutil.rmtree(DATA / "backups/.deploiement-en-cours")
    (TMP / "clock").write_text("3 0500\n")
    code, out = deploy()
    check("during the daily run: refused", code == 1 and "cron quotidien" in out, out)
    (TMP / "clock").unlink()
    (TMP / "ssh-down").touch()
    code, out = deploy()
    check("server out of reach: not 0, and nothing is claimed", code != 0 and "Déployé" not in out, out)
    (TMP / "ssh-down").unlink()

    # -------------------------------------------------------- failure on the way → everything back
    corpus = DATA / "cs_corpus_publications.json"
    sound = corpus.read_bytes()
    corpus.write_bytes(b"{ broken")
    (REPO / "scp/style.css").write_text((REPO / "scp/style.css").read_text() + "\n/* marque-3 */\n")
    (REPO / "scp-harvest/autre.py").write_text("X = 1\n")
    toml.write_text(good.replace('short_name = "UZH"', 'short_name = "V3"'))
    commit("v3")
    kept = ("logs", "backups", "__pycache__")
    snapshot, page = tree(SRV, kept), (SRV / "scp/data/cartographie.json").read_bytes()
    code, out = deploy()
    check("build fails on the server: not 0, state restored", code not in (0, 2) and "état précédent restauré" in out, out)
    now = tree(SRV, kept)
    check("… code, configuration, page and last build exactly as before; data not touched", now == snapshot
          and corpus.read_bytes() == b"{ broken" and (SRV / "scp/data/cartographie.json").read_bytes() == page,
          sorted(k for k in set(now) | set(snapshot) if now.get(k) != snapshot.get(k)))
    check("… no lock, no working file", not (DATA / "backups/.deploiement-en-cours").exists() and not list((DATA / "backups").glob(".envoyes*"))
          and not list((SRV / "context").glob(".recu*")))
    corpus.write_bytes(sound)
    code, out = deploy()
    check("same version once the cause is repaired: deployed", code == 0 and "marque-3" in (SRV / "scp/style.css").read_text(), out)

    # -------------------------------------------------------- rollback by hand, after the server went on working
    rollback = sorted((DATA / "backups").glob("avant-*.restaurer.sh"))[-1]
    d = json.loads(sound)
    d["publications"].append(dict(d["publications"][0], id="pub-99999", doi="10.9/new", title="Added since the deployment by the daily run zzqx",
                                  url="https://example.org/new"))
    d["n"] = len(d["publications"])
    corpus.write_text(json.dumps(d, ensure_ascii=False))
    added = corpus.read_bytes()
    code, out = run("bash", str(rollback), env={"HOME": str(SRV), "PATH": f"{BIN}/remote:{os.environ['PATH']}", "LANG": "C.UTF-8"}, cwd=SRV)
    check("rollback by hand: previous code and configuration", code == 0 and "marque-3" not in (SRV / "scp/style.css").read_text()
          and not (SRV / "scp-harvest/autre.py").exists() and "V3" not in (SRV / "context/pilot/instance.toml").read_text(), out)
    check("… data kept, with what was added since, and published by the previous code", corpus.read_bytes() == added
          and "zzqx" in (SRV / "scp/data/cartographie.json").read_text(), out)
    code, out = run("bash", str(rollback), "--deploiement-interrompu", env=ENV, cwd=SRV)
    check("« interrupted » rollback without an interrupted deployment: refused", code == 1 and "REFUS" in out, out)
    code, out = deploy()
    check("deployment after a rollback", code == 0 and "marque-3" in (SRV / "scp/style.css").read_text(), out)

    # -------------------------------------------------------- older version, exposed files, backup
    subprocess.run(["git", "checkout", "-q", "-b", "old", "HEAD~1"], cwd=REPO, check=True)
    code, out = deploy()
    check("a commit older than the server's: refused", code == 1 and "reviendrait en arrière" in out, out)
    subprocess.run(["git", "checkout", "-q", "-"], cwd=REPO, check=True)
    cfg.write_text(mine.replace(str(httpd.server_port) + "/", f"{open_httpd.server_port}/scp/"))
    code, out = deploy()
    check("web server that also serves the data: seen (code 2), named", code == 2 and "cs_corpus_publications.json est LISIBLE" in out
          and "instance.toml est LISIBLE" in out, out)
    cfg.write_text(mine)
    (DATA / "logs").mkdir(exist_ok=True)
    (DATA / "logs/alertes.log").write_text("ALERTE test\n")
    snapshot = tree(SRV)
    code, out = run("bash", "deploiement/sauvegarder_donnees.sh")
    copies = list((REPO / "sauvegardes/pilot").glob("*.tgz"))
    check("data download: complete archive, nothing written on the server, nothing replaced here", code == 0 and len(copies) == 1
          and tree(SRV) == snapshot and not (REPO / "data").exists(), out)
    check("… not seen by git", "sauvegardes" not in run("git", "status", "--porcelain")[1])
    (REPO / "data/pilot").mkdir(parents=True)
    (REPO / "data/pilot/mine.json").write_text("{}")
    code, out = run("bash", "deploiement/sauvegarder_donnees.sh", "--utiliser")
    check("… --utiliser: in place here, the previous folder kept", code == 0 and (REPO / "data/pilot/cs_corpus_publications.json").read_bytes() == added
          and (REPO / "data/pilot/logs/alertes.log").exists() and len(list((REPO / "data").glob("pilot.avant-*/mine.json"))) == 1, out)
    before = {k: v for k, v in tree(DATA).items() if "/" not in k}
    (REPO / "data/pilot/cs_corpus_publications.json").write_text("{}")
    code, out = deploy()
    check("local data are never sent", code == 0 and {k: v for k, v in tree(DATA).items() if "/" not in k} == before, out)
    corpus.write_bytes(b"{ broken")
    n = len(list((REPO / "sauvegardes/pilot").glob("*")))
    code, out = run("bash", "deploiement/sauvegarder_donnees.sh", "--utiliser")
    check("unreadable data on the server: download refused, nothing kept or replaced", code == 1
          and len(list((REPO / "sauvegardes/pilot").glob("*"))) == n, out)
finally:
    httpd.shutdown(); open_httpd.shutdown()
    if os.environ.get("SCP_GARDER") == "1":
        print("kept:", TMP)
    else:
        shutil.rmtree(TMP, ignore_errors=True)
print(f"BILAN deploy: {N - KO} OK, {KO} KO")
sys.exit(1 if KO else 0)
