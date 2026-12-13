# Setting up the map for another institution

One installation serves one institution. Everything that belongs to the institution is in its folder,
`context/<id>/`: its lists of sites, its `instance.toml`, its keyword and researcher lists, its logo. Nothing in the
code is edited. What every institution shares is in `defaults/` (vocabulary of participatory research, sources and
their addresses, how pages are read, organisations outside any institution).

The site is in French, German and English; an institution chooses which languages it offers.

## 1. The folder of the institution

Start from the template:

```bash
cp -r templates/instance context/<id>          # <id>: lower case, letters, digits and dashes (« unige »)
```

and put next to `instance.toml`:

| File | Content | Required |
|---|---|---|
| the site list(s), Excel | one organisation per row: its name and the address of its site. The order of the rows is the order of importance. Header rows that come back further down start a new block. | yes |
| `keywords.xlsx` | the institution's own terms: columns `term`, `language` (fr, de, en), `level` (strong, medium, context) | no |
| `researchers.xlsx` | the institution's researchers: `name` (required), `orcid`, `openalex`, `organisation`, `url` | no |
| a logo (SVG or PNG) | shown in the header of the site | no |

`context/` is not in git: these files belong to the institution and are sent by the deployment, never committed.

## 2. `instance.toml`

Each section is described in the template; the essentials:

- **`[instance]`**: identifier, short name (« UNIGE »: used in the texts of the site), name and subtitle by language,
  address of the map, **a real contact address** (it is announced to every service the harvest asks: a placeholder
  is impolite and gets the harvest blocked), languages of the site and the default one, languages searched.
- **`[[lists]]`**: the Excel file(s) and the header labels of their name and address columns.
- **`[[organisations]]`**: for the organisations of the lists that need more than their name: other names and
  acronyms (to recognise an affiliation), ROR identifier (publications), `unit` (the unit a hospital belongs to),
  hosts to read first, `crawl = false` for a site not to be read.
- **`[recognition]`**: `context_terms` (the city: makes an acronym credible), `excluded_names` (neighbours whose names
  resemble yours: never you, always external partners), `partner_names` (organisations around you that are partners,
  never units: city, canton, neighbouring university hospital), `ambiguous_in_free_text`, `institutional_hosts`.
- **`[[units]]`**: the faculties and centres the cards are attributed to (« pôles »), in display order; see § 3.
- **`[people]`**: the researcher list (optional).
- **`[keywords]`**, **`[[press]]`**, **`[channels]`**, **`[sources] disabled`**, **`[crawl]`**: own terms, press sites
  searched by name, news feeds and accounts, sources switched off, limits of the crawler.
- **`[publication]`**: card types and levels published without review (default: every type, strong only).

Check it:

```bash
cd scp-harvest
SCP_INSTANCE=<id> python3 -m instance check          # every problem at once, with the file and the row
SCP_INSTANCE=<id> python3 -m instance suggest-ror    # ROR identifiers proposed for the listed organisations
```

## 3. Units

Every card is attributed to one unit (the lead) and possibly others (partners), from its unit field, its affiliation,
its description, its people. The tool adds two units of its own: « External partners » and « <short name> – not
identified » (the fallback, to be kept small).

```toml
[[units]]
id = "medicine"                                    # key: shareable links, translations
label = { fr = "Faculté de médecine", en = "Faculty of Medicine", de = "Medizinische Fakultät" }
short = { fr = "Médecine", en = "Medicine", de = "Medizin" }
terms = ["Faculté de médecine", "Faculty of Medicine", "Institut de santé globale"]   # a mention = this unit
weak_terms = ["médecine", "medicine"]              # field words: only when nothing precise is named
faculty_names = ["Faculté de médecine", "Faculty of Medicine"]   # the faculty as a whole (hospital rule)
[[units]]
id = "hospital"
label = { fr = "Hôpitaux universitaires", en = "University hospitals", de = "Universitätsspitäler" }
terms = ["Hôpitaux universitaires de Genève", "HUG"]
academic_home = "medicine"                         # named with the faculty as a whole: the hospital leads
```

Terms are compared without accents or case, from the start of a word (« psycholog » covers psychologie,
Psychologie, psychology); an acronym (no space, two capitals or more) only as a whole word. Put the names of the
institutes under their faculty: « Department of Geography » under Science says more than « geograph ». A centre that
is not a faculty takes `kind = "centre"`. Organisations of the lists that belong to a hospital unit take
`unit = "<id>"` in `[[organisations]]`.

The rules shown in the help of the site (how a unit is chosen, the hospital rule, the themes) name the institution,
its hospitals and its faculties from this configuration, in every language.

## 3b. Vocabulary

What the tool reads in texts (participatory research, themes, project status, events and courses, media outlets, how
partners and leads are named) is shared by every institution, in French, German and English, in `defaults/*.toml`
(README § 5). An institution with its own words (a regional newspaper, a local name for a citizen lab, a term that
misleads in its context) writes them in `context/<id>/vocabulary.toml` and declares it in `instance.toml`:

```toml
[vocabulary]
file = "vocabulary.toml"
```

```toml
# vocabulary.toml: <file>.<table> of defaults/<file>.toml, with add and remove
[media.outlets.presse]
add = ["lacote.ch"]
[themes.themes.enviro]
add = ["lac", "Rhône"]
remove = ["montagne"]
[[relevance.core_patterns]]
pattern = "\\blaboratoire citoyen\\b"
label = "laboratoire citoyen de l'institution"
```

`python3 -m instance check` refuses an unknown table or a wrong expression.

## 4. First run

On an installed server, the first run is started from the admin view (README § 0, step 3; `./deploy.sh` offers to start it). By hand, on a
workstation or a server, it is:

```bash
cd scp-harvest
export SCP_INSTANCE=<id>                          # on a server, written once in scp-harvest/.instance by the deployment
python3 -m instance init                          # creates data/<id>/ with empty sources
python3 tools/build_snf_grants_scp.py             # SNSF grants, people and partners of the institution (minutes)
python3 tools/build_cordis_scp.py                 # European projects
python3 harvest_allsources_cs.py                  # every source, then the judgment (about half an hour)
python3 -m harvest.crawl --pages 50 --minutes 30  # a first, short reading of the listed sites
python3 integrate_daily_det.py --run daily_$(date +%F)
python3 build_cartographie.py && python3 publier.py
python3 review.py export                          # the review file, for the institution's team
```

What is published without review: candidates judged strong AND tied to a listed organisation by a proof (a page of a
listed site, the funder's record, an attested affiliation); people tied on two resources; partner organisations of
two resources with an SNSF partnership. Everything else is decided by the institution's team, in the admin view
(`/admin/`, README § 4b) or in the Excel review file (`review.py import`). The README (§ 1) describes each rule.

## 5. Deployment

The server, the accounts, the installation, the first harvest and the automatic updates are described step by step in
[README § 0](../README.md#0-installing-a-new-instance-step-by-step); later changes in README § 0b. In short:

```bash
cp deploiement/config.exemple.env deploiement/config.<id>.env     # server, folder, public address, SCP_INSTANCE=<id>
SCP_CONFIG=deploiement/config.<id>.env bash deploiement/deployer.sh --installation   # first time
SCP_CONFIG=deploiement/config.<id>.env bash deploiement/deployer.sh --a-blanc        # later: every check, nothing written
SCP_CONFIG=deploiement/config.<id>.env bash deploiement/deployer.sh                  # later: deploy
```

Sites can also be added later by the institution's team in the admin view (tab « Sites », README § 4b), without a
deployment; the Excel list stays the place for the sites known at setup.

The deployment sends the code and `context/<id>/` only; the data of the server are never sent, read or replaced. A
server that already carries another institution is refused. The automatic updates are switched on in the admin view
(tab « Runs ») once the institution has seen a first review.

## 6. University of Geneva: state

Installed on 6 December 2026 on its own server, `https://unige.citizenscience.ch/` (public; the admin view asks a
password). First runs done; the review is with UNIGE; automatic updates off.

Still to be confirmed or given by UNIGE:

1. the units: their names in the three languages, the institutes under each faculty, whether the HUG are a unit (with
   the Faculty of Medicine as academic home) or an external partner as in the draft;
2. the partner and organisation names of `instance.toml`, still drafts;
3. ROR identifiers of the other organisations of the list (only the university has one), and which listed sites are
   units, repositories or blogs (the review proposes each listed site once as a unit);
4. optionally, a researcher list and the institution's own keywords.
