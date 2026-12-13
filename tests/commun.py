"""Outils communs aux suites de tests de la cartographie SCP (site statique scp/).

Configuration (variables d'environnement) :
- SCP_BASE      URL du site testé (obligatoire), ex. http://127.0.0.1:8000/ ou https://service-recherche.unil.ch/scp/ ;
- SCP_JSON      chemin du cartographie.json servi par ce site (sinon : téléchargé depuis SCP_BASE + data/) ;
- SCP_EXCL      chemin du exclusions.json (sinon : à côté de SCP_JSON, sinon téléchargé) ;
- SCP_ROSTER    liste des chercheur·es (cs_chercheurs.json) ; défaut : scp-harvest/cs_chercheurs.json du dépôt ;
- SCP_CAPTURES  dossier où écrire des captures d'écran (facultatif).

Chaque contrôle s'affiche sur une ligne « OK | … », « KO | … » ou « SAUT | … » (contrôle sans objet, raison donnée),
puis « BILAN <suite> : n OK, n KO, n SAUT ». Code de sortie : 0 sans KO, 1 avec au moins un KO, 2 si la configuration
empêche de tester (site injoignable, données illisibles).

Les tests ne font que lire le site : ils chargent les pages, et les variantes de données (anciens builds, données
modifiées) sont servies au navigateur par interception (page.route), jamais écrites sur un serveur."""
import contextlib
import json
import os
import pathlib
import re
import sys
import traceback
import unicodedata
import urllib.parse
import urllib.request

ICI = pathlib.Path(__file__).resolve().parent
DEPOT = ICI.parent
FIXTURES = ICI / 'fixtures'


def erreur_config(msg):
    print('ERREUR DE CONFIGURATION :', msg)
    sys.exit(2)


def _base():
    b = os.environ.get('SCP_BASE', '').strip()
    if not b:
        erreur_config("SCP_BASE n'est pas défini (ex. SCP_BASE=http://127.0.0.1:8000/) ; "
                      "tests/lancer_tests.sh le règle tout seul.")
    if re.search(r'/[^/]+\.html?$', b):          # « …/index.html » → dossier du site
        b = b.rsplit('/', 1)[0]
    return b if b.endswith('/') else b + '/'


BASE = _base()


def _lire(env, nom):
    p = os.environ.get(env, '').strip()
    if p:
        return pathlib.Path(p).read_bytes()
    if env == 'SCP_EXCL' and os.environ.get('SCP_JSON', '').strip():
        q = pathlib.Path(os.environ['SCP_JSON']).with_name('exclusions.json')
        if q.exists():
            return q.read_bytes()
    req = urllib.request.Request(BASE + 'data/' + nom, headers={'User-Agent': 'scp-tests'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


try:
    DONNEES_BRUTES = _lire('SCP_JSON', 'cartographie.json')
    DONNEES = json.loads(DONNEES_BRUTES)
    EXCL_BRUTES = _lire('SCP_EXCL', 'exclusions.json')
    EXCL = json.loads(EXCL_BRUTES)
except Exception as exc:                                       # noqa: BLE001
    erreur_config(f'données illisibles ({exc.__class__.__name__} : {exc})')

M = DONNEES.get('meta') or {}
ENTITES = DONNEES.get('entities') or []
E = {e['id']: e for e in ENTITES}
EXCL_PAR_ID = {r['id']: r for r in EXCL.get('exclusions') or []}


def fixture(nom):
    return (FIXTURES / nom).read_bytes()


def roster():
    """Liste des chercheur·es utilisée par le build (None si introuvable)."""
    p = os.environ.get('SCP_ROSTER', '').strip() or str(DEPOT / 'scp-harvest' / 'cs_chercheurs.json')
    try:
        return json.loads(pathlib.Path(p).read_text('utf-8'))
    except Exception:                                          # noqa: BLE001
        return None


# ---------------------------------------------------------------------------------------------------------------------
# texte
def norm(s):
    """minuscules, sans accents (comme norm() du front)."""
    return ''.join(c for c in unicodedata.normalize('NFD', (s or '').lower()) if unicodedata.category(c) != 'Mn')


def ws(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def mail_parts(href):
    u = urllib.parse.urlparse(href or '')
    qs = urllib.parse.parse_qs(u.query)
    return u.path, (qs.get('subject') or [''])[0], (qs.get('body') or [''])[0]


def q(s):
    return urllib.parse.quote(s)


def retrait_documente(i):
    """Catégorie du retrait si l'identifiant figure dans les retraits publiés (exclusions.json, meta.retraits,
    meta.redirections), sinon None."""
    if i in EXCL_PAR_ID:
        return EXCL_PAR_ID[i].get('categorie') or 'retrait'
    if i in (M.get('redirections') or {}):
        return 'doublons'
    if i in (M.get('retraits') or {}):
        return 'retrait'
    return None


# ---------------------------------------------------------------------------------------------------------------------
# bilan
class Bilan:
    def __init__(self, nom):
        self.nom = nom
        self.res = []                     # (état, nom, info)
        self.erreurs = []                 # erreurs / avertissements de console (tag, type, texte)
        self._ent = None
        print(f'### {nom} — site : {BASE} — {len(ENTITES)} fiches, {len(EXCL.get("exclusions") or [])} retraits')

    def _ligne(self, etat, nom, info=''):
        self.res.append((etat, nom, info))
        info = str(info if info is not None else '').replace('\n', ' ')
        print(f'{etat:<4} | {nom}' + (f' | {info[:300]}' if info else ''), flush=True)

    def ok(self, nom, cond, info=''):
        self._ligne('OK' if cond else 'KO', nom, info)
        return bool(cond)

    def ko(self, nom, info=''):
        self._ligne('KO', nom, info)

    def saut(self, nom, raison):
        self._ligne('SAUT', nom, raison)

    @contextlib.contextmanager
    def section(self, titre):
        """Une exception dans une section devient un KO ; la suite continue avec la section suivante."""
        try:
            yield
        except Exception as exc:                               # noqa: BLE001
            tb = traceback.extract_tb(exc.__traceback__)
            ou = next((f'{pathlib.Path(f.filename).name}:{f.lineno}' for f in reversed(tb) if f.filename.startswith(str(ICI))), '')
            self.ko(f'{titre} : exception inattendue', f'{exc.__class__.__name__} ({ou}) : {str(exc).splitlines()[0] if str(exc) else ""}')

    def temoins(self, nom, ids):
        """Contrôle sur des fiches précises (« témoins ») : True si toutes sont publiées. Sinon le contrôle est SAUTÉ
        quand chaque fiche absente figure parmi les retraits publiés (retrait documenté), et KO si une fiche a disparu
        sans trace dans exclusions.json."""
        ids = [ids] if isinstance(ids, str) else list(ids)
        absents = [i for i in ids if i not in E]
        if not absents:
            return True
        doc = {i: retrait_documente(i) for i in absents}
        if all(doc.values()):
            self.saut(nom, 'fiche(s) témoin retirée(s) des données, retrait documenté : '
                      + ', '.join(f'{i} ({c})' for i, c in doc.items()))
        else:
            self.ko(nom, 'fiche(s) témoin absente(s) des données SANS trace dans les retraits publiés : '
                    + ', '.join(i for i, c in doc.items() if not c))
        return False

    def si(self, nom, ids, test, info=''):
        """ok(nom, test()) si les fiches témoins sont publiées (voir temoins)."""
        if self.temoins(nom, ids):
            try:
                r = test()
            except Exception as exc:                           # noqa: BLE001
                return self.ko(nom, f'exception : {exc.__class__.__name__} : {exc}')
            if isinstance(r, tuple):
                return self.ok(nom, r[0], r[1])
            return self.ok(nom, r, info() if callable(info) else info)
        return None

    def console(self, nom='aucune erreur / aucun avertissement de console'):
        self.ok(nom, not self.erreurs, self.erreurs[:5])

    def fin(self):
        if RESEAU:
            print(f'NOTE réseau : {len(RESEAU)} incident(s) passager(s) côté poste de test (non comptés comme erreurs du site) : {RESEAU[:3]}', flush=True)
        n = {k: sum(1 for r in self.res if r[0] == k) for k in ('OK', 'KO', 'SAUT')}
        print(f'\nBILAN {self.nom} : {n["OK"]} OK, {n["KO"]} KO, {n["SAUT"]} SAUT (sur {len(self.res)} contrôles)', flush=True)
        return 1 if n['KO'] or not self.res else 0


# ---------------------------------------------------------------------------------------------------------------------
# navigateur
RESEAU = []   # incidents réseau passagers du poste de test (net::ERR_…, chargement relancé), signalés à part


def ecouter(pg, S, tag='réel', ignorer=None):
    """Range les erreurs et avertissements de console (et les exceptions de page) dans S.erreurs. Les échecs réseau du
    poste de test (« Failed to load resource: net::ERR_… », sans réponse du serveur) sont notés à part dans RESEAU :
    s'ils empêchent un contrôle, c'est ce contrôle qui échoue."""
    def con(m):
        if m.type not in ('error', 'warning'):
            return
        if ignorer and ignorer(m):
            return
        if 'Failed to load resource: net::ERR_' in m.text:
            RESEAU.append((tag, m.text[:120]))
            return
        S.erreurs.append((tag, m.type, m.text[:200]))
    pg.on('console', con)
    pg.on('pageerror', lambda e: S.erreurs.append((tag, 'pageerror', str(e)[:200])))
    return pg


def servir(pg, corps=None, excl=None, index=None):
    """Variantes servies au navigateur par interception : données (corps), exclusions (octets ou 404), index."""
    if corps is not None:
        pg.route('**/data/cartographie.json', lambda r: r.fulfill(status=200, body=corps, headers={'content-type': 'application/json'}))
    if excl == 404:
        pg.route('**/data/exclusions.json', lambda r: r.fulfill(status=404, body=b'Not found'))
    elif excl is not None:
        pg.route('**/data/exclusions.json', lambda r: r.fulfill(status=200, body=excl, headers={'content-type': 'application/json'}))
    if index is not None:
        pg.route(lambda u: u.split('#')[0] == BASE or u.split('#')[0] == BASE + 'index.html',
                 lambda r: r.fulfill(status=200, body=index, content_type='text/html; charset=utf-8'))
    return pg


# Langue de l'interface pendant les suites : le français (elles vérifient les textes de l'instance d'origine), choisi
# comme le ferait une personne (navigateur réglé en français, choix FR mémorisé). SCP_LANGUE=de|en pour les relancer dans
# une autre langue. Toutes les pages ouvertes par les suites passent par Browser.new_page / new_context : réglage ici.
LANGUE = os.environ.get('SCP_LANGUE', 'fr')
try:
    from playwright.sync_api import Browser as _Browser, BrowserContext as _Ctx
    _LOCALE = {'fr': 'fr-CH', 'de': 'de-CH', 'en': 'en-GB'}.get(LANGUE, 'fr-CH')
    _INIT = "try{localStorage.setItem('scp-lang', %r)}catch(e){}" % LANGUE
    _np, _nc, _cnp = _Browser.new_page, _Browser.new_context, _Ctx.new_page

    def _new_page(self, *a, **k):
        k.setdefault('locale', _LOCALE)
        pg = _np(self, *a, **k)
        pg.add_init_script(_INIT)
        return pg

    def _new_context(self, *a, **k):
        k.setdefault('locale', _LOCALE)
        ctx = _nc(self, *a, **k)
        ctx.add_init_script(_INIT)
        return ctx
    _Browser.new_page, _Browser.new_context = _new_page, _new_context
except ImportError:                       # suites hors navigateur
    pass


def nouvelle_page(b, S, corps=None, excl=None, index=None, largeur=1360, hauteur=1000, tag='réel', ignorer=None, telechargements=False):
    pg = b.new_page(viewport={'width': largeur, 'height': hauteur}, accept_downloads=telechargements)
    ecouter(pg, S, tag, ignorer)
    return servir(pg, corps, excl, index)


PRET = '!document.querySelector("#loading") && typeof ENTS!=="undefined" && ENTS.length>0'


def charger(pg, h='', attente=250, condition=PRET):
    """Ouvre le site (avec le fragment #h) et attend que les fiches soient chargées. Un échec de chargement est relancé
    une fois (incident réseau passager, noté dans RESEAU) ; un second échec lève l'exception."""
    for essai in (1, 2):
        pg.goto('about:blank')
        try:
            pg.goto(BASE + ('#' + h if h else ''))
            pg.wait_for_function(condition)
            break
        except Exception as exc:                               # noqa: BLE001
            if essai == 2:
                raise
            RESEAU.append(('chargement relancé', f'#{h} : {exc.__class__.__name__}'))
    pg.wait_for_timeout(attente)


def cartes(pg):
    return pg.evaluate('[...document.querySelectorAll("#grid .card")].map(c=>c.dataset.id)')


def compte(pg):
    return int(pg.inner_text('#count').split('/')[0].strip())


def variante(mut, src=None):
    """Copie des données servies (ou de src), modifiée par mut(d), en octets JSON."""
    d = json.loads(DONNEES_BRUTES if src is None else src)
    mut(d)
    return json.dumps(d, ensure_ascii=False).encode()


def capture(pg, nom, **kw):
    dossier = os.environ.get('SCP_CAPTURES', '').strip()
    if dossier:
        pathlib.Path(dossier).mkdir(parents=True, exist_ok=True)
        pg.wait_for_timeout(350)
        pg.screenshot(path=str(pathlib.Path(dossier) / f'{nom}.png'), **kw)


def verifier_donnees_servies(S, pg):
    """Les attentes sont calculées sur SCP_JSON : il doit s'agir des données que sert le site."""
    ids = pg.evaluate('ENTS.map(e=>String(e.id)).sort().join("|")')
    S.ok('données servies = données de référence (SCP_JSON)', ids == '|'.join(sorted(str(i) for i in E)),
         f'{pg.evaluate("ENTS.length")} fiches servies / {len(E)} dans SCP_JSON')


def version_servie(pg):
    """(APP_VERSION, versions ?v= de app.js et de style.css dans l'index servi)."""
    html = pg.evaluate('document.documentElement.outerHTML')
    va = re.search(r'app\.js\?v=([0-9A-Za-z-]+)', html)
    vs = re.search(r'style\.css\?v=([0-9A-Za-z-]+)', html)
    return pg.evaluate('APP_VERSION'), va and va.group(1), vs and vs.group(1)
