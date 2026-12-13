#!/usr/bin/env python3
"""The guided installation (deploiement/assistant.py, started by ./deploy.sh), offline.

  A. a new institution from answers and a workbook: context/<id>/instance.toml passes `instance check`; wrong answers
     (bad e-mail, a column number out of range) are asked again;
  B. the settings file: written, read back as bash reads it (aliases with spaces), other lines kept, unsafe values refused;
  C. the server preparation gets its settings on stdin, a password with quotes and $ arrives intact;
  D. answers checked: domain names, logins, identifiers; unknown commands stop with a message.

Not covered: ssh, the server and the deployment themselves (tests/test_deploy.py covers deployer.sh). One line per
check; exit code 1 if one fails.
"""
import builtins
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "deploiement"))
sys.dont_write_bytecode = True
import assistant as a  # noqa: E402
from instance import xlsx  # noqa: E402

TMP = pathlib.Path(tempfile.mkdtemp(prefix="scp-assistant."))
KO = N = 0


def check(name, ok, detail=""):
    global KO, N
    N += 1
    KO += not ok
    print(f"{'OK' if ok else 'KO':<4} | {name}" + (f" | {detail}" if detail and not ok else ""), flush=True)


def answering(answers):
    """Feeds the answers to input() in order; returns the list of questions asked."""
    asked, it = [], iter(answers)

    def fake(prompt=""):
        asked.append(prompt)
        try:
            return next(it)
        except StopIteration:
            raise AssertionError(f"no answer left for: {prompt}")
    builtins.input = fake
    return asked


# --------------------------------------------------------------------------------------------- A. new institution
book = TMP / "Sites of Test University.xlsx"
xlsx.write(book, [{"name": "Sites", "header": ["Institution", "URL", "Comment"],
                   "rows": [["Test University website", "https://www.test-university.example/", "main site"],
                            ["Test University Botanical Garden", "https://garden.test-university.example/", ""]]}])
a.CONTEXT = TMP / "context"
a.CONTEXT.mkdir()
a.ror_lookup = lambda name: [("0abcdef12", "Test University", "Testville")]
asked = answering([
    "TU",                                    # short name
    "en, de",                                # interface languages
    "",                                      # content languages: default
    "Participatory science at Test University", "",   # titles en, de (default = en)
    "not-an-address", "info@test-university.example",  # contact: asked again
    "", "", "",                              # operator, country, time zone: defaults
    str(book),                               # the workbook
    "9", "1",                                # name column: out of range, asked again
    "",                                      # website column: guessed (URL)
    "",                                      # own row: 1
    "",                                      # official names: default
    "",                                      # ROR: first proposal
    "",                                      # logo: none
])
a.create_institution("tu", "map.test-university.example")
toml = (a.CONTEXT / "tu" / "instance.toml").read_text("utf-8")
check("A instance.toml written with the domain, the contact and the ROR proposed",
      'site_url = "https://map.test-university.example/"' in toml and 'contact_email = "info@test-university.example"' in toml
      and 'ror = "0abcdef12"' in toml and 'match = "Test University website"' in toml, toml[:400])
check("A the website column is guessed from its title", 'url = ["URL"]' in toml, toml)
check("A a wrong e-mail and an out-of-range column are asked again",
      sum("Contact e-mail" in q for q in asked) == 2 and sum("organisation's name" in q for q in asked) == 2, asked)
check("A the workbook is copied into the institution's folder", (a.CONTEXT / "tu" / book.name).exists())
r = subprocess.run([sys.executable, "-m", "instance", "check", "tu"], cwd=ROOT / "scp-harvest", capture_output=True, text=True,
                   env={**os.environ, "SCP_CONTEXT": str(a.CONTEXT)})
check("A instance check: configuration valid", r.returncode == 0 and "Configuration valid." in r.stdout, (r.stdout + r.stderr)[-600:])

# --------------------------------------------------------------------------------------------- B. settings file
cfg = TMP / "config.tu.env"
cfg.write_text("# my note\nSCP_RACINE=.\nOTHER=kept   # comment\n", "utf-8")
a.write_config(cfg, {"SCP_DOMAIN": "map.tu.example", "SCP_DOMAIN_ALIASES": "old.tu.example www.tu.example", "SCP_RACINE": "."})
back = a.read_config(cfg)
check("B written and read back; other lines kept", back.get("SCP_DOMAIN_ALIASES") == "old.tu.example www.tu.example"
      and back.get("OTHER") == "kept" and cfg.read_text().startswith("# my note"), cfg.read_text())
out = subprocess.run(["bash", "-c", f'. "{cfg}"; printf "%s|%s|%s" "$SCP_DOMAIN" "$SCP_DOMAIN_ALIASES" "$OTHER"'],
                     capture_output=True, text=True).stdout
check("B bash reads the same values (deployer.sh sources this file)", out == "map.tu.example|old.tu.example www.tu.example|kept", out)
try:
    a.write_config(cfg, {"SCP_DOMAIN": "x$(reboot)"})
    refused = False
except ValueError:
    refused = True
check("B a value bash would interpret is refused", refused)
plain = TMP / "deploiement"
plain.mkdir()
(plain / "config.env").write_text('SCP_INSTANCE="tu"\n', "utf-8")
a.DEPLOY = plain
check("B config.env is used when it is about this institution, config.<id>.env otherwise",
      a.config_path("tu").name == "config.env" and a.config_path("other").name == "config.other.env")

# --------------------------------------------------------------------------------------------- C. settings on stdin
fake_repo = TMP / "repo"
(fake_repo / "infra").mkdir(parents=True)
(fake_repo / "infra" / "setup_server.sh").write_text('printf "%s|%s" "$SCP_AUTH_PASSWORD" "$SCP_DOMAIN_ALIASES"\n', "utf-8")
real_repo, a.REPO = a.REPO, fake_repo
pw = "it's $HOME \"q\" `x`"
out = subprocess.run(["bash", "-s"], input=a.setup_script({"SCP_AUTH_PASSWORD": pw, "SCP_DOMAIN_ALIASES": "a.example b.example"}),
                     capture_output=True, text=True).stdout
a.REPO = real_repo
check("C a password with quotes, $ and backticks reaches the setup script intact, never on a command line",
      out == f"{pw}|a.example b.example", out)

# --------------------------------------------------------------------------------------------- D. answers and commands
check("D domain names", not a.check_domain("map.example.org") and a.check_domain("https://map.example.org/")
      and a.check_domain("map example.org") and not a.check_domains("a.example.org b.example.org") and a.check_domains("a.example.org b"))
check("D logins and identifiers", not a.check_login("ubuntu@203.0.113.7") and a.check_login("203.0.113.7")
      and not a.check_id("unige") and a.check_id("UniGE") and a.check_id("-x"))
code = subprocess.run([sys.executable, str(ROOT / "deploiement" / "assistant.py"), "tu", "bogus"], capture_output=True, text=True)
check("D an unknown command stops with a message", code.returncode == 1 and "unknown command" in code.stdout, code.stdout)
code = subprocess.run([sys.executable, str(ROOT / "deploiement" / "assistant.py"), "no-such-inst", "admin", "list"],
                      capture_output=True, text=True, env={**os.environ, "SCP_CONTEXT": str(a.CONTEXT)})
check("D admin accounts need the server settings first", code.returncode == 1 and "no server settings" in code.stdout, code.stdout)

print(f"BILAN assistant : {N - KO} OK, {KO} KO")
sys.exit(1 if KO else 0)
