#!/usr/bin/env python3
"""Revue du périmètre des publications DÉJÀ publiées (outil de la passe « lance »).

Le garde-fou de la moisson (scp_perimetre) empêche de publier automatiquement une publication dont le
rattachement à l'institution n'est pas attesté. Cet outil applique la même vérification à ce qui
est déjà dans le corpus — pour nettoyer après un incident (OpenAIRE, 5 et 6 novembre 2026 : 98 publications
publiées à tort, dont 93 sans lien établi), ou pour un contrôle périodique.

Pour chaque publication examinée, dans l'ordre :
  1. preuve du garde-fou (affiliation relevée, publication venue d'IRIS, OpenAlex par DOI)   → attestée ;
  2. preuve enregistrée par la veille à l'intégration (`perimetre_preuve` : une affiliation relevée dans la
     source) : attestée, sauf si OpenAlex ne connaît aujourd'hui que d'autres institutions   → à revoir ;
  3. notice retrouvée dans IRIS par DOI, puis par titre recoupé                              → attestée ;
  4. sinon, d'après le pôle que le build a donné à la carte et ce qu'OpenAlex sait des affiliations :

       pôle de la carte                       affiliations selon OpenAlex    décision
       identifié (auteur·e ou unité recensée) inconnues                      liée par une fiche (rien à faire)
       identifié                              d'autres institutions          À REVOIR
       « rattachement non identifié »         d'autres institutions          HORS PÉRIMÈTRE (retrait proposé),
                                                                             À REVOIR si un·e auteur·e porte le nom
                                                                             et l'initiale d'une personne recensée
       « rattachement non identifié »         inconnues                      À VÉRIFIER à la main

Pour information, le rapport signale (champ `note`) les publications attestées par IRIS que leurs auteur·es ont
signées ailleurs selon OpenAlex, ou dont la notice est marquée « external ». Elles sont attestées : une notice
IRIS établit un lien avec l'institution, et le projet a jusqu'ici gardé ces publications (voir l'en-tête de
scp_perimetre.py). La liste sert à qui voudrait en décider autrement.

Rien n'est retiré sans `--appliquer`. Avec `--appliquer`, les publications HORS PÉRIMÈTRE reçoivent une
surcharge `exclusions` (catégorie `hors_perimetre`, motif sourcé) dans retours_scp_overrides.json : la carte
est retirée au prochain build et figure, avec son motif, dans la liste publique des retraits. La source
(cs_corpus_publications.json) n'est pas modifiée — la publication n'est donc pas re-moissonnée — et il
suffit d'effacer la surcharge pour rétablir la carte. Les cas « à revoir » et « à vérifier » ne sont jamais
tranchés par l'outil ; les publications « liées par une fiche » sont seulement comptées. Une recherche qui
n'aboutit pas (OpenAlex ou IRIS muets, réponse illisible) ne vaut jamais absence : elle donne « à vérifier ».

À lancer dans un clone du dépôt, jamais sur le serveur (un déploiement y remplacerait les surcharges écrites).
Usage (dans scp-harvest/, après un build : l'outil lit les pôles dans web/data/cartographie.json) :
    python3 revue_perimetre.py                    # publications entrées par la veille automatique
    python3 revue_perimetre.py --toutes           # tout le corpus
    python3 revue_perimetre.py --depuis pub-555   # à partir d'un identifiant
    python3 revue_perimetre.py --ids pub-573,pub-574
    python3 revue_perimetre.py --appliquer        # écrit les retraits proposés
Rapport complet : logs/revue_perimetre_AAAA-MM-JJ.json. Bibliothèque standard, Python 3.9.
Code de sortie : 0 = revue faite ; 1 = fichier d'entrée illisible, ou OpenAlex n'a répondu pour aucune des
publications qui lui ont été soumises.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402

from harvest import common  # noqa: E402
import scp_perimetre as perimetre  # noqa: E402

NON_IDENTIFIE = "rattachement non identifié"           # fin du libellé que le build donne à ces cartes
OVERRIDES = DATA / "retours_scp_overrides.json"


def _num(pid: str) -> int:
    m = re.search(r"(\d+)$", pid or "")
    return int(m.group(1)) if m else -1


def _liste(noms: list[str]) -> str:
    noms = [n for n in noms if n]
    if not noms:
        return "d'autres institutions"
    if len(noms) == 1:
        return noms[0]
    return ", ".join(noms[:-1]) + " et " + noms[-1]


def _que(nom: str) -> str:
    """« que » élidé devant une voyelle : « qu'OpenAIRE », « que HAL »."""
    return ("qu'" if nom[:1].lower() in "aeiouyéèêàâîôû" else "que ") + nom


def motif_hors_perimetre(pub: dict, institutions: list[str], jour: str, n_institutions: int | None = None,
                         n_sans_affiliation: int | None = None, n_auteurs: int | None = None) -> str:
    """Motif PUBLIC d'un retrait proposé. N'affirme que ce que la revue a établi : les affiliations déclarées
    (OpenAlex), l'absence de notice IRIS, l'absence d'auteur·e portant le nom d'une personne recensée — et
    l'origine de la fiche seulement quand la source la dit (veille automatique)."""
    doi = perimetre.norm_doi(pub.get("doi"))
    brut = str(pub.get("source") or "")
    source = re.sub(r"\s*\(.*$", "", brut).strip() or "la source"
    origine = (f" La publication avait été relevée par la veille automatique parce {_que(source)} la rattachait "
               f"à tort à l'institution" if "quotidien-auto" in brut else f" Source de la fiche : {source}")
    le = ".".join(reversed(jour.split("-")))               # 2026-11-15 → 15.11.2026, comme le reste du fichier
    # trois noms au plus ; « notamment » quand OpenAlex en connaît davantage (la liste citée n'est pas complète)
    noms = [n for n in institutions if n]
    partielle = max(n_institutions or 0, len(noms)) > 3
    releve = (f"relèvent {'notamment ' if partielle else ''}de {_liste(noms[:3])}" if noms
              else "relèvent d'autres institutions")
    # Quand OpenAlex ne connaît pas l'affiliation de tou·tes les auteur·es, le motif le dit : il ne parle que de
    # celles et ceux dont l'affiliation est connue.
    if n_sans_affiliation:
        sur = f" sur {n_auteurs}" if n_auteurs else ""
        tete = (f"Aucun·e des auteur·es dont OpenAlex connaît l'affiliation n'est rattaché·e à une organisation "
                f"du périmètre ({n_sans_affiliation}{sur} sans affiliation connue) : ces auteur·es {releve}")
    else:
        tete = f"Aucun·e auteur·e rattaché·e à une organisation du périmètre : selon OpenAlex, les auteur·es {releve}"
    depot = " ; aucune notice dans le dépôt institutionnel" if perimetre.IRIS_API else ""
    return (f"{tete}{depot} ; aucun·e auteur·e n'est une "
            f"personne recensée.{origine} "
            f"(source : {perimetre.rt.endpoint('openalex')}/doi:{doi}, consultée le {le})")


def personnes_recensees(cartes: dict) -> list:
    """Noms des personnes recensées (cartes de type « personne »)."""
    return [e.get("name") for e in cartes.values() if e.get("type") == "personne"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Vérifie le rattachement au périmètre des publications publiées.")
    ap.add_argument("--toutes", action="store_true", help="tout le corpus (défaut : veille automatique seulement)")
    ap.add_argument("--depuis", help="à partir de cet identifiant (ex. pub-555)")
    ap.add_argument("--ids", help="identifiants séparés par des virgules")
    ap.add_argument("--carto", default=str(DATA / "web" / "data" / "cartographie.json"),
                    help="cartographie construite, pour lire le pôle des cartes")
    ap.add_argument("--appliquer", action="store_true", help="écrire les retraits hors périmètre dans les surcharges")
    a = ap.parse_args(argv)
    jour = date.today().isoformat()

    try:
        corpus = json.loads((DATA / "cs_corpus_publications.json").read_text("utf-8"))["publications"]
        # une instance neuve peut ne pas avoir encore de fichier de corrections : il sera créé au premier retrait
        ov = json.loads(OVERRIDES.read_text("utf-8")) if OVERRIDES.exists() else {}
        cartes = {e["id"]: e for e in json.loads(Path(a.carto).read_text("utf-8"))["entities"]
                  if isinstance(e, dict) and e.get("id")}
    except (OSError, ValueError, KeyError) as exc:
        print(f"ERREUR : entrée illisible ({exc.__class__.__name__}: {exc}) — lancer d'abord build_cartographie.py")
        return 1
    if not isinstance(ov, dict) or not isinstance(ov.setdefault("exclusions", {}), dict):
        print(f"ERREUR : {OVERRIDES.name} n'a pas la forme attendue (objet avec une section « exclusions »)")
        return 1
    excl = ov["exclusions"]
    recenses = personnes_recensees(cartes)

    if a.ids:
        voulus = {x.strip() for x in a.ids.split(",") if x.strip()}
        pubs = [p for p in corpus if p.get("id") in voulus]
    else:
        pubs = [p for p in corpus if a.toutes or "quotidien-auto" in str(p.get("source") or "")]
        if a.depuis:
            pubs = [p for p in pubs if _num(p.get("id")) >= _num(a.depuis)]
    # une carte déjà retirée (surcharge, doublon, tri) n'a pas à être revue
    pubs = [p for p in pubs if f"corp-{p.get('id')}" not in excl and f"corp-{p.get('id')}" in cartes]
    print(f"Revue du périmètre : {len(pubs)} publication(s) publiée(s) à examiner")
    if not pubs:
        return 0

    # OpenAlex par DOI (lots) pour tout ce qui a un DOI, IRIS compris : la notice ne l'emporte pas sur des
    # affiliations déclarées ailleurs.
    items = [{"id": p.get("id"), "doi": p.get("doi"), "url": p.get("url"), "source": p.get("source"),
              "title": p.get("title"), "authors": p.get("authors"), "year": p.get("year")} for p in pubs]
    perimetre.attester(items, http_get_json=common.http_get_json, mailto=common.CONTACT)
    # OpenAlex muet pour TOUTES les publications qu'on lui a soumises : quota épuisé ou panne, pas un résultat.
    soumis = [i for i in items if perimetre.norm_doi(i.get("doi")) and not perimetre.preuve_locale(i)]
    if soumis and all((i["scp_perimetre"].get("raison") or "") == perimetre.RAISON_MUET for i in soumis):
        print("ERREUR : OpenAlex ne répond pour aucune publication (quota ou panne) — revue abandonnée, rien écrit")
        return 1
    # Pour information : ce qui est attesté par le dépôt est-il signé ailleurs selon OpenAlex ?
    au_depot = sorted({perimetre.norm_doi(i.get("doi")) for i in items
                       if perimetre.preuve_depot(i) and not perimetre.preuve_affiliation(i)} - {""})
    oa_depot = perimetre.verifier_openalex(au_depot, common.http_get_json, common.CONTACT) if au_depot else {}

    rapport, proposes = [], {}
    pannes = [0]                                # recherches IRIS de suite sans réponse : après deux, on n'insiste pas

    def chercher_iris(it):
        """Notice IRIS de l'item → (lien | None, recherche aboutie ?, notice « external » ?)."""
        if pannes[0] >= 2:                      # IRIS en panne : chaque recherche attendrait jusqu'à deux minutes
            return None, False, False
        lien, abouti, externe, joignable = perimetre.notice_iris_detail(it, common.http_get_json)
        pannes[0] = 0 if joignable else pannes[0] + 1
        return lien, abouti, externe

    def note_iris(externe, oa):
        """Note d'information d'une publication attestée par une notice IRIS : marquée « external », ou signée
        ailleurs selon OpenAlex (`oa` : statut OpenAlex). None s'il n'y a rien à signaler."""
        ailleurs_oa = ", ".join(oa.get("institutions") or []) or "d'autres institutions"
        if not externe and oa.get("statut") != "non_confirme":
            return None
        return (perimetre.PREFIXE_PREUVE_DEPOT + (" marquée « external »" if externe else "")
                + (f", signée ailleurs selon OpenAlex : {ailleurs_oa}" if oa.get("statut") == "non_confirme" else ""))

    for p, it in zip(pubs, items):
        cid = f"corp-{p['id']}"
        perim = it["scp_perimetre"]
        statut = perim["statut"]
        ailleurs = ", ".join(perim.get("institutions") or []) or "d'autres institutions"
        ligne = {"id": cid, "titre": str(p.get("title") or "")[:140], "source": p.get("source"),
                 "doi": p.get("doi"), "openalex": perim}
        enregistree = str(p.get("perimetre_preuve") or "")
        if statut == "atteste":
            ligne["decision"] = "atteste"
            preuve = str(perim.get("preuve") or "")
            if preuve.startswith(perimetre.PREFIXE_PREUVE_DEPOT):
                # la marque « external » est dans la preuve du jour ou dans celle enregistrée à l'intégration
                note = note_iris("external" in preuve or "external" in enregistree,
                                 oa_depot.get(perimetre.norm_doi(p.get("doi"))) or {})
                if note:
                    ligne["note"] = "au dépôt institutionnel : " + note
        elif enregistree.startswith(perimetre.PREFIXE_PREUVE_DEPOT):
            # La veille a intégré cette publication sur une notice IRIS. On la cherche pour en donner le lien ; si la
            # recherche du jour ne la retrouve pas, la preuve enregistrée tient quand même : une personne regarde,
            # aucun retrait n'est proposé.
            ligne["preuve_enregistree"] = enregistree
            lien, abouti, externe = chercher_iris(it)
            if lien:
                ligne.update(decision="atteste", iris=lien)
                note = note_iris(externe or "external" in enregistree, perim)
                if note:
                    ligne["note"] = note
            elif not abouti:
                ligne.update(decision="a_verifier", pourquoi=f"intégrée sur « {enregistree} » ; recherche de cette notice "
                                                             "au dépôt non aboutie (pas de réponse, ou réponse illisible) : à refaire")
            else:
                ligne.update(decision="a_revoir", pourquoi=f"intégrée sur « {enregistree} », mais la recherche d'aujourd'hui "
                                                           "ne retrouve pas cette notice au dépôt")
        elif enregistree:
            # la veille a intégré cette publication sur une affiliation relevée dans la source : on ne la contredit
            # pas sans qu'une personne ait regardé
            ligne["preuve_enregistree"] = enregistree
            if statut == "non_confirme":
                ligne.update(decision="a_revoir", pourquoi=f"intégrée sur « {enregistree} », mais OpenAlex ne connaît "
                                                           f"que {ailleurs}")
            else:
                ligne["decision"] = "atteste"
        elif statut == "inconnu" and perim.get("raison") in (perimetre.RAISON_MUET, perimetre.RAISON_INDISPONIBLE):
            ligne.update(decision="a_verifier", pourquoi="OpenAlex n'a pas répondu pour cette publication : revue à refaire")
        else:
            lien, abouti, externe = chercher_iris(it)
            if lien:
                ligne.update(decision="atteste", iris=lien)
                note = note_iris(externe, perim)
                if note:
                    ligne["note"] = note
            elif not abouti:
                ligne.update(decision="a_verifier", pourquoi="recherche de notice au dépôt non aboutie (pas de réponse, "
                                                             "requête refusée ou réponse illisible) : à refaire")
            else:
                pole = (cartes.get(cid) or {}).get("pole")
                # les homonymes se cherchent dans la liste de la source ET dans celle d'OpenAlex (la première est
                # parfois vide ou coupée à douze noms) ; la vérification n'est complète que si l'une des deux nomme
                # au moins autant d'auteur·es qu'OpenAlex en compte
                noms_source = ([n for n in p["authors"] if isinstance(n, str) and n.strip()]
                               if isinstance(p.get("authors"), list) else [])        # une liste de noms, sinon rien
                noms_openalex = [n for n in perim.get("auteurs") or [] if n]
                noms_auteurs = noms_source + noms_openalex
                homonymes = perimetre.memes_personnes(noms_auteurs, recenses)
                n_noms, n_attendus = max(len(noms_source), len(noms_openalex)), perim.get("n_auteurs") or 0
                if pole and not pole.endswith(NON_IDENTIFIE) and statut == "non_confirme":
                    ligne.update(decision="a_revoir", pole=pole,
                                 pourquoi="un·e auteur·e ou une unité est recensé·e, mais les affiliations déclarées "
                                          "sont d'autres institutions")
                elif pole and not pole.endswith(NON_IDENTIFIE):
                    ligne.update(decision="liee_par_fiche", pole=pole,
                                 pourquoi="rattachée par un·e auteur·e ou une unité recensé·e ; affiliations non "
                                          "vérifiables (" + (perim.get("raison") or "inconnues") + ")")
                elif statut == "non_confirme" and homonymes:
                    ligne.update(decision="a_revoir",
                                 pourquoi="affiliations déclarées ailleurs, mais un·e auteur·e porte le nom d'une "
                                          f"personne recensée ({', '.join(homonymes[:3])}) : homonyme ou même personne ?")
                elif statut == "non_confirme" and (not noms_auteurs or n_noms < n_attendus):
                    ligne.update(decision="a_verifier",
                                 pourquoi=f"affiliations déclarées ailleurs, mais la liste des auteur·es est incomplète "
                                          f"({n_noms} nom(s) connu(s) sur {n_attendus or '?'}, ni la source ni OpenAlex ne "
                                          f"les nomment tou·tes) : impossible de vérifier qu'aucun·e n'est une personne recensée")
                elif statut == "non_confirme":
                    ligne.update(decision="hors_perimetre",
                                 motif=motif_hors_perimetre(p, perim.get("institutions") or [], jour, perim.get("n_institutions"),
                                                            perim.get("n_sans_affiliation"), perim.get("n_auteurs")))
                    proposes[cid] = {"categorie": "hors_perimetre", "motif": ligne["motif"]}
                else:
                    ligne.update(decision="a_verifier", pourquoi=perim.get("raison") or "aucune preuve")
        rapport.append(ligne)

    par = {}
    for r in rapport:
        par[r["decision"]] = par.get(r["decision"], 0) + 1
    if pannes[0] >= 2:
        print("ATTENTION : le dépôt institutionnel ne répond pas — la recherche de notice a été abandonnée après deux essais ; les "
              "publications concernées sont « à vérifier ». Relancer la revue plus tard.")
    print("Résultat : " + ", ".join(f"{k} {v}" for k, v in sorted(par.items())))
    notes = [r for r in rapport if r.get("note")]
    if notes:
        print(f"Pour information : {len(notes)} publication(s) attestée(s) par une notice du dépôt sont signées ailleurs ou "
              "marquées « external » (champ « note » du rapport). Elles restent attestées : voir l'en-tête de "
              "scp_perimetre.py.")
    for d, titre in (("hors_perimetre", "HORS PÉRIMÈTRE (retrait proposé)"),
                     ("a_revoir", "À REVOIR (un lien avec l'institution existe — personne ou unité recensée, preuve enregistrée —, mais les affiliations déclarées sont ailleurs ou la notice enregistrée n'est pas retrouvée)"),
                     ("a_verifier", "À VÉRIFIER À LA MAIN (ni lien recensé, ni affiliation connue, ou recherche non aboutie)")):
        lignes = [r for r in rapport if r["decision"] == d]
        if lignes:
            print(f"\n{titre} : {len(lignes)}")
            for r in lignes:
                detail = r.get("pourquoi") or ", ".join(r["openalex"].get("institutions") or [])
                print(f"   {r['id']}  {r['titre'][:60]}  [{detail[:130]}]")

    (DATA / "logs").mkdir(exist_ok=True)
    sortie = DATA / "logs" / f"revue_perimetre_{jour}.json"
    sortie.write_text(json.dumps({"date": jour, "examinees": len(pubs), "resultat": par, "publications": rapport},
                                 ensure_ascii=False, indent=1), "utf-8")
    print(f"\nRapport : {sortie}")

    if not a.appliquer:
        if proposes:
            print(f"{len(proposes)} retrait(s) proposé(s) — relancer avec --appliquer pour les écrire, puis reconstruire.")
        return 0
    if not proposes:
        print("Aucun retrait à écrire.")
        return 0
    excl.update(proposes)                       # ajoutées en fin de section : le reste du fichier ne bouge pas
    tmp = OVERRIDES.with_name(OVERRIDES.name + ".tmp")
    tmp.write_text(json.dumps(ov, ensure_ascii=False, indent=1), "utf-8")      # même mise en forme que le fichier
    os.replace(tmp, OVERRIDES)
    print(f"→ {len(proposes)} retrait(s) « hors_perimetre » écrit(s) dans {OVERRIDES.name}. "
          f"Reconstruire : python3 build_cartographie.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
