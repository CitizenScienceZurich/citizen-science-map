#!/usr/bin/env python3
"""Moisson : toutes les sources actives du catalogue (defaults/sources.toml), pour l'institution désignée par SCP_INSTANCE.

    python3 harvest_allsources_cs.py                 # passage complet
    python3 harvest_allsources_cs.py --only zenodo   # une source (essai)
    python3 harvest_allsources_cs.py --skip youtube sites

Sorties :
  cs_allsources_bruts.json     — items bruts par source
  cs_allsources_candidats.json — nouveautés après jugement et dédup, par destination (corpus/data/project/media)

L'échec d'une source n'arrête pas le passage. Après le jugement de pertinence, garde_fou_perimetre() vérifie le
rattachement des publications (scp_perimetre).
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
import time
import traceback
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402

from harvest import common  # noqa: E402  (paquet harvest/ du dépôt, à côté de ce script)
import scp_pertinence as pertinence  # noqa: E402  (critère de pertinence v2)
import scp_perimetre as perimetre  # noqa: E402  (garde-fou de périmètre des publications)

from instance import runtime as rt  # noqa: E402
import people  # noqa: E402  (personnes rattachées : people.py)

# Termes recherchés dans les textes, dans les trois langues (defaults/keywords.tsv et keywords.xlsx de l'institution)
STRONG = rt.INST.vocabulary("strong")
STRONG_NORM = {common.norm(t) for t in STRONG}
MATCHER = common.KeywordMatcher(STRONG + rt.INST.vocabulary("medium"))

ROR_FILTER = perimetre.filtre_ror_openalex()
MAILTO = common.CONTACT
OPENALEX = rt.endpoint("openalex")


def _oa_works(filt: str, cap_pages: int = 6) -> list[dict]:
    out, cursor = [], "*"
    for _ in range(cap_pages):
        data = common.http_get_json(
            OPENALEX,
            params={"filter": filt, "per-page": 200, "cursor": cursor, "mailto": MAILTO},
            timeout=40,
        )
        if not data:
            break
        out += data.get("results", [])
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not cursor:
            break
        time.sleep(0.15)
    return out


def _oa_abstract(w: dict) -> str:
    """Reconstruit le résumé depuis `abstract_inverted_index`.

    Les lanes OpenAlex jugeaient jusqu'ici sur le titre + les CONCEPTS (étiquettes
    posées par le classifieur d'OpenAlex) + les affiliations : jamais sur le résumé,
    alors que l'API le renvoie dans la même réponse, sans requête supplémentaire.
    D'où deux défauts symétriques — un concept « Citizen science » collé au jugé
    suffisait à déclarer l'article participatif, et un vrai article participatif
    dont le concept manquait passait à la trappe.
    """
    inv = w.get("abstract_inverted_index")
    if not inv:
        return ""
    pos: dict[int, str] = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[k] for k in sorted(pos))[:8000]


def _oa_item(w: dict, source: str) -> dict | None:
    title = w.get("display_name") or ""
    doi = (w.get("doi") or "").replace("https://doi.org/", "") or None
    url = w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") \
        or w.get("id") or ""
    authors = [a.get("author", {}).get("display_name", "")
               for a in (w.get("authorships") or [])][:12]
    affs = " ; ".join(
        i.get("display_name", "")
        for a in (w.get("authorships") or [])
        for i in (a.get("institutions") or []))
    rors = sorted({str(i.get("ror") or "").rsplit("/", 1)[-1]
                   for a in (w.get("authorships") or [])
                   for i in (a.get("institutions") or []) if i.get("ror")})
    concepts = " ".join(k.get("display_name", "") for k in (w.get("keywords") or []))
    abstract = _oa_abstract(w)
    it = common.build_item(
        MATCHER, type="publication", source=source, source_type="api",
        title=title, url=url, doi=doi, date_raw=w.get("publication_date"),
        authors=[a for a in authors if a],
        snippet=abstract or concepts,
        text_for_match=f"{title} {abstract} {concepts}",   # PAS les affiliations : cf. scp_pertinence
    )
    if it:
        it["abstract"] = abstract
        it["affiliation"] = affs          # périmètre seulement
        it["affiliation_ror"] = rors      # idem : preuve de rattachement lue par scp_perimetre
        tied = people.from_openalex(w)    # auteur·es dont l'affiliation propre est une organisation des listes
        if tied:
            it["authorships"] = tied
    return it


def _oa_credits() -> int | None:
    """Crédits OpenAlex restants sur le QUOTA JOURNALIER (1000 requêtes ≈ $0.10,
    remis à zéro à minuit UTC). None si l'API ne répond pas."""
    import urllib.error, urllib.parse, urllib.request
    params = {"per-page": 1, **({"mailto": MAILTO} if MAILTO else {})}
    req = urllib.request.Request(OPENALEX + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": common.USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            head = r.headers
    except urllib.error.HTTPError as exc:
        head = exc.headers
    except Exception:  # noqa: BLE001 — réseau : on ne bloque pas la moisson
        return None
    v = (head.get("x-ratelimit-remaining") or "").strip()
    return int(v) if v.isdigit() else None


def _oa_ready(lane: str) -> bool:
    """Garde-fou de quota. Sans crédits, chaque requête part quand même, se prend un
    429 et dort jusqu'à 30 s × 4 tentatives : les trois lanes OpenAlex ont ainsi brûlé
    993 s pour rien le 2026-08-07, et l'épuisement était invisible dans le log (juste
    « 0 items »). On saute proprement, en le DISANT."""
    c = _oa_credits()
    if c is None:
        print(f"  [{lane}] budget OpenAlex inconnu — on tente quand même", flush=True)
        return True
    print(f"  [{lane}] budget OpenAlex : {c} crédits restants (quota journalier)", flush=True)
    if c <= 0:
        print(f"  [{lane}] ATTENTION quota OpenAlex ÉPUISÉ (remise à zéro à minuit UTC) "
              f"— lane sautée", flush=True)
        return False
    return True


def _oa_phrases(phrases: list[str]) -> str:
    """Phrases pour `title_and_abstract.search` — ENTRE GUILLEMETS (audit 2026-08-07).

    Sans guillemets, OpenAlex lit « citizen science|participatory research » comme un OU de MOTS, et rend des milliers
    de résultats sans rapport.
    """
    return "|".join(f'"{p}"' if " " in p else p for p in phrases if "," not in p)


def run_openalex(keywords, matcher, sources_cfg=None):
    """OpenAlex, par lots de 12 phrases du titre et du résumé, filtré sur les identifiants ROR de l'institution (une
    centaine de requêtes ; quota journalier : 1000)."""
    if not ROR_FILTER:
        print("  [openalex] aucune organisation n'a d'identifiant ROR : source non interrogée", flush=True)
        return []
    if not _oa_ready("openalex"):
        return []
    items, phrases = [], [p for p in rt.large() if "," not in p]
    for lot in rt.chunks(phrases, 12):
        for w in _oa_works(f"{ROR_FILTER},title_and_abstract.search:{_oa_phrases(lot)}", cap_pages=4):
            it = _oa_item(w, "OpenAlex")
            if it:
                items.append(it)
    return items


def run_openalex_people(keywords, matcher, sources_cfg=None):
    """Travaux participatifs des personnes de la liste des chercheur·es (instance.toml [people] file), par identifiant
    OpenAlex ou, à défaut, par ORCID : rattrape les publications dont l'affiliation n'est pas indexée dans OpenAlex
    (lanes `openalex_auteurs` et `orcid_scp` de l'instance d'origine). Par lots de 40 personnes × 12 phrases, deux
    pages au plus : une trentaine de requêtes pour cent personnes. Sans liste : rien."""
    roster = people.researcher_list()
    aids = sorted({r["openalex"] for r in roster if r.get("openalex")})
    orcids = sorted({r["orcid"] for r in roster if r.get("orcid") and not r.get("openalex")})
    if not aids and not orcids:
        print("  [openalex_people] pas de liste des chercheur·es (ou sans ORCID ni OpenAlex) : source non interrogée",
              flush=True)
        return []
    if not _oa_ready("openalex_people"):
        return []
    phrases = [p for p in rt.large() if " " in p and "," not in p][:36]
    items = []
    for lot in rt.chunks(phrases, 12):
        for champ, valeurs in (("author.id", aids), ("author.orcid", ["https://orcid.org/" + o for o in orcids])):
            for groupe in rt.chunks(valeurs, 40):
                for w in _oa_works(f"{champ}:{'|'.join(groupe)},title_and_abstract.search:{_oa_phrases(lot)}",
                                   cap_pages=2):
                    it = _oa_item(w, "OpenAlex (liste des chercheur·es)")
                    if it:
                        items.append(it)
    return items


def _lane_snapshot(module: str, fichier: str, cle: str):
    """Enveloppe une lane qui relit un snapshot, pour lui RENDRE son texte complet.

    `common.build_item` tronque `snippet` à 320 caractères. Pour les publications ce
    n'est pas grave (le résumé est rapatrié ensuite par DOI), mais les subsides FNS et
    les projets européens n'ont pas de DOI : leur résumé, pourtant conservé en entier
    dans `config/*.json`, se trouvait amputé au moment même du jugement. Le critère
    voyait 320 caractères d'une notice de 3000. On le recolle depuis le snapshot.
    """
    def run(keywords, matcher, sources_cfg=None):
        items = importlib.import_module(module).run(keywords, matcher) or []
        if not (DATA / fichier).exists():              # la lane l'a déjà dit
            return items
        snap = json.loads((DATA / fichier).read_text(encoding="utf-8"))
        par_url = {e.get("url"): e for e in snap if e.get("url")}
        for it in items:
            e = par_url.get(it.get("url"))
            if e:
                it["abstract"] = " ".join(filter(None, (e.get("snippet"),
                                                        e.get("lay_summary"),
                                                        e.get("keywords"))))[:8000]
                it["scp_gate_snapshot"] = e.get("scp_gate")
                it["scp_motif_snapshot"] = e.get("scp_motif", "")
        return items
    run.__name__ = f"run_{cle}"
    return run


run_snf = _lane_snapshot("harvest.snf", "snapshots/snf_grants.json", "snf")
run_cordis = _lane_snapshot("harvest.cordis", "snapshots/cordis_projects.json", "cordis")


def run_registries(keywords, matcher, sources_cfg=None):
    """Registres & dépôts ouverts jamais branchés au flux quotidien :
    opendata.swiss, EnviDat, OSF, Zooniverse, snowball2 (réfs des publis récentes).
    Import paresseux : harvest_registries_cs importe ce module au chargement."""
    import harvest_registries_cs as reg
    items, echecs = [], []
    for name, fn in reg.LANES.items():
        pannes = common.PANNES_HTTP
        try:
            got = fn() or []
            items += got
        except Exception:
            print(f"  [registries:{name}] ÉCHEC", flush=True)
            traceback.print_exc()
            echecs.append(name)
            continue
        if common.PANNES_HTTP > pannes:
            # une requête restée sans réponse : la récolte de la sous-source est incomplète (une panne réseau ne lève
            # pas d'exception) — elle est en échec, ses items précédents seront gardés
            print(f"  [registries:{name}] ÉCHEC : {common.PANNES_HTTP - pannes} requête(s) sans réponse", flush=True)
            echecs.append(name)
    if echecs and len(echecs) == len(reg.LANES):
        # toutes les sous-sources en panne : c'est la lane qui est en échec (la boucle des lanes garde alors, avec
        # --merge, la récolte précédente et le dit)
        raise RuntimeError(f"registries : les {len(echecs)} sous-sources sont en échec ({', '.join(echecs)})")
    common.signaler_sous_sources_en_echec("registries", [l for n in echecs for l in reg.LIBELLES.get(n, [])])
    return items


# --------------------------------------------------------------------------- #
# Sources actives (clé, programme, options) : defaults/sources.toml, moins celles que l'institution désactive
# --------------------------------------------------------------------------- #

def _adapter(name: str):
    module, function = name.split(":")
    if module == "harvest_allsources_cs":
        return globals()[function]
    return lambda *a, **k: getattr(importlib.import_module(module), function)(*a, **k)


SOURCES = [(x["id"], _adapter(x["adapter"]), x.get("options", {})) for x in rt.active_sources()]
# Sources hebdomadaires : des stocks (catalogues, sites), pas des flux d'actualité.
LANES_HEBDO = {x["id"] for x in rt.active_sources() if x.get("weekly")}


# --------------------------------------------------------------------------- #
# Post-filtre & dédup
# --------------------------------------------------------------------------- #

def _texte_item(item: dict) -> str:
    """Le meilleur texte de fond disponible pour l'item — jamais les affiliations
    ni l'URL (cf. scp_pertinence : c'est ce mélange qui fabriquait les faux
    positifs « Department of Community Health »)."""
    return (item.get("abstract") or item.get("snippet") or "").strip()


def scp_evidence(item: dict) -> str | None:
    """Critère de pertinence v2 (scp_pertinence.juger), rendu dans le vocabulaire
    de l'ancien pour ne rien casser en aval :

        fort   → 'strong'      (intégrable par le cron déterministe)
        limite → 'medium2'     (file de jugement de la passe « lance »)
        sans_resume → 'query'  (à enrichir puis rejuger — plus accepté en aveugle)
        ecarte → None

    L'item est enrichi de `scp_verdict` / `scp_score` / `scp_motif` / `scp_core`,
    qui sont la vraie sortie : le mapping ci-dessus n'est là que pour la
    compatibilité de `integrate_daily_det.py` et des outils existants.
    """
    v = pertinence.juger(
        item.get("title", ""), _texte_item(item),
        lane=item.get("harvest_lane") or "",
        institutions=item.get("institutions") or [],
        affiliation=item.get("affiliation") or "",
        # les mots-clés d'AUTEUR d'abord (déclaration), le matching plein texte ensuite
        mots_cles=(item.get("mots_cles_auteur") or []) + (item.get("keywords") or []),
    )
    item["scp_verdict"] = v.verdict
    item["scp_score"] = round(v.score, 3)
    item["scp_motif"] = v.motif
    item["scp_core"] = v.core[:5]
    item["scp_context"] = v.context[:5]
    item["scp_exclusions"] = v.exclusions[:3]
    return {"fort": "strong", "limite": "medium2", "sans_resume": "query"}.get(v.verdict)


def enrichir_resumes(items: list[dict], budget: int = 600) -> int:
    """Rapatrie le VRAI résumé (OpenAlex, lots de 40 DOI) pour les items qui n'en
    ont pas — ou dont le `snippet` a été tronqué à 320 caractères par `build_item`.

    Sans cette étape, le critère juge sur un extrait coupé au milieu d'une phrase,
    ou sur rien : c'est précisément pour contourner ce trou qu'existait le tier
    `query` (« la source a garanti la phrase, on ne vérifie pas »), qui acceptait
    en aveugle 188 subsides FNS/CORDIS finalement écartés à la main.
    """
    besoin = [it for it in items
              if it.get("doi") and len(_texte_item(it)) < 320][:budget]
    if besoin and not _oa_ready("résumés"):
        # Même garde-fou que les lanes : sans crédits, chaque requête part quand même,
        # se prend un 429 et dort. Le 2026-08-09 le budget était à sec pour 10 h et
        # l'étape aurait tourné à vide en bloquant la moisson.
        print(f"  [résumés] {len(besoin)} résumés non rapatriés (quota OpenAlex épuisé) — "
              f"les items partent en `sans_resume`, à rejuger au prochain passage", flush=True)
        return 0
    par_doi: dict[str, list] = {}
    for it in besoin:
        d = _norm_doi(it["doi"])
        # Un « DOI » qui contient une virgule, une barre ou une espace (« 10.5194/gh-70-331-2015, 2015 », une date
        # rangée dans le champ…) fait refuser tout son lot de 40 par OpenAlex (erreur 400) : 39 résumés perdus.
        if re.search(r"[|,\s]", d):
            continue
        par_doi.setdefault(d, []).append(it)
    dois, got = sorted(par_doi), 0
    for i in range(0, len(dois), 40):
        lot = dois[i:i + 40]
        data = common.http_get_json(
            OPENALEX,
            params={"filter": "doi:" + "|".join(lot), "per-page": 100, "mailto": MAILTO,
                    "select": "doi,abstract_inverted_index"}, timeout=45)
        for w in (data or {}).get("results", []):
            d = _norm_doi(w.get("doi"))
            ab = _oa_abstract(w)
            if ab:
                for it in par_doi.get(d, []):
                    it["abstract"] = ab
                    got += 1
        time.sleep(0.2)
    if besoin:
        print(f"  [résumés] {got}/{len(besoin)} rapatriés (OpenAlex, {len(dois) // 40 + 1} requêtes)",
              flush=True)
    return got


# Domaines dont la PAGE n'apporte rien de plus que l'extrait déjà récolté (le contenu
# est la vidéo ou le post lui-même) — inutile d'aller les chercher.
_SANS_PAGE = ("youtube.com", "youtu.be", "bsky.app", "twitter.com", "x.com",
              "news.google.com", "doi.org")
_BALISES = re.compile(r"(?is)<(script|style|nav|header|footer|form|aside)[^>]*>.*?</\1>")
PAGES_ECHECS_HOTE = 3          # échecs de suite après lesquels un hôte n'est plus sollicité pendant ce passage
PAGES_DUREE_MAX = 1200         # durée maximale de l'étape, en secondes (une dizaine de minutes en temps normal)


def enrichir_pages(items: list[dict], budget: int = 600) -> int:
    """Va chercher le TEXTE DE LA PAGE pour les items sans DOI et sans résumé.

    Mesuré le 2026-08-09 : 1790 des 5877 items récoltés ont moins de 200 caractères
    de texte — le critère les juge quasiment à l'aveugle, et l'échantillon aveugle a
    montré que le premier motif de perte n'est pas le lexique mais l'absence de
    texte : un projet dont la page annonce « recherche action participative » était écarté
    parce que l'extrait récolté s'arrêtait avant.

    Le rapatriement par DOI (OpenAlex) ne couvre que les publications ; ici on traite
    tout le reste — pages de projet, billets de blog, fiches d'événement — en allant
    lire la page elle-même. Borné en nombre et poli (throttle), sur les seuls items
    FRAIS : quelques dizaines par jour en régime.

    Budget porté à 600 après le premier passage réel, qui a saturé les 260 places
    (260/260 rapatriés) : le plafond coupait l'enrichissement au milieu de la file.
    600 pages à 0,25 s de politesse ≈ 3 min, largement financées par le passage des
    lanes de stock en cadence hebdomadaire (−1040 s).
    """
    besoin = [it for it in items
              if len(_texte_item(it)) < 320 and (it.get("url") or "")
              and not any(d in it["url"].lower() for d in _SANS_PAGE)][:budget]
    got = sautees = 0
    echecs: dict[str, int] = {}                          # échecs de suite, par hôte
    debut = time.monotonic()
    for it in besoin:
        hote = urllib.parse.urlsplit(it["url"]).netloc.lower()
        # Un site qui ne répond plus coûtait 80 s par page, soit des heures :
        # 59 passages sur 147 ont ainsi fini après 05:50, jusqu'à 08:39. Après PAGES_ECHECS_HOTE échecs de
        # suite on n'insiste plus sur cet hôte, et l'étape entière s'arrête au bout de PAGES_DUREE_MAX secondes.
        # Les items non lus sont jugés sur leur extrait, comme quand la page est en erreur, et relus demain.
        if echecs.get(hote, 0) >= PAGES_ECHECS_HOTE or time.monotonic() - debut > PAGES_DUREE_MAX:
            sautees += 1
            continue
        html = common.http_get(it["url"], timeout=25, retries=2, throttle=0.25)
        if not html:
            echecs[hote] = echecs.get(hote, 0) + 1
            continue
        echecs[hote] = 0
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _BALISES.sub(" ", html))).strip()
        if len(txt) > len(_texte_item(it)):
            it["abstract"] = txt[:8000]
            it["texte_page"] = True
            got += 1
    if besoin:
        muets = sorted(h for h, n in echecs.items() if n >= PAGES_ECHECS_HOTE)
        print(f"  [pages] {got}/{len(besoin)} textes de page rapatriés en {time.monotonic() - debut:.0f}s"
              + (f" — {sautees} pages non demandées (hôtes qui ne répondent pas : {', '.join(muets) or 'aucun'} ; "
                 f"durée maximale : {PAGES_DUREE_MAX} s)" if sautees else ""), flush=True)
    return got


ETAT_IRIS = DATA / "logs" / "iris_dernieres_recherches.json"   # {publication : date de sa dernière recherche IRIS}
ETAT_IRIS_JOURS = 180                                          # au-delà, une publication est oubliée (re-cherchée)


def _etat_iris() -> dict:
    """Date de la dernière recherche de notice IRIS, par publication (voir scp_perimetre.rattraper_par_iris) ; un
    fichier absent ou abîmé vaut un état vide : les publications sont alors cherchées dans l'ordre de la file."""
    try:
        d = json.loads(ETAT_IRIS.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}


def _garder_etat_iris(etat: dict) -> None:
    import datetime
    limite = (datetime.date.today() - datetime.timedelta(days=ETAT_IRIS_JOURS)).isoformat()
    try:
        ETAT_IRIS.parent.mkdir(exist_ok=True)
        _ecrire_atomique(ETAT_IRIS, json.dumps({k: v for k, v in sorted(etat.items()) if v >= limite},
                                               ensure_ascii=False, indent=0))
    except OSError as exc:                     # l'état n'est qu'un ordre de passage : sa perte ne bloque rien
        print(f"  [périmètre] état des recherches dans le dépôt institutionnel non écrit ({exc})", flush=True)


def garde_fou_perimetre(retenus: list[dict]) -> dict:
    """Vérifie le rattachement au périmètre des PUBLICATIONS candidates et rétrograde en `limite` celles
    jugées `fort` dont le rattachement n'est pas attesté (voir scp_perimetre : incident OpenAIRE des 5 et
    6 novembre 2026). Les autres candidats (projets, médias) ne sont pas touchés.

    Rend le décompte publié dans `stats.perimetre` du fichier de candidats, lu par check_alertes.py :
    {"atteste": n, "non_confirme": n, "inconnu": n, "retrogrades": n, "retrogrades_par_lane": {lane: n}}.
    """
    # publications, et médias à DOI (le build en fait des fiches « publication ») : voir scp_perimetre.soumis_au_garde_fou
    pubs = [it for it in retenus if perimetre.soumis_au_garde_fou(it, BUCKET.get(it.get("type"), "autre"))]
    if not pubs:
        return {"retrogrades": 0, "retrogrades_par_lane": {}}
    # Passe par OpenAlex ce qui a un DOI et aucune preuve en main (ni affiliation relevée, ni dépôt institutionnel).
    a_demander = [it for it in pubs if not perimetre.preuve_locale(it) and it.get("doi")]
    disponible = True
    if a_demander:
        # Même garde-fou de quota que les lanes : sans crédits, chaque requête attendrait un 429 pendant une
        # minute. On ne vérifie que si le quota couvre toutes les requêtes ; sinon rien n'est attesté
        # aujourd'hui pour ces publications, donc rien n'est publié, et elles seront revues demain.
        besoin = len({perimetre.norm_doi(it["doi"]) for it in a_demander}) // perimetre.LOT_DOI + 1
        credits = _oa_credits()
        if credits is None:
            print("  [périmètre] budget OpenAlex inconnu — on tente quand même", flush=True)
        elif credits < besoin + 3:
            disponible = False
            print(f"  [périmètre] ATTENTION quota OpenAlex insuffisant ({credits} crédits pour {besoin} "
                  f"requêtes) — rattachements non vérifiés aujourd'hui, publications concernées non intégrées",
                  flush=True)
        else:
            print(f"  [périmètre] budget OpenAlex : {credits} crédits restants, {besoin} requête(s) à faire",
                  flush=True)
    rattrapees = 0
    try:
        perimetre.attester(pubs, http_get_json=common.http_get_json, mailto=MAILTO, openalex_disponible=disponible)
        # Dernière chance avant de rétrograder : la publication a-t-elle une notice dans IRIS ? Seulement pour les
        # `fort` restées sans preuve (une requête ou deux par publication : quelques-unes par jour).
        a_rattraper = [it for it in pubs if it.get("scp_verdict") == "fort" and not perimetre.est_atteste(it)]
        if a_rattraper:
            etat = _etat_iris()                     # dernière recherche de notice de chaque publication
            rattrapees = perimetre.rattraper_par_iris(a_rattraper, common.http_get_json, etat=etat)
            _garder_etat_iris(etat)
    except Exception:  # noqa: BLE001 — réponse d'API imprévue : le garde-fou reste fermé, la moisson continue
        traceback.print_exc()
        print("  [périmètre] ERREUR pendant la vérification — seules comptent aujourd'hui les preuves en main "
              "(affiliation relevée, dépôt institutionnel) ; les autres publications ne sont pas intégrées", flush=True)
        perimetre.attester(pubs, http_get_json=None)
        rattrapees = 0
    stats = perimetre.decompte(pubs)                     # statuts FINALS : une publication, un statut
    if rattrapees:
        stats["rattrapees_par_iris"] = rattrapees
    par_lane: dict[str, int] = {}
    for it in pubs:
        if it.get("scp_verdict") != "fort" or perimetre.est_atteste(it):
            continue
        it["scp_verdict_avant_perimetre"] = "fort"
        it["scp_verdict"] = "limite"
        it["scp_evidence"] = "medium2"                 # plus intégré par le cron : file de la passe « lance »
        it["scp_motif"] = f"{it.get('scp_motif', '')} ; {perimetre.motif_non_atteste(it)}".strip(" ;")
        lane = it.get("harvest_lane") or "?"
        par_lane[lane] = par_lane.get(lane, 0) + 1
    stats["retrogrades"] = sum(par_lane.values())
    stats["retrogrades_par_lane"] = dict(sorted(par_lane.items(), key=lambda kv: -kv[1]))
    print(f"  [périmètre] {len(pubs)} publications candidates : {stats.get('atteste', 0)} au rattachement "
          f"attesté, {stats.get('non_confirme', 0)} non confirmé, {stats.get('inconnu', 0)} non vérifiable "
          f"— {stats['retrogrades']} `fort` rétrogradée(s) en `limite`"
          + (f" {stats['retrogrades_par_lane']}" if par_lane else ""), flush=True)
    return stats


def _norm_doi(doi: str | None) -> str:
    return (doi or "").lower().replace("https://doi.org/", "").strip()


def load_existing_keys() -> tuple[set, set, set]:
    """(urls canoniques, noms/titres normalisés, DOIs) de TOUT l'existant + écartés."""
    urls, names, dois = set(), set(), set()

    def eat(name: str | None, url: str | None, doi: str | None = None):
        if url:
            urls.add(common.canonical_url(url))
        if name:
            n = common.norm(name)
            if n:
                names.add(n)
        if doi:
            d = _norm_doi(doi)
            if d:
                dois.add(d)

    carto = json.loads((DATA / "cartographie_donnees.json").read_text(encoding="utf-8"))
    for e in carto["entities"]:
        eat(e.get("name"), e.get("url"))
    corpus = json.loads((DATA / "cs_corpus_publications.json").read_text(encoding="utf-8"))
    for p in corpus["publications"]:
        eat(p.get("title"), p.get("url"), p.get("doi"))
    media = json.loads((DATA / "cs_media_evenements.json").read_text(encoding="utf-8"))
    for it in media.get("items", []):
        eat(it.get("title"), it.get("url"))
    for fn in ("cs_harvest_ecartes.json", "cs_openalex_ecartes.json",
               "cartographie_ecartees.json", "cs_allsources_ecartes.json",
               "cs_allsources_triage_rejets.json"):
        p = DATA / fn
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        rows = d if isinstance(d, list) else next(
            (v for v in d.values() if isinstance(v, list)), [])
        for r in rows:
            if isinstance(r, dict):
                eat(r.get("name") or r.get("nom") or r.get("title"),
                    r.get("url"), r.get("doi"))
    return urls, names, dois


BUCKET = {
    "publication": "corpus", "preprint": "corpus",
    "dataset": "data", "code": "data",
    "project": "project", "trial": "project", "training": "project",
    "news": "media", "blog": "media", "social": "media", "video": "media",
    "event": "media", "podcast": "media",
}


def _dernier_brut(lane: str) -> list:
    """Items de la dernière récolte connue d'une lane (report des lanes hebdo)."""
    p = DATA / "cs_allsources_bruts.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("items", {}).get(lane, [])
    except Exception:  # noqa: BLE001 — fichier absent ou tronqué : la lane repart à vide
        return []


def _ecrire_atomique(chemin: Path, texte: str) -> None:
    """Fichier temporaire du même dossier puis os.replace : un lecteur (l'intégration, un autre passage) ne voit
    jamais un fichier à moitié écrit, et un arrêt en cours d'écriture laisse l'ancien intact."""
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(texte, encoding="utf-8")
    os.replace(tmp, chemin)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--skip", nargs="*", default=[])
    ap.add_argument("--merge", action="store_true",
                    help="repartir des bruts existants (ne remplace que les lanes relancées)")
    ap.add_argument("--ecraser", action="store_true",
                    help="autoriser --only à ÉCRASER le fichier de bruts complet")
    args = ap.parse_args()

    # Garde-fou : `--only <lane>` sans `--merge` réécrit cs_allsources_bruts.json avec
    # la SEULE lane relancée. C'est le comportement voulu pour un run de test sur un
    # fichier neuf, et un effacement silencieux sur la VM — où check_alertes compare
    # ensuite les lanes jour à jour et croit toutes les autres tombées à zéro.
    # (Constaté le 2026-08-08 : un smoke-test `--only zenodo` a réduit 6260 items à 7.)
    _bruts = DATA / "cs_allsources_bruts.json"
    if args.only and not args.merge and not args.ecraser and _bruts.exists():
        _n = len(json.loads(_bruts.read_text(encoding="utf-8")).get("items", {}))
        if _n > len(args.only):
            print(f"REFUS : --only écraserait {_n} lanes déjà récoltées dans "
                  f"{_bruts.name}. Utilise --merge (recommandé) ou --ecraser si c'est "
                  f"vraiment ce que tu veux.")
            raise SystemExit(2)

    bruts: dict[str, list] = {}
    if args.merge and (DATA / "cs_allsources_bruts.json").exists():
        bruts = json.loads((DATA / "cs_allsources_bruts.json").read_text(
            encoding="utf-8")).get("items", {})
    t_all = time.time()
    lanes_en_echec: list[str] = []
    for key, mod, kw in SOURCES:
        if args.only and key not in args.only:
            continue
        if key in args.skip:
            continue
        if key in LANES_HEBDO and not args.only and os.environ.get("SCP_LANES_HEBDO") != "1":
            # On REPORTE la dernière récolte de la lane au lieu de la laisser vide :
            # sinon check_alertes la voit « tombée à 0 » chaque matin et le dédup
            # cesse de la connaître — deux régressions pour une économie de temps.
            if not bruts.get(key):
                bruts[key] = _dernier_brut(key)
            print(f"[{key}] sautée (cadence hebdomadaire) — {len(bruts[key])} items "
                  f"reportés du dernier passage", flush=True)
            continue
        t0 = time.time()
        common.SOUS_SOURCES_EN_ECHEC.pop(key, None)
        try:
            items = mod([], MATCHER, **kw) or []
            avant = list(bruts.get(key) or []) if args.merge else []
            if args.merge and not items and avant:
                # Une lane relancée par --merge qui ne rend plus RIEN alors qu'elle avait une récolte : panne plus
                # probable qu'un vrai zéro (une lane peut capter les erreurs de ses sous-sources et rendre une liste
                # vide). On garde la récolte précédente et on le signale comme un échec.
                print(f"[{key}] 0 item en {time.time()-t0:.0f}s alors que la récolte précédente en comptait {len(avant)} "
                      f"— récolte précédente gardée, lane comptée en échec", flush=True)
                lanes_en_echec.append(key)
                bruts[key] = avant
                continue
            internes = common.SOUS_SOURCES_EN_ECHEC.pop(key, None)
            precedents = [it for it in avant if it.get("source") in internes] if internes else []
            if internes and args.merge and not precedents:
                # Sous-sources en échec qui n'avaient encore rien rapporté (un sous-domaine qui ne répond jamais, par
                # exemple) : rien n'est perdu, la lane n'est pas comptée en échec ; le journal les nomme.
                print(f"[{key}] {len(items)} items en {time.time()-t0:.0f}s — sans réponse, mais sans récolte précédente "
                      f"à garder (lane non comptée en échec) : {', '.join(internes)}", flush=True)
                bruts[key] = items
                continue
            if internes:
                # Des sous-sources de la lane sont en échec (exception ou requête restée sans réponse) : avec --merge,
                # leurs items de la récolte précédente restent en service ; la lane est comptée en échec (alerte).
                gardes = []
                if args.merge:
                    deja = {it.get("id") or it.get("url") for it in items}
                    gardes = [it for it in precedents if (it.get("id") or it.get("url")) not in deja]
                    items = items + gardes
                print(f"[{key}] {len(items)} items en {time.time()-t0:.0f}s — sous-source(s) en échec : {', '.join(internes)}"
                      + (f" ; {len(gardes)} item(s) de leur récolte précédente gardé(s)" if args.merge else "")
                      + " — lane comptée en échec", flush=True)
                lanes_en_echec.append(key)
                bruts[key] = items
                continue
            bruts[key] = items
            print(f"[{key}] {len(items)} items en {time.time()-t0:.0f}s", flush=True)
        except Exception:
            print(f"[{key}] ÉCHEC en {time.time()-t0:.0f}s", flush=True)
            traceback.print_exc()
            lanes_en_echec.append(key)
            # Avec --merge (passage hebdomadaire, relance à la main), la récolte précédente de la lane reste en
            # service : une panne d'un jour ne doit pas l'effacer jusqu'au passage suivant. Sans --merge, la lane
            # repart de zéro, et check_alertes la voit « tombée à 0 » le jour même.
            bruts[key] = list(bruts.get(key) or []) if args.merge else []
            if args.merge and bruts[key]:
                print(f"[{key}] récolte précédente gardée : {len(bruts[key])} items", flush=True)

    _ecrire_atomique(DATA / "cs_allsources_bruts.json",
                     json.dumps({"date": common.now_iso(), "counts": {k: len(v) for k, v in bruts.items()},
                                 "items": bruts}, ensure_ascii=False, indent=1))

    # ---- dédup PUIS enrichissement PUIS jugement -----------------------------
    # L'ordre compte : dédupliquer d'abord réduit le jugement (et le rapatriement
    # de résumés, qui coûte du réseau) aux seuls items réellement nouveaux. Avant,
    # on jugeait les 3384 bruts pour n'en garder aucun.
    urls_x, names_x, dois_x = load_existing_keys()
    seen_run: set[str] = set()
    nouveaux: list[dict] = []
    n_raw = 0
    for key, items in bruts.items():
        for it in items:
            n_raw += 1
            cu = common.canonical_url(it.get("url") or "")
            tn = common.norm(it.get("title") or "")
            dn = _norm_doi(it.get("doi"))
            k = common.dedup_key(it)
            if k in seen_run:
                continue
            seen_run.add(k)
            if (cu and cu in urls_x) or (dn and dn in dois_x) or (tn and tn in names_x):
                continue
            it["harvest_lane"] = key
            nouveaux.append(it)

    print(f"\n[post-filtre] {len(nouveaux)} items inédits sur {n_raw} bruts "
          f"— rapatriement des résumés manquants…", flush=True)
    enrichir_resumes(nouveaux)
    enrichir_pages(nouveaux)

    retenus: list[dict] = []
    for it in nouveaux:
        ev = scp_evidence(it)
        if ev:
            it["scp_evidence"] = ev
            retenus.append(it)

    stats_perimetre = garde_fou_perimetre(retenus)

    fresh: dict[str, list] = {"corpus": [], "data": [], "project": [], "media": [], "autre": []}
    par_verdict: dict[str, int] = {}
    for it in nouveaux:
        par_verdict[it["scp_verdict"]] = par_verdict.get(it["scp_verdict"], 0) + 1
    for it in retenus:
        fresh[BUCKET.get(it.get("type"), "autre")].append(it)

    n_evid = sum(len(v) for v in fresh.values())
    out = {
        "date": common.now_iso(),
        "source_run": "allsources",
        "stats": {"bruts": n_raw, "inedits": len(nouveaux),
                  "avec_preuve_scp": n_evid,
                  "par_verdict": par_verdict,
                  "perimetre": stats_perimetre,
                  "frais": sum(len(v) for v in fresh.values()),
                  "par_bucket": {k: len(v) for k, v in fresh.items()},
                  "par_lane": {k: len(v) for k, v in bruts.items()}},
        "candidats": fresh,
    }
    _ecrire_atomique(DATA / "cs_allsources_candidats.json", json.dumps(out, ensure_ascii=False, indent=1))
    print(f"\nTOTAL {time.time()-t_all:.0f}s — bruts {n_raw}, inédits {len(nouveaux)}, "
          f"preuve SCP {n_evid}, verdicts {par_verdict}, "
          f"frais {out['stats']['frais']} {out['stats']['par_bucket']}", flush=True)
    # Une lane DEMANDÉE (--only : passage hebdomadaire, relance à la main) qui échoue fait échouer le programme : le
    # script appelant écrit alors son alerte (run_snapshots_vm.sh). Le passage quotidien, lui, continue sans la lane.
    if args.only and lanes_en_echec:
        print(f"ÉCHEC de {len(lanes_en_echec)} lane(s) demandée(s) : {', '.join(lanes_en_echec)}"
              + (" (leur récolte précédente est gardée)" if args.merge else ""), flush=True)
        raise SystemExit(3)


if __name__ == "__main__":
    main()
