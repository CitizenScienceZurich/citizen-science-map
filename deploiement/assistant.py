#!/usr/bin/env python3
"""Guided installation and update of an instance of the map — started by ./deploy.sh (README § 0).

    ./deploy.sh                       choose an institution, then install it or update it
    ./deploy.sh <id>                  install (no server yet) or update (deployment) this institution
    ./deploy.sh <id> server           prepare the server again with the saved settings (e.g. after adding a domain name)
    ./deploy.sh <id> admin add|remove|list [name]    accounts of the admin view

Every answer is saved as soon as it is given (deploiement/config.<id>.env, context/<id>/): an interrupted run starts
again where it stopped. Nothing secret is saved: passwords are typed when needed and only their hash leaves this
computer. Standard library only; the steps themselves are the repository's scripts (infra/setup_server.sh,
infra/admin_user.sh, deploiement/deployer.sh), which keep all their checks.
"""
from __future__ import annotations

import datetime
import getpass
import ipaddress
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONTEXT = Path(os.environ.get("SCP_CONTEXT") or REPO / "context")
DEPLOY = REPO / "deploiement"
sys.path.insert(0, str(REPO / "scp-harvest"))
from instance import xlsx  # noqa: E402

ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
DOMAIN_RE = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LOGIN_RE = re.compile(r"[A-Za-z0-9._-]+@[A-Za-z0-9.-]+")
LANGS = ("en", "de", "fr")
SERVER_KEYS = ("SCP_SUDO", "SCP_DOMAIN", "SCP_DOMAIN_ALIASES", "SCP_AUTH", "SCP_ACME_EMAIL")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "StrictHostKeyChecking=accept-new"]


class Stop(Exception):
    """A step cannot go on: the message says what to do."""


# ------------------------------------------------------------------------------------------------ questions
def say(text: str = "") -> None:
    print(text, flush=True)


def title(text: str) -> None:
    say(f"\n== {text}")


def ask(question: str, default: str = "", check=None, secret: bool = False) -> str:
    """Asks until the answer passes `check` (a function returning an error message, or None). Enter = default."""
    while True:
        prompt = f"{question}" + (f" [{default}]" if default and not secret else "") + ": "
        answer = (getpass.getpass(prompt) if secret else input(prompt)).strip() or default
        problem = check(answer) if check else (None if answer else "an answer is needed")
        if not problem:
            return answer
        say(f"   {problem}")


def yes(question: str, default: bool = True) -> bool:
    a = ask(question + (" (Y/n)" if default else " (y/N)"), "y" if default else "n",
            lambda x: None if x.lower() in ("y", "yes", "n", "no") else "answer y or n")
    return a.lower() in ("y", "yes")


def check_id(x: str):
    return None if ID_RE.fullmatch(x) else "lowercase letters, digits and dashes, starting with a letter or digit (e.g. exu)"


def check_domain(x: str):
    return None if DOMAIN_RE.fullmatch(x) else "a host name such as map.example.org (no https://, no slash, no space)"


def check_domains(x: str):
    return next((f"« {d} »: {check_domain(d)}" for d in x.split() if check_domain(d)), None)


def check_email(x: str):
    return None if EMAIL_RE.fullmatch(x) else "an e-mail address such as info@example.org"


def check_login(x: str):
    return None if LOGIN_RE.fullmatch(x) else "user@server, e.g. ubuntu@203.0.113.7"


# ------------------------------------------------------------------------------------------------ settings file
def config_path(inst: str) -> Path:
    """deploiement/config.<id>.env, or deploiement/config.env when that one is about this institution."""
    plain = DEPLOY / "config.env"
    if plain.exists() and read_config(plain).get("SCP_INSTANCE") == inst:
        return plain
    return DEPLOY / f"config.{inst}.env"


def read_config(path: Path) -> dict:
    values = {}
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            m = re.match(r"\s*([A-Z_]+)=(.*)$", line)
            if m:          # as bash reads it: a quoted value, or a word followed by an optional « # comment »
                q = re.match(r"\s*([\"'])(.*?)\1", m.group(2))
                values[m.group(1)] = q.group(2) if q else (m.group(2).split() or [""])[0]
    return values


def write_config(path: Path, values: dict) -> None:
    """Sets these keys, keeps every other line (comments, other keys) as it is. Values are quoted for bash."""
    lines = path.read_text("utf-8").splitlines() if path.exists() else [
        "# Deployment settings of one instance (README § 0), written by ./deploy.sh — not in git.",
        "# Read by deploiement/deployer.sh (SCP_SERVEUR … SCP_INSTANCE) and by ./deploy.sh (the server settings)."]
    for key, value in values.items():
        if re.search(r"[\"$`\\\n]", value):
            raise ValueError(f"{key}: no quote, $, backtick or backslash")
        new = f'{key}="{value}"'
        for i, line in enumerate(lines):
            if re.match(rf"\s*{key}=", line):
                lines[i] = new
                break
        else:
            lines.append(new)
    path.write_text("\n".join(lines) + "\n", "utf-8")


# ------------------------------------------------------------------------------------------------ institution folder
def header_row(sheet) -> int | None:
    """Index of the first row with two filled cells or more: the column titles."""
    return next((i for i, r in enumerate(sheet.rows) if sum(1 for v in r.cells.values() if v.strip()) >= 2), None)


def guess(headers: list[str], words: tuple) -> str:
    for i, h in enumerate(headers):
        if any(w in h.lower() for w in words):
            return str(i + 1)
    return ""


def pick(question: str, options: list[str], default: str = "") -> int:
    for i, o in enumerate(options, 1):
        say(f"   {i:>2}. {o}")
    n = ask(question, default, lambda x: None if x.isdigit() and 1 <= int(x) <= len(options) else f"a number from 1 to {len(options)}")
    return int(n) - 1


def ror_lookup(name: str) -> list[tuple[str, str, str]]:
    """Public ROR registry: (id, name, city) for an organisation name. Empty when unreachable."""
    url = "https://api.ror.org/v2/organizations?query=" + urllib.parse.quote(name)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "participatory-science-map-setup"}),
                                    timeout=20) as r:
            items = json.load(r).get("items") or []
    except (OSError, ValueError):
        return []
    out = []
    for it in items[:5]:
        display = next((n["value"] for n in it.get("names", []) if "ror_display" in n.get("types", [])), "")
        city = ((it.get("locations") or [{}])[0].get("geonames_details") or {}).get("name", "")
        out.append((it["id"].rsplit("/", 1)[-1], display, city))
    return out


def toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)      # a JSON string is a valid TOML basic string


def toml_list(items) -> str:
    return "[" + ", ".join(toml_str(x) for x in items) + "]"


def create_institution(inst: str, domain: str) -> None:
    """Asks what the map needs to know about the institution and writes context/<id>/instance.toml."""
    title(f"The institution « {inst} » (context/{inst}/ does not exist yet)")
    say("A few questions; everything can be refined later in context/%s/instance.toml (docs/adapter-a-une-autre-institution.md)." % inst)
    short = ask("Short name shown on the map (e.g. EXU)")
    languages = ask("Languages of the map's interface, in order (en, de, fr)", "en, de, fr",
                    lambda x: None if x and all(l.strip() in LANGS for l in x.split(",")) else "a list among en, de, fr")
    languages = [l.strip() for l in languages.split(",") if l.strip()]
    content = ask("Languages the institution's own content is written in (searches are made in them)", ", ".join(languages[:2]),
                  lambda x: None if x and all(l.strip() in LANGS for l in x.split(",")) else "a list among en, de, fr")
    names = {}
    for lang in languages:
        names[lang] = ask(f"Title of the map in « {lang} »", next(iter(names.values()), f"Participatory science at {short}"))
    contact = ask("Contact e-mail (shown on the map for corrections; given to the websites and APIs that are read)", check=check_email)
    operator = ask("Who runs the map (person or team, shown on the map)", short)
    country = ask("Country code (news editions)", "CH", lambda x: None if re.fullmatch(r"[A-Z]{2}", x) else "two capital letters, e.g. CH")
    timezone = ask("Time zone", "Europe/Zurich", lambda x: None if re.fullmatch(r"[A-Za-z]+/[A-Za-z_]+", x) else "e.g. Europe/Zurich")

    title("The list of websites to read (Excel)")
    say("One row per organisation: a column with its name, a column with its website. The order is the order of importance.")
    while True:
        src = Path(ask("Path of the Excel file (you can drag it here)").strip("'\"")).expanduser()
        try:
            sheets = [s for s in xlsx.read(src) if header_row(s) is not None]
        except (OSError, xlsx.XlsxError, ValueError) as exc:
            say(f"   cannot read it: {exc}")
            continue
        if sheets:
            break
        say("   no sheet with column titles found")
    sheet = sheets[pick("Which sheet", [s.name for s in sheets], "1")] if len(sheets) > 1 else sheets[0]
    h = header_row(sheet)
    headers = [sheet.rows[h].cells.get(i, "").strip() for i in range(max(sheet.rows[h].cells) + 1)]
    say("Columns:")
    name_col = pick("Which column holds the organisation's name", [x or "(empty)" for x in headers],
                    guess(headers, ("name", "institution", "organisation", "organization", "nom")))
    url_col = pick("Which column holds the website", [x or "(empty)" for x in headers],
                   guess(headers, ("url", "website", "site", "web", "adresse", "link")))
    if url_col == name_col or not headers[name_col] or not headers[url_col]:
        raise Stop("the name and the website must be two different columns with a title: fix the workbook and run ./deploy.sh again")
    rows = [r.cells.get(name_col, "").strip() for r in sheet.rows[h + 1:] if r.cells.get(name_col, "").strip()]
    if not rows:
        raise Stop(f"no organisation under the column « {headers[name_col]} »")
    say("Organisations of the list:")
    own = rows[pick("Which row is the institution itself (its main website)", rows[:40], "1")]
    official = ask(f"Official names of the institution, separated by « ; » (every language used in affiliations)",
                   "; ".join(dict.fromkeys([names[languages[0]].split(" at ")[-1], short])))
    official = [x.strip() for x in official.split(";") if x.strip()]
    ror = ""
    found = ror_lookup(official[0])
    if found:
        say(f"The ROR registry (ror.org) knows these organisations named like « {official[0]} »:")
        choice = pick("Which one is the institution (its ROR id finds its publications)", [f"{n} ({c}) — {i}" for i, n, c in found] + ["none of them"], "1")
        ror = found[choice][0] if choice < len(found) else ""
    if not ror:
        ror = ask("ROR identifier of the institution (from ror.org, e.g. 01abcde23; empty: none — its publications will then be missed)",
                  "-", lambda x: None if x == "-" or re.fullmatch(r"0[a-z0-9]{8}", x) else "nine characters starting with 0, or - for none")
        ror = "" if ror == "-" else ror
    logo = ask("Logo file (SVG or PNG; empty: none)", "-", lambda x: None if x == "-" or Path(x.strip("'\"")).expanduser().is_file() else "file not found")

    folder = CONTEXT / inst
    folder.mkdir(parents=True)
    shutil.copyfile(src, folder / src.name)
    logo_line = ""
    if logo != "-":
        lp = Path(logo.strip("'\"")).expanduser()
        shutil.copyfile(lp, folder / f"logo{lp.suffix.lower()}")
        logo_line = f'logo = "logo{lp.suffix.lower()}"\n'
    text = f"""# {short}: written by ./deploy.sh on {datetime.date.today()}. Every key: templates/instance/instance.toml and
# docs/adapter-a-une-autre-institution.md (units, recognition names, channels, press). Check: ./deploy.sh {inst}
[instance]
id = "{inst}"
short_name = {toml_str(short)}
site_url = "https://{domain}/"
contact_email = {toml_str(contact)}
operator = {toml_str(operator)}
{logo_line}timezone = {toml_str(timezone)}
country = {toml_str(country)}
languages = {toml_list(languages)}
default_language = "{languages[0]}"
content_languages = {toml_list([l.strip() for l in content.split(",") if l.strip()])}
[instance.name]
""" + "".join(f"{l} = {toml_str(n)}\n" for l, n in names.items()) + f"""
[[lists]]
file = {toml_str(src.name)}
""" + (f"sheet = {toml_str(sheet.name)}\n" if len(sheets) > 1 else "") + f"""[lists.columns]
name = [{toml_str(headers[name_col])}]
url = [{toml_str(headers[url_col])}]

[[organisations]]
match = {toml_str(own)}
id = "{inst}"
names = {toml_list(official)}
""" + (f'ror = "{ror}"\n' if ror else "") + """
# Units (faculties, centres) are optional: without them every card is attributed to the institution as a whole.
# Add them later (templates/instance/instance.toml, [[units]]), then ./deploy.sh <id>.

[keywords]
use_defaults = true
"""
    (folder / "instance.toml").write_text(text, "utf-8")
    say(f"   written: context/{inst}/instance.toml")


def check_institution(inst: str) -> None:
    r = subprocess.run([sys.executable, "-m", "instance", "check", inst], cwd=REPO / "scp-harvest", text=True,
                       capture_output=True, env={**os.environ, "SCP_CONTEXT": str(CONTEXT)})
    out = r.stdout + r.stderr
    for line in out.splitlines():
        if "warning" in line or "error" in line.lower():
            say(f"   {line.strip()}")
    if r.returncode != 0:
        raise Stop(f"the configuration of « {inst} » is not valid (above). Fix context/{inst}/instance.toml, then run ./deploy.sh {inst} again")
    say(f"   context/{inst}/: configuration valid")


# ------------------------------------------------------------------------------------------------ server
def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, **kw)


def ssh_ok(login: str, command: str = "true") -> tuple[bool, str]:
    r = run(SSH + [login, command], capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def ip_of(host: str) -> str:
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        try:
            return socket.gethostbyname(host)
        except OSError:
            return ""


def workstation_key() -> str:
    """The public key the deployment logs in with; offers to create one."""
    for name in ("id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"):
        p = Path.home() / ".ssh" / name
        if p.exists():
            return p.read_text().strip()
    say("This computer has no ssh key yet; the deployment needs one to log in to the server.")
    if not yes("Create one now (ssh-keygen; a passphrase is optional)"):
        raise Stop("create an ssh key (ssh-keygen -t ed25519), then run ./deploy.sh again")
    run(["ssh-keygen", "-t", "ed25519", "-f", str(Path.home() / ".ssh" / "id_ed25519")])
    run(["ssh-add", str(Path.home() / ".ssh" / "id_ed25519")])
    return (Path.home() / ".ssh" / "id_ed25519.pub").read_text().strip()


def server_settings(inst: str, cfg: Path, s: dict) -> dict:
    """Asks the settings not saved yet; saves each one at once."""
    def keep(key, value):
        s[key] = value
        write_config(cfg, {key: value})
    if "SCP_DOMAIN" not in s:
        keep("SCP_DOMAIN", ask("Domain name of the map (its DNS A record points to the server)", check=check_domain).lower())
    if "SCP_DOMAIN_ALIASES" not in s:
        aliases = ask("Other names for the same map, separated by spaces (- for none)", "-",
                      lambda x: None if x == "-" else check_domains(x))
        keep("SCP_DOMAIN_ALIASES", "" if aliases == "-" else aliases.lower())
    if "SCP_SUDO" not in s:
        keep("SCP_SUDO", ask("Admin login of the server, with sudo (e.g. ubuntu@203.0.113.7)", f"ubuntu@{s['SCP_DOMAIN']}", check_login))
    if "SCP_AUTH" not in s:
        keep("SCP_AUTH", "off" if yes("Should the map be public right away (only /admin/ asks a password)") else "on")
    if "SCP_ACME_EMAIL" not in s:
        default = ""
        toml = CONTEXT / inst / "instance.toml"
        if toml.exists():
            m = re.search(r'^contact_email\s*=\s*"([^"]+)"', toml.read_text("utf-8"), re.M)
            default = m.group(1) if m else ""
        keep("SCP_ACME_EMAIL", ask("E-mail for the HTTPS certificate's expiry warnings", default, check_email))
    deploy = {"SCP_SERVEUR": f"scp@{s['SCP_DOMAIN']}", "SCP_RACINE": ".", "SCP_URL": f"https://{s['SCP_DOMAIN']}/", "SCP_INSTANCE": inst}
    if any(s.get(k) != v for k, v in deploy.items()):
        write_config(cfg, deploy)
        s.update(deploy)
    return s


def preflight(s: dict) -> None:
    title("Checks before touching the server")
    login = s["SCP_SUDO"]
    ok, out = ssh_ok(login)
    while not ok:
        say(f"   cannot log in to {login} without a question ({out.splitlines()[-1] if out else 'no answer'}).")
        key = ask("Path of the key file for this login (e.g. ~/.ssh/LightsailDefaultKey-eu-central-1.pem; empty: stop)", "-")
        if key == "-":
            raise Stop(f"check that `ssh {login}` works from this computer, then run ./deploy.sh again")
        path = Path(key.strip("'\"")).expanduser()
        if path.exists():
            os.chmod(path, 0o600)
            run(["ssh-add", str(path)])
        ok, out = ssh_ok(login)
    say(f"   {login}: login works")
    if not ssh_ok(login, "sudo -n true")[0]:
        raise Stop(f"{login} cannot use sudo without a password: use the server's admin account (on Lightsail: ubuntu)")
    ok, version = ssh_ok(login, ". /etc/os-release && echo $ID $VERSION_ID")
    if version != "ubuntu 24.04":
        say(f"   warning: the server runs « {version} »; the setup is made for Ubuntu 24.04")
        if not yes("Go on anyway", False):
            raise Stop("use an Ubuntu 24.04 server")
    server_ip = ip_of(login.split("@", 1)[1])
    wrong = []
    for name in [s["SCP_DOMAIN"]] + s.get("SCP_DOMAIN_ALIASES", "").split():
        ip = ip_of(name)
        if ip and (not server_ip or ip == server_ip):
            say(f"   {name} → {ip}: points to the server")
        else:
            wrong.append(name)
            say(f"   warning: {name} " + (f"points to {ip}, not to the server ({server_ip})" if ip else "has no DNS record yet"))
    if wrong:
        say("   The HTTPS certificate needs every name to point to the server; without it the map is served over HTTP only.")
        if not yes("Go on anyway (fix the DNS later, then ./deploy.sh <id> server)", False):
            raise Stop("fix the DNS record(s) at your DNS provider (A record → the server's IP), wait a few minutes, then run ./deploy.sh again")


def setup_script(env: dict) -> str:
    """infra/setup_server.sh preceded by its settings, as one text for `sudo bash -s`: nothing on a command line."""
    head = "".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items() if v is not None)
    return head + (REPO / "infra" / "setup_server.sh").read_text("utf-8")


def prepare_server(s: dict, first: bool) -> None:
    title(f"Preparing the server {s['SCP_SUDO']} (infra/setup_server.sh, a few minutes)")
    env = {"SCP_DOMAIN": s["SCP_DOMAIN"], "SCP_DOMAIN_ALIASES": s.get("SCP_DOMAIN_ALIASES", ""), "SCP_AUTH": s["SCP_AUTH"],
           "SCP_ACME_EMAIL": s.get("SCP_ACME_EMAIL", "")}
    if first:
        env["SCP_SSH_KEY"] = workstation_key()
    if s["SCP_AUTH"] == "on" and not ssh_ok(s["SCP_SUDO"], "sudo -n test -s /etc/nginx/scp.htpasswd")[0]:
        say("The map will ask a preview password until it is made public (./deploy.sh <id> server, after answering public).")
        env["SCP_AUTH_USER"] = ask("Preview user name", "preview", lambda x: None if re.fullmatch(r"[A-Za-z0-9._-]+", x) else "letters, digits, . _ -")
        env["SCP_AUTH_PASSWORD"] = ask("Preview password (at least 8 characters)", secret=True,
                                       check=lambda x: None if len(x) >= 8 else "at least 8 characters")
    r = run(SSH + [s["SCP_SUDO"], "sudo -n bash -s"], input=setup_script(env))
    if r.returncode != 0:
        raise Stop("the server preparation stopped (message above). Fix the cause, then run ./deploy.sh again: it is safe to repeat")
    ok, out = ssh_ok(f"scp@{s['SCP_DOMAIN']}")
    if not ok:
        raise Stop(f"the deployment cannot log in as scp@{s['SCP_DOMAIN']} ({out[-200:]}). If your key has a passphrase: "
                   f"ssh-add ~/.ssh/id_ed25519 (macOS: ssh-add --apple-use-keychain …), then ./deploy.sh again")


def admin_accounts(s: dict, action: str = "add", name: str = "") -> None:
    script = str(REPO / "infra" / "admin_user.sh")
    if action != "add":
        run(["bash", script, s["SCP_SUDO"], action] + ([name] if name else []))
        return
    while True:
        name = name or ask("Name of the account (the person's name or initials; shown next to their decisions)", "admin",
                           lambda x: None if re.fullmatch(r"[A-Za-z0-9._-]+", x) else "letters, digits, . _ -")
        if run(["bash", script, s["SCP_SUDO"], "add", name]).returncode != 0:
            say("   not set; try again")
            name = ""
            continue
        name = ""
        if not yes("Add another account", False):
            return


def deployer(cfg: Path, *args: str) -> int:
    env = {**os.environ, "SCP_CONFIG": str(cfg), "PYTHON": os.environ.get("PYTHON") or sys.executable}
    # stdin closed: its ssh calls would otherwise read (and swallow) what is typed for the next question
    return run(["bash", str(DEPLOY / "deployer.sh"), *args], env=env, stdin=subprocess.DEVNULL).returncode


def git_clean() -> None:
    r = run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO, capture_output=True)
    if r.stdout.strip():
        raise Stop("the repository has changes that are not committed (git status): the deployment sends the committed state only. "
                   "Commit them (git commit) or set them aside (git stash), then run ./deploy.sh again")


def installed(s: dict) -> bool:
    ok, out = ssh_ok(f"scp@{s['SCP_DOMAIN']}", "cat .instance 2>/dev/null || true")
    return ok and out == s["SCP_INSTANCE"]


def first_harvest(s: dict) -> None:
    title("First harvest")
    say("Downloads the SNSF and CORDIS datasets and reads every source, then publishes what is strong and proven.")
    say("It runs on the server (a few hours); closing this window does not stop it.")
    if not yes("Start it now"):
        say(f"   later: https://{s['SCP_DOMAIN']}/admin/, tab Runs: « Weekly update », then « Daily update »")
        return
    cmd = ('cd ~ && mkdir -p data/{i}/logs && nohup bash -c "bash scp-harvest/run_snapshots_vm.sh; bash scp-harvest/run_daily_vm.sh" '
           '> data/{i}/logs/first-harvest.out 2>&1 < /dev/null & echo started').format(i=s["SCP_INSTANCE"])
    ok, out = ssh_ok(f"scp@{s['SCP_DOMAIN']}", cmd)
    say("   started: the admin view shows a run in progress; the map fills in when the daily update ends" if ok
        else f"   not started ({out[-200:]}): start it in the admin view, tab Runs")


# ------------------------------------------------------------------------------------------------ flows
def install(inst: str, cfg: Path, s: dict) -> None:
    preflight(s)
    prepare_server(s, first=True)
    title("Accounts of the admin view")
    if ssh_ok(s["SCP_SUDO"], "sudo -n test -s /etc/nginx/scp-admin.htpasswd")[0]:
        say("   accounts exist already (./deploy.sh %s admin list)" % inst)
        if yes("Add one", False):
            admin_accounts(s)
    else:
        admin_accounts(s)
    title("Installing the map")
    git_clean()
    if deployer(cfg, "--installation") not in (0, 2):
        raise Stop("the installation stopped (message above); fix the cause and run ./deploy.sh again")
    first_harvest(s)
    title("Done")
    say(f"   map:        https://{s['SCP_DOMAIN']}/")
    say(f"   admin view: https://{s['SCP_DOMAIN']}/admin/   (accounts: ./deploy.sh {inst} admin add|remove|list)")
    say("   next: review in the admin view (tab « To decide »), then tab Runs → « Automatic updates » → Switch on.")
    say(f"   later changes: commit, then ./deploy.sh {inst}  (README § 0b)")


def update(inst: str, cfg: Path) -> None:
    title(f"Updating « {inst} »: checks first, nothing is written")
    git_clean()
    if deployer(cfg, "--a-blanc") != 0:
        raise Stop("a check failed (above): nothing was sent")
    if yes("Deploy now"):
        code = deployer(cfg)
        if code not in (0, 2):
            raise Stop("the deployment stopped; the message above says what was restored")


def main(argv: list[str]) -> int:
    try:
        inst = argv[0] if argv else ""
        if not inst:
            known = sorted(p.name for p in CONTEXT.iterdir() if (p / "instance.toml").exists()) if CONTEXT.exists() else []
            if known:
                say("Institutions on this computer: " + ", ".join(known))
            inst = ask("Identifier of the institution (an existing one, or a new one: lowercase, e.g. exu)", check=check_id)
        if check_id(inst):
            raise Stop(f"« {inst} »: {check_id(inst)}")
        cfg = config_path(inst)
        s = read_config(cfg)
        mode = argv[1] if len(argv) > 1 else ""
        if mode == "admin":
            if not s.get("SCP_SUDO"):
                raise Stop(f"no server settings for « {inst} » yet: run ./deploy.sh {inst} first")
            action = argv[2] if len(argv) > 2 else "list"
            if action not in ("add", "remove", "list"):
                raise Stop("admin add|remove|list [name]")
            admin_accounts(s, action, argv[3] if len(argv) > 3 else "")
            return 0
        if mode not in ("", "server"):
            raise Stop(f"unknown command « {mode} »: ./deploy.sh <id> [server | admin add|remove|list [name]]")
        if not (CONTEXT / inst / "instance.toml").exists():
            if "SCP_DOMAIN" not in s:
                s["SCP_DOMAIN"] = ask("Domain name of the map (its DNS A record points to the server)", check=check_domain).lower()
                write_config(cfg, {"SCP_DOMAIN": s["SCP_DOMAIN"]})
            create_institution(inst, s["SCP_DOMAIN"])
        check_institution(inst)
        s = server_settings(inst, cfg, s)
        say(f"   settings: {cfg.relative_to(REPO)}")
        if mode == "server":
            preflight(s)
            prepare_server(s, first=False)
            say("   server prepared again with the saved settings")
        elif installed(s):
            update(inst, cfg)
        else:
            install(inst, cfg, s)
        return 0
    except Stop as exc:
        say(f"\nSTOPPED: {exc}")
        return 1
    except (KeyboardInterrupt, EOFError):
        say("\nInterrupted: the answers given so far are saved; run ./deploy.sh again to go on.")
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
