# Tests of the SCP map

Two families of tests. The tests print their results in French (`OK`, `KO`, `SAUT` = skipped, `BILAN` = summary).

- **The pipeline, offline** (`test_pipeline.py`): perimeter guard, daily integration, alerts, publication, build,
  review of what is already published and cron scripts, on a copy of `scp-harvest/`, without network or browser.
  Standard library only: `python3 tests/test_pipeline.py`, about thirty seconds.
- **The site, end to end** (the nine other suites): they open the public site (`scp/`: index.html, app.js,
  style.css) in Chromium (Playwright) and compare what is displayed with the data the build produces
  (`scp-harvest/build_cartographie.py` → `cartographie.json`, `exclusions.json`).

## Requirements

- For the site suites: Python 3 with Playwright for Python and Chromium
  (`python3 -m pip install playwright && python3 -m playwright install chromium`). `test_pipeline.py` does not need them.
- The build uses only the standard library. The launcher runs it with `/usr/bin/python3` if it exists (Python 3.9
  on macOS), otherwise with `SCP_PYTHON`.
- `bash` and `tar`. The repository must contain `scp/` and `scp-harvest/`.

## Commands

```sh
tests/lancer_tests.sh                                        # local: build in a temporary folder, served, everything
tests/lancer_tests.sh https://map.example.org/                # public site, read-only
```

- **Without an argument**: checks that Playwright is there, copies `scp/` and `scp-harvest/` into a `mktemp -d`
  folder, runs `cd scp-harvest && build_cartographie.py` in the copy, copies the two JSON files into the copy's
  `scp/data/`, serves this folder on `127.0.0.1` (free port) with `python3 -m http.server`, then runs the suites,
  `test_pipeline.py` first. If Playwright is missing or the build fails, no suite is run, not even the pipeline
  one: then run it alone (`python3 tests/test_pipeline.py`). The repository is not modified, and the copy is
  erased at the end (`SCP_GARDER=1` keeps it). `publier.py` is never run.
- **With a URL**: downloads `data/cartographie.json` and `data/exclusions.json` from the site, then runs the site
  suites (not `test_pipeline.py`, which tests the repository's code). Nothing is written on the server: the data
  variants are served to the browser by interception.
- **A single suite**: `SCP_BASE=http://127.0.0.1:8000/ SCP_JSON=chemin/cartographie.json python3 tests/test_clavier.py`.
  Without `SCP_JSON`, the suite downloads the data from `SCP_BASE`. `SCP_EXCL` gives the path of `exclusions.json`
  (by default, next to `SCP_JSON`).
- **Optional variables**: `SCP_SUITES` (list of suites), `SCP_JOURNAUX` (logs folder), `SCP_CAPTURES` (screenshots),
  `SCP_PYTHON`, `SCP_PYTHON_BUILD`, `SCP_ROSTER` (list of researchers).
- **Result**: one line per check (`OK`, `KO`, or `SAUT` with the reason), a summary per suite, then a final summary
  that repeats the `KO`s. Exit code: 0 if everything passes, 1 if a check fails, 2 if the tests could not be run
  (Playwright missing, failed build, site unreachable). Duration: about 5 minutes locally.

## What each suite covers

| Suite | Origin | Content |
|---|---|---|
| `test_pipeline.py` | written at the handover (November 2026) | offline, 169 checks. A: self-tests of the criterion and of the guard. B: guard in the harvest (proofs, downgrade, outages and unexpected answers from OpenAlex and the repository, quota, bounded requests, media items with a DOI, HES-SO) and lane failures (exception, request left unanswered, failed sub-source: previous harvest kept; sub-source without a previous harvest: no failure). C: integration (publication rule: a proof of connection for every card type, projects and training courses with their proof; second barrier, media items with a DOI included, duplicates, cumulative report, emptied or unreadable source). D: alerts (mass publication, projects included, none on the first run of a new instance; drift per source, queue, volume drop) and reset of the reference. E: publication (invalid build, drop of more than 30 %, shrinking source, missing removals). F: build (determinism, emptied source, new instance). G: review of what is already published (no removal proposed against a proof, a record, a homonym, an incomplete author list or a truncated result; degradation test: 28 degraded answers from OpenAlex, the repository and the source, none leads to a removal). H: cron scripts (alerts, exit codes, run lock held, deployment lock set). I: judgment pass (`appliquer_jugements.py`: a removal of something already published is written in the corrections, never in the sources; identifiers of media cards, duplicates included; unknown level refused). J: deployment (server cards missing from the commit). |
| `test_site.py` | written in December 2026 | the site on generic data (`fixtures/site/`, built for the pilot institution), in French, German and English: every card and type chip, no translation key or {variable} left, filters (type, sub-type key, theme, unit key, status, reliability, perimeter), search (apostrophes ’ / ' / none, accents, people), links project ↔ people ↔ publications, partner organisation, old link of a removed duplicate, Analysis (matrix, key people, timeline), help (sections, rules filled from the configuration, removals, correction to the institution's contact), language switch keeping the filters, Excel export, 390 px |
| `test_toutes_les_fiches.py` | `scan_fiches.py` | opens every card: single template of 10 sections; « Pourquoi recensé ? », type, theme, pole, perimeter and reliability never empty; status for projects only; date shown if the card carries one |
| `test_clavier.py` | `kbd_8881.py` | keyboard accessibility: modal card, tab trap, Escape, radios, ⓘ bubble, Previous, matrix, skip link |

`commun.py` gathers the configuration, the display of results and the browser helpers. `fixtures/site/` holds the
generic data of the site suites (`fabriquer.py` writes them); `fixtures/uzh/` the small data of the offline suites. The
suites that checked the original instance's cards one by one (V5 to V10 reviews) needed that instance's data and are
not part of this repository.

## Robustness rules

- **No number of cards written in hard.** Expectations are computed on the served data. Each suite first checks that
  `SCP_JSON` matches the site's data. The only fixed numbers describe the front end: 12 help sections (13 with « science communication »), 10 card
  sections, 7 steps of pole attribution, 4 origins of reliability.
- **Witness cards** (checks on a precise identifier, all older than 30.09.2026): if the card was removed and the
  removal appears in `exclusions.json`, the check is `SAUT`, with the reason. If it disappeared without trace, the
  check is `KO`.
- **Lost mocks replaced by variants** of the served data, modified in the test: OpenAlex or directory affiliation,
  chained redirection, enlarged inventory, preamble and test step in the theme rule, marked perimeters, key person
  without a card, « à venir » project, domain wording.

## Known limits

- The texts of the help and of a few cards are checked word for word. An intended rewording makes the check fail:
  then update the test with the new text.
- The status of projects depends on the build date (« à venir » becomes « en cours »). The checks are on the day's
  state, with a variant when no project is « à venir » any more.
- In URL mode, if the daily update republishes the data during the run, the check « données servies = SCP_JSON »
  fails: rerun.
- A network incident on the test workstation (`net::ERR_…`) is not counted as a site error. The load is retried once,
  and the summary says so with a « NOTE réseau » line. If the page still does not load, the check concerned is `KO`:
  rerun.
- A full run on the public site downloads the main JSON (2.6 MB) about 27 times, and revalidates it (304 response)
  about 180 times.
- Chromium only. The harvesters (calls to the sources) are not tested, except the crawler (below). The cron scripts are tested with a substitute
  for `python3`: sequence, alerts, exit codes, lock held; the real lock (`flock`) and the deployment were tried on the
  server, by hand, at the handover. The build output is tested through the site.
- `completer_metadonnees.py` has no automatic test.
- The check « affiliation coupée en plein mot » (affiliation cut mid-word) reads the repository's
  `scp-harvest/cs_chercheurs.json` (or `SCP_ROSTER`). It is `SAUT` if the file is missing.

- `test_deploy.py` runs the deployment, backup and rollback scripts against a simulated server (a folder, a fake `ssh`, a
  local web server). Not covered: the real `ssh`, `flock` and `/proc`.
- `test_crawl.py` runs the crawler (`harvest/crawl.py`) against a local web server that plays several sites (every
  host name points to it): `robots.txt` and its delays, one request at a time, loops, redirects leaving the lists,
  huge files, encodings, failing and refusing hosts, conditional requests, resume after a kill, memory. About a
  minute. The other harvesters are not tested against their services.
- `test_i18n.py` checks the site's three languages (`scp/i18n/*.json`): same keys and placeholders everywhere, every
  key used by the page exists, the build's French texts are those that were translated, and every code the build
  attaches to a card text has its text in the three languages. A few seconds; no browser. The browser suites open the
  page in French (`SCP_LANGUE=de` or `en` to run them in another language).
- `test_review.py` runs the publication rule and the review file (`connection.py`, `integrate_daily_det.py`,
  `review.py`): what the cron publishes with its proof, the export, refusals of a badly filled file, the import of
  each decision, the build of the result, and duplicates (language versions as one card and one row, similar titles
  flagged). About twenty seconds.
- `test_admin.py` runs the admin backend (`admin_server.py`) on temporary data, against a real server: access refused
  without the user nginx passes or from another site; review, decisions of two users, preview writing nothing, apply
  (the same decisions file as the workbook import), jobs refused while the lock is held or too often, a running job
  stopped, a workbook uploaded and imported, the audit log; sites added, refused (name or pages taken, bad address),
  changed, removed, and set aside when the lists get the same one. About a minute.
- `test_admin_site.py` drives the admin page (`admin/`) in Chromium: three languages, 390 px, decisions by click,
  keyboard and for all filtered rows kept after a reload, preview, apply and publish, the runs, the Sites tab. About a
  minute.
- `test_people.py` runs the people rule (`people.py`): names (titles, « Last, First »), names read on pages (labels,
  structured data, confirmation by e-mail or profile link, menu words refused), OpenAlex authors tied by their own
  affiliation, the researcher list and its checks, person cards published by the integration with their proof, the
  others in the review file, decisions on people, and the build linking a person to their resources. About fifteen
  seconds.
- `test_vocab.py` checks the field vocabulary out of the code (`defaults/*.toml`, `vocab.py`): every expression
  compiles, every list has German; German texts are read (status, events, themes, co-production, partners); an
  institution adds to and removes from the lists with its own file, and `instance check` refuses a wrong one. Seconds.
- `test_units.py` runs a French-speaking institution other than the pilot, with its own faculties, a centre and a
  hospital: units in order, lead and partner units, the hospital rule, own names never external. Seconds.
- `test_structures.py` runs structures and media proofs (`structures.py`, `connection.project_named`): structure pages
  of the crawler, partner organisations from SNSF and CORDIS records (two resources: a card; one SNSF grant: review),
  organisations of the lists proposed once, cards completed from the snapshots, a media item naming a project, the
  review decisions and the build (partner organisation linked to its resources). About fifteen seconds.
