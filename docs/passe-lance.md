# The judgment pass ("lance")

> **Since December 2026 the data belong to the server.** Judge on a copy
> (`bash deploiement/sauvegarder_donnees.sh --utiliser`), try the decisions here, then apply them **there**: copy the file
> of decisions into `data/<institution>/` of the server and run, in `~/scp-harvest`,
> `flock ../data/<institution>/logs/.passage.verrou sh -c 'python3 appliquer_jugements.py ../data/<institution>/FILE.json
> && python3 build_cartographie.py && python3 publier.py'`. Nothing of the local copy is ever sent back.
> A review in Excel will replace this procedure. Everything below that commits or deploys data is out of date.

The daily monitoring publishes only what is safe. Everything else waits for a person: candidates with ambiguous
vocabulary, publications whose link with the institution is not attested, and all the cards for projects,
structures and people, which the monitoring never creates. This pass is done on demand, in a clone of the
repository; it ends with a deployment.

It is due when `logs/alertes.log` (data folder) says "N candidats en attente de jugement (seuil 40)". With Claude
Code, the `/lance` command (`.claude/commands/lance.md`) runs through this procedure.

## 1. Prepare

```bash
bash deploiement/sauvegarder_donnees.sh --utiliser   # server data, judgment queue, alerts
git add -A && git commit -m "Server data as of $(date +%F)"
tail -20 data/<institution>/logs/alertes.log      # what cron reported
cd scp-harvest
python3 file_jugement.py --n 0             # how many candidates, by destination
```

The queue is `cs_allsources_candidats.json`: the items the harvest found, that are neither already published nor
already discarded, and that the criterion did not reject. Each carries its verdict (`scp_verdict`), a score, a
reason (`scp_motif`), the terms found and its real abstract (`abstract`).

| Verdict | Meaning | What to do with it |
|---|---|---|
| `fort` | Core term of the participatory vocabulary in the title or the abstract. | Publications and media items: already integrated by cron. Projects: to be written as a card. |
| `limite` | Ambiguous vocabulary that is corroborated, co-production described without being named, or a `fort` publication whose link with the institution is not attested (the reason says so). | This is the work queue. |
| `sans_resume` | No retrievable abstract. | Read the publisher's page, then judge. |

The destinations (`candidats.corpus`, `data`, `media`, `project`, `autre`) say what the item will become:
publication, dataset, media item, project card.

## 2. Read and decide

```bash
python3 file_jugement.py                          # the first 60, by decreasing score
python3 file_jugement.py --bucket project --n 40  # one destination
python3 file_jugement.py --verdict fort           # also review what cron integrated
```

**Keep** if people who are not scientists take part in the research (action research, co-creation, patient
partners, citizen advisory board, photovoice, living lab with residents, science shop), or if citizen
participation is the very object of the study (sortition, deliberation, local participation).

Three levels: `GARDER` (participation is established), `LIMITE` (announced but poorly documented; the card is
published with lower reliability), `ECARTER`.

**Check the perimeter.** For a publication, the `scp_perimetre` field says what the guard found: `atteste` with
its proof, `non_confirme` with the institutions OpenAlex knows for the authors, `inconnu`. A `non_confirme` or
`inconnu` publication is to be kept only if you establish a link with the institution yourself: publisher's page,
author's profile, record in the institutional repository.

Works signed elsewhere by a person now at UNIL are not settled once and for all. When such a work has a record in
IRIS, the project has so far kept it and attached it to its author's pole (eighteen corrections of September
2026, `poles` section of `retours_scp_overrides.json`); the monitoring does the same. Without an IRIS record, a
work older than its author's arrival has no established link with the institution: do not keep it.
A stricter rule would need the check to compare the publication date with the author's arrival.

**Measured traps** (audit of August 2026):

- "shared decision-making" usually means shared medical decision in consultation, not participatory research; but
  real decision aids are built with patient partners: read before discarding.
- "collaborative research", "co-design", "living lab", "action research", "community health", "political
  participation", "collective memory" are mostly incidental.
- The strong terms of SNSF grants and European projects depend a lot on disciplinary indexing: of 87 "strong"
  candidates reread, 12 held.
- Code repositories, OSF and Zooniverse do not guarantee the perimeter: look at the contributors.

## 3. Write the decisions

Decisions are written in a JSON file, which `appliquer_jugements.py` applies while refusing duplicates. Store it
in `jugements/`, at the root of the repository, named `YYYY-MM-DD.json`, and commit it with the rest: it is the
record of the pass. All sections are optional.

```json
{
  "documents": [
    {"url": "https://doi.org/10.1234/example", "tier": "GARDER", "motif": "co-design workshop with patients"},
    {"url": "https://example.org/article", "tier": "ECARTER", "motif": "expert consensus, no patient on the panel"}
  ],
  "projets": [
    {"tier": "GARDER", "type": "projet", "name": "Project name", "url": "https://…",
     "institution": "UNIL", "faculty": "Faculty …", "affiliation": "Institute …",
     "domain": "domain keywords", "people": ["First Last"], "year": 2026, "theme": "sante",
     "description": "The real abstract, rephrased.",
     "evidence": "Why this card is listed: the passage that describes the participation.",
     "confidence": 0.85}
  ],
  "personnes": [
    {"tier": "GARDER", "name": "First Last", "url": "https://…", "institution": "UNIL",
     "faculty": "Faculty …", "affiliation": "Institute …", "domain": "domain keywords",
     "description": "What this person does in participatory research.",
     "evidence": "The resource that establishes it.", "confidence": 0.75}
  ],
  "revue_publie": [{"url": "https://…", "tier": "ECARTER", "motif": "…"}],
  "repechages": [{"url": "https://…", "tier": "GARDER", "motif": "…"}]
}
```

The public site is in French: write `motif`, `description` and `evidence` in French for the UNIL instance.

- `documents`: publications and media items of the queue, designated by their `url`. `GARDER` and `LIMITE` add
  them to the sources; `ECARTER` puts them in the memory of discarded items (`cs_allsources_ecartes.json`),
  otherwise the harvest would propose them again every morning.
- `projets`, `personnes`: verified cards, added to `cartographie_donnees.json`. The `type` of a `projets` card is
  `projet` by default (other values: those of the existing cards — structure, network, training…); that of a
  `personnes` card is `personne`. `description` is the real abstract rephrased, never a stock sentence; `evidence`
  quotes the participatory passage; `confidence` is a number (0.6 to 0.9), never a text; `theme` is one of the keys
  `formes`, `sante`, `enviro`, `democratie`, `humanites`, `sts`. The script refuses a card whose name or address
  resembles an existing card, and says so.
- `revue_publie`: re-judges a publication or a media item already published (see § 5). With `ECARTER`, the script
  writes an override in `retours_scp_overrides.json` (`exclusions` section, category `ecartes_tri_pertinence`,
  reason « écartée à la revue du … »): the card is removed at the next build and the public list files it, with
  this reason, among the resources discarded by the relevance sorting; deleting the entry cancels it. With `GARDER`
  or `LIMITE`, it changes the sorting verdict in the source (field `scp_tier`, with the previous level in
  `scp_tier_avant` and the reason in `tier_motif`), without removing anything. For a removal of another kind — out
  of perimeter, duplicate, error — write an entry yourself in the `exclusions` section of
  `retours_scp_overrides.json`.
- `repechages`: takes back an item wrongly discarded (see § 5).

A level other than `GARDER`, `LIMITE` or `ECARTER` (a typo such as "Ecarter") makes the script refuse the whole
file, before writing anything.

```bash
python3 appliquer_jugements.py ../jugements/2026-11-20.json --dry    # what would be written, duplicates refused
python3 appliquer_jugements.py ../jugements/2026-11-20.json
python3 completer_metadonnees.py --dry                     # after rescues: missing years and authors
```

The script reports the decisions that could do nothing: `documents` without a candidate in the queue,
`ECARTER` without a known title. It is the sign that the queue was brought back again from the server between
reading and applying, and that these candidates are no longer in it. The snapshot keeps the previous queue: pass it
with `--candidats backups/cs_allsources_candidats.avant-instantane.json`.

The script keeps a copy of every file it modifies in `backups/` of the data folder (not tracked by git); `git diff` shows
exactly what changed.

A rescued publication comes in without year or authors (the reservoir of discarded items does not keep them).
`completer_metadonnees.py` finds them by DOI, never replacing a field already filled. Reread the result: an added
author can link the publication to a listed person of the same name.

## 4. Check, build, deploy

```bash
python3 build_cartographie.py                 # the new cards get pole, theme, links
python3 revue_perimetre.py                    # link of what the monitoring published; --appliquer to remove
python3 build_cartographie.py                 # rebuilds with the removals and the poles
python3 publier.py && (cd ../scp && python3 -m http.server 8000)    # reread on http://127.0.0.1:8000/
```

`revue_perimetre.py` classifies each publication:
- attested;
- linked by a card (an author or a unit is listed, without a verifiable affiliation: nothing to do);
- out of perimeter (removal proposed, with a sourced reason);
- « à revoir », to review: a link exists — listed author or unit, name of a listed person, proof recorded at
  integration — but the declared affiliations are other institutions, or the IRIS record on which the publication
  was integrated is not found that day;
- « à vérifier », to check: no listed link, no institution identified by OpenAlex, incomplete author list, or a
  search that did not complete — no answer, partly unreadable answer, truncated result.

A removal is proposed only on answers that are complete and readable throughout; when OpenAlex does not know the
affiliation of every author, the reason says so and speaks only of those whose affiliation is known. It never
proposes to remove a publication that has a record in IRIS, found or recorded at integration; it only reports, for
information, those that their authors signed elsewhere or whose record is marked "external". The « à revoir » and
« à vérifier » categories come back to you; a removal is written by hand in the `exclusions` section of
`retours_scp_overrides.json`, with the category `hors_perimetre` and a reason that cites its source. The tool runs
its full report is `logs/revue_perimetre_YYYY-MM-DD.json`.

Then the tests, a commit and the deployment: `README.md`, § 5 and 6. The next morning, the harvest proposes neither
what was integrated nor what was discarded: the queue goes down.

Do the pass and its deployment on the same day. If cron integrates a publication between your snapshot and your
deployment, the deployment stops, and the new snapshot reports a conflict (your additions and cron's are at the
same place in the same files). So keep your decisions file: resuming consists of starting again from the server's
version and reapplying it, as the script's message says.

## 5. In-depth checks, to do from time to time

| Command | What it does |
|---|---|
| `python3 tests/test_relevance.py` | Self-test of the criterion on ten real cases. To pass before deploying a vocabulary change. |
| `python3 revue_publie.py` | Re-judges what is already published and lists what would no longer pass (report `cs_revue_publie.json`, nothing is modified). |
| `python3 retri_reservoir.py` | Re-judges the discarded items and proposes rescues (`cs_reservoir_repeches.json`, nothing is modified). |
| `python3 rejuger_candidats.py --dry` | Effect of a vocabulary change on the current queue. |
| `python3 ngram.py` | Word sequences frequent in the kept items and rare in the discarded items of the evaluation set: candidates for the vocabulary, to choose on data rather than by guesswork. |
| `python3 tests/test_perimeter.py` | Self-test of the perimeter guard. |

`python3 audit_lanes.py` says what each source returns (raw, by verdict, new) and helps decide whether to add or
remove one. It reads the raw harvest (`cs_allsources_bruts.json`), which exists only on the server: run it there,
or bring this file (12 MB) back into the clone's `scp-harvest/`.

**Measuring the criterion without bias.** The evaluation sets do not say how many true items the criterion
rejects. To find out: `python3 echantillon_aveugle.py` draws at random in each verdict class, discarded items
included, and writes batches to be judged without seeing the machine's verdict (`echantillon_aveugle/`, where
`cle.json` keeps those verdicts: do not show it to the judges). Like `audit_lanes.py`, it reads the raw harvest.
The judgments are given in a JSON file, a list of objects `{"url": "…", "tier": "GARDER"}` with `GARDER`, `LIMITE` or
`ECARTER`; `python3 mesure_aveugle.py mes_verdicts.json` tallies them and estimates precision and recall with their
confidence intervals. Rerunning `echantillon_aveugle.py` erases the previous batches. Measurement of August 2026:
`fort` 83 % precision for 45 % recall — the first cause of loss was not the vocabulary but the lack of text to
judge.

If you rerun on the server, by hand, a full run (`run_daily_vm.sh`) or the alert check alone, the next day's check
will compare cron with your run. `python3 reset_alertes.py`, run on the server the same day, resets the reference
from the morning cron run (volumes per source and number of publications held back by the guard). Your run is added
to the same daily log: the script keeps the one that started at the cron time, 05:00, and announces it; if your
cron runs at another time, `python3 reset_alertes.py --heure HH:MM`. Without a run started at that time, it changes
nothing and says so.
