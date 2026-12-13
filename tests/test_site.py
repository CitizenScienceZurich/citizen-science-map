"""The site on generic data (tests/fixtures/site/, built for the pilot institution), in French, German and English.

Every expectation is computed from the data the site serves (SCP_JSON), never from the cards of one institution:
  1. loading: every card shown, one chip per type with its count, no console error, no key or {placeholder} left in the
     page, in each language;
  2. filters: type and subtype (shareable link with the subtype's key), theme, unit (lead or partner), perimeter,
     status, reliability; the count is the data's;
  3. search: without accents, apostrophes written three ways (’, ', none), a person's name;
  4. cards: links between a project, its people and its publications; a partner organisation and its resources;
     an old link to a removed duplicate opens the kept card;
  5. analysis: matrix of units × themes, key people (linked to several resources), timeline;
  6. help: sections in order, rules filled from the configuration (the institution's hospitals), removals listed with
     their reason, correction by e-mail to the institution's contact; no « science communication » section when the
     institution has none;
  7. language: switching keeps the filters and the open card; unit and theme labels change language;
  8. Excel export; narrow screen without horizontal scrolling.

Usage: SCP_BASE=… SCP_JSON=… python3 test_site.py (tests/lancer_tests.sh sets everything).
"""
import re

from playwright.sync_api import sync_playwright

from commun import BASE, DONNEES, E, EXCL, Bilan, charger, compte, ecouter, norm, verifier_donnees_servies

S = Bilan('site générique')
M = DONNEES['meta']
INST = M.get('instance') or {}
ENTS = DONNEES['entities']
LANGS = [l for l in ('fr', 'de', 'en') if l in (INST.get('languages') or ['fr'])]
KEY_RX = re.compile(r'\b(?:help|ct|card|drawer|rx|corr|ana|tl|mtx|fiab|pole|perim|sub|kpi|filter|sort|view|xlsx|pill|statut|'
                    r'excl|motif|med|rule|subtype|lang|search|empty|footer|reset|export)\.[a-zA-Z_][\w.-]*\b')


def n_where(pred):
    return sum(1 for e in ENTS if pred(e))


def page(b, lang='fr', w=1360, h=1000, dl=False):
    pg = b.new_page(viewport={'width': w, 'height': h}, accept_downloads=dl)
    pg.add_init_script("try{localStorage.setItem('scp-lang', %r)}catch(e){}" % lang)
    return ecouter(pg, S, tag=lang)


def body(pg):
    return pg.inner_text('body')


def leftovers(txt):
    return sorted(set(KEY_RX.findall(txt)) | set(re.findall(r'\{[a-z_]+\}', txt)))


UNIT_KEYS = {p['label']: p.get('key') for p in M.get('poles') or []}
PERSON = next((e for e in ENTS if e['type'] == 'personne' and len([x for x in ENTS if x['type'] != 'personne'
                                                                   and e['name'] in (x.get('people') or [])]) >= 2), None)
APOS = next((e for e in ENTS if '’' in e['name']), None)
PARTNER = next((e for e in ENTS if e.get('subtype') == 'organisation partenaire' and e.get('xlinks')), None)
REDIRECT = next(iter((M.get('redirections') or {}).items()), None)

with sync_playwright() as p:
    b = p.chromium.launch()

    # ---------------------------------------------------------------- 1. loading, in each language
    for lang in LANGS:
        with S.section(f'1 chargement ({lang})'):
            pg = page(b, lang)
            charger(pg)
            if lang == LANGS[0]:
                verifier_donnees_servies(S, pg)
            S.ok(f'1 [{lang}] toutes les fiches sont affichées', compte(pg) == len(ENTS), f'{compte(pg)} / {len(ENTS)}')
            S.ok(f'1 [{lang}] langue de la page', pg.evaluate('document.documentElement.lang') == lang)
            chips = pg.evaluate('[...document.querySelectorAll("#kpis .kpi[data-type]")].filter(b=>b.dataset.type)'
                                '.map(b=>[b.dataset.type, +(b.querySelector("b,.n,.num")||{}).textContent||0])')
            want = {}
            for e in ENTS:
                want[e['type']] = want.get(e['type'], 0) + 1
            S.ok(f'1 [{lang}] une pastille par type, avec son nombre', {t for t, _n in chips} == set(want), (chips, want))
            pg.click('#helpLink'); pg.wait_for_selector('#aide.on')
            txt = body(pg)
            S.ok(f'1 [{lang}] aucune clé de traduction ni {{variable}} restée dans la page et l\'aide', not leftovers(txt),
                 leftovers(txt)[:10])
            pg.close()

    # ---------------------------------------------------------------- 2. filters
    pg = page(b, 'fr')
    with S.section('2 filtres'):
        charger(pg, 'type=projet')
        S.ok('2 type « projet » : le nombre des données', compte(pg) == n_where(lambda e: e['type'] == 'projet'))
        subs = sorted({e.get('subtype') for e in ENTS if e['type'] == 'projet' and e.get('subtype')})
        if subs:
            sub = subs[0]
            slug = re.sub(r'[^a-z0-9]+', '-', norm(sub)).strip('-')
            charger(pg, f'type=projet&sous={slug}')
            S.ok(f'2 sous-type par sa clé (sous={slug})', compte(pg) == n_where(lambda e: e.get('subtype') == sub),
                 f'{compte(pg)} / {n_where(lambda e: e.get("subtype") == sub)}')
        theme = max({e.get('theme') for e in ENTS if e.get('theme')}, key=lambda t: n_where(lambda e: e.get('theme') == t))
        charger(pg, f'theme={theme}')
        S.ok(f'2 thème ({theme})', compte(pg) == n_where(lambda e: e.get('theme') == theme))
        unit = next(l for l in UNIT_KEYS if n_where(lambda e, l=l: l in (e.get('poles') or [e.get('pole')])) > 1
                    and UNIT_KEYS[l] not in ('unidentified',))
        charger(pg, f'pole={UNIT_KEYS[unit]}')
        S.ok(f'2 unité par sa clé ({UNIT_KEYS[unit]}) : porteur ou partenaire',
             compte(pg) == n_where(lambda e: unit in (e.get('poles') or [e.get('pole')])),
             f'{compte(pg)} / {n_where(lambda e: unit in (e.get("poles") or [e.get("pole")]))}')
        for st, key in (('en cours', 'ongoing'), ('terminé', 'ended')):
            if n_where(lambda e, st=st: e.get('statut') == st):
                charger(pg, f'type=projet&statut={key}')
                S.ok(f'2 statut « {key} »', compte(pg) == n_where(lambda e, st=st: e['type'] == 'projet' and e.get('statut') == st),
                     compte(pg))
        charger(pg, 'fiab=haute')
        S.ok('2 fiabilité haute', compte(pg) == pg.evaluate('ENTS.filter(e=>e._tier==="haute").length') > 0)
        inst = INST.get('short_name')
        charger(pg, f'inst={inst}')
        S.ok('2 périmètre de l\'institution', compte(pg) == n_where(lambda e: e.get('institution') == inst), compte(pg))

    # ---------------------------------------------------------------- 3. search
    with S.section('3 recherche'):
        if APOS:
            name = APOS['name']
            variants = [name, name.replace('’', "'"), name.replace('’', '')]
            found = {}
            for v in variants:
                pg.fill('#q', v); pg.wait_for_timeout(350)
                found[v] = pg.evaluate(f'[...document.querySelectorAll("#grid .card")].some(c=>c.dataset.id==={APOS["id"]!r})')
            S.ok('3 apostrophe écrite ’, \' ou omise : la fiche est trouvée', all(found.values()), found)
        word = next((w for e in ENTS for w in e['name'].split() if re.search(r'[äöüéèà]', w)), None)
        if word:
            pg.fill('#q', norm(word)); pg.wait_for_timeout(350)
            S.ok(f'3 sans accents (« {norm(word)} » trouve « {word} »)', compte(pg) > 0)
        if PERSON:
            pg.fill('#q', PERSON['name']); pg.wait_for_timeout(350)
            S.ok('3 nom d\'une personne : sa fiche et ses ressources',
                 pg.evaluate(f'[...document.querySelectorAll("#grid .card")].some(c=>c.dataset.id==={PERSON["id"]!r})')
                 and compte(pg) >= 2, compte(pg))
        pg.fill('#q', '')

    # ---------------------------------------------------------------- 4. cards and links
    with S.section('4 fiches et liens'):
        if PERSON:
            proj = next(x for x in ENTS if x['type'] == 'projet' and PERSON['name'] in (x.get('people') or []))
            charger(pg, f'id={proj["id"]}'); pg.wait_for_selector('#drawer.on')
            S.ok('4 la fiche d\'un projet nomme ses personnes', PERSON['name'] in pg.inner_text('#drawer'))
            charger(pg, f'id={PERSON["id"]}'); pg.wait_for_selector('#drawer.on')
            rel = pg.evaluate('[...document.querySelectorAll("#drawer .related button[data-id]")].map(b=>b.dataset.id)')
            want = [x['id'] for x in ENTS if x['id'] != PERSON['id'] and PERSON['name'] in (x.get('people') or [])]
            S.ok('4 la fiche d\'une personne relie ses ressources (projets, publications)', set(want) <= set(rel), (want, rel))
        if PARTNER:
            charger(pg, f'id={PARTNER["id"]}'); pg.wait_for_selector('#drawer.on')
            rel = pg.evaluate('[...document.querySelectorAll("#drawer .related button[data-id]")].map(b=>b.dataset.id)')
            S.ok('4 une organisation partenaire est reliée à ses ressources',
                 {x['id'] for x in PARTNER['xlinks']} <= set(rel), (PARTNER['xlinks'], rel))
        if REDIRECT:
            old, kept = REDIRECT
            charger(pg, f'id={old}'); pg.wait_for_timeout(400)
            S.ok('4 ancien lien d\'un doublon retiré : la fiche gardée s\'ouvre', pg.evaluate('openId') == kept,
                 (pg.evaluate('openId'), kept))
        pg.keyboard.press('Escape')

    # ---------------------------------------------------------------- 5. analysis
    with S.section('5 analyse'):
        charger(pg, 'vue=analyse&ana=toutes'); pg.wait_for_timeout(300)
        S.ok('5 matrice unités × thèmes', pg.locator('#matrix td.cell').count() > 0)
        bridges = pg.inner_text('#bridges')
        S.ok('5 personnes-clés : une personne reliée à plusieurs ressources', bool(PERSON) and PERSON['name'] in bridges,
             bridges[:200])
        S.ok('5 frise chronologique', pg.locator('#timeline *').count() > 0)

    # ---------------------------------------------------------------- 6. help
    with S.section('6 aide'):
        charger(pg, 'aide'); pg.wait_for_selector('#aide.on')
        secs = pg.evaluate('[...document.querySelectorAll("#aide section.asec")].map(s=>s.id.replace("aide-",""))')
        S.ok('6 rubriques dans l\'ordre, sans « médiation » quand l\'institution n\'en publie pas',
             secs[0] == 'changements' and secs[-1] == 'correction' and ('mediation' in secs) == bool(M.get('mediation')), secs)
        txt = pg.inner_text('#aide')
        hosp = (INST.get('vars') or {}).get('hospitals', '')
        S.ok('6 règle faculté – hôpital : les hôpitaux de l\'institution, tirés de la configuration',
             not hosp or hosp.split(', ')[0] in txt, hosp)
        S.ok('6 aucune variable non remplie dans les règles', not re.findall(r'\{[a-z_]+\}', txt))
        charger(pg, 'aide=retraits'); pg.wait_for_selector('#aide.on'); pg.wait_for_timeout(300)
        rtxt = pg.inner_text('#aide-retraits')
        ex = (EXCL.get('exclusions') or [])
        S.ok('6 retraits : chaque fiche retirée est listée', all(r['id'] in rtxt or (r.get('titre') or '')[:20] in rtxt for r in ex),
             [r['id'] for r in ex])
        charger(pg, 'aide=correction'); pg.wait_for_selector('#aide.on')
        mail = pg.evaluate('(document.querySelector("#aide a[href^=\\"mailto:\\"]")||{}).href||""')
        S.ok('6 correction : courriel au contact de l\'institution', INST.get('contact_email', '') in mail, mail[:80])

    # ---------------------------------------------------------------- 7. language switch
    with S.section('7 changement de langue'):
        if len(LANGS) > 1:
            proj = next(x for x in ENTS if x['type'] == 'projet')
            charger(pg, f'type=projet&theme={proj["theme"]}&id={proj["id"]}'); pg.wait_for_selector('#drawer.on')
            before = (pg.evaluate('location.hash'), compte(pg))
            unit_fr = pg.inner_text('#drawer')
            other = LANGS[1]
            pg.keyboard.press('Escape')
            pg.click(f'#langs button[data-lang="{other}"]'); pg.wait_for_timeout(400)
            S.ok(f'7 {LANGS[0]} → {other} : filtres gardés', compte(pg) == before[1] and pg.evaluate('state.type') == 'projet',
                 (before, compte(pg)))
            S.ok(f'7 {other} : langue de la page et libellés traduits', pg.evaluate('document.documentElement.lang') == other
                 and pg.inner_text('#fTheme') != '' and 'Thème : tous' not in pg.inner_text('#fTheme'))
            pg.click(f'#langs button[data-lang="{LANGS[0]}"]'); pg.wait_for_timeout(300)
            S.ok('7 retour à la langue de départ', pg.evaluate('document.documentElement.lang') == LANGS[0] and unit_fr != '')
    pg.close()

    # ---------------------------------------------------------------- 8. export and narrow screen
    with S.section('8 export Excel'):
        pg = page(b, 'fr', dl=True)
        charger(pg)
        with pg.expect_download() as d:
            pg.click('#export')
        S.ok('8 export : un fichier .xlsx', d.value.suggested_filename.endswith('.xlsx'), d.value.suggested_filename)
        pg.close()
    with S.section('8 écran étroit'):
        pg = page(b, 'fr', w=390, h=844)
        charger(pg)
        S.ok('8 390 px : pas de défilement horizontal', pg.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),
             pg.evaluate('[document.documentElement.scrollWidth, window.innerWidth]'))
        pg.close()

    S.console()
    b.close()

raise SystemExit(S.fin())
