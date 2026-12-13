# Citizen and participatory science map (Cartographie des sciences citoyennes et participatives)

A website that lists the projects, structures, people, publications, media items and training courses of an
institution's participatory research, and an automated monitoring pipeline that updates it every morning.

First built at the University of Lausanne (UNIL, https://service-recherche.unil.ch/scp/), handed over in November
2026 and made generic by Citizen Science Zürich: one installation per institution, configured in `context/<id>/`.
This repository holds everything needed to run an instance, change it, deploy it, and install another one. It holds
no data of any institution: the data live on each server.

The site is in French, German and English (button FR | DE | EN; § 5, "The site's languages"). The code and its
messages are in French; this documentation is in English. Messages, file names, options and categories printed by the
code are quoted here exactly as they appear (in French).

| You want to… | Read |
|---|---|
| understand how it works | § 1 and 2 below |
| **install a new instance** (new institution, new server) | **§ 0, step by step** |
| **update an instance** (code, configuration, domain names, accounts) | **§ 0b** |
| install on a machine without these scripts | § 3 |
| know what to watch day to day | § 4 |
| have the candidates the monitoring did not decide reviewed | § 1, "The review file", and § 4b (in the browser) |
| start a harvest, a crawl or a publication without ssh | § 4b, "The admin view" |
| add a website to scrape without a deployment | § 4b, "Sites" |
| run a judgment pass by hand | [`docs/passe-lance.md`](docs/passe-lance.md) |
| change the site or the rules, then deploy | § 5 and 6 |
| set up the map for another institution | [`docs/adapter-a-une-autre-institution.md`](docs/adapter-a-une-autre-institution.md) |

## 0. Installing a new instance, step by step

One instance = one institution = one server. The steps below take a person with a clone of this repository and an
ssh connection to a fresh server from nothing to a public map with its admin view. Each step says how to check it
worked. Count about an hour of work, then a few hours of unattended harvesting.

**You need**

- a workstation (macOS or Linux) with `git`, `bash`, `ssh`, `curl` and **Python 3.11 or later** (`python3 --version`;
  if yours is older, install a recent one and put `PYTHON=/path/to/python3.12` in front of the `deployer.sh` commands);
- an **ssh key** on the workstation (`ls ~/.ssh/id_ed25519.pub`; if missing: `ssh-keygen -t ed25519`). The scripts
  connect without asking questions, so a key with a passphrase must be loaded first:
  `ssh-add ~/.ssh/id_ed25519` (macOS: `ssh-add --apple-use-keychain ~/.ssh/id_ed25519`);
- a **fresh Ubuntu 24.04 server** with at least 2 GB of memory, a fixed public IP address, ports 22 (ssh), 80 and
  443 open, and an account with `sudo` you can log in to (on AWS Lightsail: `ubuntu`, with the key from the console).
  [`infra/README.md`](infra/README.md) § 1 shows how to create one on Lightsail;
- a **domain name** for the map, e.g. `map.example.org`, whose DNS you can change.

In the commands below, replace `<id>` by the institution's short identifier (lowercase letters, digits, dashes:
`unige`), `<domain>` by the map's domain name and `<sudo>@<server>` by your admin login on the server
(`ubuntu@203.0.113.7`).

### Step 1. Point the domain name to the server

At your DNS provider, add an **A record** from `<domain>` to the server's IP address. Check, on the workstation:

```bash
dig +short <domain>          # must print the server's IP address (can take a few minutes)
```

### Step 2. Describe the institution: `context/<id>/`

Everything specific to the institution is in one folder: `context/<id>/`, with `instance.toml` (names, contact,
languages, organisations, units) and the Excel list of the websites to read. Start from the template:

```bash
cp -R templates/instance context/<id>
cp /path/to/websites.xlsx context/<id>/
# edit context/<id>/instance.toml: id = "<id>", site_url = "https://<domain>/", contact_email, names, the list's file name
cd scp-harvest && SCP_CONTEXT=../context python3 -m instance check <id>; cd ..
```

The check must end with `Configuration valid.` [The setup guide](docs/adapter-a-une-autre-institution.md) explains
every key; units can be added later.

**This folder is not in git** (`.gitignore` keeps every folder of `context/` out of it): the deployment sends it to the
server, where it lives in `~scp/context/<id>/`. Keep a copy. Someone taking over an existing instance with a fresh
clone gets it back from the server: `scp -r scp@<domain>:context/<id> context/`.

### Step 3. Prepare the server (once, as root)

`infra/setup_server.sh` installs everything the map needs on the server: the service account `scp`, nginx, the HTTPS
certificate (Let's Encrypt), the admin view's service, the schedule (off), swap and security updates. From the
workstation, in the repository:

```bash
scp infra/setup_server.sh <sudo>@<server>:
ssh -t <sudo>@<server> "sudo SCP_DOMAIN=<domain> SCP_SSH_KEY='$(cat ~/.ssh/id_ed25519.pub)' SCP_AUTH=off SCP_ACME_EMAIL=<your e-mail> bash setup_server.sh"
```

(On Lightsail, add `-i ~/.ssh/LightsailDefaultKey-<region>.pem` after `scp` and after `ssh -t`.) The settings:

| Setting | Meaning |
|---|---|
| `SCP_DOMAIN` | the map's domain name (step 1). |
| `SCP_DOMAIN_ALIASES` | optional: more names for the same site, separated by spaces (e.g. an old name kept for existing links). Their DNS must point here too; the certificate covers them all. |
| `SCP_SSH_KEY` | your workstation's public key, which lets the deployment log in as `scp`. Written exactly as above, it is read on your workstation (the double quotes make `$(cat …)` run before the command is sent). |
| `SCP_AUTH` | `off` = the map is public, only `/admin/` asks a password. `on` (the default) = the whole site asks a preview password: then also give `SCP_AUTH_USER=preview SCP_AUTH_PASSWORD='…'`, and see § 0b, "Preview password". |
| `SCP_ACME_EMAIL` | where Let's Encrypt sends certificate expiry warnings. |

It ends with `URL : https://<domain>/`. Check: `ssh scp@<domain> true` prints nothing and asks nothing, and
`curl -sI https://<domain>/ | head -1` prints `HTTP/2 403` (nothing installed yet). If it says the certificate was not
obtained, the DNS record or ports 80/443 are not ready: fix them and run the same command again. **Running it again is
always safe — but always with the same settings**: a run without `SCP_DOMAIN_ALIASES` removes the extra names, a run
without `SCP_AUTH=off` puts the preview password back. Write them down in your deployment settings (step 5).

### Step 4. Create the admin accounts

The admin view (`https://<domain>/admin/`) has its own accounts, one per person (their name is kept next to every
decision they take):

```bash
bash infra/admin_user.sh <sudo>@<server> add <name>     # asks the password twice, here; at least 12 characters
bash infra/admin_user.sh <sudo>@<server> list
```

### Step 5. Deployment settings

One small file per instance on the workstation, not in git: `deploiement/config.<id>.env`.

```bash
cp deploiement/config.exemple.env deploiement/config.<id>.env
```

and set, in it:

```
SCP_SERVEUR=scp@<domain>
SCP_RACINE=.
SCP_URL=https://<domain>/
SCP_INSTANCE=<id>
```

plus the server settings of step 3 as comments, for the next time. (If this workstation deploys only one instance,
you may call the file `deploiement/config.env` instead and leave out every `SCP_CONFIG=…` below.)

### Step 6. Install the map

```bash
git status                     # must be clean: the deployment sends the committed state only
SCP_CONFIG=deploiement/config.<id>.env bash deploiement/deployer.sh --installation
```

It checks everything locally (configuration, code, a trial build), sends the code and `context/<id>/`, builds and
publishes on the server, then checks the site online. It must end with `Installation faite (0 fiches)`.
Open `https://<domain>/`: the map shows with the institution's name, logo and language buttons, and no card yet.
`https://<domain>/admin/` asks for the account of step 4.

### Step 7. First harvest

In the admin view, tab **Runs**: start **Weekly update** (downloads the SNSF and CORDIS datasets and reads the slow
sources: a few hours), and when it has finished, **Daily update** (every source, then publication: about an hour).
Each run's log is shown live; closing the page does not stop it. When the daily update ends, the map shows what is
strong and proven (§ 1); the rest waits for review.

### Step 8. Review, then switch on the automatic updates

- Tab **To decide**: the institution's team decides the candidates the monitoring left open (§ 4b). Or download the
  workbook and send it.
- Once the team agrees with what is published: tab **Runs**, **Automatic updates → Switch on**. From then on the
  daily update runs every day at 05:00 and the weekly one on Sundays at 03:30 (server time). It can be switched off
  the same way at any time. Until then, nothing runs by itself.

Day to day, read § 4 (alerts) and § 4b (admin view).

## 0b. Updating an instance

All commands run on the workstation, in the repository, with the deployment settings of step 5.

| You want to… | Do |
|---|---|
| change the code, `defaults/`, or `context/<id>/` (names, units, Excel list) | commit, then `SCP_CONFIG=deploiement/config.<id>.env bash deploiement/deployer.sh --a-blanc` (checks only), then the same without `--a-blanc`. § 6 explains every check, the exit codes and the rollback. |
| add a website to read | nothing to deploy: admin view, tab **Sites** (§ 4b). |
| add or remove a person of the team | `bash infra/admin_user.sh <sudo>@<server> add|remove <name>` |
| run an update, publish, switch the automatic updates | admin view, tab **Runs** (§ 4b). |
| add a domain name, make the map public or private | step 3 again, with all the settings (the new ones and those that stay). |
| undo the last deployment | on the server (`ssh scp@<domain>`): `bash data/<id>/backups/avant-deploiement-<date>.restaurer.sh` (the deployment prints the exact command). |
| take over an instance on a new workstation | clone the repository, get `context/<id>/` back from the server (step 2), write the deployment settings (step 5), `ssh scp@<domain> true` (your key must be on the server: someone with access adds it to `~scp/.ssh/authorized_keys`). |

**Preview password.** With `SCP_AUTH=on`, the deployment's final check downloads the public pages and gets "401":
it then ends with code 2 although everything is in place. Give `curl` the preview account, once:

```bash
printf 'machine <domain> login preview password <the preview password>\n' >> ~/.netrc && chmod 600 ~/.netrc
printf 'netrc-optional\n' >> ~/.curlrc
```

**Deployments are refused** while a run is going on, and every day between 04:50 and 05:50 and on Sundays between
03:20 and 04:20 (server time), whether the automatic updates are on or not: try again later.

## 1. How it works

```
 sources (APIs, feeds, sites)       every morning at 05:00 (cron), no human, no AI
        │
        ▼
 harvest_allsources_cs.py   harvest: one "lane" per source, then deduplication against what exists
        │                   and against what has already been discarded
        ▼
 scp_pertinence.py          judgment on the title and the real abstract:
        │                     fort · limite · sans_resume · ecarte   (strong · borderline · no abstract · discarded)
        ▼
 scp_perimetre.py           perimeter guard: a "fort" publication can be published only if its link with
        │                   the institution is attested; otherwise it becomes "limite" (see § 4)
        ▼
 cs_allsources_candidats.json ──────────────► review file (review.py), decided by the institution's team
        │  fort + connected to a listed organisation (connection.py)
        ▼
 integrate_daily_det.py     adds publications, media items, projects and training courses, each with its proof
        ▼
 build_cartographie.py      classification rules + tracked corrections → web/data/*.json
        ▼
 publier.py                 checks, then atomic copy into the served folder  ../scp/data/
        ▼
 check_alertes.py           compares with the previous day, writes logs/alertes.log
```

Two layers work together.

- **The daily monitoring** is deterministic and publishes only what is safe: a candidate judged `fort` AND connected
  to an organisation of the lists by a proof (`connection.py`). The proofs: for a publication, an attested
  affiliation (perimeter guard, § 4); for a project or a training course, a page on a listed site, or the funder's or
  registry's own record naming the organisation as holder, participant or sponsor (SNSF, CORDIS,
  ClinicalTrials.gov); for a media item, a listed organisation named in it. The proof is written on the card. Which
  card types and levels are published on their own is set in `instance.toml` (`[publication] types`, `auto`). A media
  item is also proven when it names a card of the map by its full distinctive name (never a name that is only a term
  of the vocabulary, « Citizen Science – … »).
- **Structures** (`structures.py`) follow the same rule. A page of a listed site that describes a centre, lab,
  network or platform (`defaults/crawl.toml` `[structure]`) is published like a project page, as a unit, network or
  platform. An organisation outside the lists named as partner in the funder's own record (SNSF project or practice
  partner, CORDIS participant) of two published resources or more becomes a « partner organisation » card, linked to
  them; a partner of one SNSF grant waits in the review file (a partner of one CORDIS project is not proposed:
  consortia name dozens). Every organisation of the lists without a card is proposed once in the review file, as a
  unit: the team decides which ones are units of participatory research. Cards published before people and partners
  were read get them from the SNSF and CORDIS snapshots on the next integration.
- **People** (`people.py`) follow the same rule. A person is tied to a listed organisation by a record attached to a
  resource of the map: SNSF applicant, co-applicant, partner or contact whose SNSF institution is listed; author of a
  publication whose own affiliation in OpenAlex is listed (co-authors from elsewhere never count); named as project
  lead, team member or contact on a page of a listed site (labels of `defaults/crawl.toml` `[people]`, or the page's
  structured data). The integration publishes a person card when the person is on the institution's researcher list
  (`instance.toml` `[people] file`, optional), or is tied on two resources or more, at least one of them a record or a
  confirmed page (the page also gives the person's e-mail address or a link to their profile). Projects and
  publications list their people, so a person card links to its resources and the analysis shows key people. One
  resource, or pages never confirmed: the person waits in the review file (Type `person`). Publications published
  before people were read get their tied authors once with `python3 tools/auteurs_rattaches.py` (OpenAlex by DOI).
- **The review file** holds everything else: `limite` candidates, and `fort` ones without a proof (a project found
  outside the lists, a registry entry that only mentions an organisation, a publication whose affiliation is not
  attested). The tool never decides these; the institution's team does, in the admin view (§ 4b) or in Excel.

      cd scp-harvest
      python3 review.py export                # → <data>/review/review-<date>.xlsx, to send to the team
      python3 review.py import filled.xlsx --dry   # check, write nothing
      python3 review.py import filled.xlsx         # apply

  Sheet "To decide": `publish`, `borderline` (shown, marked less certain), `reject` (not shown, not asked again), or
  empty (asked again in a later file). Sheet "Published automatically": what the cron published since the last
  review, `keep` or `remove`; a removal is a traced correction, listed publicly among the removals. The import
  refuses the whole file when one decision is unknown or one row cannot be found again, and goes through
  `appliquer_jugements.py`, which copies every file it changes into `backups/` first. A judgment pass by hand
  (`docs/passe-lance.md`) remains possible.

  **Duplicates** (`duplicates.py`). The same page in another language (`/de/…` and `/en/…`, `page.de.html`,
  `?lang=en`, or the language versions and canonical address a crawled page announces) and another version of a
  record (a DOI ending in `/v2`) are one thing: the cron adds one card, the review file shows one row with the
  others under "Other versions", and the decision applies to all of them. Different addresses with a similar title
  (same title, same name before a dash, same acronym, or a close project name) are only flagged under "Possible
  duplicate of": successive grants of a project or a preprint and its article are for people to decide.

**The sites of the lists** are read every Sunday by `harvest/crawl.py` (source `crawl`). It starts from every listed
address, the sitemaps announced in `robots.txt` and the subdomains of a listed domain found in public certificate
logs, then follows links, best pages first. It is polite: the instance's User-Agent with its contact address,
`robots.txt` obeyed (including `Crawl-delay`), one request at a time, `[crawl] delay_seconds` between two requests to
a host, conditional requests. Each run takes at most `pages_per_site` requests per listed organisation and
`minutes_per_run` in all; what is left is read on the next run. Only pages that describe a project or a training
(words of `defaults/crawl.toml`) become candidates; other pages only lead to them. From pages judged `fort`, links to
unlisted sites are followed one step, and what they give goes to the judgment queue. A site that keeps failing or
refusing is left alone until the next run and named in the log. Trial: `cd scp-harvest && python3 -m harvest.crawl
--pages 10 --minutes 15`, then `python3 -m harvest.crawl --report`.

Three principles hold the whole together.

1. **The data sources are not corrected by hand.** An editorial correction (removing a card, changing a pole, a
   theme, a text) is written in `scp-harvest/retours_scp_overrides.json`, by card identifier and with a reason
   (`motif`). The build applies it on every run; a removed card stays visible, with its reason, in the public
   list of removals. When the judgment pass concludes that a publication or a media item already published has
   nothing participatory, `appliquer_jugements.py` writes that override itself (category of the resources
   discarded by the relevance sorting). Only the sorting verdict that removes nothing (`GARDER` or `LIMITE`, field
   `scp_tier`) is written in the sources, by the same tool, with the previous level and the reason.
2. **When in doubt, nothing is published.** A publication whose link with the institution is not attested does
   not enter on its own: it waits in the judgment queue. An incomplete build, an unreadable or emptied source, a
   page that would lose more than 30 % of its cards, publications or media items: the online page stays as it is
   and an alert is written.
3. **Everything is plain Python standard library** (3.11 or later) and dependency-free JavaScript: nothing to
   install, nothing to compile.

## 2. What the repository contains

```
scp/                     the site: index.html, i18n.js, app.js, style.css. This is the folder served by the web server.
  i18n/fr.json, de.json, en.json   the site's texts in the three languages; build-fr.json: the build's French they
                                   were translated from (tests/test_i18n.py)
                         scp/data/ (not tracked by git) receives what publier.py publishes: the two JSON files and the
                         institution's logo (from instance.toml).
scp-harvest/             the pipeline and its data
  run_daily_vm.sh          daily run (cron)
  run_snapshots_vm.sh      weekly run (cron): SNSF and CORDIS snapshots, slow sources
  harvest_allsources_cs.py the harvest; harvest/ holds one module per source
  scp_pertinence.py        relevance criterion          scp_perimetre.py   perimeter guard
  integrate_daily_det.py   daily integration            build_cartographie.py   builds the cards
  publier.py               publication                  check_alertes.py   alerts
  tools/                   builds the SNSF and CORDIS snapshots
  instance/                reads the institution's folder (context/<id>/); runtime.py is what the sources ask
  (other *.py)             tools of the judgment pass: docs/passe-lance.md
deploiement/             synchronisation with the server, deployment, rollback (§ 6)
jugements/               decisions of the judgment passes, one per pass: the record of what was decided
tests/                   tests of the pipeline (offline) and of the site (Playwright): tests/LISEZMOI.md
docs/                    judgment pass, adaptation to another institution
```

The data of an installation, in `data/<institution>/` next to the code (or `SCP_DATA`). They belong to the server: git
does not track them, a deployment neither sends nor replaces them. `python3 -m instance init` creates the missing ones, empty.

| File | Content | Written by |
|---|---|---|
| `cartographie_donnees.json` | Verified cards: projects, structures, people, training courses. `meta.date` = date of the latest addition. | judgment pass; `integrate_daily_det.py` for the date |
| `cs_corpus_publications.json` | Publications. | daily monitoring and judgment pass |
| `cs_media_evenements.json` | Media items and events. | daily monitoring and judgment pass |
| `retours_scp_overrides.json` | Tracked corrections: removals, types, poles, themes, texts. | by hand, `revue_perimetre.py`, `appliquer_jugements.py` (removals from the review of what is already published) |
| `statuts_projets.json` | Verified status and period of projects. | by hand |
| `poles_publications.json` | Pole of publications according to the declared affiliation. | by hand |
| `defaults/lexicon.json` | Field vocabulary by concept (from the participatory-science glossary of the UNIL project), read by the build for the reason of media items. Shared by every institution. | by hand |
| `cs_allsources_ecartes.json` and the other `*ecart*`, `*rejets*` files | Memory of what was discarded, so it is not proposed again. | judgment pass |

Also there, made again by the runs: `cs_allsources_bruts.json` (the day's raw harvest), `cs_allsources_candidats.json`
(judgment queue), `snapshots/` (SNSF and CORDIS), `crawl/frontier.sqlite` (what the crawler has read and will read
next; not archived: lost, it is rebuilt from the lists), `web/data/` (build output), `logs/` (`logs/crawl_report.json`:
the last crawl, per listed site), `backups/` (daily archives, backups of deployments; `backups/derniere-publication/`
keeps the three data files as they were at the latest publication).

## 3. Installing an instance

On an Ubuntu server, follow § 0: the scripts do all of this. This section describes what is needed on any
Linux machine, without them.

On the machine that hosts the instance you need: Linux, Python 3.11 or later, `bash`, `tar`, `gzip`, `sha256sum`,
`pgrep` and `flock` (present on any common distribution), `cron`, a web server able to serve a static folder, and
outgoing Internet access. The repository can live anywhere; the only constraint is that `scp/` and `scp-harvest/`
stay side by side.

On the workstation from which you change and deploy (§ 5 and 6): `git`, `bash`, `ssh` with a key accepted by the
server, `curl`, Python 3.11 or later; `node` is optional (syntax check of the site); the site tests need Playwright
(`tests/LISEZMOI.md`).

1. **Copy the repository** to the machine (`git clone`, or from a workstation: `bash deploiement/deployer.sh
   --installation` after setting up `deploiement/config.env`, see § 6).
2. **Choose the institution**: `SCP_INSTANCE=<id>` names a folder of `context/` (template:
   `templates/instance/instance.toml`). Lists, names, ROR identifiers, channels, press, languages and the contact
   announced to the APIs all come from it; `python3 -m instance check` (in `scp-harvest/`) verifies it. Without it
   the harvest refuses to start.
3. **Serve the `scp/` folder.** With Apache:

   ```apache
   Alias /scp /path/to/scp
   <Directory "/path/to/scp">
     Options -Indexes
     AllowOverride None
     Require all granted
     AddType application/json .json
   </Directory>
   ```
4. **First run by hand**, to check before handing over to cron:

   ```bash
   cd scp-harvest
   python3 build_cartographie.py && python3 publier.py    # 10 seconds: the site shows up straight away
   bash run_snapshots_vm.sh    # downloads the SNSF and CORDIS datasets, writes data/<institution>/snapshots/, harvests the slow sources
   bash run_daily_vm.sh        # harvest, integration, build, publication, alerts
   tail -5 ../data/*/logs/daily_$(date +%F).log
   ```

   Each of the two runs usually takes between half an hour and an hour, and sometimes much longer when a source
   answers badly (§ 4). The log must end with `=== FIN ===` and contain a line
   `[publier] page MAJ — … cartes servies`. Lines `[http] abandon …` report isolated failed requests: they
   stop nothing.
5. **Schedule** (`crontab -e`):

   ```cron
   0 5 * * *  /bin/bash /path/to/scp-harvest/run_daily_vm.sh --cron
   30 3 * * 0 /bin/bash /path/to/scp-harvest/run_snapshots_vm.sh --cron
   ```

   With `--cron`, a script runs only while the automatic updates are switched on in the admin view (the file
   `data/<institution>/schedule.on`; § 4b); without it, it always runs. `infra/setup_server.sh` installs these two
   lines.

   To receive the alerts by email instead of reading them, add above these two lines
   `MAILTO=address@example.org` and `SCP_ALERTES_COURRIEL=1`: the scripts then write the run's alerts on their
   output, which `cron` sends to that address (the machine must be able to send mail). Without this setting, the
   scripts write nothing on their output.

A new institution (its folder `context/<id>/`, its units, a first run, a second installation deployed from the same
workstation) is described in [the setup guide](docs/adapter-a-une-autre-institution.md).

## 4. Day-to-day operation

Once the automatic updates are on (§ 4b), cron does everything. What remains is to **read a single file**: `data/<institution>/logs/alertes.log`, short and
cumulative. Both cron runs write to it; each line starts with `ALERTE`, the date and the time. The full log of a
run is `logs/daily_YYYY-MM-DD.log` (daily) or `logs/snapshots_YYYY-MM-DD.log` (weekly). A run that met a failure
exits with code 1.

| Alert (as written in `alertes.log`) | What it means | What to do |
|---|---|---|
| `ECHEC harvest`, `ECHEC integrate`, `ECHEC build` | A step of the daily run failed; the online page has not changed. | Read the end of the day's log. |
| `PUBLICATION REFUSÉE` | The build is invalid, or the page would lose more than 30 % of its cards, publications or media items, or a whole card type that had at least five. | Look for the degraded source. `python3 publier.py --force` only if the drop is intended. |
| `annexe … absente / illisible / de schéma invalide` | A corrections file is missing or malformed. Unreadable or invalid: the build stops. | Fix the named file. |
| `source requise … absente / illisible / vide` | One of the three data files is missing, malformed, or empty although it was already published full: integration and build stop. | Restore it: `cp backups/derniere-publication/<file> .` (the version of the last successful publication), or from git. |
| `passage hebdomadaire : ECHEC …` | A snapshot (SNSF, CORDIS) or a slow source failed. A slow source has failed when it raises an error, when one of its requests gets no answer (server error, timeout, network down), or when it returns nothing after having returned results; the failure can affect only part of the source (one site, one registry). The previous snapshot and the previous results of the failed part stay in use. A part that does not answer but has never returned anything (a dead subdomain, for instance) is not counted: nothing is lost, the log names it. | Read `logs/snapshots_YYYY-MM-DD.log`. This alert is the only one that reports a slow source: the daily runs carry it over without judging it, and the next attempt is on the following Sunday. If it repeats, the `snf` and `cordis` lanes grow stale. |
| `passage … annulé : un autre passage tient le verrou` | A run waited three hours for another one to finish. | Find the stuck run (`pgrep -fl run_`), read its log. |
| `passage … annulé : un déploiement est en cours ou a été interrompu` | The deployment lock (`backups/.deploiement-en-cours`) is set: the run does not work on a server that may be half updated. | If nobody is deploying: a deployment could not finish; follow § 6 (restore, then remove the lock). |
| `contrôle d'alertes en panne` | The page is published, but `check_alertes.py` failed: harvest failures are no longer monitored. | Read the end of the day's log. |
| `lane « x » TOMBÉE à 0` | A source that produced yesterday returns nothing. | Usually a passing API outage; if it lasts, look at the lane's module. |
| `lanes muettes depuis 7 jours ou plus` | A source has produced nothing for a long time. | Check the module; if the silence is normal, add it to `MUETTES_CONNUES` in `check_alertes.py`. |
| `les trois lanes OpenAlex sont à 0` | OpenAlex daily quota exhausted (reset at midnight UTC) — or, on a new instance, no organisation of `instance.toml` has a `ror` identifier, so OpenAlex is not asked at all (the day's log says « aucune organisation n'a d'identifiant ROR »). | Wait for the next day; do not rerun the harvest several times a day. Missing ROR: add it to the institution's organisation (ror.org) and deploy. |
| `volume brut en chute` | The harvest returned less than 75 % of the previous day's volume. | Look for the failing source. |
| `N candidats en attente de jugement` | The queue holds 40 candidates or more. | Start a new review in the admin view (§ 4b), or send a review file (`python3 review.py export`). |
| `N ressources publiées automatiquement depuis le dernier contrôle` | Cron published 15 resources or more (publications, media items, projects and training courses); usually 0 to 3 a day. Not raised on the first run of a new instance, which publishes everything proven at once: the log says so in an `INFO premier remplissage` line. | Check that a source has not drifted, then, in a clone, `python3 revue_perimetre.py` (`docs/passe-lance.md`, § 4). |
| `N publications fort de plus qu'hier au rattachement non attesté` | A source (named in the alert) returns ten more non-attested publications than the day before: either they are not from the institution, or the check could not be done. They are not published. | Examine the named source; the candidates wait in the queue. |
| `état de la veille … illisible` | The file used to compare alerts was corrupted; it is reset. | Nothing: comparisons resume the next day. |

**The perimeter guard** was born from an incident. On 5 and 6 November 2026, a source (OpenAIRE) started
returning articles from other universities under the UNIL identifier. In two days the monitoring integrated 98
publications from this source (96 new cards on the site, two being duplicates); 93 were removed on 15 November (90
are signed in other institutions; for 3, no affiliation is known and no link established), the other 5 have a
record in the UNIL repository. Since then a publication enters on its own only if a link with the institution is
attested, by one of these proofs, looked for in this order:

1. an affiliation with the institution found in the source itself;
2. the publication comes from the institutional repository (IRIS);
3. an affiliation with the institution known to OpenAlex for this DOI;
4. failing that, a record of the institutional repository that describes the same publication.

A publication without proof is not discarded: it waits for a person's judgment, with the reason. When OpenAlex or
the repository do not answer, they attest nothing that day, and the publication is reviewed at the next run. The
header of `scp_perimetre.py` says more; `python3 tests/test_perimeter.py` tests it.

A repository record attests a link with the institution, not an affiliation at the date of publication:
researchers also deposit works signed before they arrived. The project has kept these publications so far; it is
an open editorial question for each institution.

**Durations.** A daily run usually takes between half an hour and an hour. Of the 147 runs before the handover, 59
ended after 05:50 and the longest at 08:39, when a site answered badly; reading pages is now capped at twenty
minutes and gives up on a site after three failures. The weekly run usually takes 35 to 45 minutes; the one of
1 November 2026 lasted until 06:07. The two runs share a lock (`logs/.passage.verrou`, `flock` command): if one is
still running when the other starts, the second waits for the first to finish.

**Archives.** Every daily run first archives the data in `backups/archives/` (the last 14 days, then one a month for a
year); a failed archive is an alert and does not stop the run. To restore one, on the server: switch off the automatic updates (§ 4b),
`tar xzf` it in `data/<institution>/`, then `python3 build_cartographie.py && python3 publier.py` in `scp-harvest/`
(`--force` if more than 30 % of the cards disappear). These archives are on the same disk as the data:
`deploiement/sauvegarder_donnees.sh` downloads a copy.

**Disk space.** Nothing purges `logs/` nor the deployment backups (`backups/avant-deploiement-<date>.*`, to be moved or
deleted together; keep those of the last deployment). Never move `backups/derniere-publication/` (without it, an emptied
source would pass for a new instance), `backups/deploiement-en-place.*`, nor, in `logs/`, `alertes.log`,
`lane_counts_prev.json`, `derniere_integration.json`, `iris_dernieres_recherches.json` and `.passage.verrou`.

## 4b. The admin view

`https://<site>/admin/` lets the institution's team review and run the map from a browser, without ssh. It has its own
accounts (not the site's password), created with `infra/admin_user.sh` from a workstation:

```bash
bash infra/admin_user.sh ubuntu@map.example.org add anna      # asks the password here; only its hash is sent
bash infra/admin_user.sh ubuntu@map.example.org list
```

- **To decide / Published automatically**: the rows of the review file (same rules, same words), with filters,
  search, details, a note per row, the keyboard (`j`/`k`, `1` `2` `3`, `0`) and a decision for all filtered rows.
  Each decision is saved at once with who took it; several people can review together. **New review** takes today's
  queue and keeps the decisions not applied yet (not while a run is going on). **Preview** shows what applying would change, writing nothing.
  **Apply and publish** applies the decisions (`review.py apply`), rebuilds and publishes with `publier.py`'s
  checks (never `--force`); while it runs, that review takes no more decisions. The name of whoever decided is kept in the reason of each decision. The workbook can
  still be downloaded and, filled in, uploaded: it is checked, then applied the same way.
- **Sites**: every site the crawler reads, in list order. A site added here (name, address, comment) counts as a
  row of the Excel list, without any deployment: its pages are read from the next crawl (or at once with « Read
  now », which reads that site only and keeps the others' results), a page of it proves the connection, its name is
  recognised in affiliations. It is kept in `data/<institution>/sites.json` (the server's data: backed up, never
  touched by a deployment). The address is checked, and a site whose name or pages the lists already have is
  refused; if the Excel list later gets the same site, the one of the admin view is set aside with a warning
  (`python3 -m instance check`) and nothing breaks. Sites of the Excel list are changed in the list only. Every site
  can be downloaded as one workbook.
- **Runs**: the daily update (`run_daily_vm.sh`), the crawl of the listed sites (built, not published: look at the
  review first), the weekly update (`run_snapshots_vm.sh`) and a publication of the map. One run at a time, never
  while the cron or a deployment holds the lock; the three that call outside services at most once an hour. A run
  goes on if the page is closed or the service restarts; its log is shown live and it can be stopped.
- **Automatic updates** (tab Runs): off on a new instance. Switched on, the daily update runs every day at 05:00
  and the weekly update on Sundays at 03:30 (server time); switched off, nothing runs by itself. The switch writes or
  removes `data/<institution>/schedule.on` (who and when), which the two cron lines (`--cron`) look for.
- Every action is written to `data/<institution>/logs/admin.log` (who, what, when, result).

How it is served: nginx asks the admin password on `/admin/` (HTTPS only) and passes the user name to
`scp-harvest/admin_server.py`, a small standard-library server on `127.0.0.1` (service `scp-admin`, installed by
`infra/setup_server.sh`, restarted by each deployment). The page is `admin/`, in French, German and English
(`admin/i18n/`). On a workstation: `python3 admin_server.py --dev-user me --site ../scp`, then
`http://127.0.0.1:8765/admin/`.

## 5. Making changes

Always in a clone, never directly on the server: a deployment replaces the repository files there, and refuses to
start if it finds one modified in place.

```bash
export SCP_INSTANCE=<institution>
bash deploiement/sauvegarder_donnees.sh --utiliser   # a copy of the server's data, in data/<institution>/ of the clone

# … changes to the code, to defaults/ or to context/<institution>/ …

cd scp-harvest
python3 build_cartographie.py                    # rebuilds web/data/*.json (10 seconds)
python3 publier.py                               # publishes into the scp/ folder OF THE CLONE
cd ../scp && python3 -m http.server 8000         # the changed site on http://127.0.0.1:8000/
```

- **Correct a card**: an entry in `retours_scp_overrides.json`, in the data folder **of the server**, then build and
  publish there (the format of each section is described in the
  file's `_meta.format` key; each entry carries a `motif`). An invalid entry stops the build, which says which one.
- **Change a classification rule**: `build_cartographie.py`. Its comments cite the decision records of the UNIL
  project (for instance "DECISIONS_V3 §A3.2"), which say why a rule exists; those records are not public.
- **Change the site**: `scp/app.js`, `scp/style.css`, `scp/index.html`. Then set the same new version in four
  places: `APP_VERSION` in `app.js` and the three `?v=…` in `index.html`, otherwise browsers keep the old code (the
  texts in `scp/i18n/` are fetched with the same version).

**The site's languages.** Every text of the page is a key of `scp/i18n/<language>.json` (`fr`, `de`, `en`): add or
change a text in the three files, never in the code. A text can have parameters (`{n}`, `{inst}` = the institution's
short name, `{operator}` = who runs the map) and plural forms (`{"one": …, "other": …}`). The language is, in this
order: `?lang=` in the address, the visitor's last choice, the browser's language, `default_language` of the
instance; only the `languages` of the instance are offered. What the sources say (titles, summaries, names) and what
a person wrote (reasons of a correction or a review) is never translated.
  The build writes its reference texts (types, subtypes, rules, reasons) in French; it publishes next to each text of a
  card a language-neutral code (`i18n` of the card, `meta.retraits_codes`), from which the page writes the text in
  the visitor's language. When a rule or a definition of the build changes, `python3 tests/test_i18n.py` fails:
  update `de.json` and `en.json`, then `cd scp-harvest && python3 tools/textes_build.py --write`. Name, subtitle,
  logo, contact and the units' labels, short labels and descriptions come from `instance.toml` (`meta.instance`).
- **Change the vocabulary**: no word list lives in the code (`tests/test_generic.py` refuses a new one). Search terms:
  one institution's in its `keywords.xlsx`, the shared ones in `defaults/keywords.tsv`. Everything else the tool reads
  in texts, in French, German and English, is in `defaults/` and read by `scp-harvest/vocab.py`:
  `relevance.toml` (is it participatory research?), `themes.toml`, `status.toml` (ongoing, ended), `subtypes.toml`
  (events, courses, reports…), `media.toml` (outlets, press titles), `organisations.toml` (partners, leads, generic
  names), `units.toml` (external organisations), `lexicon.json`. An institution adds or removes terms in its own
  `vocabulary.toml` (`[vocabulary] file` in instance.toml; same tables, keys `add` and `remove`). Then
  `python3 tests/test_vocab.py`, `python3 tests/test_relevance.py`, and compare a build before and after.
- **Add or remove a source**: `defaults/sources.toml`; one institution leaves one out with `[sources] disabled`. To try a lane without touching the
  rest: `python3 harvest_allsources_cs.py --merge --only lane_name`.

Before deploying: `bash tests/lancer_tests.sh` (see `tests/LISEZMOI.md`). Without a browser or Playwright,
`python3 tests/test_pipeline.py` checks the guard, integration, alerts, publication and build in thirty seconds.

## 6. Deploying

Settings, once per instance (§ 0, step 5): `deploiement/config.<id>.env`, not tracked by git, with the SSH account,
the remote folder, the site address and the institution. The commands below use `deploiement/config.env`; for any
other file, put `SCP_CONFIG=deploiement/config.<id>.env` in front of them.

```bash
git commit …                              # the deployment sends the committed state, nothing else
bash deploiement/deployer.sh --a-blanc    # dry run: all the checks, nothing is written
bash deploiement/deployer.sh
```

For a second instance, or a trial in another folder: a second settings file, given by
`SCP_CONFIG=deploiement/config.autre.env` in front of each of the two commands.

`deployer.sh` does, in this order:

1. read-only checks: everything is committed; the institution's configuration is valid; the server holds this
   institution; the commit in place there is an ancestor of the one you deploy; no file sent was modified directly on the
   server; the code compiles and a trial build on empty data succeeds;
2. a backup of the code, the configuration and the published page, in `data/<institution>/backups/`, with the script that
   restores them;
3. sending the code (`scp/`, `scp-harvest/`, `defaults/`) and `context/<institution>/`, checked there before it replaces the
   previous one, then the build and the publication by the server's Python;
4. comparing the published page with the server's build, then the site online; checking that neither the configuration nor
   the data can be read by an address.

If it stops between the backup and the check on the server — a failed step, a keyboard interruption — it puts the
server back in its previous state before returning. If the server can no longer be reached at that moment, it
cannot: it prints the command to run on the server as soon as possible.

| Exit code | Meaning |
|---|---|
| 0 | Deployed, checked on the server and online. |
| 1 | Stopped: nothing changed on the server (except, if the stop follows the backup, the backup and its restore script in `data/<institution>/backups/`), or the previous state was restored (the message says so). |
| 2 | The server is up to date and checked, but the public site does not reflect it (`SCP_URL`, web server or cache to examine), or a private file can be read online. Nothing is restored. |
| 130 | Interrupted (Ctrl-C, signal): as for 1, the previous state is restored if sending had started and the server was not yet checked (an interruption during the public-site check restores nothing: the server is already checked); the message says whether the restore could be done (if not, it gives the command to run on the server). |
| other | A command failed along the way — for instance 255 when the ssh connection is lost: same handling as for 130, and the same message. |

It refuses to run during the cron runs: between 04:50 and 05:50 every day, between 03:20 and 04:20 on Sundays
(server time; these times are written in `deploiement/commun.sh`, to be changed if your runs are scheduled
otherwise), and at any time while a run is still going on the server. `sauvegarder_donnees.sh` does the same.

Three things to know.

- **A deployment deletes nothing on the server.** A file removed from the repository stays there; `deployer.sh`
  reports it ("fichier(s) du serveur ne viennent ni du dépôt ni de l'exploitation"), dry run included, and it is up
  to you to delete it there, **after** the deployment that removes it from the repository. Deleted before, it would
  stop that deployment: the mark of the previous deployment still counts it among the files sent.
- **If someone else deployed since**, `deployer.sh` stops: the server holds a commit your clone does not know. Get
  their work (`git pull`) and deploy again. `ECRASER=1` overrides this check and the one on files modified in
  place; the backup keeps what you overwrite.
- **One deployment at a time.** The script sets a lock on the server (`data/<institution>/backups/.deploiement-en-cours`)
  and removes it on exit; while it is set, both cron runs refuse to run (alert "un déploiement est en cours ou a
  été interrompu"). If it reports another deployment in progress while nobody is deploying — a previous deployment
  could not finish, server unreachable —, on the server, in the instance folder: `cat
  data/<institution>/backups/.deploiement-en-cours/sauvegarde` gives the backup of that deployment; run its script with
  `--deploiement-interrompu`, then delete the lock folder. Without a `sauvegarde` file, the deployment stopped
  before writing anything: deleting the folder is enough.

**Rolling back afterwards.** On the server, in the folder that contains `scp/` and `data/`:

```bash
bash data/<institution>/backups/avant-deploiement-YYYYMMDD-HHMMSS.restaurer.sh
```

puts the code and the configuration back as they were before that deployment, removes the files it had added, then builds
and publishes with the current data, which are never touched. It refuses during a cron run or a deployment.

## 7. Environment variables

On a workstation `SCP_INSTANCE` is required; on a server nothing is.

| Variable | Read by | Effect |
|---|---|---|
| `SCP_INSTANCE` | everything | Institution: an id of `context/`, or a folder. On a server: the file `.instance`, written by the deployment. |
| `SCP_DATA` | everything | Data folder, instead of `data/<institution>/`. |
| `SCP_CONTEXT` | harvest, tools | Folder of the institutions, instead of `context/`. |
| `SCP_SITE` | `publier.py` | Folder to publish into, instead of `../scp`. |
| `SCP_DATE_STATUT` | `build_cartographie.py` | Reference date for project statuses (`YYYY-MM-DD`), instead of today; used to reproduce a build. |
| `SCP_ALERTES_COURRIEL=1` | `run_daily_vm.sh`, `run_snapshots_vm.sh` | Writes the run's alerts on the script's output, so that `cron` emails them (§ 3). |
| `SCP_LANES_HEBDO=1` | `harvest_allsources_cs.py` | Runs the slow sources, normally carried over from one run to the next; set by `run_snapshots_vm.sh`. |
| `SCP_IRIS_DEEP=1`, `SCP_AVISDEXPERTS_DEEP=1` | `harvest_allsources_cs.py` | Deep harvest of IRIS and Avis d'experts, for a one-off catch-up. |
| `SCP_CONFIG`, `PYTHON` | `deploiement/*.sh` | Another settings file; interpreter for the local build. |
| `FORCER=1` | `deploiement/*.sh` | Override the cron window and the check for a run in progress. |
| `ECRASER=1` | `deploiement/deployer.sh` | Deploy even though the server holds a commit unknown to this clone or files modified in place. |

The test variables are described in `tests/LISEZMOI.md`.

## 8. Known limits

- The relevance criterion publishes without review what it judges `fort`. Measured blind in August 2026 on 30
  draws, this verdict is right 83 times out of 100 (confidence interval: 66 to 93) and keeps only about 45 % of
  what is relevant. About one automatic publication in six would deserve removal (`revue_publie.py` helps spot
  them), and a good share of what is relevant waits in the judgment queue or was discarded (`retri_reservoir.py`
  proposes rescues).
- The perimeter guard can attest only a publication whose affiliation is known — found by the source or by
  OpenAlex — or which has a record in the institutional repository. The others — theses and reports without a DOI
  from HAL or Zenodo, for instance — wait for the judgment pass even when the criterion judges them `fort`: the
  monitoring publishes less on its own than before November 2026; that is the price of safety.
- It relies on OpenAlex, which sometimes gets the institution wrong, both ways, and on the institutional
  repository, where researchers also deposit works signed before they arrived: a record there attests a link with
  the institution, not an affiliation at the date of publication. These publications therefore enter on their own;
  their proof carries the mention "external" when the repository marks them so, and `revue_perimetre.py` lists
  them for information.
- The guard trusts the identity the source gives a publication: it asks OpenAlex about the announced DOI without
  comparing titles, and takes a link to the institutional repository as a repository record.
- The guard checks neither projects nor media items, except a media item that carries a DOI (a video or a dataset
  deposited under a DOI): the build turns it into a "publication" card, so it goes through the guard like a
  publication. Another media item enters if it comes from a source limited to the institution or if one of its
  organisations is named; the place alone is not enough. Media items are reviewed during the judgment pass (`revue_publie.py`).
- Publishing replaces two files one after the other (`cartographie.json`, then `exclusions.json`): for a fraction of
  a second, a visitor can receive the new map with the old list of removals.
- The alerts are written in a file: if nobody reads it, nobody is warned, unless email is turned on (§ 3). A daily
  lane that stays silent produces the same alert every morning until it is repaired or listed in `MUETTES_CONNUES`.
  A slow source (weekly run) is judged only on Sundays: its failure produces that run's alert, once a week.
- The lock between the two cron runs relies on the `flock` command (Linux). Without it the scripts run without a
  lock, and a daily run can start while a weekly run that overran is still going.
- `build_cartographie.py` is almost 6000 lines long and mixes general rules with UNIL rules.
