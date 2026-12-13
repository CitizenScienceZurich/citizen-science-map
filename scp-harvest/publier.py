#!/usr/bin/env python3
"""Publication ATOMIQUE et VÉRIFIÉE de la page live (appelé par run_daily_vm.sh).

Destination : le dossier servi par le serveur web, `../scp` par rapport à ce script (sur le serveur :
~/scp-harvest/publier.py écrit dans ~/scp), ou le dossier donné par la variable d'environnement SCP_SITE.
Dans un clone du dépôt, la même commande publie donc dans le dossier scp/ du clone : c'est ainsi qu'on
prévisualise le site en local, sans jamais toucher au serveur.

Avant, le cron faisait `cp -f web/data/cartographie.json ~/scp/data/` sans rien contrôler,
et ne comptait les entités qu'APRÈS la publication : un build tronqué (source dégradée,
JSON invalide, disque plein) partait en ligne tel quel, et un visiteur pouvait tomber sur
un fichier à moitié écrit. Ici, trois verrous :

  1. **validité** — le fichier construit doit être un JSON lisible contenant les blocs que
     `app.js` consomme réellement (meta/entities/corpus/media/facets), AVEC LEURS TYPES (V2 :
     entities = liste non vide de cartes id/type/name ; meta et facets = objets ; corpus/media = listes) ;
  2. **non-régression** — il doit contenir au moins 70 % des cartes actuellement publiées
     (même seuil que les snapshots FNS/CORDIS) ; (V3) aucun type d'affichage publié en ligne
     (≥ 5 cartes) ne doit tomber à zéro ; (15.11.2026) aucune des trois sources ne doit avoir
     perdu plus de 30 % de ses entrées (compteurs `meta.n_curated`, `n_corpus`, `n_media` du build
     en ligne et du nouveau) — une source vidée puis repeuplée d'une seule entrée passait sous le
     seuil global. Sinon on REFUSE et la page en ligne reste telle quelle, ce qui est toujours
     préférable à une page amputée ;
  3. **atomicité** — écriture dans un fichier temporaire du même répertoire puis
     `os.replace()`, qui est atomique : aucun visiteur ne peut lire un fichier partiel.

V4 (DECISIONS_V4 §B9) : la liste LISIBLE des retraits `web/data/exclusions.json` (id, titre, type, catégorie
libellée, motif, fiche gardée) est publiée aussi, dans `~/scp/data/exclusions.json` (lue par l'aide « Ressources
retirées » ; elle renvoyait 404). Validée AVANT toute publication — objet avec une liste « exclusions » de lignes
{id, titre, categorie, motif} textes, et même date de build que cartographie.json (pas de liste périmée) — puis
écrite atomiquement APRÈS cartographie.json. Absente ou invalide → REFUS de toute la publication (code 1).

Après une publication réussie, les trois sources sont copiées dans backups/derniere-publication/ : c'est la
référence d'une source saine (l'intégration et le build refusent une source vide si elle y est pleine) et le moyen
de rétablir une source abîmée. Hors du dossier servi : ces fichiers ne sont pas publics.

Instance neuve : tant qu'il n'y a aucune fiche à publier et rien en ligne, le script le dit et rend 0.

Sortie : code 0 si publié (une instance neuve publie sa page vide), 1 si refusé — le shell en fait une ALERTE.

Usage : python3 publier.py [--force]   (--force outrepasse le seuil de 70 %, à la main)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
LIVE = Path(os.environ.get("SCP_SITE") or HERE.parent / "scp")
SOURCES = ("cartographie_donnees.json", "cs_corpus_publications.json", "cs_media_evenements.json")
REFERENCE = DATA / "backups" / "derniere-publication"          # dernières sources publiées (hors du dossier servi)
COMPTEURS = (("n_curated", "fiches vérifiées"), ("n_corpus", "publications de la source"), ("n_media", "médias de la source"))
BLOCS = ("meta", "entities", "corpus", "media", "facets")
TYPES_AFFICHAGE = ("projet", "structure", "personne", "publication", "média", "formation")
EXCLUSIONS = "exclusions.json"


def type_errors(d: dict, vide_permis: bool = False) -> list:
    """Types attendus par app.js : entities = liste NON VIDE de cartes (objets avec id, type, name texte), vide permise
    pour une instance neuve (vide_permis) ; meta et facets = objets ; corpus et media = listes. → liste d'erreurs."""
    err = []
    ents = d.get("entities")
    if not isinstance(ents, list):
        err.append(f"entities de type {type(ents).__name__}, liste attendue")
    elif not ents and not vide_permis:
        err.append("entities vide (0 carte)")
    else:
        mauvaises = [i for i, e in enumerate(ents)
                     if not isinstance(e, dict) or not all(isinstance(e.get(k), str) and e.get(k) for k in ("id", "type", "name"))]
        if mauvaises:
            err.append(f"{len(mauvaises)} carte(s) sans objet id/type/name texte (positions {mauvaises[:5]})")
    for b in ("meta", "facets"):
        if not isinstance(d.get(b), dict):
            err.append(f"{b} de type {type(d.get(b)).__name__}, objet attendu")
    for b in ("corpus", "media"):
        if not isinstance(d.get(b), list):
            err.append(f"{b} de type {type(d.get(b)).__name__}, liste attendue")
    return err


def exclusions_errors(x, d: dict) -> list:
    """V4 (§B9) : liste lisible des retraits — objet, « exclusions » = liste de lignes {id, titre, categorie, motif}
    (textes non vides), « date » identique à meta.date_statut du build (même build). → liste d'erreurs."""
    if not isinstance(x, dict):
        return [f"racine de type {type(x).__name__}, objet attendu"]
    err = []
    lignes = x.get("exclusions")
    if not isinstance(lignes, list):
        err.append(f"« exclusions » de type {type(lignes).__name__}, liste attendue")
    else:
        mauvaises = [i for i, l in enumerate(lignes)
                     if not isinstance(l, dict) or not all(isinstance(l.get(k), str) and l.get(k).strip()
                                                           for k in ("id", "titre", "categorie", "motif"))]
        if mauvaises:
            err.append(f"{len(mauvaises)} ligne(s) sans id/titre/categorie/motif texte (positions {mauvaises[:5]})")
        if isinstance(x.get("n"), int) and x["n"] != len(lignes):
            err.append(f"« n » = {x['n']} mais {len(lignes)} ligne(s)")
    date_build = (d.get("meta") or {}).get("date_statut")
    if x.get("date") != date_build:
        err.append(f"date {x.get('date')!r} ≠ date du build {date_build!r} (liste d'un autre build)")
    return err


def copie_atomique(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)                      # atomique : même système de fichiers


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true",
                    help="publier malgré la chute sous 70 % (décision humaine)")
    a = ap.parse_args()

    neuf = DATA / "web" / "data" / "cartographie.json"
    live = LIVE / "data" / "cartographie.json"

    # --- 1. validité -------------------------------------------------------------
    try:
        d = json.loads(neuf.read_text("utf-8"))
    except Exception as exc:                  # noqa: BLE001
        print(f"[publier] REFUS : {neuf} illisible ({exc.__class__.__name__}: {exc})")
        return 1
    if not isinstance(d, dict):
        print(f"[publier] REFUS : racine du build de type {type(d).__name__}, objet attendu")
        return 1
    manquants = [b for b in BLOCS if b not in d]
    if manquants:
        print(f"[publier] REFUS : blocs absents du build → {manquants}")
        return 1
    # V2 : valider aussi les TYPES — des blocs présents mais mal typés (ex. `entities` en objet au lieu
    # d'une liste) passaient le contrôle et laissaient la page bloquée sur « Chargement… ».
    # Instance neuve (rien en ligne, ou une page encore sans fiche) : la page vide est publiée, pour que l'en-tête
    # (logo, langues, nom) s'affiche avant la première fiche. Une page qui a des fiches n'est jamais vidée ainsi.
    try:
        neuve = not live.exists() or json.loads(live.read_text("utf-8")).get("entities") == []
    except Exception:                         # noqa: BLE001 — page live illisible : pas une instance neuve
        neuve = False
    erreurs = type_errors(d, vide_permis=neuve)
    if erreurs:
        print(f"[publier] REFUS : schéma du build invalide → {erreurs}")
        return 1
    n_neuf = len(d["entities"])
    # V4 (§B9) : liste des retraits du MÊME build, validée avant toute publication.
    neuf_excl = DATA / "web" / "data" / EXCLUSIONS
    try:
        x = json.loads(neuf_excl.read_text("utf-8"))
    except Exception as exc:                  # noqa: BLE001
        print(f"[publier] REFUS : {neuf_excl} absent ou illisible ({exc.__class__.__name__}: {exc}) — page live CONSERVÉE")
        return 1
    erreurs = exclusions_errors(x, d)
    if erreurs:
        print(f"[publier] REFUS : liste des retraits {EXCLUSIONS} invalide → {erreurs} — page live CONSERVÉE")
        return 1

    # --- 2. non-régression -------------------------------------------------------
    n_live, types_live, meta_live = 0, {}, {}
    if live.exists():
        try:
            d_live = json.loads(live.read_text("utf-8"))
            ents_live = d_live["entities"]
            meta_live = d_live.get("meta") if isinstance(d_live.get("meta"), dict) else {}
            n_live = len(ents_live)
            for e in ents_live:
                if isinstance(e, dict) and isinstance(e.get("type"), str):
                    types_live[e["type"]] = types_live.get(e["type"], 0) + 1
        except Exception:                     # noqa: BLE001 — page live corrompue : on republie
            n_live, types_live, meta_live = 0, {}, {}
    if n_live and n_neuf < 0.7 * n_live and not a.force:
        print(f"[publier] REFUS : {n_neuf} cartes contre {n_live} en ligne (< 70 %). "
              f"Page live CONSERVÉE — enquêter (source dégradée ?), puis --force si volontaire.")
        return 1
    # V3 (DECISIONS_V3 §A3.2, deuxième verrou) : une CATÉGORIE entière qui disparaît (tous les médias, toutes les
    # publications…) passait sous le seuil global de 70 % (22 médias sur 991 cartes). Refus si un type publié en
    # ligne à 5 cartes ou plus tombe à 0 (types d'affichage communs aux deux versions seulement).
    types_neuf = {}
    for e in d["entities"]:
        types_neuf[e["type"]] = types_neuf.get(e["type"], 0) + 1
    vides = sorted(t for t in TYPES_AFFICHAGE if types_live.get(t, 0) >= 5 and not types_neuf.get(t))
    if vides and not a.force:
        print(f"[publier] REFUS : plus aucune carte de type {vides} (en ligne : "
              f"{', '.join(f'{t} {types_live[t]}' for t in vides)}). Page live CONSERVÉE — source dégradée ? "
              f"--force si volontaire.")
        return 1

    # (15.11.2026) Une SOURCE qui fond : le seuil global ne le voit pas quand elle pèse peu (13 médias sur 962
    # cartes). On compare les compteurs de sources que chaque build écrit dans meta.
    fondues = []
    for cle, nom in COMPTEURS:
        avant, apres = meta_live.get(cle), d["meta"].get(cle)
        if isinstance(avant, int) and isinstance(apres, int) and avant >= 5 and apres < 0.7 * avant:
            fondues.append(f"{nom} : {apres} contre {avant}")
    if fondues and not a.force:
        print(f"[publier] REFUS : une source a perdu plus de 30 % de ses entrées ({' ; '.join(fondues)}). Page live "
              f"CONSERVÉE — source vidée ou tronquée ? La rétablir depuis backups/derniere-publication/, ou --force "
              f"si la baisse est voulue.")
        return 1

    # --- 3. publication atomique -------------------------------------------------
    live.parent.mkdir(parents=True, exist_ok=True)
    copie_atomique(neuf, live)
    copie_atomique(neuf_excl, LIVE / "data" / EXCLUSIONS)     # V4 (§B9) : liste lisible des retraits
    # v11 : logo de l'institution (copié par le build depuis instance.toml, désigné par meta.instance.logo)
    logos = sorted((DATA / "web" / "data").glob("logo.*"))
    for f in (LIVE / "data").glob("logo.*"):
        if f.name not in {x.name for x in logos}:
            f.unlink()
    for f in logos:
        copie_atomique(f, LIVE / "data" / f.name)
    # (14.11.2026) Les trois fichiers sources ne sont plus recopiés dans le dossier servi : ils y étaient
    # téléchargeables par n'importe qui. Ils vivent dans scp-harvest/, que le cron lit directement.
    # Référence des sources publiées (voir l'en-tête). Un échec ici n'annule pas la publication : il est dit.
    try:
        REFERENCE.mkdir(parents=True, exist_ok=True)
        for nom in SOURCES:
            if (DATA / nom).exists():
                copie_atomique(DATA / nom, REFERENCE / nom)
    except OSError as exc:
        print(f"[publier] ATTENTION : copie de référence des sources impossible ({exc}) — {REFERENCE} n'est pas à jour")
    delta = n_neuf - n_live
    print(f"[publier] page MAJ — {n_neuf} cartes servies "
          f"({delta:+d} vs {n_live}) | MAJ affichée : {d['meta'].get('date')} | "
          f"{len(x['exclusions'])} retraits publiés dans data/{EXCLUSIONS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
