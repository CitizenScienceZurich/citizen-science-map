#!/usr/bin/env python3
"""Perimeter guard (scp_perimetre): which affiliations prove a link, and what happens when a service fails. Offline; exit code 1 if a case fails."""
import pathlib
import re
import sys
import tempfile

sys.dont_write_bytecode = True
import instances

TMP = tempfile.TemporaryDirectory(prefix="scp-instances.")
instances.use(TMP.name)
import scp_perimetre as M  # noqa: E402

globals().update({k: v for k, v in vars(M).items() if not k.startswith("__")})


def _selftest_depot(verifie) -> int:
    """Sections 3 à 7, avec un dépôt fictif réglé (voir _selftest) ; les échecs passent par verifie."""
    # 3. lecture d'une notice OpenAlex
    berne = {"authorships": [{"institutions": [{"ror": "https://ror.org/02k7v4d05", "display_name": "University of Bern"}],
                              "raw_affiliation_strings": ["Department of Geography, University of Bern"]}]}
    verifie("Berne → non confirmé", lire_openalex(berne)["statut"], "non_confirme")
    verifie("Berne → institutions citées", lire_openalex(berne).get("institutions"), ["University of Bern"])
    uzh = {"authorships": [{"institutions": [{"ror": "https://ror.org/02k7v4d05", "display_name": "University of Bern"}]},
                           {"institutions": [{"ror": "https://ror.org/02crff812", "display_name": "University of Zurich"}]}]}
    verifie("co-autrice UZH → attesté", lire_openalex(uzh)["statut"], "atteste")
    brut = {"authorships": [{"institutions": [], "raw_affiliation_strings": ["Universitätsspital Zürich, Schweiz"]}]}
    verifie("texte imprimé USZ → attesté", lire_openalex(brut)["statut"], "atteste")
    verifie("aucune affiliation → inconnu", lire_openalex({"authorships": [{"institutions": []}]})["statut"], "inconnu")
    eth = {"authorships": [{"institutions": [{"ror": "https://ror.org/05a28rw58", "display_name": "ETH Zurich"}],
                            "raw_affiliation_strings": ["ETH Zürich, Department of Biology"]}]}
    verifie("ETH seule → non confirmé", lire_openalex(eth)["statut"], "non_confirme")
    verifie("notice mal formée : ne lève pas d'exception",
            [lire_openalex(x)["statut"] for x in (None, "x", {"authorships": ["x", None]}, {"authorships": [{"institutions": ["x"]}]})],
            ["inconnu"] * 4)
    consortium = {"authorships": [dict(berne["authorships"][0]) for _ in range(100)]}
    verifie("100 auteur·es sans le périmètre : liste tronquée → inconnu, pas « non confirmé »",
            lire_openalex(consortium)["statut"], "inconnu")
    verifie("institution vide ou sans nom ni ROR : pas une affiliation connue → inconnu, pas « non confirmé »",
            [lire_openalex({"authorships": [{"institutions": insts}]})["statut"]
             for insts in ([{}], [{"id": "https://openalex.org/I1"}], [{"display_name": "  ", "ror": None}])], ["inconnu"] * 3)
    verifie("textes d'affiliation seuls, sans institution identifiée ni nom du périmètre → inconnu, pas « non confirmé »",
            [lire_openalex({"authorships": [{"institutions": [], "raw_affiliation_strings": [s]}]})["statut"]
             for s in ("Anatomie de la salope. Des savoirs profanes autour du slutshaming,", "View further author information",
                       "Department of Geography, University of Bern")], ["inconnu"] * 3)
    cinq = {"authorships": [{"institutions": [{"display_name": f"Université {i}"} for i in range(5)]}]}
    verifie("institution OpenAlex NOMMÉE du périmètre, sans ROR → attesté (jamais « signée ailleurs »)",
            [lire_openalex({"authorships": [{"institutions": [{"display_name": n}]}]})["statut"]
             for n in ("University of Zurich", "University Hospital Zurich", "Universitätsklinik Balgrist")], ["atteste"] * 3)
    verifie("institution nommée ETH, sans ROR → non confirmé (l'ETH n'est pas du périmètre)",
            lire_openalex({"authorships": [{"institutions": [{"display_name": "ETH Zurich"}]}]})["statut"],
            "non_confirme")
    quatre = {"authorships": [{"institutions": [{"display_name": "A", "ror": "https://ror.org/0aaaa"},
                                                {"display_name": "B", "ror": "https://ror.org/0bbbb"},
                                                {"display_name": "C", "ror": "https://ror.org/0cccc"}, {"ror": "https://ror.org/0dddd"}]}]}
    verifie("quatre institutions dont une sans nom : trois noms, quatre institutions comptées",
            (lire_openalex(quatre)["institutions"], lire_openalex(quatre)["n_institutions"]), (["A", "B", "C"], 4))
    verifie("cinq institutions hors périmètre : quatre nommées, le total est gardé",
            (lire_openalex(cinq)["institutions"], lire_openalex(cinq)["n_institutions"]),
            ([f"Université {i}" for i in range(4)], 5))

    # 4. chaîne complète avec un faux réseau : un DOI mal formé ne doit pas emporter son lot
    def faux_reseau(url, params=None, **kw):
        lot = params["filter"][4:].split("|")
        if "10.9/casse" in lot:
            return None                                   # 400 sur le lot entier, puis sur le DOI seul
        connus = {"10.1/berne": berne, "10.1/uzh": uzh}
        return {"results": [dict(connus[d], doi="https://doi.org/" + d) for d in lot if d in connus] + [None]}

    items = [
        {"doi": "10.1/BERNE", "source": "OpenAIRE", "harvest_lane": "openaire", "institutions": ["UZH"]},
        {"doi": "https://doi.org/10.1/uzh", "source": "OpenAIRE", "harvest_lane": "openaire"},
        {"doi": "10.9/casse", "source": "OpenAIRE", "harvest_lane": "openaire"},
        {"doi": "10.1/absent", "source": "HAL", "harvest_lane": "hal"},
        {"doi": None, "source": "OpenAIRE", "harvest_lane": "openaire"},
        {"doi": "10.1/berne", "source": "IRIS (plein-texte)", "harvest_lane": "iris_fulltext"},   # dans le dépôt, signée à Berne
        {"doi": "10.1/absent", "source": "IRIS", "harvest_lane": "iris"},                           # dans IRIS, inconnue d'OpenAlex
        {"doi": None, "source": "IRIS", "harvest_lane": "iris"},                                    # dans IRIS, sans DOI
        {"doi": "10.9/casse", "url": "https://depot.exemple/handle/iris/1", "source": "OpenAIRE"},   # dans IRIS, OpenAlex muet
        {"doi": "10.1/berne", "source": "Europe PMC", "affiliation": "Universitätsspital Zürich"},            # affiliation relevée
        {"doi": "10.1/berne", "source": "IRIS (plein-texte)", "harvest_lane": "iris_fulltext",
         "affiliation": "Klinik für Innere Medizin; Institut für Epidemiologie (EBPI)"},     # unités IRIS ≠ affiliation
    ]
    compte = attester(items, http_get_json=faux_reseau)
    verifie("statuts", [it["scp_perimetre"]["statut"] for it in items],
            ["non_confirme", "atteste", "inconnu", "inconnu", "inconnu", "atteste", "atteste", "atteste", "atteste", "atteste",
             "atteste"])
    verifie("décompte", compte, {"non_confirme": 1, "atteste": 7, "inconnu": 3})
    verifie("dans le dépôt, signée à Berne : attestée par le dépôt (un lien avec l'institution), sans passer par OpenAlex",
            items[5]["scp_perimetre"], {"statut": "atteste", "preuve": PREUVE_IRIS})
    verifie("dans IRIS, inconnue d'OpenAlex : la notice fait foi", items[6]["scp_perimetre"].get("preuve"), PREUVE_IRIS)
    verifie("lien IRIS : attestée même quand OpenAlex est muet", items[8]["scp_perimetre"].get("preuve"), PREUVE_IRIS)
    verifie("item du dépôt : ses unités IRIS ne sont pas lues comme une affiliation déclarée, c'est le dépôt qui atteste",
            items[10]["scp_perimetre"].get("preuve"), PREUVE_IRIS)
    verifie("motif non confirmé", "University of Bern" in motif_non_atteste(items[0]), True)
    verifie("motif inconnu", "pas de DOI" in motif_non_atteste(items[4]), True)

    # 5. garde-fou fermé quand OpenAlex n'est pas disponible
    seuls = [{"doi": "10.1/uzh", "source": "OpenAIRE", "harvest_lane": "openaire"},
             {"doi": "10.1/uzh", "source": "IRIS", "harvest_lane": "iris"},
             {"doi": None, "source": "IRIS", "harvest_lane": "iris"}]
    attester(seuls, http_get_json=faux_reseau, openalex_disponible=False)
    verifie("OpenAlex indisponible → inconnu hors du dépôt ; le dépôt atteste sans réseau",
            [s["scp_perimetre"]["statut"] for s in seuls], ["inconnu", "atteste", "atteste"])

    # 6. recherche d'une notice IRIS : DOI exact, titre recoupé, panne ≠ absence
    def objet(doi, titre, handle, annee="2024", auteurs=("Dupont, Anne",), institution="internal"):
        return {"_embedded": {"indexableObject": {"handle": handle, "metadata": {
            "dc.identifier.doi": [{"value": doi}] if doi else [], "dc.title": [{"value": titre}],
            "dc.date.issued": [{"value": annee}], "dc.contributor.author": [{"value": a} for a in auteurs],
            M.IRIS_CHAMP_INSTITUTION: [{"value": institution}]}}}}

    notices = [objet("10.5/DANS-IRIS", "Une recherche participative menée avec des habitantes d'Altstetten", "iris/1"),
               objet("10.5/autre", "Analyse critique et décoloniale de la participation en santé communautaire", "iris/2"),
               objet("10.5/bresil", "Assessing the impact of citizen science on biodiversity monitoring in Brazil", "iris/3"),
               objet(None, "Les jardins partagés de Zurich : une enquête participative au long cours", "iris/4", auteurs=()),
               objet("10.5/externe", "Un travail signé à Berne puis versé dans le dépôt par son autrice", "iris/5",
                     institution="external")]

    def faux_iris(url, params=None, **kw):
        q = params["query"]
        if "panne" in q:
            return None
        if "maintenance" in q:
            return {"message": "service indisponible"}
        if q.startswith("dc.identifier.doi:"):
            trouves = [n for n in notices if q.split('"')[1] in
                       [v["value"].lower() for v in n["_embedded"]["indexableObject"]["metadata"]["dc.identifier.doi"]]]
        else:
            trouves = notices                             # la recherche plein texte rend du bruit : c'est le recoupement qui tranche
        return {"_embedded": {"searchResult": {"_embedded": {"objects": list(trouves)}}}}

    def cherche(item):
        return notice_iris(item, faux_iris, pause=0)

    verifie("IRIS par DOI", cherche({"doi": "https://doi.org/10.5/dans-iris", "title": "x"}), ("https://depot.exemple/handle/iris/1", True))

    def iris_bruite(url, params=None, **kw):              # la même réponse, avec des objets illisibles glissés dedans
        r = faux_iris(url, params, **kw)
        r["_embedded"]["searchResult"]["_embedded"]["objects"] += [None, "x", {}, {"_embedded": {"indexableObject": {}}}]
        return r

    verifie("IRIS : objets illisibles dans la réponse, la notice cherchée est lisible → trouvée",
            notice_iris_detail({"doi": "https://doi.org/10.5/dans-iris", "title": "x"}, iris_bruite, pause=0),
            ("https://depot.exemple/handle/iris/1", True, False, True))
    verifie("IRIS : objets illisibles dans la réponse, notice non trouvée → recherche NON aboutie (pas « aucune notice »)",
            notice_iris_detail({"doi": "10.5/absente-du-depot", "title": "x"}, iris_bruite, pause=0), (None, False, False, True))
    verifie("IRIS par titre, même autrice et même année", cherche(
        {"title": "Analyse critique et décoloniale de la participation en santé communautaire", "authors": ["Anne Dupont"], "year": 2024}),
        ("https://depot.exemple/handle/iris/2", True))
    verifie("IRIS : titre seulement voisin → rien", cherche(
        {"title": "Une recherche participative menée avec des pêcheurs du lac de Zurich, tout autre sujet"}), (None, True))
    verifie("IRIS : même titre à un mot près mais AUTRE DOI → rien", cherche(
        {"doi": "10.5/france", "title": "Assessing the impact of citizen science on biodiversity monitoring in France",
         "authors": ["Anne Dupont"], "year": 2024}), (None, True))
    verifie("IRIS : même titre mais autre année → rien", cherche(
        {"title": "Analyse critique et décoloniale de la participation en santé communautaire", "year": 2019}), (None, True))
    verifie("IRIS : même titre mais aucun·e auteur·e en commun → rien", cherche(
        {"title": "Analyse critique et décoloniale de la participation en santé communautaire", "authors": ["Paul Martin"], "year": 2024}),
        (None, True))
    verifie("IRIS : titre à un mot près, sans rien pour recouper → rien", cherche(
        {"title": "Assessing the impact of citizen science on biodiversity monitoring in France"}), (None, True))
    verifie("IRIS : titre identique, sans rien pour recouper → notice", cherche(
        {"title": "Les jardins partagés de Zurich : une enquête participative au long cours"}),
        ("https://depot.exemple/handle/iris/4", True))
    verifie("IRIS en panne → non abouti", cherche({"doi": "10.5/panne", "title": "court"}), (None, False))
    verifie("IRIS rend autre chose qu'un résultat → non abouti", cherche({"doi": "10.5/maintenance", "title": "court"}), (None, False))
    verifie("IRIS : notice marquée « external » → rendue comme les autres",
            cherche({"doi": "10.5/externe", "title": "x"}), ("https://depot.exemple/handle/iris/5", True))
    verifie("IRIS : la recherche détaillée dit qu'elle est marquée « external »",
            notice_iris_detail({"doi": "10.5/externe", "title": "x"}, faux_iris, pause=0),
            ("https://depot.exemple/handle/iris/5", True, True, True))
    verifie("notice externe : valeurs du champ", [notice_externe({M.IRIS_CHAMP_INSTITUTION: [{"value": v} for v in vals]})
                                                  for vals in (["external"], ["internal"], ["External", "internal"], [])]
            + [notice_externe(None), notice_externe({M.IRIS_CHAMP_INSTITUTION: "external"})], [True, False, False, False, False, False])
    verifie("noms de famille", _noms_famille(["Julie G. Exemplaire", "Lopez, Jorge C.", "Exemplaire JG", "", None]),
            {"exemplaire", "lopez"})
    verifie("même personne possible : nom et initiale", memes_personnes(
        ["Guy Beispiel", "Müller, Martin", "Ferrari G.", "Ferrari"], ["Patrick Beispiel", "Martin Müller", "Pascale Ferrari"]),
        ["Martin Müller", "Pascale Ferrari"])                            # « Ferrari » sans prénom : on ne peut pas l'exclure

    def reseau_sans_pause(*a, **k):
        return faux_iris(*a, **{**k, "throttle": 0})

    cas = [{"doi": "10.5/dans-iris", "title": "x", "scp_perimetre": {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"}},
           {"doi": "10.5/panne", "title": "court", "scp_perimetre": {"statut": "inconnu", "raison": "pas de DOI"}},
           {"doi": "10.5/dans-iris", "title": "x", "scp_perimetre": {"statut": "non_confirme", "institutions": ["University of Bern"]}},
           {"doi": "10.5/dans-iris", "title": "x", "scp_perimetre": {"statut": "inconnu", "raison": RAISON_MUET}},
           {"doi": "10.5/dans-iris", "title": "x", "scp_perimetre": {"statut": "inconnu", "raison": RAISON_INDISPONIBLE}},
           {"doi": "10.5/externe", "title": "x", "source": "OpenAIRE", "scp_perimetre": {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"}}]
    verifie("rattrapage : 5 attestées sur 6", rattraper_par_iris(cas, reseau_sans_pause), 5)
    verifie("rattrapage : une notice atteste un lien, quelles que soient les affiliations connues ; une panne n'atteste rien",
            [c["scp_perimetre"]["statut"] for c in cas], ["atteste", "inconnu", "atteste", "atteste", "atteste", "atteste"])
    verifie("rattrapage : panne notée", cas[1]["scp_perimetre"].get("iris"), "injoignable")
    verifie("rattrapage : le statut précédent est gardé, et la marque « external » est dite dans la preuve",
            (cas[2]["scp_perimetre"]["avant_iris"].get("statut"), "external" in cas[5]["scp_perimetre"]["preuve"],
             "external" in cas[0]["scp_perimetre"]["preuve"]), ("non_confirme", True, False))
    def iris_qui_refuse(url, params=None, **kw):          # refuse certaines requêtes par DOI, répond aux requêtes par titre
        if params["query"].startswith("dc.identifier.doi:") and "refuse" in params["query"]:
            return None
        return faux_iris(url, params, **{**kw, "throttle": 0})

    long_ = "Un titre assez long pour être cherché dans le dépôt institutionnel numéro "
    verifie("IRIS refuse la requête par DOI mais répond à celle par titre : recherche incomplète, IRIS joignable",
            notice_iris_detail({"doi": "10.5/refuse-1", "title": long_ + "un"}, iris_qui_refuse, pause=0), (None, False, False, True))
    file_ = [{"doi": "10.5/refuse-1", "title": long_ + "un", "scp_perimetre": {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"}},
             {"doi": "10.5/refuse-2", "title": long_ + "deux", "scp_perimetre": {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"}},
             {"doi": "10.5/dans-iris", "title": "x", "scp_perimetre": {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"}}]
    verifie("deux requêtes refusées de suite ne valent pas panne : la publication suivante est cherchée et attestée",
            (rattraper_par_iris(file_, iris_qui_refuse), [c["scp_perimetre"].get("iris") for c in file_[:2]],
             file_[2]["scp_perimetre"]["statut"]), (1, ["recherche incomplète"] * 2, "atteste"))
    illisibles = ({"_embedded": {"searchResult": {"_embedded": {"objects": [{}]}}}},
                  {"_embedded": {"searchResult": {"_embedded": [1]}}},
                  {"_embedded": {"searchResult": {"_embedded": {"objects": [{"_embedded": {"indexableObject": {"metadata": [1]}}}]}}}},
                  {"_embedded": []})
    verifie("IRIS : notices illisibles ou schéma imprévu → recherche non aboutie (jamais « aucune notice »), sans exception",
            [notice_iris_detail({"doi": "10.5/x", "title": long_ + "trois"}, (lambda r: lambda *a, **k: r)(r), pause=0)[:2]
             for r in illisibles], [(None, False)] * 4)

    def iris_qui_plante(*a, **k):
        raise ValueError("réponse d'un type imprévu")
    def notice_brute(handle, meta):
        return {"_embedded": {"indexableObject": {"handle": handle, "metadata": meta}}}
    cible = {"doi": "10.5/cible", "title": long_ + "quatre"}
    bonne = notice_brute("iris/40", {"dc.identifier.doi": [{"value": "10.5/cible"}]})
    autres = [notice_brute(f"iris/9{k:02d}", {"dc.identifier.doi": [{"value": f"10.5/autre-{k}"}]}) for k in range(TAILLE_RECHERCHE_IRIS)]
    verifie("IRIS : résultat tronqué (une page pleine, total annoncé plus grand), notice absente de la page → NON aboutie",
            notice_iris_detail(cible, lambda *a, **k: {"_embedded": {"searchResult": {"_embedded": {"objects": autres},
                "page": {"totalElements": TAILLE_RECHERCHE_IRIS + 5}}}}, pause=0)[:2], (None, False))
    verifie("IRIS : page pleine mais total annoncé égal → résultat complet, aucune notice",
            notice_iris_detail(cible, lambda *a, **k: {"_embedded": {"searchResult": {"_embedded": {"objects": autres},
                "page": {"totalElements": TAILLE_RECHERCHE_IRIS}}}}, pause=0)[:2], (None, True))
    verifie("IRIS : notice aux valeurs en chaînes (pas en objets) → illisible, recherche NON aboutie",
            notice_iris_detail(cible, lambda *a, **k: {"_embedded": {"searchResult": {"_embedded": {"objects": [
                notice_brute("iris/41", {"dc.identifier.doi": ["10.5/cible"]})]}}}}, pause=0)[:2], (None, False))
    verifie("IRIS : notice à valeur numérique avant la bonne → la bonne est trouvée",
            notice_iris_detail(cible, lambda *a, **k: {"_embedded": {"searchResult": {"_embedded": {"objects": [
                notice_brute("iris/42", {"dc.identifier.doi": 42}), bonne]}}}}, pause=0)[:2],
            ("https://depot.exemple/handle/iris/40", True))
    verifie("IRIS : exception pendant la recherche → non aboutie, IRIS compté comme muet",
            notice_iris_detail({"doi": "10.5/x", "title": "x"}, iris_qui_plante, pause=0), (None, False, False, False))
    externes = [{"doi": None, "source": "IRIS", "harvest_lane": "iris", "depot_externe": True},
                {"doi": "10.1/berne", "source": "IRIS (plein-texte)", "harvest_lane": "iris_fulltext", "depot_externe": True},
                {"doi": "10.1/absent", "source": "IRIS", "harvest_lane": "iris"}]
    attester(externes, http_get_json=faux_reseau)
    verifie("item du dépôt marqué « external » : attesté, et sa preuve garde la marque",
            [e["scp_perimetre"].get("preuve") for e in externes], [PREUVE_IRIS_EXTERNE, PREUVE_IRIS_EXTERNE, PREUVE_IRIS])
    verifie("motif d'une publication non attestée : IRIS muet ou non cherché, c'est dit",
            ["dépôt institutionnel n'a pas répondu" in motif_non_atteste(cas[1]),
             "non cherchée" in motif_non_atteste({"source": "HAL", "scp_perimetre": {"statut": "inconnu", "raison": "pas de DOI",
                                                                                  "iris": "non cherché"}})], [True, True])

    # 7. pannes et lenteurs : on n'insiste pas. OpenAlex muet → 3 requêtes par lot, 2 lots, puis plus rien.
    appels_panne = []

    def openalex_en_panne(url, params=None, **kw):
        appels_panne.append(1)
        return None

    beaucoup = [f"10.7/panne.{i}" for i in range(130)]            # 4 lots de 40
    res = verifier_openalex(beaucoup, openalex_en_panne, pause=0)
    verifie("panne OpenAlex : requêtes bornées", len(appels_panne), 6)
    verifie("panne OpenAlex : tous inconnus", {v["statut"] for v in res.values()}, {"inconnu"})
    verifie("panne OpenAlex : raison", {v["raison"] for v in res.values()}, {RAISON_MUET})
    verifie("DOI inexploitable", verifier_openalex(["10.1/a|b"], openalex_en_panne, pause=0)["10.1/a|b"]["raison"],
            "DOI inexploitable dans une requête")
    appels_lents = []

    def openalex_lent(url, params=None, **kw):
        appels_lents.append(1)
        return {"results": []}

    res = verifier_openalex(beaucoup, openalex_lent, pause=0, duree_max=-1)
    verifie("durée épuisée : plus aucun lot demandé, tout reste « n'a pas répondu »",
            (len(appels_lents), sum(1 for v in res.values() if v["raison"] == RAISON_MUET)), (0, 130))
    appels_iris = []

    def iris_en_panne(url, params=None, **kw):
        appels_iris.append(1)
        return None

    def file_de(n):
        return [{"doi": f"10.8/y{i}", "title": "court", "scp_perimetre": {"statut": "inconnu", "raison": "DOI absent d'OpenAlex"}}
                for i in range(n)]

    files = file_de(10)
    verifie("panne IRIS : aucune attestation", rattraper_par_iris(files, iris_en_panne), 0)
    verifie("panne IRIS : deux recherches seulement", len(appels_iris), 2)
    verifie("panne IRIS : la suite n'est pas cherchée", [f["scp_perimetre"].get("iris") for f in files[:3]],
            ["injoignable", "injoignable", "non cherché"])
    verifie("panne IRIS : statut inchangé", {f["scp_perimetre"]["statut"] for f in files}, {"inconnu"})
    plafond = file_de(5)
    rattraper_par_iris(plafond, reseau_sans_pause, maximum=3, depart=0)
    verifie("plafond IRIS", [f["scp_perimetre"].get("iris") for f in plafond], [None, None, None, "non cherché", "non cherché"])
    lente = file_de(5)
    rattraper_par_iris(lente, reseau_sans_pause, duree_max=-1)
    verifie("durée épuisée : plus aucune recherche, tout reste « non cherché »",
            [f["scp_perimetre"].get("iris") for f in lente], ["non cherché"] * 5)
    # la file se présente chaque matin dans le même ordre : le point de départ doit tourner, sinon les dernières
    # ne sont jamais cherchées (rejeu de l'incident : 42 publications sur 102)
    vues = set()
    for jour in range(3):
        f5 = file_de(5)
        rattraper_par_iris(f5, reseau_sans_pause, maximum=3, depart=jour)
        vues |= {i for i, f in enumerate(f5) if f["scp_perimetre"].get("iris") is None}
        if jour == 0:
            verifie("rotation IRIS : jour 0", sorted(vues), [0, 1, 2])
    verifie("rotation IRIS : toute la file est cherchée en deux jours de plus", sorted(vues), [0, 1, 2, 3, 4])
    f100 = file_de(100)
    for jour in (739000, 739001):
        rattraper_par_iris(f100, reseau_sans_pause, maximum=60, depart=jour)
        for f in f100:                                       # ce qui a été cherché ce jour-là le reste le lendemain
            if f["scp_perimetre"].get("iris") is None:
                f["cherchee"] = True
            f["scp_perimetre"].pop("iris", None)
    verifie("rotation IRIS : 100 publications, plafond 60 → toutes cherchées en deux passages",
            sum(1 for f in f100 if f.get("cherchee")), 100)
    # IRIS lent : le budget de durée coupe la recherche bien avant le plafond (20 s par recherche, 300 s → 16 par
    # passage). Avec l'état des recherches tenu d'un passage à l'autre, toute la file finit par être cherchée.
    horloge, vrai_temps = [0.0], vars(M)["time"]

    class TempsSimule:
        @staticmethod
        def monotonic():
            return horloge[0]

    def iris_lent(url, params=None, **kw):
        horloge[0] += 10.0                                   # deux requêtes par publication : 20 s
        return reseau_sans_pause(url, params, **kw)
    vars(M)["time"] = TempsSimule
    try:
        etat, vues_lent, debuts = {}, set(), []
        for passage in range(8):
            f120, horloge[0] = file_de(120), 0.0
            for f in f120:
                f["title"] = f"Titre assez long pour une recherche par titre numéro {f['doi'][-3:]}"
            rattraper_par_iris(f120, iris_lent, etat=etat)
            cherchees_ce_jour = [i for i, f in enumerate(f120) if f["scp_perimetre"].get("iris") != "non cherché"]
            vues_lent |= set(cherchees_ce_jour)
            debuts.append(len(cherchees_ce_jour))
    finally:
        vars(M)["time"] = vrai_temps
    verifie("IRIS lent, budget de durée atteint : 16 recherches par passage, toute la file (120) cherchée en 8 passages",
            (debuts[0], len(vues_lent)), (16, 120))



def _selftest() -> int:
    ko = 0

    def verifie(nom, obtenu, attendu):
        nonlocal ko
        if obtenu != attendu:
            ko += 1
            print(f"KO  {nom} : attendu {attendu!r}, obtenu {obtenu!r}")

    # 1. textes d'affiliation
    UZH, USZ = "Universität Zürich", "Universitätsspital Zürich"
    for texte, attendu in [
        ("Department of Geography, University of Zurich, Switzerland", UZH),
        ("Geographisches Institut, Universität Zürich", UZH),
        ("Geographisches Institut, Universitaet Zuerich", UZH),
        ("Institut de géographie, Université de Zurich", UZH),
        ("Department of Evolutionary Biology, University of Zürich", UZH),
        ("Citizen Science Center Zurich, UZH and ETH Zurich", UZH),          # centre commun : l'UZH compte
        ("Institute of Neuroinformatics, University of Zurich and ETH Zurich", UZH),
        ("Institute for Biomedical Engineering, University and ETH Zurich", UZH),   # institut commun
        ("Institut für Biomedizinische Technik, Universität und ETH Zürich", UZH),
        ("Laboratory X, ETH Zürich ; Department of Biology, University of Zurich", UZH),
        ("Zurich University, Switzerland", UZH),
        ("a.muster@uzh.ch", UZH),
        ("University\nof Zurich", UZH),                                      # saut de ligne
        ("University of\u00a0Zurich", UZH),                                  # espace insécable
        ("Department of Infectious Diseases, University Hospital Zurich", USZ),
        ("Universitätsspital Zürich, Klinik für Neurologie", USZ),
        ("Zurich University Hospital, Department of Dermatology", USZ),
        ("USZ, Zürich", USZ),
        ("Universitätsklinik Balgrist, Zürich", "Universitätsklinik Balgrist"),
        ("Psychiatric University Hospital Zurich, Department of Psychiatry", "Psychiatrische Universitätsklinik Zürich"),
        ("Psychiatrische Universitätsklinik Zürich", "Psychiatrische Universitätsklinik Zürich"),
        ("University Children's Hospital Zurich, Eleonore Foundation", "Universitäts-Kinderspital Zürich"),
        ("Kinderspital Zürich", "Universitäts-Kinderspital Zürich"),
        ("ETH Zurich, Department of Environmental Systems Science", None),   # l'ETH n'est pas du périmètre
        ("ETH Zürich", None),
        ("ETHZ, Switzerland", None),
        ("Eidgenössische Technische Hochschule Zürich", None),
        ("Swiss Federal Institute of Technology Zurich", None),
        ("Swiss Federal Institute of Technology (ETH), Zurich", None),
        ("ZHAW Zurich University of Applied Sciences, Wädenswil", None),
        ("Zurich University of Applied Sciences, School of Engineering", None),
        ("Zürcher Hochschule für Angewandte Wissenschaften", None),
        ("Zurich University of the Arts (ZHdK)", None),
        ("Zürcher Hochschule der Künste", None),
        ("Zurich University of Teacher Education", None),
        ("Pädagogische Hochschule Zürich", None),
        ("Stadt Zürich, Grün Stadt Zürich", None),                             # la Ville
        ("Department of Geography, University of Bern", None),
        ("University of Lausanne", None),
        ("Zurich Insurance Group", None),
        ("", None), (None, None), (["University of Zurich"], None),
    ]:
        verifie(f"affiliation « {texte} »", institution_du_perimetre(texte), attendu)

    # 2. ce que l'item porte sans réseau
    verifie("affiliation par ROR", preuve_affiliation({"affiliation_ror": ["01462r250"]}),
            "affiliation relevée dans la source : Universitätsspital Zürich")
    verifie("affiliation par ROR (URL)", bool(preuve_affiliation({"affiliation_ror": ["https://ror.org/02crff812"]})), True)
    verifie("ROR de l'ETH : pas une affiliation du périmètre", preuve_affiliation({"affiliation_ror": ["05a28rw58"]}), None)
    api, vars(M)["IRIS_API"] = M.IRIS_API, ""                # une instance sans dépôt (réglage actuel de l'UZH)
    try:
        verifie("instance sans dépôt : ni preuve par le dépôt, ni recherche de notice",
                (preuve_locale({"harvest_lane": "iris", "source": "IRIS"}), dans_le_depot({"url": "https://depot.exemple/handle/1"}),
                 notice_iris_detail({"doi": "10.1/x", "title": "x"}, None)), (None, False, (None, True, False, True)))
    finally:
        vars(M)["IRIS_API"] = api
    verifie("OpenAIRE sans affiliation", preuve_locale({"harvest_lane": "openaire", "source": "OpenAIRE",
                                                         "institutions": ["UZH"], "url": "https://doi.org/10.1/x"}), None)

    # Sections 2 à 7 : la mécanique du dépôt (preuves n° 2 et 4) reste testée avec un dépôt FICTIF de type DSpace,
    # pour le jour où un adaptateur (ZORA) sera branché. Réglages remis à la fin, quoi qu'il arrive.
    reglages = {k: vars(M)[k] for k in ("IRIS_API", "IRIS_CONFIGURATION", "IRIS_LIEN", "LANES_IRIS", "SOURCE_DEPOT",
                                           "IRIS_CHAMP_INSTITUTION", "_RX_LIEN_IRIS")}
    vars(M).update(IRIS_API="https://depot.exemple/api/discover/search/objects", IRIS_CONFIGURATION="publication",
                     IRIS_LIEN="https://depot.exemple/handle/", LANES_IRIS={"iris", "iris_fulltext"}, SOURCE_DEPOT="IRIS",
                     IRIS_CHAMP_INSTITUTION="depot.organization.institution",
                     _RX_LIEN_IRIS=re.compile(r"https?://depot\.exemple/", re.I))
    try:
        _selftest_depot(verifie)          # counts its failures through verifie
    finally:
        vars(M).update(reglages)

    # 8. le filtre des requêtes couvre les organisations de l'instance
    verifie("filtre ROR", filtre_ror_openalex().count("https://ror.org/"), len(ROR_PERIMETRE))
    verifie("filtre ROR : UZH dedans, ETH dehors", ("02crff812" in filtre_ror_openalex(), "05a28rw58" in filtre_ror_openalex()), (True, False))

    print(f"auto-test du garde-fou de périmètre : {'OK' if not ko else str(ko) + ' cas en échec'}")
    return ko


if __name__ == "__main__":
    sys.exit(1 if _selftest() else 0)
