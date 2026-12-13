#!/usr/bin/env python3
"""Tests hors ligne du pipeline : garde-fou de périmètre, intégration quotidienne, alertes, publication, build.

Sans réseau ni navigateur : bibliothèque standard seulement. Le dépôt n'est pas modifié : tout se passe dans une
copie de scp-harvest/ (dossier temporaire, effacé à la fin ; SCP_GARDER=1 la garde).

    python3 tests/test_pipeline.py            # une trentaine de secondes

Ce que la suite établit — chaque contrôle échoue si la propriété est perdue :
  A. les auto-tests du critère de pertinence et du garde-fou de périmètre passent ;
  B. garde-fou dans la moisson : une publication `fort` sans rattachement attesté devient `limite` ; avec une preuve
     (dépôt institutionnel, affiliation relevée, OpenAlex) elle reste `fort` ; un média à DOI (futur « publication »
     du build) est traité comme une publication, les autres médias et les projets ne sont pas touchés ;
     une publication du dépôt est attestée même signée ailleurs (un lien avec l'institution), et sa preuve garde
     la marque « external » ; quand OpenAlex ou le dépôt ne répondent pas, que le quota manque ou qu'une réponse
     est imprévue, ils n'attestent rien et le nombre de requêtes reste borné ; un « DOI » mal formé ne fait pas perdre les résumés de son lot ; un site muet n'est
     sollicité que trois fois ; la moisson complète appelle bien le garde-fou ; une lane ou une sous-source en échec
     (exception, requête restée sans réponse, résultat vide après un résultat) garde sa récolte précédente et fait
     échouer le passage hebdomadaire ;
  C. intégration : seules les publications `fort` ET attestées entrent dans le corpus (seconde barrière), sans
     doublon, avec leur preuve ; le bilan du jour est écrit ; un second passage n'ajoute rien ;
  D. alertes : publication massive et dérive d'une source déclenchent une ALERTE, pas en deçà des seuils ;
  E. publication : build invalide, chute de plus de 30 %, type de fiches vidé, liste des retraits absente ou
     d'un autre build → refus, page servie intacte ; rien d'autre que les deux fichiers publiés n'arrive dans le
     dossier servi ;
  F. build : déterministe (deux builds identiques octet pour octet), arrêté par une source vidée sans toucher à
     la sortie précédente ; une instance neuve (sources vides, rien de publié) se construit sans réglage ;
  G. revue du déjà-publié : jamais de retrait proposé contre une preuve enregistrée, une notice du dépôt, un
     homonyme possible, une liste d'auteur·es incomplète ou une recherche non aboutie (réponse en partie illisible,
     résultat tronqué) — essai de dégradation : aucune des réponses dégradées ne mène à un retrait ; ce qui est au
     dépôt mais signé ailleurs est signalé ;
  H. scripts du cron (avec un substitut de python3) : une étape en échec donne une ALERTE dans alertes.log et un
     code de sortie 1 ; le passage hebdomadaire poursuit ses autres étapes ; un verrou tenu, ou le verrou de
     déploiement posé, annule le passage ;
  I. passe de jugement (appliquer_jugements.py) : un retrait du déjà-publié (ECARTER) s'écrit dans les corrections
     tracées, jamais dans les sources, et vise toutes les cartes de l'adresse ; GARDER et LIMITE restent dans la source ;
     un niveau inconnu fait refuser le fichier entier ;
  J. données et code : rien n'est écrit dans le code ; installation neuve ; archives quotidiennes et leur rétention.
Le déploiement a sa suite : test_deploy.py.
Le garde-fou et la revue (B, G) sont testés avec un dépôt institutionnel FICTIF, réglé dans la copie (`depot_fictif`).

Variables facultatives : SCP_PYTHON_BUILD (interpréteur des scripts lancés ; défaut : celui qui lance la suite),
SCP_GARDER=1.
Sortie : une ligne « OK | … » ou « KO | … » par contrôle, puis « BILAN … ». Code 0 sans KO, 1 sinon, 2 si la
copie n'a pas pu être faite.
"""
import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import instances

ICI = pathlib.Path(__file__).resolve().parent
DEPOT = ICI.parent
PYB = os.environ.get("SCP_PYTHON_BUILD") or sys.executable
N = {"OK": 0, "KO": 0}


def controle(nom, ok, detail=""):
    """Une ligne par contrôle ; le détail (valeur obtenue, fin de la sortie du script) tient sur la même ligne."""
    etat = "OK" if ok else "KO"
    N[etat] += 1
    detail = " ".join(str(detail).split())
    print(f"{etat:<4} | {nom}" + (f" | {detail[-260:]}" if detail else ""), flush=True)
    return ok


def lancer(dossier, *args, env=None):
    """Lance un script du pipeline dans la copie → (code de sortie, sortie standard et d'erreur)."""
    e = {k: v for k, v in os.environ.items() if not k.startswith("SCP_")}
    e.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "SCP_CONTEXT": os.environ["SCP_CONTEXT"],
              "SCP_INSTANCE": os.environ["SCP_INSTANCE"]}, **(env or {}))
    r = subprocess.run([PYB, *args], cwd=dossier, env=e, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=600)
    return r.returncode, r.stdout + r.stderr


def lire(p):
    return json.loads(pathlib.Path(p).read_text("utf-8"))


def ecrire(p, objet):
    p = pathlib.Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(objet if isinstance(objet, str) else json.dumps(objet, ensure_ascii=False, indent=1), "utf-8")


# ----------------------------------------------------------------------------------------------- copie de travail
try:
    TMP = pathlib.Path(tempfile.mkdtemp(prefix="scp-pipeline."))
    H = TMP / "scp-harvest"
    shutil.copytree(DEPOT / "scp-harvest", H, ignore=shutil.ignore_patterns(
        "logs", "backups", "web", "__pycache__", "*.tmp", "echantillon_aveugle", "eval_set*.json",
        "cs_allsources_bruts.json", "cs_allsources_candidats.json", "cs_roster_candidats.json",
        "contact.txt", "snf_grants.json", "cordis_projects.json"))
    shutil.copytree(DEPOT / "defaults", TMP / "defaults")
    instances.use(TMP / "context")
    D = TMP / "data" / "pilot"                                  # les données : hors du code
    sys.path.remove(str(DEPOT / "scp-harvest"))                 # le code testé est celui de la copie
    for _m in [m for m in sys.modules if m.split(".")[0] == "instance"]:
        del sys.modules[_m]
except Exception as exc:                                        # noqa: BLE001
    print(f"ERREUR DE CONFIGURATION : copie de scp-harvest/ impossible ({exc.__class__.__name__} : {exc})")
    sys.exit(2)
print(f"copie de travail : {H} — scripts lancés avec {PYB}", flush=True)


def depot_fictif():
    """Règle un dépôt institutionnel fictif de type DSpace dans l'instance.toml de l'institution d'essai ([repository]) :
    l'instance UZH n'en a pas encore, mais la mécanique des preuves n° 2 et 4 doit rester testée."""
    f = pathlib.Path(os.environ["SCP_CONTEXT"]) / os.environ.get("SCP_INSTANCE", "pilot") / "instance.toml"
    with open(f, "a", encoding="utf-8") as out:
        out.write('''
[repository]
api = "https://depot.exemple/api/discover/search/objects"
configuration = "publication"
record_url = "https://depot.exemple/handle/"
lanes = ["iris", "iris_fulltext"]
source = "IRIS"
institution_field = "depot.organization.institution"
''')


depot_fictif()
code, sortie = lancer(H, "-m", "instance", "init")
if code:
    print(f"ERREUR DE CONFIGURATION : {sortie}")
    sys.exit(2)
CODE_INITIAL = {p.relative_to(H).as_posix(): p.read_bytes() for p in H.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
# Données d'essai : les sources du dépôt sont celles de l'instance (vides au départ, puis ce que la veille intègre) ;
# les parties C, F et I partent d'un petit jeu UZH fixe (tests/fixtures/uzh/), indépendant des données en service.
FIXTURES = ICI / "fixtures" / "uzh"
for _f in FIXTURES.glob("*.json"):
    shutil.copyfile(_f, D / _f.name)


# ------------------------------------------------------------------------------------------------- A. auto-tests
def partie_a():
    for script in ("test_relevance.py", "test_perimeter.py", "test_generic.py"):
        code, sortie = lancer(ICI, script)
        controle(f"A {script}", code == 0, sortie.strip().splitlines()[-1] if sortie.strip() else "")


# ------------------------------------------------------------------------- B. garde-fou de périmètre dans la moisson
# Instance UZH : l'UZH est l'institution du périmètre ; l'Université de Berne sert d'institution extérieure.
BERNE = {"authorships": [{"institutions": [{"ror": "https://ror.org/02k7v4d05", "display_name": "University of Bern"}],
                          "raw_affiliation_strings": ["Department of Geography, University of Bern"]}]}
UZH = {"authorships": [{"institutions": [{"ror": "https://ror.org/02crff812", "display_name": "University of Zurich"}]}]}
CONNUS_OPENALEX = {"10.1/uzh": UZH, "10.1/berne": BERNE, "10.1/jeu-berne": BERNE}


class FauxReseau:
    """Remplace harvest.common.http_get_json : OpenAlex connaît trois DOI, le dépôt institutionnel une notice."""

    def __init__(self, openalex=True, depot=True):
        self.openalex, self.depot = openalex, depot
        self.appels_openalex = self.appels_depot = 0

    def __call__(self, url, params=None, **kw):
        if "api.openalex.org/works" in url:
            self.appels_openalex += 1
            if not self.openalex:
                return None
            lot = params["filter"][4:].split("|")
            return {"results": [dict(CONNUS_OPENALEX[d], doi="https://doi.org/" + d) for d in lot if d in CONNUS_OPENALEX]}
        self.appels_depot += 1
        if not self.depot:
            return None
        objets = []
        if 'dc.identifier.doi:"10.1/dans-le-depot"' in params.get("query", ""):
            objets = [{"_embedded": {"indexableObject": {"handle": "iris/1", "metadata": {
                "dc.identifier.doi": [{"value": "10.1/dans-le-depot"}], "dc.title": [{"value": "Notice du dépôt"}]}}}}]
        return {"_embedded": {"searchResult": {"_embedded": {"objects": objets}}}}


def candidats_moisson():
    fort = {"scp_verdict": "fort", "scp_evidence": "strong", "scp_motif": "terme cœur : citizen science"}
    return {it["cle"]: it for it in [
        dict(fort, cle="uzh", type="publication", doi="10.1/uzh", source="OpenAIRE", harvest_lane="openaire"),
        dict(fort, cle="berne", type="publication", doi="https://doi.org/10.1/BERNE", source="OpenAIRE",
             harvest_lane="openaire", institutions=["UZH"]),
        dict(fort, cle="sans_doi", type="publication", title="Titre court", source="OpenAIRE", harvest_lane="openaire"),
        # dans le dépôt institutionnel, signée à Zurich : le dépôt atteste un lien avec l'institution
        dict(fort, cle="depot_ailleurs", type="publication", doi="10.1/berne", source="IRIS", harvest_lane="iris"),
        # dans le dépôt, affiliations inconnues d'OpenAlex : la notice fait foi
        dict(fort, cle="depot_inconnu", type="publication", doi="10.1/depot-inconnu", source="IRIS", harvest_lane="iris"),
        # dans le dépôt, sans DOI ; ses « affiliations » sont des unités d'IRIS, pas une affiliation déclarée
        dict(fort, cle="depot_sans_doi", type="publication", source="IRIS (plein-texte)", harvest_lane="iris_fulltext",
             affiliation="Klinik für Innere Medizin; Institut für Epidemiologie (EBPI)"),
        # dans le dépôt, notice marquée « external » (travail signé ailleurs, versé après coup) : attestée, marque gardée
        dict(fort, cle="depot_externe", type="publication", source="IRIS", harvest_lane="iris", depot_externe=True),
        dict(fort, cle="affiliation", type="publication", doi="10.1/inconnu-d-openalex", source="Europe PMC",
             harvest_lane="europepmc", affiliation="Department of Geography, University of Zurich, Switzerland"),
        dict(fort, cle="notice_depot", type="preprint", doi="10.1/dans-le-depot", source="OpenAIRE", harvest_lane="openaire"),
        dict(fort, cle="jeu", type="dataset", doi="10.1/jeu-berne", source="Zenodo", harvest_lane="zenodo"),
        dict(fort, cle="media", type="news", url="https://exemple.org/article", source="RSS", harvest_lane="rss"),
        dict(fort, cle="projet", type="project", source="CORDIS", harvest_lane="cordis"),
        dict(cle="deja_limite", type="publication", doi="10.1/berne", source="OpenAIRE", harvest_lane="openaire",
             scp_verdict="limite", scp_evidence="medium2", scp_motif="terme de contexte"),
    ]}


PUBLICATIONS = ("uzh", "berne", "sans_doi", "depot_ailleurs", "depot_inconnu", "depot_sans_doi", "depot_externe",
                "affiliation", "notice_depot", "jeu", "deja_limite")


def en_silence(fonction, *args):
    """Appelle une fonction de la moisson en taisant son compte rendu."""
    with open(os.devnull, "w", encoding="utf-8") as nul:
        ancien, sys.stdout = sys.stdout, nul
        ancien_err, sys.stderr = sys.stderr, nul
        try:
            return fonction(*args)
        finally:
            sys.stdout, sys.stderr = ancien, ancien_err


def partie_b():
    sys.path.insert(0, str(H))
    try:
        import harvest_allsources_cs as moisson
        from harvest import common
    except Exception as exc:                                    # noqa: BLE001
        controle("B import du moissonneur depuis la copie", False, f"{exc.__class__.__name__} : {exc}")
        return
    controle("B le moissonneur vient de la copie, pas du dépôt", pathlib.Path(moisson.__file__).resolve().parent == H.resolve())
    vrais_http = (common.http_get, common.http_get_json)           # les parties suivantes les remplacent par des faux

    def passer(reseau, credits):
        its = candidats_moisson()
        common.http_get_json = reseau
        moisson._oa_credits = lambda: credits
        return its, en_silence(moisson.garde_fou_perimetre, list(its.values()))

    def verdicts(its):
        return {k: v.get("scp_verdict") for k, v in its.items()}

    # B1 — cas nominal : OpenAlex et le dépôt répondent
    reseau = FauxReseau()
    its, stats = passer(reseau, 900)
    attendu = {"uzh": "fort", "berne": "limite", "sans_doi": "limite", "depot_ailleurs": "fort", "depot_inconnu": "fort",
               "depot_sans_doi": "fort", "depot_externe": "fort", "affiliation": "fort", "notice_depot": "fort", "jeu": "limite",
               "media": "fort", "projet": "fort", "deja_limite": "limite"}
    controle("B1 verdicts après le garde-fou", verdicts(its) == attendu, verdicts(its))
    controle("B1 la publication rétrogradée garde la trace de son verdict et le motif nomme l'institution",
             its["berne"].get("scp_verdict_avant_perimetre") == "fort" and its["berne"].get("scp_evidence") == "medium2"
             and "University of Bern" in its["berne"]["scp_motif"], its["berne"].get("scp_motif"))
    controle("B1 sans DOI : motif « non vérifiable (pas de DOI) »", "pas de DOI" in its["sans_doi"]["scp_motif"],
             its["sans_doi"]["scp_motif"])
    controle("B1 dépôt institutionnel : attestée même signée ailleurs (un lien avec l'institution), sans requête de plus",
             its["depot_ailleurs"]["scp_perimetre"] == {"statut": "atteste", "preuve": "notice du dépôt institutionnel"},
             its["depot_ailleurs"]["scp_perimetre"])
    controle("B1 notice du dépôt marquée « external » : attestée, et la preuve garde la marque",
             its["depot_externe"]["scp_perimetre"].get("statut") == "atteste"
             and "external" in its["depot_externe"]["scp_perimetre"].get("preuve", ""), its["depot_externe"]["scp_perimetre"])
    controle("B1 preuves : affiliation relevée, OpenAlex, dépôt, notice retrouvée dans le dépôt",
             [its[k]["scp_perimetre"].get("statut") for k in ("affiliation", "uzh", "depot_inconnu", "depot_sans_doi", "notice_depot")]
             == ["atteste"] * 5 and "notice du dépôt trouvée" in its["notice_depot"]["scp_perimetre"]["preuve"]
             and its["depot_sans_doi"]["scp_perimetre"]["preuve"].startswith("notice du dépôt")
             and its["affiliation"]["scp_perimetre"]["preuve"].startswith("affiliation relevée"),
             {k: its[k]["scp_perimetre"] for k in ("affiliation", "uzh", "depot_inconnu", "depot_sans_doi", "notice_depot")})
    controle("B1 média et projet : jamais examinés", "scp_perimetre" not in its["media"] and "scp_perimetre" not in its["projet"])
    controle("B1 une publication déjà `limite` n'est pas marquée comme rétrogradée",
             "scp_verdict_avant_perimetre" not in its["deja_limite"])
    controle("B1 décompte publié : 3 rétrogradées, par source", stats.get("retrogrades") == 3
             and stats.get("retrogrades_par_lane") == {"openaire": 2, "zenodo": 1}
             and stats.get("rattrapees_par_iris") == 1, stats)
    controle("B1 décompte : une publication, un statut (la somme des statuts = le nombre de publications)",
             sum(stats.get(k, 0) for k in ("atteste", "non_confirme", "inconnu")) == len(PUBLICATIONS)
             and (stats.get("atteste"), stats.get("non_confirme"), stats.get("inconnu")) == (7, 3, 1), stats)
    controle("B1 une requête OpenAlex pour le lot ; une recherche au dépôt par publication `fort` restée sans preuve",
             (reseau.appels_openalex, reseau.appels_depot) == (1, 3), (reseau.appels_openalex, reseau.appels_depot))

    # B2 — OpenAlex et le dépôt en panne : seules comptent les preuves en main, et on n'insiste pas
    reseau = FauxReseau(openalex=False, depot=False)
    its, stats = passer(reseau, 900)
    attendu = {"uzh": "limite", "berne": "limite", "sans_doi": "limite", "depot_ailleurs": "fort", "depot_inconnu": "fort",
               "depot_sans_doi": "fort", "depot_externe": "fort", "affiliation": "fort", "notice_depot": "limite", "jeu": "limite",
               "media": "fort", "projet": "fort", "deja_limite": "limite"}
    controle("B2 panne : seules comptent l'affiliation relevée et le dépôt institutionnel (échec fermé)", verdicts(its) == attendu,
             verdicts(its))
    controle("B2 panne : motif « OpenAlex n'a pas répondu », et « le dépôt institutionnel n'a pas répondu »",
             "OpenAlex n'a pas répondu" in its["uzh"]["scp_motif"] and "dépôt institutionnel n'a pas répondu" in its["uzh"]["scp_motif"],
             its["uzh"]["scp_motif"])
    controle("B2 panne : requêtes bornées (3 à OpenAlex ; 2 recherches au dépôt, puis on n'insiste pas)",
             (reseau.appels_openalex, reseau.appels_depot) == (3, 2), (reseau.appels_openalex, reseau.appels_depot))
    controle("B2 panne : ce qui n'a pas été cherché au dépôt le dit", "non cherchée" in its["jeu"]["scp_motif"], its["jeu"]["scp_motif"])

    # B3 — quota OpenAlex insuffisant : aucune requête à OpenAlex ; le dépôt, lui, est consulté
    reseau = FauxReseau()
    its, stats = passer(reseau, 2)
    controle("B3 quota insuffisant : aucune requête à OpenAlex", reseau.appels_openalex == 0, reseau.appels_openalex)
    controle("B3 quota insuffisant : sans OpenAlex, seuls l'affiliation relevée et le dépôt (source ou notice retrouvée) attestent",
             [its[k]["scp_verdict"] for k in ("uzh", "berne", "depot_inconnu", "notice_depot", "depot_sans_doi", "affiliation")]
             == ["limite", "limite", "fort", "fort", "fort", "fort"], verdicts(its))

    # B4 — quota inconnu (OpenAlex ne dit pas son compte) : on vérifie quand même
    reseau = FauxReseau()
    its, stats = passer(reseau, None)
    controle("B4 quota inconnu : la vérification a lieu", reseau.appels_openalex == 1 and its["uzh"]["scp_verdict"] == "fort"
             and its["berne"]["scp_verdict"] == "limite", (reseau.appels_openalex, verdicts(its)))

    # B5 — aucune publication parmi les candidats : rien à faire, rien ne casse
    common.http_get_json = FauxReseau()
    seuls = [candidats_moisson()["media"], candidats_moisson()["projet"]]
    stats = en_silence(moisson.garde_fou_perimetre, seuls)
    controle("B5 sans publication candidate : décompte vide", stats == {"retrogrades": 0, "retrogrades_par_lane": {}}, stats)

    # B6 — résumés : un « DOI » inexploitable ne doit pas faire refuser le lot où il se trouve
    lots = []

    def openalex_strict(url, params=None, **kw):
        lot = params["filter"][4:].split("|")
        lots.append(lot)
        if any(" " in d or "," in d for d in lot):
            return None                                         # OpenAlex répond 400 à tout le lot
        return {"results": [{"doi": "https://doi.org/" + d, "abstract_inverted_index": {"résumé": [0], "rapatrié": [1]}}
                            for d in lot]}

    common.http_get_json = openalex_strict
    moisson._oa_ready = lambda lane: True
    sans_resume = [{"doi": "10.1/bon", "title": "a"}, {"doi": "10.5194/gh-70-331-2015, 2015", "title": "b"},
                   {"doi": "2026-03-17 09:58:14", "title": "c"}]
    n = en_silence(moisson.enrichir_resumes, sans_resume)
    controle("B6 résumés : le DOI valide reçoit son résumé malgré deux « DOI » inexploitables dans la moisson",
             n == 1 and sans_resume[0].get("abstract") == "résumé rapatrié" and lots == [["10.1/bon"]], (n, lots))

    # B7 — réponse d'API imprévue (ici : une exception) : le garde-fou reste fermé et la moisson continue
    def reseau_casse(url, params=None, **kw):
        raise ValueError("réponse imprévue")

    try:
        its, stats = passer(reseau_casse, 900)
        attendu = {k: ("fort" if k in ("depot_ailleurs", "depot_inconnu", "depot_sans_doi", "depot_externe", "affiliation", "media",
                                       "projet") else "limite") for k in candidats_moisson()}
        controle("B7 erreur imprévue pendant la vérification : pas d'arrêt, et seules les preuves en main comptent",
                 verdicts(its) == attendu, verdicts(its))
    except Exception as exc:                                    # noqa: BLE001
        controle("B7 erreur imprévue pendant la vérification : pas d'arrêt", False, f"{exc.__class__.__name__} : {exc}")

    # B12 — un média qui porte un DOI devient une fiche « publication » dans le build : il passe par le garde-fou
    fort_ = {"scp_verdict": "fort", "scp_evidence": "strong", "scp_motif": "terme cœur : citizen science"}
    video = dict(fort_, cle="video", type="video", doi="10.5281/zenodo.999", source="Zenodo", harvest_lane="zenodo",
                 title="Vidéo d'essai sur une recherche participative", url="https://zenodo.org/records/999",
                 affiliation="Zurich University of Applied Sciences (ZHAW)", institutions=["UZH"])
    nouvelle = dict(fort_, cle="nouvelle", type="news", url="https://exemple.org/nouvelle", source="RSS", harvest_lane="rss")
    common.http_get_json = FauxReseau()
    moisson._oa_credits = lambda: 900
    en_silence(moisson.garde_fou_perimetre, [video, nouvelle])
    controle("B12 média à DOI (vidéo Zenodo, affiliation ZHAW) : soumis au garde-fou, non attesté → `limite` ; "
             "média sans DOI : pas touché", (video.get("scp_verdict"), nouvelle.get("scp_verdict"),
                                              (video.get("scp_perimetre") or {}).get("statut")) == ("limite", "fort", "inconnu"),
             (video.get("scp_verdict"), nouvelle.get("scp_verdict"), video.get("scp_perimetre")))

    controle("B12 « Zurich University of Applied Sciences » (ZHAW) et l'ETH ne sont pas l'UZH ; « University of Zurich » "
             "et « University Hospital Zurich » restent reconnues",
             (common.detect_institutions("Zurich University of Applied Sciences"), common.detect_institutions("ETH Zürich"),
              common.detect_institutions("University of Zurich"),
              "USZ" in common.detect_institutions("University Hospital Zurich")) == ([], [], ["UZH"], True))

    # B8 — pages : un site qui ne répond plus n'est sollicité que trois fois par passage
    demandes = []

    def page(url, **kw):
        demandes.append(url)
        return None if "muet.exemple.org" in url else "<html><body>" + "texte de la page " * 40 + "</body></html>"

    common.http_get = page
    a_lire = ([{"url": f"https://muet.exemple.org/p{i}", "title": "t", "snippet": ""} for i in range(10)]
              + [{"url": f"https://vif.exemple.org/p{i}", "title": "t", "snippet": ""} for i in range(4)])
    n = en_silence(moisson.enrichir_pages, a_lire)
    controle("B8 pages : trois essais sur le site muet, puis il est laissé ; les autres sites sont lus",
             (n, sum(1 for u in demandes if "muet" in u), sum(1 for u in demandes if "vif" in u)) == (4, 3, 4),
             (n, len(demandes)))

    # B9 — la moisson appelle bien le garde-fou : une publication `fort` venue d'une source qui dérive ressort `limite`
    article = {"id": "essai-1", "type": "publication", "source": "OpenAIRE", "source_type": "api", "institutions": ["UZH"],
               "title": "A citizen science project to monitor urban biodiversity with volunteers zzqx",
               "url": "https://doi.org/10.1/berne", "doi": "10.1/berne", "year": 2026, "date": "2026-05-01", "authors": ["A. Essai"],
               "keywords": ["citizen science"], "lang": "en", "score": 1,
               "snippet": ("This citizen science project invited volunteers and local residents to co-design the protocol, collect "
                           "observations and interpret the results together with researchers. Participatory research methods "
                           "and community-based participatory research principles guided every step of the citizen science study, "
                           "from the research questions to the dissemination of findings with the participants themselves.")}
    ecrire(D / "cs_allsources_bruts.json", {"date": "2031-01-02", "counts": {"openaire": 1}, "items": {"openaire": [article]}})
    common.http_get_json = FauxReseau()
    common.http_get = lambda url, **kw: None
    moisson._oa_credits = lambda: 900
    ancien_argv, sys.argv = sys.argv, ["harvest_allsources_cs.py", "--merge", "--only", "aucune_lane"]
    try:
        en_silence(moisson.main)
        file = lire(D / "cs_allsources_candidats.json")
        trouve = [it for it in file["candidats"].get("corpus", []) if it.get("doi") == "10.1/berne"]
        controle("B9 moisson complète : la publication signée à Zurich est dans la file, rétrogradée par le garde-fou",
                 len(trouve) == 1 and trouve[0].get("scp_verdict") == "limite" and trouve[0].get("scp_verdict_avant_perimetre") == "fort"
                 and (file["stats"].get("perimetre") or {}).get("retrogrades") == 1,
                 [(it.get("scp_verdict"), it.get("scp_verdict_avant_perimetre")) for it in trouve] + [file["stats"].get("perimetre")])
        etat_iris = lire(D / "logs" / "iris_dernieres_recherches.json") if (D / "logs" / "iris_dernieres_recherches.json").exists() else {}
        controle("B9 la moisson garde la date de la recherche de notice de chaque publication (ordre du passage suivant)",
                 etat_iris.get("10.1/berne") == datetime.date.today().isoformat(), etat_iris)
    except BaseException as exc:                                # noqa: BLE001 — SystemExit compris
        controle("B9 moisson complète (hors ligne)", False, f"{exc.__class__.__name__} : {exc}")
    finally:
        sys.argv = ancien_argv
        for f in ("cs_allsources_bruts.json", "cs_allsources_candidats.json"):
            if (D / f).exists():
                (D / f).unlink()

    # B10 — passage hebdomadaire (--merge --only) : une lane qui lève une exception garde sa récolte précédente, et le
    # programme rend un code non nul (run_snapshots_vm.sh écrit alors son alerte)
    def lane_en_panne(*a, **k):
        raise RuntimeError("panne simulée de la lane")
    ancienne = dict(article, id="essai-hebdo", url="https://exemple.org/registre-1", doi=None, type="dataset")
    ecrire(D / "cs_allsources_bruts.json", {"date": "2031-01-01", "counts": {"registries": 1}, "items": {"registries": [ancienne]}})
    sources_avant = moisson.SOURCES
    moisson.SOURCES = [("registries", lane_en_panne, {})]
    ancien_argv, sys.argv = sys.argv, ["harvest_allsources_cs.py", "--merge", "--only", "registries"]
    code = None
    try:
        en_silence(moisson.main)
        code = 0
    except SystemExit as exc:
        code = exc.code
    except BaseException as exc:                                # noqa: BLE001
        code = f"{exc.__class__.__name__} : {exc}"
    finally:
        sys.argv, moisson.SOURCES = ancien_argv, sources_avant
    bruts_apres = lire(D / "cs_allsources_bruts.json")
    controle("B10 lane hebdomadaire en panne : récolte précédente gardée, code de sortie non nul (alerte du passage)",
             code == 3 and [x.get("id") for x in bruts_apres["items"].get("registries", [])] == ["essai-hebdo"],
             (code, bruts_apres.get("counts")))
    # B11 — la lane capte elle-même les erreurs de ses sous-sources et rend une liste VIDE : même traitement
    ecrire(D / "cs_allsources_bruts.json", {"date": "2031-01-01", "counts": {"registries": 1}, "items": {"registries": [ancienne]}})
    moisson.SOURCES = [("registries", lambda *a, **k: [], {})]
    ancien_argv, sys.argv = sys.argv, ["harvest_allsources_cs.py", "--merge", "--only", "registries"]
    code = None
    try:
        en_silence(moisson.main)
        code = 0
    except SystemExit as exc:
        code = exc.code
    except BaseException as exc:                                # noqa: BLE001
        code = f"{exc.__class__.__name__} : {exc}"
    finally:
        sys.argv, moisson.SOURCES = ancien_argv, sources_avant
    bruts_apres = lire(D / "cs_allsources_bruts.json")
    controle("B11 lane hebdomadaire qui ne rend plus rien (sous-sources en panne) : récolte précédente gardée, code 3",
             code == 3 and [x.get("id") for x in bruts_apres["items"].get("registries", [])] == ["essai-hebdo"],
             (code, bruts_apres.get("counts")))
    import harvest_registries_cs as registres
    lanes_avant = registres.LANES
    registres.LANES = {"a": lane_en_panne, "b": lane_en_panne}
    try:
        en_silence(moisson.run_registries, [], None)
        leve = False
    except RuntimeError:
        leve = True
    finally:
        registres.LANES = lanes_avant
    controle("B11 registries : toutes les sous-sources en panne → la lane est en échec (exception), pas une récolte vide",
             leve)

    # B13 — une requête restée sans réponse ne lève pas d'exception : elle doit pourtant compter comme un échec
    import urllib.error
    vrai_urlopen, vrai_sleep = common.urllib.request.urlopen, common.time.sleep

    def urlopen_essai(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "introuvable" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if "erreur-serveur" in url:
            raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
        raise urllib.error.URLError("réseau coupé (essai)")

    faux_http = (common.http_get, common.http_get_json)
    common.http_get, common.http_get_json = vrais_http            # le vrai code HTTP, sur un faux réseau
    common.urllib.request.urlopen, common.time.sleep = urlopen_essai, (lambda s: None)
    try:
        compte = []
        for url in ("https://exemple.invalid/introuvable", "https://exemple.invalid/erreur-serveur", "https://exemple.invalid/coupe"):
            avant = common.PANNES_HTTP
            en_silence(lambda: common.http_get_json(url, retries=1))
            compte.append(common.PANNES_HTTP - avant)
        controle("B13 compteur des pannes : un 404 est une réponse (0) ; un 503 et une coupure réseau sont des pannes (1)",
                 compte == [0, 1, 1], compte)

        def sous_source_ok():
            return [dict(ancienne, id="osf-neuf", url="https://exemple.org/osf-neuf", source="OSF")]

        def sous_source_muette():                 # sa requête reste sans réponse : http_get_json rend None, sans exception
            data = common.http_get_json("https://exemple.invalid/coupe", retries=1)
            return [] if data is None else [data]

        precedents = [dict(ancienne, id="osf-ancien", url="https://exemple.org/osf-ancien", source="OSF"),
                      dict(ancienne, id="envidat-ancien", url="https://exemple.org/envidat-ancien", source="EnviDat")]
        ecrire(D / "cs_allsources_bruts.json", {"date": "2031-01-01", "counts": {"registries": 2}, "items": {"registries": precedents}})
        lanes_avant, libelles_avant = registres.LANES, registres.LIBELLES
        registres.LANES = {"osf": sous_source_ok, "envidat": sous_source_muette}
        registres.LIBELLES = {"osf": ["OSF"], "envidat": ["EnviDat"]}
        moisson.SOURCES = [("registries", moisson.run_registries, {})]
        ancien_argv, sys.argv = sys.argv, ["harvest_allsources_cs.py", "--merge", "--only", "registries"]
        code = None
        try:
            en_silence(moisson.main)
            code = 0
        except SystemExit as exc:
            code = exc.code
        except BaseException as exc:                            # noqa: BLE001
            code = f"{exc.__class__.__name__} : {exc}"
        finally:
            sys.argv, moisson.SOURCES = ancien_argv, sources_avant
            registres.LANES, registres.LIBELLES = lanes_avant, libelles_avant
        ids = sorted(x.get("id") for x in lire(D / "cs_allsources_bruts.json")["items"].get("registries", []))
        controle("B13 registries : une sous-source dont la requête reste sans réponse est en échec ; ses items précédents "
                 "restent, ceux des autres sont remplacés, code 3", code == 3 and ids == ["envidat-ancien", "osf-neuf"],
                 (code, ids))
        # une sous-source sans réponse qui n'avait encore rien rapporté (sous-domaine qui ne répond jamais) : rien n'est
        # perdu, la lane n'est pas comptée en échec
        precedents = [dict(ancienne, id="osf-ancien", url="https://exemple.org/osf-ancien", source="OSF")]
        ecrire(D / "cs_allsources_bruts.json", {"date": "2031-01-01", "counts": {"registries": 1}, "items": {"registries": precedents}})
        registres.LANES = {"osf": sous_source_ok, "envidat": sous_source_muette}
        registres.LIBELLES = {"osf": ["OSF"], "envidat": ["EnviDat"]}
        moisson.SOURCES = [("registries", moisson.run_registries, {})]
        ancien_argv, sys.argv = sys.argv, ["harvest_allsources_cs.py", "--merge", "--only", "registries"]
        code = None
        try:
            en_silence(moisson.main)
            code = 0
        except SystemExit as exc:
            code = exc.code
        except BaseException as exc:                            # noqa: BLE001
            code = f"{exc.__class__.__name__} : {exc}"
        finally:
            sys.argv, moisson.SOURCES = ancien_argv, sources_avant
            registres.LANES, registres.LIBELLES = lanes_avant, libelles_avant
        ids = sorted(x.get("id") for x in lire(D / "cs_allsources_bruts.json")["items"].get("registries", []))
        controle("B13 sous-source sans réponse qui n'avait encore rien rapporté : rien à garder, lane non comptée en échec "
                 "(code 0), récolte du jour en service", code == 0 and ids == ["osf-neuf"], (code, ids))
    finally:
        common.urllib.request.urlopen, common.time.sleep = vrai_urlopen, vrai_sleep
        common.http_get, common.http_get_json = faux_http
    for f in ("cs_allsources_bruts.json", "cs_allsources_candidats.json"):
        if (D / f).exists():
            (D / f).unlink()


# ------------------------------------------------------------------------------------------------ C. intégration
def partie_c():
    corpus0 = lire(D / "cs_corpus_publications.json")
    media0 = lire(D / "cs_media_evenements.json")
    deja = next(p for p in corpus0["publications"] if p.get("doi"))
    atteste = {"statut": "atteste", "preuve": "OpenAlex : auteur·e rattaché·e à Universität Zürich"}
    fort = {"scp_verdict": "fort", "scp_evidence": "strong", "scp_motif": "terme cœur : test", "source": "Source d'essai"}

    def pub(cle, **kw):
        return dict(fort, title=f"Publication d'essai {cle} zzqx", doi=f"10.99999/essai.{cle}", url=f"https://exemple.org/{cle}",
                    type="publication", year=2031, authors=["A. Essai"], **kw)

    cand = {"candidats": {
        "corpus": [pub("attestee", scp_perimetre=atteste),
                   pub("non-confirmee", scp_perimetre={"statut": "non_confirme", "institutions": ["University of Bern"]}),
                   pub("sans-verification"),
                   pub("limite", scp_perimetre=atteste, scp_verdict="limite", scp_evidence="medium2"),
                   dict(pub("doublon", scp_perimetre=atteste), doi=deja["doi"])],
        "data": [dict(pub("jeu", scp_perimetre=atteste), type="dataset")],
        "media": [dict(fort, title="Média d'essai fort zzqx", url="https://exemple.org/media-fort", type="news", date="12 mars 2031",
                       snippet="Une équipe de l'Universität Zürich lance un projet participatif."),
                  # aucune organisation des listes nommée : pas de preuve, au fichier de revue
                  dict(fort, title="Média d'essai sans organisation zzqx", url="https://exemple.org/media-anonyme", type="news"),
                  # un média à DOI devient une fiche « publication » : sans rattachement attesté, il reste dehors
                  dict(fort, title="Média d'essai à DOI non attesté zzqx", url="https://zenodo.org/records/999", type="video",
                       doi="10.5281/zenodo.999"),
                  dict(fort, title="Média d'essai limite zzqx", url="https://exemple.org/media-limite", type="news",
                       scp_verdict="limite", scp_evidence="medium2")],
        "project": [dict(fort, title="Projet d'essai zzqx", type="project", url="https://exemple.org/projet-sans-preuve"),
                    # page d'un site des listes : publiée, avec sa preuve
                    dict(fort, title="Bürgerforschung Seeufer zzqx", type="project", url="https://www.uzh.ch/projekte/seeufer",
                         abstract="Freiwillige messen die Wasserqualität.", crawl={"organisation": "UZH", "outside_lists": False}),
                    # formation d'un site des listes, `limite` : au fichier de revue
                    dict(fort, title="Kurs Citizen Science zzqx", type="training", url="https://www.uzh.ch/kurse/cs",
                         scp_verdict="limite", crawl={"organisation": "UZH", "outside_lists": False}),
                    # page hors des listes, trouvée par un lien sortant, même si elle nomme l'UZH : au fichier de revue
                    dict(fort, title="Projet ailleurs zzqx", type="project", url="https://ailleurs.example/projet",
                         snippet="Avec l'Universität Zürich.", crawl={"organisation": "", "outside_lists": True}),
                    # essai clinique : le promoteur nommé dans les données du registre est une preuve
                    dict(fort, title="Patient partnership trial zzqx", type="trial", url="https://clinicaltrials.gov/study/NCT0",
                         connection={"organisation": "USZ", "proof": "ClinicalTrials.gov record: Universitätsspital Zürich is lead sponsor or collaborator"})]},
        "stats": {}}
    ecrire(D / "cs_allsources_candidats.json", cand)

    code, sortie = lancer(H, "integrate_daily_det.py", "--run", "daily_2031-01-02")
    controle("C intégration : code de sortie 0", code == 0, sortie[-300:])
    controle("C compte rendu : +2 corpus +1 médias +2 projets", "+2 corpus +1 médias +2 projets" in sortie, sortie[-300:])
    corpus = lire(D / "cs_corpus_publications.json")
    media = lire(D / "cs_media_evenements.json")
    neufs = corpus["publications"][len(corpus0["publications"]):]
    titres = [p["title"] for p in neufs]
    controle("C seules la publication et le jeu de données `fort` et attestés entrent",
             titres == ["Publication d'essai attestee zzqx", "Publication d'essai jeu zzqx"], titres)
    tout = json.dumps(corpus, ensure_ascii=False)
    controle("C seconde barrière : `fort` non confirmée ou jamais vérifiée, `limite` attestée et doublon restent dehors",
             not any(f"Publication d'essai {c} zzqx" in tout for c in ("non-confirmee", "sans-verification", "limite", "doublon")))
    ids = [p["id"] for p in corpus["publications"]]
    controle("C identifiants neufs, uniques, à la suite", len(ids) == len(set(ids)) and corpus["n"] == len(ids)
             and all(i.startswith("pub-") for i in ids[-2:]), ids[-3:])
    controle("C la publication intégrée porte sa source, son type et sa preuve de rattachement",
             len(neufs) == 2 and neufs[0]["source"].endswith("(quotidien-auto)") and [p["kind"] for p in neufs] == ["publication", "dataset"]
             and all(p.get("perimetre_preuve") == atteste["preuve"] for p in neufs), neufs[:1])
    mneufs = media["items"][len(media0["items"]):]
    controle("C médias : le `fort` entre (année lue dans la date), le `limite` non",
             [m["title"] for m in mneufs] == ["Média d'essai fort zzqx"] and mneufs[0].get("year") == 2031, mneufs)
    controle("C seconde barrière : un média à DOI (futur « publication ») sans rattachement attesté n'entre pas",
             "Média d'essai à DOI non attesté zzqx" not in json.dumps(media, ensure_ascii=False))
    controle("C un média qui ne nomme aucune organisation des listes n'entre pas",
             "Média d'essai sans organisation zzqx" not in json.dumps(media, ensure_ascii=False))
    controle("C le média publié garde sa preuve", mneufs[:1] and mneufs[0].get("connection", {}).get("organisation") == "UZH",
             mneufs[:1])
    ents = lire(D / "cartographie_donnees.json")["entities"]
    nouvelles = {e["name"]: e for e in ents if e.get("source_run") == "daily_2031-01-02"}
    controle("C projets : seuls ceux d'un site des listes ou portés selon le registre entrent",
             sorted(nouvelles) == ["Bürgerforschung Seeufer zzqx", "Patient partnership trial zzqx"], sorted(nouvelles))
    seeufer = nouvelles.get("Bürgerforschung Seeufer zzqx") or {}
    controle("C la fiche projet porte l'organisation, la preuve et le texte de la page",
             seeufer.get("type") == "projet" and seeufer.get("institution") == "UZH"
             and "page on uzh.ch, a site of the list" in seeufer.get("evidence", "")
             and seeufer.get("description", "").startswith("Freiwillige"), seeufer)
    controle("C identifiants de fiches neufs et uniques", len({e["id"] for e in ents}) == len(ents), [e["id"] for e in ents][-3:])
    bilan = lire(D / "logs" / "derniere_integration.json")
    controle("C bilan du jour, et ajouts en attente du prochain contrôle d'alertes",
             bilan == {"date": "2031-01-02", "run": "daily_2031-01-02", "corpus": 2, "media": 1, "entites": 2,
                       "sans_perimetre": 3, "a_revoir": 3, "premiere": True,
                       "en_attente": {"corpus": 2, "media": 1, "entites": 2}}, bilan)
    controle("C les `fort` sans preuve sont annoncés pour le fichier de revue",
             "3 candidat(s) `fort` sans preuve" in sortie and "media 1, project 2" in sortie, sortie[-400:])
    controle("C trois fiches `fort` signalées comme non intégrées (deux publications, un média à DOI)",
             "3 publication(s) `fort` NON intégrée(s)" in sortie, sortie[-400:])
    controle("C date de dernière nouveauté avancée", lire(D / "cartographie_donnees.json")["meta"].get("date") == "2031-01-02")
    controle("C aucun fichier temporaire laissé", not list(D.glob("*.tmp")) and not list((D / "logs").glob("*.tmp")))

    code, sortie = lancer(H, "integrate_daily_det.py", "--run", "daily_2031-01-03")
    controle("C second passage : rien n'est ajouté deux fois", code == 0 and "+0 corpus +0 médias +0 projets" in sortie
             and lire(D / "cs_corpus_publications.json")["n"] == corpus["n"], sortie[-200:])
    controle("C second passage : la date de dernière nouveauté ne bouge pas",
             lire(D / "cartographie_donnees.json")["meta"].get("date") == "2031-01-02")
    bilan = lire(D / "logs" / "derniere_integration.json")
    controle("C second passage (reprise après un build en échec) : les ajouts du premier restent en attente d'alerte",
             (bilan["corpus"], bilan["media"], bilan["en_attente"]) == (0, 0, {"corpus": 2, "media": 1, "entites": 2}), bilan)

    # fichier de candidats d'avant le critère v2 (pas de scp_verdict) : `strong` vaut `fort`, mais toujours pas sans preuve
    ecrire(D / "cs_allsources_candidats.json", {"candidats": {"corpus": [
        {"title": "Publication d'essai ancien format zzqx", "doi": "10.99999/essai.ancien", "type": "publication",
         "scp_evidence": "strong", "source": "Source d'essai"}]}})
    code, sortie = lancer(H, "integrate_daily_det.py", "--run", "daily_2031-01-04")
    controle("C ancien format de candidats : `strong` sans preuve de rattachement n'entre pas",
             code == 0 and "+0 corpus" in sortie and "1 publication(s) `fort` NON intégrée(s)" in sortie, sortie[-300:])

    # Source vidée par accident : l'intégration ne doit RIEN écrire (y ajouter un média la ferait passer pour saine).
    reference = D / "backups" / "derniere-publication"
    reference.mkdir(parents=True, exist_ok=True)
    for nom in ("cs_corpus_publications.json", "cs_media_evenements.json", "cartographie_donnees.json"):
        shutil.copyfile(D / nom, reference / nom)              # ce que publier.py garde après chaque publication
    sain = (D / "cs_media_evenements.json").read_bytes()
    corpus_avant = (D / "cs_corpus_publications.json").read_bytes()
    ecrire(D / "cs_allsources_candidats.json", {"candidats": {
        "corpus": [pub("apres-vidage", scp_perimetre=atteste)],
        "media": [dict(fort, title="Média d'essai après vidage zzqx", url="https://exemple.org/media-vidage", type="news",
                       snippet="Universität Zürich")]}})
    ecrire(D / "cs_media_evenements.json", {"n": 0, "items": []})
    code, sortie = lancer(H, "integrate_daily_det.py", "--run", "daily_2031-01-05")
    controle("C source vidée (elle était pleine à la dernière publication) : arrêt, rien n'est écrit dans aucune source",
             code == 1 and "ARRÊT" in sortie and lire(D / "cs_media_evenements.json")["items"] == []
             and (D / "cs_corpus_publications.json").read_bytes() == corpus_avant, sortie[-300:])
    ecrire(D / "cs_media_evenements.json", "{ tronqué")
    code, sortie = lancer(H, "integrate_daily_det.py", "--run", "daily_2031-01-05")
    controle("C source illisible : arrêt, et le message dit comment la rétablir",
             code == 1 and "backups/derniere-publication" in sortie
             and (D / "cs_corpus_publications.json").read_bytes() == corpus_avant, sortie[-300:])
    (D / "cs_media_evenements.json").write_bytes(sain)
    shutil.rmtree(D / "backups")
    ecrire(D / "cs_media_evenements.json", {"n": 0, "items": []})
    code, sortie = lancer(H, "integrate_daily_det.py", "--run", "daily_2031-01-05")
    controle("C source vide sans publication antérieure (instance neuve) : l'intégration la remplit",
             code == 0 and "+1 corpus +1 médias" in sortie and len(lire(D / "cs_media_evenements.json")["items"]) == 1, sortie[-300:])
    (D / "cs_media_evenements.json").write_bytes(sain)


# ---------------------------------------------------------------------------------------------------- D. alertes
def partie_d():
    auj = datetime.date.today().isoformat()
    hier = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    lanes = {"openaire": 120, "iris": 40}

    def passer(veille, retro_auj, bilan, frais=12, comptes=None, comptes_veille=None, journal_du_jour=""):
        """veille : None (pas d'état), un entier (ancien état : total seul) ou un dict par lane."""
        comptes = comptes or lanes
        ecrire(D / "cs_allsources_bruts.json", {"counts": comptes, "items": []})
        etat = {"date": hier, "counts": comptes_veille or comptes, "last_nonzero": {k: hier for k in comptes}}
        if isinstance(veille, int):
            etat["retrogrades_perimetre"] = veille
        elif isinstance(veille, dict):
            etat["retrogrades_perimetre"], etat["retrogrades_par_lane"] = sum(veille.values()), veille
        ecrire(D / "logs" / "lane_counts_prev.json", etat)
        retro_auj = retro_auj if isinstance(retro_auj, dict) else {"openaire": retro_auj}
        ecrire(D / "cs_allsources_candidats.json", {"candidats": {}, "stats": {"frais": frais, "perimetre": {
            "retrogrades": sum(retro_auj.values()), "retrogrades_par_lane": retro_auj}}})
        fichier_bilan, fichier_alertes = D / "logs" / "derniere_integration.json", D / "logs" / "alertes.log"
        for f in list((D / "logs").glob("*.log")) + [fichier_bilan]:
            if f.exists():
                f.unlink()
        if bilan is not None:
            ecrire(fichier_bilan, bilan)
        if journal_du_jour:
            ecrire(D / "logs" / f"daily_{auj}.log", journal_du_jour)
        code, sortie = lancer(H, "check_alertes.py")
        return code, sortie, fichier_alertes.read_text("utf-8") if fichier_alertes.exists() else ""

    def bilan(corpus, media, attente=None, date=auj):
        b = {"date": date, "run": f"daily_{date}", "corpus": corpus, "media": media, "sans_perimetre": 0}
        if attente is not None:
            b["en_attente"] = {"corpus": attente[0], "media": attente[1]}
        return b

    code, sortie, journal = passer({"openaire": 5}, 7, bilan(2, 1, (2, 1)))
    controle("D jour ordinaire : aucune alerte", code == 0 and "ALERTE" not in sortie and journal == "" and "[alertes] RAS" in sortie,
             sortie[-300:])
    controle("D jour ordinaire : les publications retenues par le garde-fou sont rappelées en information",
             "INFO garde-fou de périmètre : 7 publication(s)" in sortie, sortie[-300:])
    etat = lire(D / "logs" / "lane_counts_prev.json")
    controle("D l'état du jour garde les rétrogradées, en tout et par source, pour la comparaison du lendemain",
             (etat.get("retrogrades_perimetre"), etat.get("retrogrades_par_lane")) == (7, {"openaire": 7}), etat)
    controle("D les ajouts vus par le contrôle ne restent pas en attente",
             lire(D / "logs" / "derniere_integration.json").get("en_attente") == {"corpus": 0, "media": 0, "entites": 0})

    code, sortie, journal = passer({"openaire": 5}, 7, bilan(14, 1, (14, 1)))
    controle("D publication massive : ALERTE à 15 ressources, écrite dans alertes.log",
             "15 ressources publiées automatiquement" in sortie and "15 ressources publiées" in journal, sortie[-300:])
    code, sortie, journal = passer({"openaire": 5}, 7, bilan(13, 1, (13, 1)))
    controle("D 14 ressources : pas d'alerte", "ressources publiées automatiquement" not in sortie and journal == "", sortie[-200:])
    b = dict(bilan(4, 1), entites=10, en_attente={"corpus": 4, "media": 1, "entites": 10})
    code, sortie, journal = passer({"openaire": 5}, 7, b)
    controle("D les projets et formations publiés comptent dans l'alerte de publication massive",
             "15 ressources publiées automatiquement" in journal and "10 fiches projets, formations, structures ou personnes" in journal, sortie[-300:])
    code, sortie, journal = passer({"openaire": 5}, 7, dict(b, premiere=True))
    controle("D premier remplissage d'une instance neuve : pas d'alerte, une ligne d'information le dit",
             "ressources publiées automatiquement" not in journal and "INFO premier remplissage" in sortie
             and "ne s'applique pas" in sortie, sortie[-300:])
    code, sortie, journal = passer({"openaire": 5}, 7, bilan(0, 0, (15, 0)))
    controle("D reprise après un build en échec : 15 ajouts en attente, 0 aujourd'hui → ALERTE quand même",
             "15 ressources publiées automatiquement" in journal, sortie[-300:])
    code, sortie, journal = passer({"openaire": 5}, 7, bilan(50, 0, date=hier))
    controle("D bilan d'un ancien format daté de la veille : pas d'alerte", "ressources publiées automatiquement" not in sortie)
    code, sortie, journal = passer({"openaire": 5}, 7, None)
    controle("D bilan absent : le contrôle ne tombe pas", code == 0 and "ressources publiées automatiquement" not in sortie, sortie[-200:])

    code, sortie, journal = passer({"openaire": 7}, 17, bilan(0, 0, (0, 0)))
    controle("D dérive d'une source : ALERTE à 10 rétrogradées de plus que la veille, source nommée, deux causes possibles",
             "10 publications `fort` de plus qu'hier" in sortie and "openaire +10" in journal and "OpenAlex ou dépôt institutionnel muets" in journal,
             sortie[-400:])
    code, sortie, journal = passer({"openaire": 7}, 16, bilan(0, 0, (0, 0)))
    controle("D 9 de plus que la veille : pas d'alerte", "de plus qu'hier" not in sortie, sortie[-200:])
    code, sortie, journal = passer({"hal": 20}, {"openaire": 20}, bilan(0, 0, (0, 0)))
    controle("D une baisse ailleurs ne masque pas la hausse d'une source (total constant : 20 → 20)",
             "openaire +20" in journal, sortie[-300:])
    code, sortie, journal = passer(7, 17, bilan(0, 0, (0, 0)))
    controle("D état de la veille d'avant le suivi par source : comparaison du total", "toutes sources +10" in journal, sortie[-300:])
    code, sortie, journal = passer(None, 99, bilan(0, 0, (0, 0)))
    controle("D premier passage après l'installation (pas de veille) : pas d'alerte de dérive, information seulement",
             "de plus qu'hier" not in sortie and "INFO garde-fou de périmètre : 99" in sortie, sortie[-300:])

    code, sortie, journal = passer({"openaire": 5}, 7, bilan(0, 0, (0, 0)), frais=40)
    controle("D file de jugement : ALERTE à 40 candidats", "40 candidats en attente de jugement" in journal, sortie[-200:])
    code, sortie, journal = passer({"openaire": 5}, 7, bilan(0, 0, (0, 0)), comptes={"openaire": 10, "sites": 300},
                                   comptes_veille={"openaire": 100, "sites": 300},
                                   journal_du_jour="[sites] sautée (cadence hebdomadaire) — 300 items reportés du dernier passage\n")
    controle("D chute du volume : ALERTE même quand une lane hebdomadaire est sautée ce jour-là",
             "volume brut en chute : 10 items contre 100" in journal, sortie[-300:])
    ecrire(D / "logs" / "lane_counts_prev.json", "{ tronqué")
    code, sortie = lancer(H, "check_alertes.py")
    controle("D état de la veille illisible : ALERTE et reprise, pas de plantage", code == 0 and "illisible" in sortie, sortie[-200:])

    # remise de la référence d'après le passage du CRON du journal du jour (reset_alertes.py) : run_daily_vm.sh ajoute
    # au même journal les passages lancés à la main, qui ne doivent pas compter
    def passage(heure, iris, retro):
        return (f"[{auj} {heure}:01] === MAJ QUOTIDIENNE SCP (déterministe) ===\n[iris] {iris} items en 5s\n[sites] sautée "
                "(cadence hebdomadaire) — 391 items reportés du dernier passage\n[nau] sautée (cadence hebdomadaire)\n"
                "  [périmètre] 270 publications candidates : 59 au rattachement attesté, 162 non confirmé, 49 non vérifiable — "
                f"{retro} `fort` rétrogradée(s) en `limite` {{'openaire': {retro - 1}, 'hal': 1}}\n[{auj} {heure}:40] === FIN ===\n")
    ecrire(D / "logs" / f"daily_{auj}.log", passage("05:00", 204, 12) + passage("14:10", 0, 60))
    code, sortie = lancer(H, "reset_alertes.py")
    etat = lire(D / "logs" / "lane_counts_prev.json")
    controle("D reset_alertes.py : référence reprise du passage du cron (05:00), pas du passage manuel ajouté au même journal",
             code == 0 and etat.get("counts") == {"iris": 204, "sites": 391, "nau": 0}
             and (etat.get("retrogrades_perimetre"), etat.get("retrogrades_par_lane")) == (12, {"openaire": 11, "hal": 1}), etat)
    code, sortie = lancer(H, "reset_alertes.py", "--heure", "14:10")
    controle("D reset_alertes.py --heure : le passage commencé à l'heure donnée",
             code == 0 and lire(D / "logs" / "lane_counts_prev.json").get("counts", {}).get("iris") == 0, sortie[-200:])
    ecrire(D / "logs" / "lane_counts_prev.json", {"date": "2031-01-01", "counts": {"iris": 7}})
    ecrire(D / "logs" / f"daily_{auj}.log", passage("14:10", 0, 60))
    code, sortie = lancer(H, "reset_alertes.py")
    controle("D reset_alertes.py sans passage du cron dans le journal : code 1, référence inchangée",
             code == 1 and "référence inchangée" in sortie
             and lire(D / "logs" / "lane_counts_prev.json").get("counts") == {"iris": 7}, sortie[-200:])


# ------------------------------------------------------------------------------------------------ E. publication
def faux_build(types, date="2031-01-02", sources=(40, 600, 150)):
    """Build minimal ; `sources` = nombre de fiches vérifiées, de publications et de médias dans les sources."""
    ents = [{"id": f"{t}-{i}", "type": t, "name": f"{t} {i}"} for t, n in types.items() for i in range(n)]
    meta = {"date": date, "date_statut": date, "n_curated": sources[0], "n_corpus": sources[1], "n_media": sources[2]}
    return {"meta": meta, "entities": ents, "corpus": [], "media": [], "facets": {}}


def faux_retraits(date="2031-01-02"):
    return {"date": date, "n": 1, "exclusions": [{"id": "x-1", "titre": "Fiche retirée", "categorie": "Doublon", "motif": "Essai."}]}


def partie_e():
    site = TMP / "site"
    env = {"SCP_SITE": str(site)}
    wd = D / "web" / "data"
    servi = site / "data" / "cartographie.json"

    def publier(build, retraits, *args):
        shutil.rmtree(wd, ignore_errors=True)
        if build is not None:
            ecrire(wd / "cartographie.json", build)
        if retraits is not None:
            ecrire(wd / "exclusions.json", retraits)
        return lancer(H, "publier.py", *args, env=env)

    code, sortie = publier(faux_build({}), faux_retraits())
    controle("E instance neuve (aucune fiche, rien en ligne) : la page vide est publiée (en-tête visible), sans alerte",
             code == 0 and "0 cartes servies" in sortie and lire(servi)["entities"] == [], sortie[-200:])
    code, sortie = publier(faux_build({}), faux_retraits())
    controle("E instance neuve, page vide déjà en ligne : la page vide est republiée", code == 0 and "0 cartes servies" in sortie,
             sortie[-200:])
    complet = faux_build({"projet": 5, "média": 5})
    code, sortie = publier(complet, faux_retraits())
    controle("E première publication : acceptée", code == 0 and "page MAJ — 10 cartes servies" in sortie, sortie[-200:])
    controle("E les sources publiées sont gardées en référence, hors du dossier servi",
             sorted(p.name for p in (D / "backups" / "derniere-publication").glob("*.json"))
             == ["cartographie_donnees.json", "cs_corpus_publications.json", "cs_media_evenements.json"])
    controle("E le dossier servi ne reçoit que les deux fichiers publiés",
             sorted(str(p.relative_to(site)) for p in site.rglob("*") if p.is_file()) == ["data/cartographie.json", "data/exclusions.json"],
             sorted(str(p.relative_to(site)) for p in site.rglob("*") if p.is_file()))
    reference = servi.read_bytes()

    def refuse(nom, build, retraits, *args):
        code, sortie = publier(build, retraits, *args)
        controle(f"E {nom} : refus, page servie intacte", code == 1 and "REFUS" in sortie and servi.read_bytes() == reference,
                 sortie[-200:])

    refuse("chute à 60 % des fiches", faux_build({"projet": 3, "média": 3}), faux_retraits())
    refuse("un type de fiches entier disparaît", faux_build({"projet": 10}), faux_retraits())
    refuse("une source fond (150 médias → 1) alors que le nombre de fiches tient",
           faux_build({"projet": 5, "média": 5}, sources=(40, 600, 1)), faux_retraits())
    refuse("aucune fiche", faux_build({}), faux_retraits())
    refuse("build tronqué (JSON invalide)", json.dumps(complet)[:200], faux_retraits())
    refuse("bloc manquant", {k: v for k, v in complet.items() if k != "facets"}, faux_retraits())
    refuse("fiches sans identifiant", dict(complet, entities=[{"type": "projet", "name": "sans id"}] * 10), faux_retraits())
    refuse("liste des retraits absente", complet, None)
    refuse("liste des retraits d'un autre build", complet, faux_retraits("2030-12-31"))
    refuse("build absent", None, faux_retraits())

    code, sortie = publier(faux_build({"projet": 3, "média": 3}), faux_retraits(), "--force")
    controle("E --force : la baisse voulue est publiée", code == 0 and len(lire(servi)["entities"]) == 6, sortie[-200:])
    controle("E aucun fichier temporaire dans le dossier servi", not list(site.rglob("*.tmp")))


# ------------------------------------------------------------------------------------------------------ F. build
def partie_f():
    # Les parties C et D ont modifié les sources et la file de la copie : on repart des données d'essai.
    for nom in ("cs_corpus_publications.json", "cs_media_evenements.json", "cartographie_donnees.json"):
        shutil.copyfile(FIXTURES / nom, D / nom)
    shutil.rmtree(D / "web", ignore_errors=True)
    shutil.rmtree(D / "logs", ignore_errors=True)
    env = {"SCP_DATE_STATUT": "2031-01-02"}
    wd = D / "web" / "data"
    code, sortie = lancer(H, "build_cartographie.py", env=env)
    if not controle("F build des données d'essai : code de sortie 0", code == 0, sortie[-400:]):
        return
    premier = {n: (wd / n).read_bytes() for n in ("cartographie.json", "exclusions.json")}
    d = json.loads(premier["cartographie.json"])
    controle("F le build produit des fiches et la liste des retraits", len(d["entities"]) > 0
             and isinstance(json.loads(premier["exclusions.json"]).get("exclusions"), list), len(d["entities"]))
    controle("F aucune fiche retirée n'est servie", not ({e["id"] for e in d["entities"]}
             & {x["id"] for x in json.loads(premier["exclusions.json"])["exclusions"]}))
    code, sortie = lancer(H, "build_cartographie.py", env=env)
    controle("F déterminisme : un second build est identique octet pour octet",
             code == 0 and all((wd / n).read_bytes() == premier[n] for n in premier))
    site = TMP / "site-build"
    code, sortie = lancer(H, "publier.py", env={"SCP_SITE": str(site)})
    controle("F le build réel passe les contrôles de publication", code == 0
             and (site / "data" / "cartographie.json").read_bytes() == premier["cartographie.json"], sortie[-200:])

    # source vide alors qu'elle a déjà été publiée pleine : le build s'arrête et ne touche pas à la sortie précédente
    controle("F la publication a laissé une copie de référence des sources",
             (D / "backups" / "derniere-publication" / "cs_corpus_publications.json").exists())
    ecrire(D / "cs_corpus_publications.json", {"n": 0, "publications": []})
    code, sortie = lancer(H, "build_cartographie.py", env=env)
    controle("F source vidée : le build s'arrête (code ≠ 0) et le dit", code != 0 and "vide" in sortie, sortie[-300:])
    controle("F source vidée : la sortie précédente est intacte", all((wd / n).read_bytes() == premier[n] for n in premier))
    ecrire(D / "cs_corpus_publications.json", "{ tronqué")
    code, sortie = lancer(H, "build_cartographie.py", env=env)
    controle("F source illisible : le build s'arrête, sortie précédente intacte",
             code != 0 and all((wd / n).read_bytes() == premier[n] for n in premier), sortie[-300:])

    # instance neuve : les squelettes du guide d'adaptation (docs/adapter-a-une-autre-institution.md, § 3), rien de
    # publié auparavant — aucun réglage à poser
    ecrire(D / "cartographie_donnees.json", {"meta": {}, "entities": []})
    ecrire(D / "cs_corpus_publications.json", {"n": 0, "publications": []})
    ecrire(D / "cs_media_evenements.json", {"n": 0, "items": []})
    ecrire(D / "cs_allsources_ecartes.json", {"n": 0, "items": []})
    for nom in ("retours_scp_overrides.json", "statuts_projets.json", "poles_publications.json", "cs_harvest_ecartes.json",
                "cs_openalex_ecartes.json", "cartographie_ecartees.json", "cs_allsources_triage_rejets.json"):
        if (D / nom).exists():
            (D / nom).unlink()
    shutil.rmtree(D / "web", ignore_errors=True)
    code, sortie = lancer(H, "build_cartographie.py", env=env)
    controle("F instance neuve, mais des sources pleines ont déjà été publiées ici : le build refuse les sources vides",
             code != 0, sortie[-200:])
    shutil.rmtree(D / "backups")
    code, sortie = lancer(H, "build_cartographie.py", env=env)
    controle("F instance neuve : le build aboutit sans réglage, zéro fiche",
             code == 0 and lire(wd / "cartographie.json")["entities"] == [] and "instance neuve" in sortie, sortie[-300:])
    code, sortie = lancer(H, "publier.py", env={"SCP_SITE": str(TMP / "site-neuf")})
    controle("F instance neuve : la page vide est publiée tant qu'il n'y a aucune fiche, sans erreur", code == 0 and "0 cartes servies" in sortie,
             sortie[-200:])
    for outil, args in (("retri_reservoir.py", []), ("file_jugement.py", ["--n", "0"])):
        code, sortie = lancer(H, outil, *args)
        controle(f"F instance neuve : {outil} tourne sans les fichiers que le guide autorise à supprimer",
                 code == 0 and "Traceback" not in sortie, sortie[-200:])


# --------------------------------------------------------------------------------- G. revue du déjà-publié
class ReseauRevue:
    """OpenAlex connaît six DOI (un à l'UZH, cinq à Berne) ; le dépôt institutionnel a une notice."""
    CONNUS = {"10.1/uzh": UZH, **{f"10.1/berne-{x}": BERNE for x in "abcde"}, "10.1/notice-ailleurs": BERNE}

    def __init__(self, openalex=True, depot="ok"):
        self.openalex, self.depot = openalex, depot

    def __call__(self, url, params=None, **kw):
        if "api.openalex.org/works" in url:
            if not self.openalex:
                return None
            lot = params["filter"][4:].split("|")
            return {"results": [dict(self.CONNUS[d], doi="https://doi.org/" + d) for d in lot if d in self.CONNUS]}
        if self.depot == "muet":
            return None
        if self.depot == "illisible":
            return {"message": "service indisponible"}
        objets = []
        for doi, handle, institution in (("10.1/notice-ailleurs", "iris/6", "internal"), ("10.1/depot-externe", "iris/10", "external"),
                                         ("10.1/depot-interne", "iris/11", "internal")):
            if f'dc.identifier.doi:"{doi}"' in params.get("query", ""):
                objets = [{"_embedded": {"indexableObject": {"handle": handle, "metadata": {
                    "dc.identifier.doi": [{"value": doi}], "dc.title": [{"value": "Notice du dépôt"}],
                    "depot.organization.institution": [{"value": institution}]}}}}]
        return {"_embedded": {"searchResult": {"_embedded": {"objects": objets}}}}


def partie_g():
    import contextlib
    import io
    import revue_perimetre as revue
    from harvest import common
    controle("G l'outil de revue vient de la copie", pathlib.Path(revue.__file__).resolve().parent == H.resolve())
    veille = "OpenAIRE (quotidien-auto 2031-01-02)"
    preuve = "affiliation relevée dans la source : Universität Zürich"

    def pub(i, doi, source=veille, **k):
        return dict({"id": f"pub-{i}", "title": f"Titre d'essai numéro {i} sur la recherche participative zzqx", "doi": doi,
                     "url": f"https://exemple.org/{i}", "source": source, "authors": ["Auteur, Test"], "year": 2024}, **k)

    corpus = [pub(1, "10.1/uzh"),                                         # un·e auteur·e à l'UZH
              pub(2, "10.1/berne-a", "Europe PMC (quotidien-auto 2031-01-02)", perimetre_preuve=preuve),
              pub(3, "10.1/berne-b", "IRIS"),                              # venue du dépôt, signée ailleurs
              pub(4, "10.1/berne-c"),                                      # signée ailleurs, aucun lien : le seul retrait
              pub(5, "10.1/berne-d", authors=["Dupont, Marie", "Autre, Jean"]),   # nom d'une personne recensée
              pub(6, "10.1/notice-ailleurs"),                               # notice au dépôt, signée ailleurs
              pub(7, "10.1/inconnu-d-openalex"),                            # affiliations inconnues
              pub(8, "10.1/berne-e"),                                      # unité recensée (pôle identifié)
              pub(9, None, "Crossref (quotidien-auto 2031-01-02)", perimetre_preuve=preuve),
              pub(10, "10.1/depot-externe", "IRIS"),                        # au dépôt, notice marquée « external »
              pub(11, "10.1/depot-interne", "IRIS")]                        # au dépôt, affiliations inconnues
    cartes = [{"id": f"corp-pub-{i}", "type": "publication", "pole": revue.NON_IDENTIFIE} for i in range(1, 12)]
    cartes[7]["pole"] = "Faculté des géosciences et de l'environnement"
    cartes.append({"id": "csp-001", "type": "personne", "name": "Marie Dupont"})
    ecrire(D / "cs_corpus_publications.json", {"n": len(corpus), "publications": corpus})
    ecrire(D / "essai_carto.json", {"entities": cartes})
    surcharges = {"exclusions": {"csp-900": {"categorie": "hors_perimetre", "motif": "retrait antérieur"}}, "autre": {"x": 1}}
    ecrire(D / "retours_scp_overrides.json", surcharges)

    def passer(reseau, *args):
        common.http_get_json = reseau
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            code = revue.main(["--toutes", "--carto", str(D / "essai_carto.json"), *args])
        rapports = sorted((D / "logs").glob("revue_perimetre_*.json"))
        decisions = {x["id"][5:]: x["decision"] for x in lire(rapports[-1])["publications"]} if rapports and code == 0 else {}
        return code, tampon.getvalue(), decisions

    code, sortie, d = passer(ReseauRevue())
    attendu = {"pub-1": "atteste", "pub-2": "a_revoir", "pub-3": "atteste", "pub-4": "hors_perimetre", "pub-5": "a_revoir",
               "pub-6": "atteste", "pub-7": "a_verifier", "pub-8": "a_revoir", "pub-9": "atteste", "pub-10": "atteste",
               "pub-11": "atteste"}
    controle("G décisions de la revue", code == 0 and d == attendu, d or sortie[-300:])
    notes = {x["id"][5:]: x.get("note", "") for x in lire(sorted((D / "logs").glob("revue_perimetre_*.json"))[-1])["publications"]}
    controle("G au dépôt mais signée ailleurs : attestée (un lien avec l'institution), et signalée pour information",
             "signée ailleurs selon OpenAlex" in notes["pub-3"] and "University of Bern" in notes["pub-3"]
             and "signée ailleurs" in notes["pub-6"] and not notes["pub-11"] and not notes["pub-1"]
             and "Pour information : 2 publication(s)" in sortie, {k: v for k, v in notes.items() if v} or sortie[-300:])
    controle("G une preuve enregistrée à l'intégration n'est jamais contredite par un retrait (à revoir)",
             d.get("pub-2") == "a_revoir" and d.get("pub-9") == "atteste")
    controle("G une notice du dépôt n'est jamais contredite par un retrait",
             d.get("pub-3") == "atteste" and d.get("pub-6") == "atteste" and d.get("pub-10") == "atteste")
    controle("G un·e auteur·e au nom d'une personne recensée → à revoir (homonyme ou même personne ?)",
             d.get("pub-5") == "a_revoir" and "Marie Dupont" in sortie, sortie[-300:])
    controle("G sans --appliquer, rien n'est écrit dans les corrections", lire(D / "retours_scp_overrides.json") == surcharges)
    motif = next((x.get("motif", "") for x in lire(sorted((D / "logs").glob("revue_perimetre_*.json"))[-1])["publications"]
                  if x["id"] == "corp-pub-4"), "")
    controle("G motif public du retrait : affiliations nommées, source citée, origine dite pour la veille automatique",
             "University of Bern" in motif and "api.openalex.org/works/doi:10.1/berne-c" in motif
             and "veille automatique" in motif, motif)

    for etat, nom in (("muet", "le dépôt ne répond pas"), ("illisible", "le dépôt rend autre chose qu'un résultat de recherche")):
        code, sortie, d = passer(ReseauRevue(depot=etat))
        controle(f"G {nom} : aucun retrait proposé, « à vérifier »",
                 code == 0 and "hors_perimetre" not in d.values() and d.get("pub-4") == "a_verifier", d or sortie[-300:])
    code, sortie, d = passer(ReseauRevue(openalex=False), "--appliquer")
    controle("G OpenAlex muet pour toutes les publications : revue abandonnée (code 1), rien n'est écrit",
             code == 1 and "revue abandonnée" in sortie and lire(D / "retours_scp_overrides.json") == surcharges, sortie[-200:])

    code, sortie, d = passer(ReseauRevue(), "--appliquer")
    apres = lire(D / "retours_scp_overrides.json")
    controle("G --appliquer écrit le seul retrait proposé et ne touche pas au reste du fichier",
             code == 0 and sorted(apres["exclusions"]) == ["corp-pub-4", "csp-900"] and apres["autre"] == {"x": 1}
             and apres["exclusions"]["corp-pub-4"]["categorie"] == "hors_perimetre", sorted(apres.get("exclusions", {})))
    code, sortie, d = passer(ReseauRevue())
    controle("G une publication déjà retirée n'est pas revue une seconde fois", code == 0 and "pub-4" not in d, d)
    (D / "retours_scp_overrides.json").unlink()
    code, sortie, d = passer(ReseauRevue(), "--appliquer")
    controle("G instance sans fichier de corrections : il est créé au premier retrait",
             code == 0 and sorted(lire(D / "retours_scp_overrides.json")["exclusions"]) == ["corp-pub-4"], sortie[-200:])

    # preuves enregistrées « notice IRIS », réponses illisibles, institutions vides, motif d'une liste partielle
    notice_enr = "notice du dépôt trouvée : https://depot.exemple/handle/iris/20"
    externe_enr = "notice du dépôt institutionnel, marquée « external » : travail signé ailleurs"
    corpus2 = [pub(20, "10.1/berne-f", perimetre_preuve=notice_enr),    # notice enregistrée, introuvable ce jour-là
               pub(21, "10.1/berne-g", perimetre_preuve=notice_enr),    # notice enregistrée, retrouvée (external)
               pub(22, "10.1/berne-h"),                                  # IRIS rend des objets illisibles
               pub(23, "10.1/institution-vide"),                          # OpenAlex : une institution `{}`
               pub(24, "10.1/cinq-institutions"),                         # cinq institutions hors périmètre
               pub(25, "10.1/externe-sans-openalex", "IRIS", perimetre_preuve=externe_enr),
               pub(26, "10.1/textes-seulement"),                          # OpenAlex : textes d'affiliation sans institution
               pub(27, "10.1/homonyme-openalex", authors=[]),             # liste de la source vide ; OpenAlex nomme Marie Dupont
               pub(28, "10.1/sans-auteurs", authors=[]),                  # aucune liste d'auteur·es, ni source ni OpenAlex
               pub(29, "10.1/affiliation-partielle"),                     # une autrice sans affiliation connue d'OpenAlex
               pub(30, "10.1/tronque"),                                   # IRIS : page pleine, total annoncé plus grand
               pub(31, "10.1/texte-seul")]                                # un·e auteur·e au seul texte d'affiliation
    ecrire(D / "cs_corpus_publications.json", {"n": len(corpus2), "publications": corpus2})
    ecrire(D / "essai_carto.json", {"entities": [{"id": f"corp-pub-{i}", "type": "publication", "pole": revue.NON_IDENTIFIE}
                                                 for i in range(20, 32)]
                                    + [{"id": "csp-001", "type": "personne", "name": "Marie Dupont"}]})
    berne_nomme = {"authorships": [dict(BERNE["authorships"][0], author={"display_name": "Paul Martin"}),
                                    dict(BERNE["authorships"][0], author={"display_name": "Marie Dupont"})]}
    partielle = {"authorships": [dict(BERNE["authorships"][0], author={"display_name": "Paul Martin"}),
                                 {"author": {"display_name": "Anne Sans-Affiliation"}, "institutions": [],
                                  "raw_affiliation_strings": []}]}
    taille = revue.perimetre.TAILLE_RECHERCHE_IRIS
    page_pleine = {"_embedded": {"searchResult": {
        "_embedded": {"objects": [{"_embedded": {"indexableObject": {"handle": f"iris/9{k:02d}", "metadata": {
            "dc.identifier.doi": [{"value": f"10.5/autre-{k}"}], "dc.title": [{"value": f"Autre notice {k}"}]}}}}
            for k in range(taille)]},
        "page": {"totalElements": taille + 5}}}}
    ecrire(D / "retours_scp_overrides.json", {"exclusions": {}})

    def reseau2(url, params=None, **kw):
        if "api.openalex.org/works" in url:
            connus = {"10.1/berne-f": BERNE, "10.1/berne-g": BERNE, "10.1/berne-h": BERNE,
                      "10.1/institution-vide": {"authorships": [{"institutions": [{}]}]},
                      "10.1/textes-seulement": {"authorships": [{"institutions": [], "raw_affiliation_strings": ["View further author information"]}]},
                      "10.1/cinq-institutions": {"authorships": [{"institutions": [
                          {"display_name": f"Université {c}", "ror": f"https://ror.org/0essai{c}"} for c in "abcde"]}]},
                      "10.1/homonyme-openalex": berne_nomme, "10.1/sans-auteurs": BERNE,
                      "10.1/affiliation-partielle": partielle, "10.1/tronque": BERNE,
                      "10.1/texte-seul": {"authorships": [dict(BERNE["authorships"][0], author={"display_name": "Paul Martin"}),
                                                          {"author": {"display_name": "Luc Texte"}, "institutions": [],
                                                           "raw_affiliation_strings": ["View further author information"]}]}}
            return {"results": [dict(connus[x], doi="https://doi.org/" + x) for x in params["filter"][4:].split("|") if x in connus]}
        q = params.get("query", "")
        if "tronque" in q or "numéro 30" in q:
            return page_pleine
        if "berne-h" in q or "numéro 22" in q:
            return {"_embedded": {"searchResult": {"_embedded": {"objects": [{}]}}}}
        if "berne-g" in q:
            return {"_embedded": {"searchResult": {"_embedded": {"objects": [{"_embedded": {"indexableObject": {
                "handle": "iris/21", "metadata": {"dc.identifier.doi": [{"value": "10.1/berne-g"}],
                                                  "depot.organization.institution": [{"value": "external"}]}}}}]}}}}
        return {"_embedded": {"searchResult": {"_embedded": {"objects": []}, "page": {"totalElements": 0}}}}

    code, sortie, d = passer(reseau2, "--appliquer")
    rapport2 = {x["id"][5:]: x for x in lire(sorted((D / "logs").glob("revue_perimetre_*.json"))[-1])["publications"]}
    controle("G preuve « notice IRIS » enregistrée, notice introuvable ce jour-là : à revoir, jamais un retrait",
             d.get("pub-20") == "a_revoir", d)
    controle("G preuve « notice IRIS » enregistrée, notice retrouvée : attestée, lien donné, marque « external » signalée",
             d.get("pub-21") == "atteste" and rapport2["pub-21"].get("iris", "").endswith("iris/21")
             and "external" in rapport2["pub-21"].get("note", ""), rapport2.get("pub-21"))
    controle("G IRIS rend des objets illisibles : recherche non aboutie, « à vérifier », aucun retrait",
             d.get("pub-22") == "a_verifier", d)
    controle("G OpenAlex : une institution vide n'est pas une affiliation connue → « à vérifier », aucun retrait",
             d.get("pub-23") == "a_verifier", (d, rapport2.get("pub-23", {}).get("openalex")))
    motif5 = rapport2.get("pub-24", {}).get("motif", "")
    controle("G motif d'un retrait dont OpenAlex connaît plus de trois institutions : « notamment » avant les trois citées",
             d.get("pub-24") == "hors_perimetre" and "relèvent notamment de Université a, Université b et Université c" in motif5,
             motif5)
    controle("G au dépôt, preuve enregistrée « external », affiliations inconnues d'OpenAlex : attestée et signalée",
             d.get("pub-25") == "atteste" and "external" in rapport2.get("pub-25", {}).get("note", ""), rapport2.get("pub-25"))
    controle("G OpenAlex : un texte d'affiliation sans institution identifiée ne dit pas « signée ailleurs » → « à vérifier »",
             d.get("pub-26") == "a_verifier", (d, rapport2.get("pub-26", {}).get("openalex")))
    controle("G liste de la source vide, OpenAlex nomme une personne recensée : à revoir (homonyme), jamais un retrait",
             d.get("pub-27") == "a_revoir" and "Marie Dupont" in rapport2.get("pub-27", {}).get("pourquoi", ""),
             rapport2.get("pub-27"))
    controle("G aucune liste d'auteur·es (ni la source ni OpenAlex) : « à vérifier », jamais un retrait",
             d.get("pub-28") == "a_verifier", rapport2.get("pub-28"))
    motif29 = rapport2.get("pub-29", {}).get("motif", "")
    controle("G une autrice sans affiliation connue : le motif ne parle que des affiliations connues et le dit",
             d.get("pub-29") == "hors_perimetre" and "dont OpenAlex connaît l'affiliation" in motif29
             and "1 sur 2 sans affiliation connue" in motif29 and not motif29.startswith("Aucun·e auteur·e rattaché·e"), motif29)
    controle("G IRIS rend une page pleine sur un total plus grand (résultat tronqué) : « à vérifier », jamais un retrait",
             d.get("pub-30") == "a_verifier", rapport2.get("pub-30"))
    motif31 = rapport2.get("pub-31", {}).get("motif", "")
    controle("G un texte d'affiliation qui ne nomme pas le périmètre n'est pas une affiliation connue : le motif le compte",
             d.get("pub-31") == "hors_perimetre" and "1 sur 2 sans affiliation connue" in motif31, motif31)
    controle("G --appliquer : seuls les retraits établis sont écrits (pas les publications à revoir ou à vérifier)",
             sorted(lire(D / "retours_scp_overrides.json")["exclusions"]) == ["corp-pub-24", "corp-pub-29", "corp-pub-31"],
             sortie[-300:])
    partie_g_degradations(revue, passer, pub)


def partie_g_degradations(revue, passer, pub):
    """Garantie G1 : une décision négative (retrait proposé) n'est permise que sur des réponses complètes et lisibles
    en entier. On part d'une réponse complète qui mène au retrait, puis on la dégrade champ par champ (forme
    inattendue, liste tronquée, total incohérent, réponse absente). Aucune version dégradée ne doit mener au retrait."""
    import copy
    base_oa = {"authorships": [
        {"author": {"display_name": "Paul Martin"}, "raw_affiliation_strings": ["Department of Geography, ETH Zurich"],
         "institutions": [{"ror": "https://ror.org/05a28rw58", "display_name": "ETH Zurich"}]},
        {"author": {"display_name": "Anne Durand"}, "raw_affiliation_strings": ["University of Geneva, Switzerland"],
         "institutions": [{"ror": "https://ror.org/01swzsf04", "display_name": "University of Geneva"}]}]}

    def oa(chemin, valeur):
        w = copy.deepcopy(base_oa)
        cible = w
        for k in chemin[:-1]:
            cible = cible[k]
        cible[chemin[-1]] = valeur
        return w

    degradations_oa = {
        "authorships en texte": oa(["authorships"], "Paul Martin; Anne Durand"),
        "authorships en objet": oa(["authorships"], {"0": base_oa["authorships"][0]}),
        "un·e auteur·e en texte": oa(["authorships", 0], "Paul Martin, University of Zurich"),
        "institutions en texte": oa(["authorships", 0, "institutions"], "University of Zurich"),
        "institutions en objet": oa(["authorships", 0, "institutions"], {"display_name": "University of Zurich"}),
        "une institution en texte": oa(["authorships", 0, "institutions", 0], "University of Zurich"),
        "ROR numérique": oa(["authorships", 0, "institutions", 0, "ror"], 19909),
        "nom d'institution en liste": oa(["authorships", 0, "institutions", 0, "display_name"], ["ETH Zurich"]),
        "textes d'affiliation en texte": oa(["authorships", 0, "raw_affiliation_strings"], "University of Zurich"),
        "un texte d'affiliation numérique": oa(["authorships", 0, "raw_affiliation_strings", 0], 42),
        "auteur·e en texte": oa(["authorships", 0, "author"], "Paul Martin"),
        "nom d'auteur·e numérique": oa(["authorships", 0, "author", "display_name"], 7),
        "liste de 100 auteur·es (tronquée)": {"authorships": [copy.deepcopy(base_oa["authorships"][0]) for _ in range(100)]},
        "notice absente d'OpenAlex": None,
    }
    taille = revue.perimetre.TAILLE_RECHERCHE_IRIS
    autre = {"_embedded": {"indexableObject": {"handle": "iris/999", "metadata": {
        "dc.identifier.doi": [{"value": "10.5/autre"}], "dc.title": [{"value": "Une autre notice"}]}}}}

    def resultat(objets=None, page=None, sans_objets=False):
        r = {} if sans_objets else {"_embedded": {"objects": objets if objets is not None else []}}
        if page is not None:
            r["page"] = page
        return {"_embedded": {"searchResult": r}}

    degradations_iris = {
        "IRIS sans réponse": None,
        "IRIS : message d'erreur": {"message": "service indisponible"},
        "IRIS : objet vide": resultat([{}]),
        "IRIS : valeurs en chaînes": resultat([{"_embedded": {"indexableObject": {"handle": "iris/1", "metadata": {
            "dc.identifier.doi": "10.5/x", "dc.title": "Titre"}}}}]),
        "IRIS : DOI numérique": resultat([{"_embedded": {"indexableObject": {"handle": "iris/1", "metadata": {
            "dc.identifier.doi": [{"value": 105}]}}}}]),
        "IRIS : page pleine, total plus grand": resultat([autre] * taille, {"totalElements": taille + 3}),
        "IRIS : page vide, total non nul": resultat([], {"totalElements": 3}),
        "IRIS : total en texte": resultat([], {"totalElements": "0"}),
        "IRIS : total booléen": resultat([], {"totalElements": False}),
        "IRIS : objets en objet": {"_embedded": {"searchResult": {"_embedded": {"objects": {"0": autre}}}}},
        "IRIS : page pleine sans total": resultat([autre] * taille),
    }
    vide = resultat([], {"totalElements": 0})
    sans_noms = {"authorships": [{k: v for k, v in au.items() if k != "author"} for au in base_oa["authorships"]]}
    variantes = [("référence", base_oa, vide, {})]
    variantes += [(nom, w, vide, {}) for nom, w in degradations_oa.items()]
    variantes += [(nom, base_oa, r, {}) for nom, r in degradations_iris.items()]
    # la liste d'auteur·es de la source elle-même, quand OpenAlex ne nomme personne
    variantes += [("noms absents d'OpenAlex, liste de la source en texte", sans_noms, vide, {"authors": "Martin, Paul; Durand, Anne"}),
                  ("noms absents d'OpenAlex, liste de la source vide", sans_noms, vide, {"authors": []}),
                  ("noms absents d'OpenAlex, liste de la source plus courte", sans_noms, vide, {"authors": ["Martin, Paul"]})]
    corpus, par_doi, par_mot = [], {}, {}
    for k, (nom, w, r, champs) in enumerate(variantes):
        i, doi, mot = 40 + k, f"10.1/degrade-{k}", f"zzdeg{k}x"
        corpus.append(pub(i, doi, title=f"Degradation {mot} recherche participative citoyenne essai controle", **champs))
        par_doi[doi] = (nom, w, r)
        par_mot[mot] = r
    ecrire(D / "cs_corpus_publications.json", {"n": len(corpus), "publications": corpus})
    ecrire(D / "essai_carto.json", {"entities": [{"id": "corp-" + p["id"], "type": "publication", "pole": revue.NON_IDENTIFIE}
                                                 for p in corpus]})
    ecrire(D / "retours_scp_overrides.json", {"exclusions": {}})

    def reseau3(url, params=None, **kw):
        if "api.openalex.org/works" in url:
            lot = params["filter"][4:].split("|")
            return {"results": [dict(par_doi[d][1], doi="https://doi.org/" + d) for d in lot
                                if d in par_doi and par_doi[d][1] is not None]}
        q = params.get("query", "")
        for doi, (nom, w, r) in par_doi.items():
            if doi in q:
                return copy.deepcopy(r)
        for mot, r in par_mot.items():
            if mot in q:
                return copy.deepcopy(r)
        return resultat([], {"totalElements": 0})

    code, sortie, d = passer(reseau3)
    noms = {f"pub-{40 + k}": nom for k, (nom, _, _, _) in enumerate(variantes)}
    controle("G1 référence : réponses complètes et lisibles, signée ailleurs → retrait proposé",
             code == 0 and d.get("pub-40") == "hors_perimetre", (code, d.get("pub-40"), sortie[-200:]))
    fautives = [f"{noms[i]} → {d.get(i)}" for i in sorted(noms) if i != "pub-40" and d.get(i) in ("hors_perimetre", None)]
    controle(f"G1 {len(variantes) - 1} réponses dégradées (OpenAlex, IRIS, liste de la source) : aucune ne mène à un retrait",
             code == 0 and not fautives, fautives or sortie[-200:])


# ------------------------------------------------------------------------------------ H. scripts lancés par cron
def partie_h():
    """Les deux scripts du cron, avec un substitut de python3 : enchaînement, alertes, code de sortie, verrou."""
    bac = TMP / "bac"
    bac.mkdir()
    (bac / "python3").write_text('#!/bin/sh\necho "[substitut] $*"\nfor e in $SUBSTITUT_ECHECS; do case "$1" in *"$e") exit 1 ;; '
                                 'esac; done\nexit 0\n', "utf-8")
    (bac / "python3").chmod(0o755)
    verrou_pris = TMP / "bac-verrou"
    verrou_pris.mkdir()
    (verrou_pris / "flock").write_text("#!/bin/sh\nexit 1\n", "utf-8")       # un autre passage tient le verrou
    (verrou_pris / "flock").chmod(0o755)
    auj = datetime.date.today().isoformat()

    def passer(script, echecs="", courriel=False, verrou=False, premier=False):
        shutil.rmtree(D / "logs", ignore_errors=True)
        if not premier:                                         # premier passage d'une instance : ni logs/ ni alertes.log
            (D / "logs").mkdir()
            ecrire(D / "logs" / "alertes.log", "ALERTE 2030-12-31 05:00:00 : alerte d'un passage précédent\n")
        chemin = os.pathsep.join(([str(verrou_pris)] if verrou else []) + [str(bac), "/usr/bin", "/bin"])
        e = {"PATH": chemin, "SUBSTITUT_ECHECS": echecs, "HOME": str(TMP), "LANG": os.environ.get("LANG", "C"), "SCP_INSTANCE": "pilot"}
        if courriel:
            e["SCP_ALERTES_COURRIEL"] = "1"
        r = subprocess.run(["bash", str(H / script)], cwd=TMP, env=e, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        journaux = "".join(f.read_text("utf-8", errors="replace") for f in sorted((D / "logs").glob("*_" + auj + ".log")))
        fichier = D / "logs" / "alertes.log"
        nouvelles = fichier.read_text("utf-8").splitlines()[0 if premier else 1:] if fichier.exists() else []
        return r.returncode, r.stdout + r.stderr, journaux, nouvelles

    code, sortie, journal, alertes = passer("run_daily_vm.sh")
    controle("H quotidien, tout réussit : code 0, six étapes dans l'ordre, aucune alerte, rien sur la sortie",
             code == 0 and alertes == [] and sortie == "" and "=== FIN ===" in journal
             and [x.split()[1] for x in journal.splitlines() if x.startswith("[substitut]")]
             == ["archiver.py", "harvest_allsources_cs.py", "integrate_daily_det.py", "build_cartographie.py", "publier.py", "check_alertes.py"],
             journal[-300:] + sortie)
    for script in ("run_daily_vm.sh", "run_snapshots_vm.sh"):
        code, sortie, journal, alertes = passer(script, premier=True)
        controle(f"H {script}, tout premier passage (ni logs/ ni alertes.log) : code 0, rien sur la sortie ni sur l'erreur",
                 code == 0 and sortie == "" and alertes == [] and "=== FIN ===" in journal, journal[-200:] + sortie)
    code, sortie, journal, alertes = passer("run_daily_vm.sh", echecs="integrate_daily_det.py")
    controle("H quotidien, l'intégration échoue : code 1, ALERTE, ni build ni publication, rien sur la sortie sans réglage",
             code == 1 and len(alertes) == 1 and "ECHEC integrate" in alertes[0] and "build_cartographie.py" not in journal
             and sortie == "", journal[-300:] + sortie)
    code, sortie, journal, alertes = passer("run_daily_vm.sh", echecs="publier.py", courriel=True)
    controle("H SCP_ALERTES_COURRIEL=1 : les alertes de CE passage (pas les anciennes) sortent pour le courriel de cron",
             code == 1 and sortie.count("ALERTE") == 1 and "PUBLICATION REFUSÉE" in sortie and "précédent" not in sortie, sortie)
    code, sortie, journal, alertes = passer("run_daily_vm.sh", verrou=True)
    controle("H quotidien, verrou tenu par un autre passage : annulé, code 1, ALERTE, aucune étape lancée",
             code == 1 and len(alertes) == 1 and "annulé" in alertes[0] and "[substitut]" not in journal, journal[-300:] + sortie)

    code, sortie, journal, alertes = passer("run_snapshots_vm.sh")
    controle("H hebdomadaire, tout réussit : code 0, trois étapes, aucune alerte",
             code == 0 and alertes == [] and journal.count("[substitut]") == 3 and "=== FIN ===" in journal, journal[-300:] + sortie)
    code, sortie, journal, alertes = passer("run_snapshots_vm.sh", echecs="build_snf_grants_scp.py")
    controle("H hebdomadaire, l'instantané FNS échoue : ALERTE dans alertes.log, code 1, les deux autres étapes tournent",
             code == 1 and len(alertes) == 1 and "instantané FNS" in alertes[0] and journal.count("[substitut]") == 3
             and "FIN (1 étape(s) en échec)" in journal, journal[-300:] + sortie)
    code, sortie, journal, alertes = passer("run_snapshots_vm.sh", echecs="harvest_allsources_cs.py build_cordis_scp.py",
                                            courriel=True)
    controle("H hebdomadaire, deux étapes échouent : deux ALERTE, envoyées sur la sortie avec le réglage de courriel",
             code == 1 and len(alertes) == 2 and sortie.count("ALERTE") == 2, sortie[-300:])
    code, sortie, journal, alertes = passer("run_snapshots_vm.sh", verrou=True)
    controle("H hebdomadaire, verrou tenu : annulé, code 1, ALERTE, aucune étape lancée",
             code == 1 and len(alertes) == 1 and "annulé" in alertes[0] and "[substitut]" not in journal, journal[-300:] + sortie)
    # déploiement en cours, ou interrompu sans avoir pu se restaurer : verrou de déploiement laissé en place
    (D / "backups" / ".deploiement-en-cours").mkdir(parents=True, exist_ok=True)
    try:
        for script in ("run_daily_vm.sh", "run_snapshots_vm.sh"):
            code, sortie, journal, alertes = passer(script)
            controle(f"H {script}, verrou de déploiement présent : passage annulé, code 1, ALERTE, aucune étape lancée",
                     code == 1 and len(alertes) == 1 and "déploiement" in alertes[0] and "[substitut]" not in journal,
                     journal[-300:] + sortie)
    finally:
        shutil.rmtree(D / "backups" / ".deploiement-en-cours", ignore_errors=True)



# ------------------------------------------------------------------------- I. passe de jugement (appliquer_jugements.py)
def partie_i():
    """Revue du déjà-publié : un retrait (ECARTER) s'écrit dans les corrections tracées, jamais dans les sources."""
    for nom in ("cs_corpus_publications.json", "cs_media_evenements.json", "cartographie_donnees.json",
                "retours_scp_overrides.json", "cs_allsources_ecartes.json"):
        shutil.copyfile(FIXTURES / nom, D / nom)
    ecrire(D / "cs_allsources_candidats.json", {"candidats": {}})
    corpus, media = lire(D / "cs_corpus_publications.json"), lire(D / "cs_media_evenements.json")
    pub = next(x for x in corpus["publications"] if x.get("url") and x.get("id") and x.get("scp_tier") != "ECARTER")
    # un niveau mal orthographié vaudrait « garder » : le fichier entier est refusé, rien n'est écrit
    avant = {n: (D / n).read_bytes() for n in ("cs_corpus_publications.json", "retours_scp_overrides.json")}
    ecrire(D / "essai_jugements.json", {"revue_publie": [{"url": pub["url"], "tier": "Ecarter", "motif": "faute de frappe"}]})
    code, sortie = lancer(H, "appliquer_jugements.py", str(D / "essai_jugements.json"))
    controle("I niveau inconnu (« Ecarter ») : fichier de jugements refusé, code non nul, rien n'est écrit",
             code != 0 and "niveau inconnu" in sortie and all((D / n).read_bytes() == b for n, b in avant.items()),
             (code, sortie[-200:]))
    med = next(x for x in media["items"] if x.get("url") and x.get("scp_tier") not in ("ECARTER", "LIMITE"))
    ecrire(D / "essai_jugements.json", {"revue_publie": [
        {"url": pub["url"], "tier": "ECARTER", "motif": "rien de participatif (essai)"},
        {"url": med["url"], "tier": "LIMITE", "motif": "participation à préciser (essai)"}]})
    code, sortie = lancer(H, "appliquer_jugements.py", str(D / "essai_jugements.json"))
    corpus2, media2, ov = lire(D / "cs_corpus_publications.json"), lire(D / "cs_media_evenements.json"), lire(D / "retours_scp_overrides.json")
    pub2 = next(x for x in corpus2["publications"] if x.get("id") == pub["id"])
    med2 = next(x for x in media2["items"] if x.get("url") == med["url"])
    cid = f"corp-{pub['id']}"
    controle("I revue_publie ECARTER : surcharge tracée (catégorie ecartes_tri_pertinence, motif daté), source intacte",
             code == 0 and (ov["exclusions"].get(cid) or {}).get("categorie") == "ecartes_tri_pertinence"
             and "rien de participatif (essai)" in ov["exclusions"][cid].get("motif", "") and pub2 == pub, sortie[-300:])
    controle("I revue_publie LIMITE : verdict du tri dans la source (ancien niveau et motif gardés), aucune surcharge",
             med2.get("scp_tier") == "LIMITE" and med2.get("scp_tier_avant") == med.get("scp_tier")
             and "participation à préciser" in med2.get("tier_motif", "")
             and not any("participation à préciser" in str(v) for v in ov["exclusions"].values()), med2.get("tier_motif"))
    shutil.rmtree(D / "web", ignore_errors=True)
    code, sortie = lancer(H, "build_cartographie.py", env={"SCP_DATE_STATUT": "2031-01-02"})
    excl = {x["id"]: x for x in lire(D / "web" / "data" / "exclusions.json").get("exclusions", [])} if code == 0 else {}
    cartes = {e["id"] for e in lire(D / "web" / "data" / "cartographie.json")["entities"]} if code == 0 else set()
    controle("I après le build : la fiche est retirée et figure, avec son motif, parmi les écartées du tri de pertinence",
             code == 0 and cid not in cartes and (excl.get(cid) or {}).get("categorie") == "ecartes_tri_pertinence"
             and "rien de participatif (essai)" in (excl.get(cid) or {}).get("motif", ""), (excl.get(cid), sortie[-200:]))

    # médias : l'outil doit viser les identifiants que le build donne aux cartes, y compris aux enregistrements en double
    sys.path.insert(0, str(H))
    import importlib
    import appliquer_jugements as aj
    importlib.reload(aj)
    media3 = lire(D / "cs_media_evenements.json")
    ids_outil = set(filter(None, aj.ids_medias(media3["items"])))
    cartes_media = {e["id"] for e in lire(D / "web" / "data" / "cartographie.json")["entities"] if str(e["id"]).startswith("med-")}
    controle("I identifiants des médias : chaque carte média du build a l'identifiant que calcule l'outil de jugement",
             cartes_media and cartes_media <= ids_outil, sorted(cartes_media - ids_outil)[:5])
    publie = next(m for m in media3["items"] if m.get("url") and m.get("scp_tier") != "ECARTER"
                  and aj.ids_medias([m])[0] in cartes_media and m.get("url") != med["url"])
    media3["items"].append(dict(publie))                        # second enregistrement EXACT de la même adresse
    ecrire(D / "cs_media_evenements.json", media3)
    ecrire(D / "essai_jugements.json", {"revue_publie": [{"url": publie["url"], "tier": "ECARTER", "motif": "doublon d'essai"}]})
    code, sortie = lancer(H, "appliquer_jugements.py", str(D / "essai_jugements.json"))
    shutil.rmtree(D / "web", ignore_errors=True)
    code2, sortie2 = lancer(H, "build_cartographie.py", env={"SCP_DATE_STATUT": "2031-01-02"})
    base = aj.ids_medias([publie])[0]
    restantes = sorted(e["id"] for e in lire(D / "web" / "data" / "cartographie.json")["entities"]
                       if str(e["id"]).startswith(base)) if code2 == 0 else ["build en échec"]
    controle("I ECARTER d'un média enregistré deux fois : les deux enregistrements sont retirés (aucun ne reste publié)",
             code == 0 and restantes == [], (restantes, sortie[-150:]))


# ------------------------------------------------------------------------------------------------ J. données et code
def partie_j():
    """Rien ne s'écrit dans le code ; archives quotidiennes ; une installation neuve part de données vides."""
    maintenant = {p.relative_to(H).as_posix(): p.read_bytes() for p in H.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    controle("J toute la suite (moisson, intégration, build, publication, revue, jugements) n'a rien écrit dans le code",
             maintenant == CODE_INITIAL, sorted(set(maintenant) ^ set(CODE_INITIAL))[:8]
             + [k for k in maintenant if k in CODE_INITIAL and maintenant[k] != CODE_INITIAL[k]][:8])
    neuf = TMP / "data-neuve"
    e = {"SCP_DATA": str(neuf)}
    code, sortie = lancer(H, "-m", "instance", "init", env=e)
    code2, sortie2 = lancer(H, "build_cartographie.py", env=e)
    controle("J installation neuve : init puis build réussissent sur des données vides, sans alerte d'annexe absente",
             code == 0 and code2 == 0 and "absente" not in sortie2, sortie + sortie2[-300:])
    ecrire(neuf / "cs_corpus_publications.json", {"n": 1, "publications": [{"id": "pub-1", "title": "x"}]})
    (neuf / "statuts_projets.json").unlink()
    code, sortie = lancer(H, "-m", "instance", "init", env=e)
    controle("J init ne remplace jamais un fichier, recrée seulement ce qui manque", code == 0 and "created statuts_projets.json" in sortie
             and lire(neuf / "cs_corpus_publications.json")["n"] == 1 and sortie.count(".json") == 1, sortie)
    code, sortie = lancer(H, "-m", "instance", "init", env={"SCP_DATA": str(TMP / "scp" / "donnees")})
    controle("J un dossier de données dans le dossier servi est refusé", code == 1 and "public" in sortie
             and not (TMP / "scp" / "donnees").exists(), sortie)
    code, sortie = lancer(H, "archiver.py", env=e)
    auj = datetime.date.today()
    archive = neuf / "backups" / "archives" / f"donnees-{auj}.tgz"
    import tarfile
    with tarfile.open(archive) as t:
        noms = set(t.getnames())
    controle("J archive du jour : données et corrections, ni journaux, ni build, ni archives", code == 0
             and {"cs_corpus_publications.json", "retours_scp_overrides.json"} <= noms
             and not any(n.split("/")[0] in ("logs", "web", "backups", "snapshots") for n in noms), sorted(noms))
    controle("J archive lisible par le seul compte du service", archive.stat().st_mode & 0o077 == 0, oct(archive.stat().st_mode))
    sain = archive.read_bytes()
    ecrire(neuf / "cs_corpus_publications.json", "{ tronqué")
    code, sortie = lancer(H, "archiver.py", env=e)
    controle("J source illisible : archive refusée (code 1), celle d'avant reste, aucun fichier temporaire", code == 1
             and archive.read_bytes() == sain and not list(archive.parent.glob("*.tmp")), sortie)
    archive.write_bytes(sain[:len(sain) // 2])
    code, sortie = lancer(H, "archiver.py", "--verifier", str(archive), env=e)
    controle("J archive tronquée : vue par --verifier", code == 1, sortie)
    sys.path.insert(0, str(H))
    import archiver
    jours = [auj - datetime.timedelta(days=i) for i in range(500)]
    noms = [f"donnees-{d}.tgz" for d in jours]
    effaces = set(archiver.a_effacer(noms + ["notes.txt", "donnees-x.tgz", "donnees-2026-02-31.tgz"], auj))
    gardes = [n for n in noms if n not in effaces]
    controle("J rétention : 14 derniers jours et un par mois sur un an, rien d'étranger effacé",
             set(noms[:14]) <= set(gardes) and 24 <= len(gardes) <= 26 and effaces <= set(noms), len(gardes))


try:
    for partie in (partie_a, partie_b, partie_c, partie_d, partie_e, partie_f, partie_g, partie_h, partie_i, partie_j):
        try:
            partie()
        except Exception as exc:                                # noqa: BLE001 — une partie qui plante est un échec, pas un arrêt
            import traceback
            controle(f"{partie.__name__} : exception", False, f"{exc.__class__.__name__} : {exc}")
            traceback.print_exc()
finally:
    if os.environ.get("SCP_GARDER") == "1":
        print(f"copie gardée : {TMP}")
    else:
        shutil.rmtree(TMP, ignore_errors=True)

print(f"\nBILAN pipeline (garde-fou, intégration, alertes, publication, build, revue, scripts du cron) : {N['OK']} OK, {N['KO']} KO, 0 SAUT "
      f"(sur {N['OK'] + N['KO']} contrôles)")
sys.exit(1 if N["KO"] else 0)
