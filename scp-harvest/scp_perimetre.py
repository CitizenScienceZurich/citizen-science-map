#!/usr/bin/env python3
"""Garde-fou de périmètre : une publication n'est publiée automatiquement que si son rattachement à une organisation de
l'institution est ATTESTÉ.

Périmètre = les organisations des listes de l'institution (identifiants ROR et noms de son instance.toml). Les noms à
exclure (institutions voisines) viennent de la même configuration. Le dépôt institutionnel se règle dans instance.toml [repository] (`IRIS_API`
vide) : les preuves n° 2 et 4 ci-dessous sont désactivées jusqu'à l'écriture d'un adaptateur.

Pourquoi (incident de novembre 2026, sur l'instance d'origine)
--------------------------------------------------------------
Le périmètre d'une publication moissonnée était tenu pour garanti dès que la source filtrait, de son côté, sur
l'identifiant ROR de l'institution. Pendant deux jours, l'API d'OpenAIRE a rendu sous cet identifiant des articles signés
ailleurs : 98 ont reçu le verdict `fort` et le cron les a publiés ; 93 ont dû être retirés dix jours plus tard. Rien ne
vérifiait ce que la source affirmait.

Règle
-----
Le verdict `fort` d'une PUBLICATION (destinations `corpus` et `data`) ne vaut publication automatique que si un
lien avec l'institution est attesté. Les preuves, dans l'ordre où elles sont cherchées :

  1. l'affiliation relevée par le moissonneur dans la source nomme une institution du périmètre (identifiant
     ROR ou nom complet) ;
  2. la publication vient du dépôt institutionnel (`LANES_IRIS`, `SOURCE_DEPOT`, lien `_RX_LIEN_IRIS`) — désactivée
     sans dépôt réglé ;
  3. OpenAlex, interrogé par DOI, rattache au moins un·e auteur·e à une institution du périmètre (identifiant
     ROR), ou le texte d'affiliation imprimé dans la publication en nomme une ;
  4. à défaut, une notice du dépôt décrit la même publication : même DOI, ou titre quasi identique recoupé par
     l'année ou par un·e auteur·e — désactivée sans dépôt réglé.

Ce qu'atteste une notice du dépôt : un LIEN avec l'institution, pas une affiliation à la date de parution. Des
chercheur·es y versent aussi des travaux signés avant leur arrivée ; un dépôt peut marquer ces notices « external ». Le
garde-fou les accepte et en garde la trace dans la preuve.

Sans preuve, la publication n'est PAS écartée : son verdict passe à `limite` et elle attend le jugement humain
de la passe « lance », avec le motif. `scp_perimetre.statut` distingue :

  atteste        une preuve ci-dessus (`preuve` la nomme) ;
  non_confirme   OpenAlex connaît les affiliations, aucune n'est du périmètre (`institutions` les cite) ;
  inconnu        ni preuve ni affiliation connue, ou vérification impossible aujourd'hui (`raison` le dit).

Le garde-fou échoue « fermé » : sans preuve, pas de publication automatique. Quand OpenAlex ou IRIS ne
répondent pas, ou rendent autre chose que ce qui est attendu, ils n'attestent rien ce jour-là — et ne valent
jamais preuve d'absence ; la publication est revue au passage suivant.

Les médias et les projets ne sont pas vérifiés par ce garde-fou : leur périmètre vient du critère de pertinence
(`scp_pertinence` : une organisation nommée, ou une requête limitée à l'institution).

Bornes : au plus MAX_IRIS recherches de notice par passage, les publications jamais cherchées d'abord, puis les plus
anciennement cherchées (état tenu par la moisson dans logs/iris_dernieres_recherches.json) ;
arrêt après deux recherches sans réponse, après MAX_PANNES lots OpenAlex sans réponse, et au bout de
BUDGET_IRIS_S ou BUDGET_OPENALEX_S secondes. Ce qui n'a pas été vérifié reste non attesté.

Essais hors ligne : tests/test_perimeter.py.
"""
from __future__ import annotations

import datetime
import difflib
import re
import time
import unicodedata

from instance import runtime as rt
import people

# Identifiant ROR → nom affiché dans les motifs. Le filtre des requêtes OpenAlex et le périmètre du rebond de citations en
# sont dérivés.
ROR_PERIMETRE = {o.ror: o.name for o in rt.INST.organisations if o.ror}

# Dépôt institutionnel de type DSpace (instance.toml [repository]) : sans `api`, aucun — ni recherche de notice, ni preuve
# par le dépôt (preuves n° 2 et 4).
_DEPOT = rt.INST.data.get("repository", {})
IRIS_API = _DEPOT.get("api", "")
IRIS_CONFIGURATION = _DEPOT.get("configuration", "")
IRIS_LIEN = _DEPOT.get("record_url", "")
LANES_IRIS: set = set(_DEPOT.get("lanes", []))
SOURCE_DEPOT = _DEPOT.get("source", "")
# Champ par lequel le dépôt distingue les travaux de l'institution (« internal ») des travaux signés ailleurs que
# leurs auteur·es y ont versés (« external »).
IRIS_CHAMP_INSTITUTION = _DEPOT.get("institution_field", "")
_RX_LIEN_IRIS = (re.compile(r"https?://" + re.escape(re.sub(r"^https?://", "", IRIS_LIEN).split("/")[0]) + "/", re.I)
                 if IRIS_LIEN else re.compile(r"(?!)"))     # aucun dépôt : aucun lien ne compte comme notice
# Toute preuve par le dépôt commence par ce préfixe : revue_perimetre.py les reconnaît ainsi.
PREFIXE_PREUVE_DEPOT = "notice du dépôt"
PREUVE_IRIS = "notice du dépôt institutionnel"
PREUVE_IRIS_EXTERNE = "notice du dépôt institutionnel, marquée « external » : travail signé ailleurs"
BUCKETS_PUBLICATION = ("corpus", "data")
LOT_DOI = 40                                            # DOI par requête OpenAlex (même taille que les résumés)
MAX_PANNES = 2                                          # lots consécutifs sans réponse d'OpenAlex avant d'arrêter
TAILLE_RECHERCHE_IRIS = 20                              # notices demandées par recherche (titre : beaucoup d'homonymes)
MAX_IRIS = 60                                           # publications cherchées dans IRIS par passage (2 requêtes chacune)
BUDGET_OPENALEX_S = 600                                 # durée maximale de la vérification par DOI, en secondes
BUDGET_IRIS_S = 300                                     # durée maximale de la recherche de notices, en secondes
AUTEURS_TRONQUES = 100                                  # une liste OpenAlex ne rend que les 100 premiers auteur·es
SIMILARITE_TITRE = 0.93                                 # titre de la notice et de la publication quasi identiques
SIMILARITE_SEULE = 0.985                                # … sans année ni auteur·e pour recouper : presque à la lettre
# Vérification impossible AUJOURD'HUI (et non : rien à vérifier).
RAISON_MUET = "OpenAlex n'a pas répondu"
RAISON_INDISPONIBLE = "OpenAlex indisponible (quota ou panne)"


def institution_du_perimetre(texte: str | None) -> str | None:
    """Nom de la première organisation de l'institution nommée dans un texte d'affiliation, sinon None."""
    if not texte or not isinstance(texte, str):
        return None
    texte = " ".join(texte.split())                     # espaces multiples, sauts de ligne, espaces insécables
    found = rt.INST.matcher.in_text(texte)
    return found[0].name if found else None


def norm_doi(doi: str | None) -> str:
    return (doi if isinstance(doi, str) else "").lower().replace("https://doi.org/", "").replace("http://doi.org/", "").strip()


def filtre_ror_openalex() -> str:
    """Filtre OpenAlex « au moins un·e auteur·e d'une institution du périmètre »."""
    if not ROR_PERIMETRE:
        return ""
    return "institutions.ror:" + "|".join(f"https://ror.org/{r}" for r in ROR_PERIMETRE)


def _vient_du_depot(item: dict) -> bool:
    """L'item a été moissonné DANS le dépôt institutionnel (lane ou libellé de source IRIS)."""
    return ((item.get("harvest_lane") or "") in LANES_IRIS
            or bool(SOURCE_DEPOT and str(item.get("source") or "").startswith(SOURCE_DEPOT)))


def preuve_affiliation(item: dict) -> str | None:
    """Preuve n° 1 : affiliation du périmètre relevée par le moissonneur dans la source (sans réseau), sinon None.
    Ne vaut pas pour un item moissonné dans le dépôt : son champ `affiliation` y porte les unités ACTUELLES des
    contributeur·rices pas l'affiliation déclarée dans la publication."""
    if _vient_du_depot(item):
        return None
    for ror in item.get("affiliation_ror") or []:
        if isinstance(ror, str) and ror.rsplit("/", 1)[-1] in ROR_PERIMETRE:
            return f"affiliation relevée dans la source : {ROR_PERIMETRE[ror.rsplit('/', 1)[-1]]}"
    nom = institution_du_perimetre(item.get("affiliation"))
    if nom:
        return f"affiliation relevée dans la source : {nom}"
    return None


def dans_le_depot(item: dict) -> bool:
    """La publication vient du dépôt institutionnel : lane, libellé de source ou lien IRIS. Toujours faux quand
    aucun dépôt n'est réglé (IRIS_API vide)."""
    return bool(IRIS_API) and (_vient_du_depot(item) or bool(_RX_LIEN_IRIS.match(str(item.get("url") or ""))))


def notice_externe(meta) -> bool:
    """Les métadonnées d'une notice IRIS la disent-elles « external » (travail signé hors de l'institution) ?"""
    champ = meta.get(IRIS_CHAMP_INSTITUTION) if isinstance(meta, dict) else None
    vals = {str(x.get("value") or "").strip().lower() for x in (champ if isinstance(champ, list) else [])
            if isinstance(x, dict)}
    return "external" in vals and "internal" not in vals


def preuve_depot(item: dict) -> str | None:
    """Preuve n° 2 : l'item vient du dépôt institutionnel (sans réseau), sinon None. La marque « external » de
    la notice, relevée par les lanes (`depot_externe`), reste lisible dans le libellé de la preuve."""
    if not dans_le_depot(item):
        return None
    return PREUVE_IRIS_EXTERNE if item.get("depot_externe") else PREUVE_IRIS


def preuve_locale(item: dict) -> str | None:
    """Ce que l'item porte sans réseau : une affiliation du périmètre, sinon sa présence dans le dépôt."""
    return preuve_affiliation(item) or preuve_depot(item)


def _liste(v) -> list:
    """Valeur d'un champ qui devrait être une liste : la liste, [v] pour un objet ou un texte seul, [] pour rien."""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _openalex_lisible(work: dict) -> bool:
    """Chaque champ que lit `lire_openalex` a-t-il la forme attendue ? Listes d'objets, textes ou rien. Sinon la notice
    n'est pas lue en entier : elle peut encore attester, jamais conclure « signée ailleurs »."""
    def texte_ou_rien(v):
        return v is None or isinstance(v, str)
    auteurs = work.get("authorships")
    if auteurs is None:
        return True
    if not isinstance(auteurs, list):
        return False
    for au in auteurs:
        if not isinstance(au, dict):
            return False
        a = au.get("author")
        if a is not None and not (isinstance(a, dict) and texte_ou_rien(a.get("display_name"))):
            return False
        insts = au.get("institutions")
        if insts is not None and not (isinstance(insts, list) and all(
                isinstance(i, dict) and texte_ou_rien(i.get("ror")) and texte_ou_rien(i.get("display_name")) for i in insts)):
            return False
        bruts = au.get("raw_affiliation_strings")
        if bruts is not None and not (isinstance(bruts, list) and all(isinstance(b, str) for b in bruts)):
            return False
    return True


def lire_openalex(work) -> dict:
    """Notice OpenAlex (champ `authorships`) → {statut, preuve | institutions | raison}. Une notice mal formée
    (un élément qui n'est pas un objet, un texte à la place d'une liste…) peut encore attester par ce qui s'y lit,
    mais ne conclut jamais « signée ailleurs » : elle rend alors `inconnu`.

    « Non confirmé » (signée ailleurs) exige au moins une INSTITUTION identifiée par OpenAlex (ROR ou nom). Les textes
    d'affiliation imprimés (`raw_affiliation_strings`) servent seulement à attester : OpenAlex y range parfois autre
    chose qu'une affiliation (le début du titre, « View further author information »), et un texte qui ne nomme pas
    le périmètre ne dit donc pas que la publication est signée ailleurs."""
    if not isinstance(work, dict):
        return {"statut": "inconnu", "raison": "notice OpenAlex illisible"}
    # Lecture tolérante pour ATTESTER (une preuve lisible reste une preuve), stricte pour conclure « signée ailleurs » :
    # si un seul champ lu n'a pas la forme attendue, la notice n'est pas lue en entier et rien de négatif n'est conclu.
    entiere = _openalex_lisible(work)
    auteurs = [au for au in _liste(work.get("authorships")) if isinstance(au, dict)]
    vues: list[str] = []
    a_des_affiliations = textes = False
    connues: set[str] = set()           # institutions distinctes (ROR, à défaut nom), nommées ou non
    noms_auteurs: list[str] = []
    sans_affiliation = 0                  # auteur·es sans institution identifiée (ROR ou nom)
    for au in auteurs:
        nom_auteur = (au.get("author") or {}).get("display_name") if isinstance(au.get("author"), dict) else None
        if isinstance(nom_auteur, str) and nom_auteur.strip():
            noms_auteurs.append(nom_auteur.strip())
        for inst in _liste(au.get("institutions")):
            if not isinstance(inst, dict):
                continue
            ror = inst.get("ror").rsplit("/", 1)[-1].strip() if isinstance(inst.get("ror"), str) else ""
            nom = inst.get("display_name").strip() if isinstance(inst.get("display_name"), str) else ""
            if not ror and not nom:
                continue                    # objet vide ou sans nom ni ROR : ce n'est pas une affiliation connue
            a_des_affiliations = True
            if ror in ROR_PERIMETRE:
                return {"statut": "atteste", "preuve": f"OpenAlex : auteur·e rattaché·e à {ROR_PERIMETRE[ror]}"}
            du_perimetre = institution_du_perimetre(nom) if nom else None   # institution nommée, sans ROR du périmètre
            if du_perimetre:
                return {"statut": "atteste", "preuve": f"OpenAlex : auteur·e rattaché·e à {du_perimetre}"}
            connues.add(ror or nom.lower())
            if nom and nom not in vues:
                vues.append(nom)
        for brut in _liste(au.get("raw_affiliation_strings")):
            if not isinstance(brut, str) or not brut.strip():
                continue
            textes = True
            nom = institution_du_perimetre(brut)
            if nom:
                return {"statut": "atteste", "preuve": f"affiliation imprimée dans la publication : {nom}"}
        # « sans affiliation connue » : aucune institution identifiée. Un texte d'affiliation qui ne nomme pas le
        # périmètre ne compte pas : il ne dit pas que l'auteur·e est ailleurs (voir plus haut).
        if not any(isinstance(i, dict) and any(isinstance(i.get(k), str) and i[k].strip() for k in ("ror", "display_name"))
                   for i in _liste(au.get("institutions"))):
            sans_affiliation += 1
    if not entiere:
        return {"statut": "inconnu", "raison": "notice OpenAlex en partie illisible (un champ n'a pas la forme attendue) : "
                                               "aucune conclusion négative"}
    if not a_des_affiliations:
        return {"statut": "inconnu", "raison": "aucune institution identifiée par OpenAlex (affiliations en texte seulement)"
                if textes else "aucune affiliation enregistrée dans OpenAlex"}
    if len(auteurs) >= AUTEURS_TRONQUES:
        # Une requête de liste ne rend que les 100 premiers auteur·es : on ne peut pas conclure pour les suivant·es.
        return {"statut": "inconnu", "raison": f"plus de {AUTEURS_TRONQUES - 1} auteur·es : liste tronquée par OpenAlex"}
    # quatre noms suffisent pour un motif ; le nombre total dit si la liste est complète (« notamment » sinon)
    # noms des auteur·es (pour chercher des homonymes de personnes recensées) ; combien n'ont aucune affiliation connue
    return {"statut": "non_confirme", "institutions": vues[:4], "n_institutions": len(connues),
            "auteurs": noms_auteurs, "n_auteurs": len(auteurs), "n_sans_affiliation": sans_affiliation}


def _requete(dois: list[str], http_get_json, mailto: str, pause: float):
    """Notices OpenAlex d'un lot de DOI, ou None si la requête a échoué (panne, quota épuisé, lot refusé)."""
    params = {"filter": "doi:" + "|".join(dois), "per-page": 100, "select": "doi,authorships"}
    if mailto:
        params["mailto"] = mailto
    data = http_get_json(rt.endpoint("openalex"), params=params, timeout=30, retries=2)
    if pause:
        time.sleep(pause)
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        return [w for w in data["results"] if isinstance(w, dict)]
    return None


def _lot(dois: list[str], http_get_json, mailto: str, pause: float, deja_refuse: bool = False):
    """→ (notices, DOI restés sans réponse). `deja_refuse` : ce lot vient d'être demandé et refusé.

    Un DOI mal formé fait refuser tout son lot (400). On coupe alors le lot en deux pour isoler le fautif, sans
    quoi les 39 publications qui l'accompagnent deviendraient « inconnues ». Mais on ne poursuit dans une moitié
    en échec que si l'AUTRE a répondu : deux moitiés en échec, c'est une panne d'OpenAlex, pas un DOI mal
    formé, et il ne faut pas multiplier les requêtes (chacune peut attendre jusqu'à une minute).
    """
    if not deja_refuse:
        notices = _requete(dois, http_get_json, mailto, pause)
        if notices is not None:
            return notices, []
    if len(dois) <= 1:
        return [], list(dois)
    milieu = len(dois) // 2
    gauche, droite = dois[:milieu], dois[milieu:]
    rg, rd = _requete(gauche, http_get_json, mailto, pause), _requete(droite, http_get_json, mailto, pause)
    if rg is None and rd is None:
        return [], list(dois)
    if rg is None:
        rg, muets = _lot(gauche, http_get_json, mailto, pause, deja_refuse=True)
        return rg + rd, muets
    if rd is None:
        rd, muets = _lot(droite, http_get_json, mailto, pause, deja_refuse=True)
        return rg + rd, muets
    return rg + rd, []


def verifier_openalex(dois, http_get_json, mailto: str = "", pause: float = 0.2,
                      duree_max: float = BUDGET_OPENALEX_S) -> dict:
    """{doi normalisé: {statut, …}} pour chaque DOI demandé. `inconnu` si OpenAlex ne connaît pas le DOI, s'il
    n'a pas répondu, ou si le DOI ne peut pas entrer dans une requête. Après MAX_PANNES lots consécutifs sans
    aucune réponse, ou `duree_max` secondes, les lots suivants ne sont plus demandés."""
    demandes = {norm_doi(d) for d in dois if norm_doi(d)}
    # Un DOI contenant « | », « , » ou une espace casserait la syntaxe du filtre : on ne l'envoie pas.
    propres = sorted(d for d in demandes if not re.search(r"[|,\s]", d))
    out: dict = {}
    sans_reponse: set = set()
    pannes = 0
    debut = time.monotonic()
    for i in range(0, len(propres), LOT_DOI):
        lot = propres[i:i + LOT_DOI]
        if pannes >= MAX_PANNES or time.monotonic() - debut > duree_max:
            sans_reponse.update(lot)
            continue
        notices, muets = _lot(lot, http_get_json, mailto, pause)
        sans_reponse.update(muets)
        pannes = pannes + 1 if len(muets) == len(lot) else 0
        for w in notices:
            cle = norm_doi(w.get("doi"))
            if cle:
                out[cle] = lire_openalex(w)
                tied = people.from_openalex(w)        # auteur·es rattaché·es à une organisation des listes (people.py)
                if tied:
                    out[cle]["auteurs_lies"] = tied
    for d in demandes:
        if d in out:
            continue
        raison = (RAISON_MUET if d in sans_reponse
                  else "DOI absent d'OpenAlex" if d in propres else "DOI inexploitable dans une requête")
        out[d] = {"statut": "inconnu", "raison": raison}
    return out


def _titre_norm(s: str | None) -> str:
    s = re.sub(r"<[^>]+>|&[a-z]+;", " ", s if isinstance(s, str) else "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _annee(x) -> int | None:
    m = re.search(r"(?:19|20)\d{2}", str(x or ""))
    return int(m.group(0)) if m else None


def _nom_et_initiale(n):
    """(nom de famille normalisé, initiale du prénom ou "") d'un·e auteur·e écrit·e « Prénom Nom », « Nom, Prénom »
    ou « Nom PN » ; None si le nom est illisible."""
    if not isinstance(n, str) or not n.strip():
        return None
    if "," in n:
        fam, reste = n.split(",", 1)
    else:
        mots = n.split()
        fam, reste = mots[-1], " ".join(mots[:-1])
        if len(mots) > 1 and len(fam.strip(".")) <= 3 and fam.strip(".").isupper():
            fam, reste = mots[0], " ".join(mots[1:])    # « Exemplaire JG » : les initiales sont à la fin
    fam = _titre_norm(fam)
    return (fam, _titre_norm(reste)[:1]) if len(fam) >= 2 else None


def _noms_famille(noms) -> set:
    """Noms de famille normalisés d'une liste d'auteur·es."""
    return {x[0] for x in map(_nom_et_initiale, noms if isinstance(noms, (list, tuple)) else []) if x}


def memes_personnes(auteurs, personnes) -> list:
    """Personnes de la liste `personnes` qu'un·e des auteur·es pourrait être : même nom de famille et même
    initiale de prénom (ou initiale inconnue d'un côté). → leurs noms, tels que donnés, triés."""
    connus = [(x, str(p).strip()) for p in (personnes if isinstance(personnes, (list, tuple)) else [])
              for x in [_nom_et_initiale(p)] if x]
    out = set()
    for a in map(_nom_et_initiale, auteurs if isinstance(auteurs, (list, tuple)) else []):
        if a:
            out.update(nom for c, nom in connus if a[0] == c[0] and (not a[1] or not c[1] or a[1] == c[1]))
    return sorted(out)


def _meme_publication(item: dict, meta: dict) -> bool:
    """La notice du dépôt (ses métadonnées) décrit-elle la même publication que l'item ? Un titre quasi
    identique ne suffit pas : deux articles d'une même série ne diffèrent parfois que d'un mot. On refuse donc
    toute notice qui porte un AUTRE DOI, une autre année (à un an près) ou des auteur·es sans nom commun, et
    l'on n'accepte un titre seul — ni année ni auteur·e à recouper — que s'il est presque identique à la lettre."""
    def valeurs(cle):
        return [x.get("value") for x in (meta.get(cle) or []) if isinstance(x, dict) and isinstance(x.get("value"), str)]

    titre = _titre_norm(item.get("title"))
    if len(titre) < 25:
        return False
    ratio = max((difflib.SequenceMatcher(None, titre, _titre_norm(v)).ratio() for v in valeurs("dc.title")), default=0.0)
    if ratio < SIMILARITE_TITRE:
        return False
    doi = norm_doi(item.get("doi"))
    dois = {norm_doi(v) for v in valeurs("dc.identifier.doi")} - {""}
    if doi and dois and doi not in dois:
        return False                                    # la notice est celle d'une autre publication
    an_item, an_notice = _annee(item.get("year") or item.get("date")), _annee(next(iter(valeurs("dc.date.issued")), None))
    if an_item and an_notice and abs(an_item - an_notice) > 1:
        return False
    fam_item, fam_notice = _noms_famille(item.get("authors")), _noms_famille(valeurs("dc.contributor.author"))
    if fam_item and fam_notice and not (fam_item & fam_notice):
        return False
    recoupe = bool(an_item and an_notice) or bool(fam_item and fam_notice)
    return recoupe or ratio >= SIMILARITE_SEULE


def notice_iris(item: dict, http_get_json, pause: float = 1.0):
    """Notice IRIS de la publication → (lien | None, recherche aboutie ?). Voir `notice_iris_detail`."""
    lien, abouti, _externe, _joignable = notice_iris_detail(item, http_get_json, pause)
    return lien, abouti


def notice_iris_detail(item: dict, http_get_json, pause: float = 1.0):
    """Cherche la publication dans IRIS → (lien de la notice | None, recherche aboutie ?, notice « external » ?,
    IRIS joignable ?). « Aboutie » = toutes les requêtes faites ont reçu un résultat de recherche ; « joignable » =
    au moins une. Une requête refusée pour CETTE publication (DOI aux caractères inattendus, par exemple) laisse la
    recherche non aboutie sans dire qu'IRIS est en panne.

    DOI exact d'abord ; sinon les premiers mots du titre, la notice n'étant retenue que si elle décrit bien la
    même publication (`_meme_publication`) — jamais « la plus proche ». `False` en second = IRIS n'a pas
    répondu, ou a rendu autre chose qu'un résultat de recherche : ce n'est pas une absence de notice, et
    l'appelant ne doit pas en conclure que la publication est hors périmètre.
    """
    if not IRIS_API:
        return None, True, False, True
    try:
        return _notice_iris_detail(item, http_get_json, pause)
    except Exception:                                   # noqa: BLE001 — réponse d'un type imprévu : inexploitable
        return None, False, False, False


def _dict(x, cle):
    """x[cle] si x est un objet et que la valeur en est un aussi, sinon None (réponses d'API au schéma imprévu)."""
    v = x.get(cle) if isinstance(x, dict) else None
    return v if isinstance(v, dict) else None


# Champs d'une notice que le garde-fou lit (rapprochement, marque « external ») : chacun, s'il est présent, doit
# être une liste d'objets {"value": texte}. Une notice dont l'un d'eux a une autre forme ne peut pas être lue.
CHAMPS_NOTICE = ("dc.identifier.doi", "dc.title", "dc.date.issued", "dc.contributor.author")   # + IRIS_CHAMP_INSTITUTION


def _notice_lisible(obj) -> bool:
    """Un objet de résultat IRIS porte-t-il une notice lisible : objet indexé, métadonnées, et chaque champ utilisé
    (`CHAMPS_NOTICE`) absent ou de la forme attendue ? Une notice aux valeurs d'une autre forme (chaînes, nombres)
    n'est pas une notice vide : elle rend la recherche non aboutie, jamais « aucune notice »."""
    meta = _dict(_dict(_dict(obj, "_embedded"), "indexableObject"), "metadata")
    if meta is None:
        return False
    for champ in CHAMPS_NOTICE + (IRIS_CHAMP_INSTITUTION,):
        v = meta.get(champ)
        if v is not None and not (isinstance(v, list)
                                  and all(isinstance(x, dict) and isinstance(x.get("value"), str) for x in v)):
            return False
    return True


def _notice_iris_detail(item: dict, http_get_json, pause: float):
    def chercher(requete: str):
        """→ (notices lisibles du résultat, réponse entièrement lisible ET complète ?), ou (None, False) si la réponse
        n'est pas un résultat de recherche (message d'erreur, page de maintenance, schéma changé…). « Complète » :
        IRIS a rendu tous ses résultats — moins que la taille demandée, ou autant que son total annoncé. Un résultat
        tronqué (plus de résultats que la page n'en montre) ne prouve pas l'absence de la notice."""
        data = http_get_json(IRIS_API, params={"configuration": IRIS_CONFIGURATION, "size": TAILLE_RECHERCHE_IRIS,
                                               "query": requete},
                             headers={"Accept": "application/json"}, timeout=20, retries=2, throttle=pause)
        resultat = _dict(_dict(data, "_embedded"), "searchResult")
        if resultat is None:
            return None, False
        objets = (_dict(resultat, "_embedded") or {}).get("objects")
        page = _dict(resultat, "page")
        total = page.get("totalElements") if page is not None else None
        total_lisible = isinstance(total, int) and not isinstance(total, bool)
        if isinstance(objets, list):
            lisibles = [o for o in objets if _notice_lisible(o)]
            if page is not None and "totalElements" in page:       # total annoncé : il doit être lisible et atteint
                entiere = total_lisible and total <= len(objets)
            else:                                                  # pas de total : une page incomplète est la dernière
                entiere = len(objets) < TAILLE_RECHERCHE_IRIS
            return lisibles, len(lisibles) == len(objets) and entiere
        return ([], True) if total_lisible and total == 0 else (None, False)

    def notice(obj):
        it = _dict(_dict(obj, "_embedded"), "indexableObject") or {}
        return it, _dict(it, "metadata") or {}

    # Par requête faite : a-t-elle reçu un résultat de recherche (IRIS joignable) ? ce résultat était-il entièrement
    # lisible ? Une notice illisible ne prouve rien : la notice cherchée pourrait être celle-là. Seule une recherche
    # dont toutes les réponses sont lisibles, et vides de la notice, vaut « aucune notice ».
    reponses, lisibles = [], []
    doi = norm_doi(item.get("doi"))
    if doi and not re.search(r'["\s]', doi):
        objs, complet = chercher(f'dc.identifier.doi:"{doi}"')
        reponses.append(objs is not None)
        lisibles.append(complet)
        for obj in objs or []:
            it, meta = notice(obj)
            vals = [x.get("value") for x in (meta.get("dc.identifier.doi") or []) if isinstance(x, dict)]
            if doi in [norm_doi(v) for v in vals if v]:
                return IRIS_LIEN + str(it.get("handle") or it.get("uuid") or ""), True, notice_externe(meta), True
    titre = _titre_norm(item.get("title"))
    if len(titre) >= 25:
        objs, complet = chercher('"' + " ".join(titre.split()[:8]) + '"')
        reponses.append(objs is not None)
        lisibles.append(complet)
        for obj in objs or []:
            it, meta = notice(obj)
            if _meme_publication(item, meta):
                return IRIS_LIEN + str(it.get("handle") or it.get("uuid") or ""), True, notice_externe(meta), True
    # aucune requête possible (ni DOI utilisable ni titre assez long) : rien à reprocher à IRIS
    return None, all(lisibles), False, (any(reponses) or not reponses)


def cle_recherche(item: dict) -> str:
    """Clé stable d'une publication pour le suivi des recherches de notices : son DOI, sinon son titre normalisé."""
    return norm_doi(item.get("doi")) or _titre_norm(item.get("title"))[:120]


def rattraper_par_iris(items: list[dict], http_get_json, maximum: int = MAX_IRIS, depart: int | None = None,
                       duree_max: float = BUDGET_IRIS_S, etat: dict | None = None) -> int:
    """Preuve n° 4 : pour des items déjà passés par `attester` et restés sans preuve, cherche une notice IRIS.
    → nombre d'items devenus `atteste` (leur statut précédent est gardé dans `avant_iris`).

    Une panne d'IRIS est notée (`iris: "injoignable"`), jamais tue. La recherche s'arrête après deux recherches
    de suite sans réponse, après `maximum` publications ou `duree_max` secondes ; les suivantes sont marquées
    `iris: "non cherché"` et restent non attestées, donc non publiées.

    Ordre de la file. `etat` = {clé de la publication (`cle_recherche`) : date ISO de sa dernière recherche}, tenu par
    l'appelant d'un passage à l'autre (la moisson le garde dans logs/). Avec lui, les publications jamais cherchées
    passent d'abord, puis les plus anciennement cherchées, et chaque recherche qui a reçu une réponse y est notée :
    quel que soit le nombre de recherches qu'un passage a pu faire (plafond, budget de durée, panne), chacune finit
    par être cherchée. Sans lui, et seulement quand il y a plus de `maximum` publications, le point de départ avance
    de `maximum` d'un jour à l'autre (`depart` : numéro du jour, par défaut aujourd'hui) — ce qui ne suffit pas
    quand le budget de durée coupe la recherche avant `maximum`."""
    a_chercher = [it for it in items if not est_atteste(it)]
    if etat is not None:
        a_chercher.sort(key=lambda it: str(etat.get(cle_recherche(it)) or ""))    # tri stable : l'ordre reste sinon
    elif len(a_chercher) > maximum > 0:
        jour = datetime.date.today().toordinal() if depart is None else depart
        debut = (jour * maximum) % len(a_chercher)
        a_chercher = a_chercher[debut:] + a_chercher[:debut]
    aujourdhui = datetime.date.today().isoformat()
    n = cherchees = echecs = 0
    t0 = time.monotonic()
    for it in a_chercher:
        it.setdefault("scp_perimetre", {"statut": "inconnu", "raison": "non vérifié"})
        if echecs >= 2 or cherchees >= maximum or time.monotonic() - t0 > duree_max:
            it["scp_perimetre"]["iris"] = "non cherché"
            continue
        cherchees += 1
        lien, abouti, externe, joignable = notice_iris_detail(it, http_get_json)
        echecs = 0 if joignable else echecs + 1        # seule une recherche sans AUCUNE réponse compte comme une panne
        if etat is not None and joignable:             # IRIS a répondu : la publication a bien été cherchée aujourd'hui
            etat[cle_recherche(it)] = aujourdhui
        if lien:
            it["scp_perimetre"] = {"statut": "atteste", "avant_iris": it.get("scp_perimetre"),
                                   "preuve": f"{PREFIXE_PREUVE_DEPOT} trouvée : {lien}" + (" (marquée « external »)" if externe else "")}
            n += 1
        elif not abouti:
            it["scp_perimetre"]["iris"] = "injoignable" if not joignable else "recherche incomplète"
    return n


def attester(items: list[dict], http_get_json=None, mailto: str = "", openalex_disponible: bool = True) -> dict:
    """Pose `scp_perimetre` sur chaque item (publications candidates) et rend le décompte par statut.

    `http_get_json` : fonction réseau (harvest.common.http_get_json) ; None ou `openalex_disponible=False`
    → seules comptent les preuves que l'item porte (affiliation relevée, dépôt institutionnel) ; le reste est
    `inconnu` (le garde-fou reste fermé).
    """
    a_verifier: dict[str, list[dict]] = {}
    for it in items:
        preuve, doi = preuve_locale(it), norm_doi(it.get("doi"))
        if preuve:
            it["scp_perimetre"] = {"statut": "atteste", "preuve": preuve}
        elif not doi:
            it["scp_perimetre"] = {"statut": "inconnu", "raison": "pas de DOI"}
        elif http_get_json is None or not openalex_disponible:
            it["scp_perimetre"] = {"statut": "inconnu", "raison": RAISON_INDISPONIBLE}
        else:
            a_verifier.setdefault(doi, []).append(it)
    if a_verifier:
        res = verifier_openalex(list(a_verifier), http_get_json, mailto)
        for doi, its in a_verifier.items():
            for it in its:
                it["scp_perimetre"] = dict(res.get(doi) or {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"})
    return decompte(items)


def decompte(items: list[dict]) -> dict:
    """Nombre d'items par statut final (`scp_perimetre.statut`)."""
    out: dict[str, int] = {}
    for it in items:
        s = (it.get("scp_perimetre") or {}).get("statut") or "inconnu"
        out[s] = out.get(s, 0) + 1
    return out


def motif_non_atteste(item: dict) -> str:
    """Phrase ajoutée au motif d'un candidat `fort` rétrogradé, lisible dans la file de jugement."""
    p = item.get("scp_perimetre") or {}
    source = item.get("source") or "la source"
    iris = {"injoignable": " ; le dépôt institutionnel n'a pas répondu",
            "non cherché": " ; notice du dépôt non cherchée aujourd'hui",
            "recherche incomplète": " ; recherche de notice au dépôt incomplète (une requête refusée)"}.get(p.get("iris"), "")
    if p.get("statut") == "non_confirme":
        vues = ", ".join(p.get("institutions") or []) or "autres institutions"
        return (f"rattachement annoncé par {source} non confirmé : aucun·e auteur·e du périmètre selon "
                f"OpenAlex ({vues}){iris}")
    return f"rattachement annoncé par {source} non vérifiable ({p.get('raison') or 'aucune preuve'}){iris}"


def soumis_au_garde_fou(item: dict, bucket: str) -> bool:
    """Le candidat doit-il passer par le garde-fou ? Les publications (`BUCKETS_PUBLICATION`), et aussi un média qui
    porte un DOI : le build en fait une fiche « publication » (vidéo ou jeu de données déposés sous DOI, par exemple),
    qui ne doit pas être publiée sans rattachement attesté. Les autres médias et les projets n'y passent pas."""
    return bucket in BUCKETS_PUBLICATION or (bucket == "media" and bool(norm_doi(item.get("doi"))))


def est_atteste(item: dict) -> bool:
    return (item.get("scp_perimetre") or {}).get("statut") == "atteste"
