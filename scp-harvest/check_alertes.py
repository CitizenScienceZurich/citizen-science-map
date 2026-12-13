#!/usr/bin/env python3
"""Détection d'anomalies après la moisson quotidienne (appelé par run_daily_vm.sh).

Motivation : la plateforme n'avait AUCUNE alerte. Les lanes snf/cordis ont rendu « 0 items
en 0s » pendant des semaines sans que rien ne le signale, le quota OpenAlex se vidait chaque
matin en silence, et le stock de candidats est monté à 86 sans que personne ne le voie. Un
log de 20 000 caractères que personne ne lit n'est pas une alerte.

Ce script compare la moisson du jour à celle de la veille et écrit des lignes `ALERTE …`
dans le log du jour ET dans `logs/alertes.log` (fichier court, cumulé, à lire en premier).

Détecte :
  · une lane qui TOMBE à zéro alors qu'elle produisait la veille (panne d'API, config perdue) ;
  · les lanes durablement à zéro (config absente, comme snf/cordis avant le 2026-08-07) ;
  · le quota OpenAlex épuisé (les trois lanes OpenAlex à zéro le même jour) ;
  · le stock de candidats qui gonfle → une passe `/lance` est due ;
  · une chute du volume brut global de plus de 25 % d'un jour à l'autre ;
  · (14.11.2026) une publication automatique MASSIVE : le cron ajoute d'ordinaire 0 à 3 ressources par jour ;
    les 5 et 6 novembre 2026 il en a publié 69 puis 29, toutes venues d'OpenAIRE et 93 d'entre elles sans lien
    avec l'institution, sans qu'aucune alerte ne se lève. Alerte dès SEUIL_AJOUTS ressources intégrées depuis le dernier
    contrôle (le bilan de l'intégration les cumule : un build en échec puis une reprise ne les font pas oublier) ;
  · (14.11.2026) une source qui DÉRIVE ou une vérification en panne : bond, pour une même source, du nombre de
    publications `fort` que le garde-fou de périmètre (scp_perimetre) a rétrogradées faute de rattachement
    attesté. La cause peut être la source (elle rend des publications signées ailleurs) ou la
    vérification (OpenAlex ou IRIS muets) : le message donne les deux pistes.

V3 (DECISIONS_V3 §A3.14) : un état de la veille (`logs/lane_counts_prev.json`) illisible ou mal formé ne fait
plus tomber le contrôle : ALERTE, état réinitialisé (la comparaison reprend demain) ; l'état est écrit de
façon ATOMIQUE (fichier temporaire + os.replace), pour qu'un arrêt en cours d'écriture ne le corrompe plus.
Code de sortie ≠ 0 seulement si le contrôle lui-même n'a pas pu se faire (run_daily_vm.sh alerte alors).

Usage : python3 check_alertes.py
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
PREV = DATA / "logs" / "lane_counts_prev.json"
ALERTES = DATA / "logs" / "alertes.log"
SEUIL_STOCK = 40          # au-delà, une passe de jugement est due
MUETTE_JOURS = 7          # une lane sans aucune production depuis 7 jours est suspecte
CHUTE_BRUTS = 0.75        # < 75 % du volume de la veille = suspect
SEUIL_AJOUTS = 15         # ressources publiées par le cron en un jour (d'ordinaire 0 à 3)
SEUIL_DERIVE = 10         # publications `fort` rétrogradées par le garde-fou de périmètre, en plus de la veille
BILAN_INTEGRATION = DATA / "logs" / "derniere_integration.json"
OA_LANES = {"openalex"}
# Lanes au silence expliqué, constatées dans une instance (aucune pour l'instant) : {lane: raison}. Elles sortent de
# l'alerte « muette » et sont rappelées sur une ligne d'INFO.
MUETTES_CONNUES: dict = {}


def _lanes_excusees() -> set[str]:
    """Lanes dont le log du jour dit explicitement pourquoi elles rendent 0."""
    import re
    import time
    excusees: set[str] = set()
    # On balaie TOUS les logs écrits dans les 24 h, quel que soit leur nom : deviner
    # « logs/valid3_%s.log » avec la date en tirets alors que le fichier s'appelle
    # « valid3_20260809.log » ne trouve rien, et l'excuse est perdue en silence.
    limite = time.time() - 86400
    for p in (DATA / "logs").glob("*.log"):
        try:
            if p.stat().st_mtime < limite:
                continue
            txt = p.read_text("utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"\[([a-z_0-9]+)\][^\n]*?(?:sautée|ATTENTION quota|lane sautée)", txt):
            excusees.add(m.group(1))
    return excusees


def _lire_etat_veille(msgs: list) -> dict:
    """État de la veille ; illisible ou mal formé → ALERTE (dans `msgs`) et état vide (réinitialisation)."""
    if not PREV.exists():
        return {}
    try:
        prev = json.loads(PREV.read_text("utf-8"))
        if not isinstance(prev, dict):
            raise ValueError(f"racine de type {type(prev).__name__}, objet attendu")
        counts = prev.get("counts") or {}
        last = prev.get("last_nonzero") or {}
        if not isinstance(counts, dict) or not isinstance(last, dict):
            raise ValueError("« counts » ou « last_nonzero » n'est pas un objet")
        prev["counts"] = {str(k): int(v) for k, v in counts.items()}
        for k, v in last.items():
            date.fromisoformat(str(v))            # date lisible, sinon état réinitialisé
        return prev
    except Exception as exc:                  # noqa: BLE001 — JSON tronqué, types inattendus, date invalide
        msgs.append(f"état de la veille {PREV.name} illisible ({exc.__class__.__name__}: {str(exc)[:120]}) — "
                    "réinitialisé : les comparaisons avec la veille reprendront demain")
        return {}


def _ecrire_atomique(path: Path, texte: str) -> None:
    """Écriture atomique : fichier temporaire du même répertoire puis os.replace (jamais de fichier à moitié écrit)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(texte, "utf-8")
    os.replace(tmp, path)


def main() -> None:
    bruts = json.loads((DATA / "cs_allsources_bruts.json").read_text("utf-8"))
    counts = {k: int(v) for k, v in (bruts.get("counts") or {}).items()}
    msgs: list[str] = []
    prev = _lire_etat_veille(msgs)
    aujourdhui = date.today().isoformat()
    prev_counts = dict(prev.get("counts") or {})

    # Une lane peut rendre 0 pour une raison CONNUE et annoncée dans le log : quota
    # d'API épuisé, cadence hebdomadaire. Ce n'est pas une panne, et le signaler
    # comme telle apprend à ne plus lire les alertes — le 2026-08-09, six alertes
    # ont été émises pour des lanes volontairement sautées.
    excusees = _lanes_excusees()
    tombees = sorted(k for k, v in counts.items()
                     if v == 0 and prev_counts.get(k, 0) > 0 and k not in excusees)
    if excusees:
        print(f"[alertes] lanes à 0 pour raison annoncée (non alertées) : "
              f"{', '.join(sorted(excusees))}")
    if tombees:
        for k in tombees:
            msgs.append(f"lane « {k} » TOMBÉE à 0 (hier : {prev_counts[k]}) — API en panne "
                        f"ou configuration perdue ?")

    # Lane muette depuis longtemps. On suit la DERNIÈRE production réelle plutôt que
    # « zéro deux jours de suite » : nau et recunil rendent légitimement 0 la plupart des
    # jours, et une alerte quotidienne sur elles noierait les vraies (fatigue d'alerte).
    last_nz = dict(prev.get("last_nonzero") or {})
    for k, v in counts.items():
        if v > 0:
            last_nz[k] = aujourdhui
        else:
            last_nz.setdefault(k, aujourdhui)
    muettes, connues = [], []
    for k, v in counts.items():
        if v:
            continue
        if k in MUETTES_CONNUES or k in excusees:   # zéro expliqué (diagnostic ou raison annoncée au log)
            connues.append(k)
            continue
        jours = (date.today() - date.fromisoformat(last_nz[k])).days
        if jours >= MUETTE_JOURS:
            muettes.append(f"{k} ({jours} j)")
    if connues:
        print("[alertes] INFO lanes à zéro expliqué (non alertées) : "
              + " ; ".join(f"{k} — {MUETTES_CONNUES.get(k, 'raison annoncée au log')}" for k in sorted(connues)))
    if muettes:
        msgs.append("lanes muettes depuis " + str(MUETTE_JOURS) + " jours ou plus : "
                    + ", ".join(sorted(muettes))
                    + " — vérifier leur configuration (une lane muette est indiscernable "
                      "d'une absence de résultat)")

    oa_zero = sorted(k for k in OA_LANES if k in counts and counts[k] == 0
                     and k not in excusees)
    if len(oa_zero) == len(OA_LANES & set(counts)) and oa_zero:
        msgs.append("les trois lanes OpenAlex sont à 0 — quota journalier probablement épuisé "
                    "(1000 requêtes, remise à zéro à minuit UTC) ; vérifier le compte de crédits "
                    "imprimé par chaque lane")

    # Chute du volume brut, calculée HORS des lanes excusées : les lanes hebdomadaires sont « sautées » chaque
    # jour de semaine, et tant que la moindre excuse suspendait toute la comparaison l'alerte ne partait jamais.
    total = sum(v for k, v in counts.items() if k not in excusees)
    total_prev = sum(v for k, v in prev_counts.items() if k not in excusees)
    if total_prev and total < CHUTE_BRUTS * total_prev:
        msgs.append(f"volume brut en chute : {total} items contre {total_prev} hier "
                    f"({100 * total / total_prev:.0f} %, hors lanes sautées pour raison annoncée)")

    cand = DATA / "cs_allsources_candidats.json"
    retrogrades, par_lane = None, {}
    if cand.exists():
        stats = json.loads(cand.read_text("utf-8")).get("stats", {})
        frais = stats.get("frais", 0)
        if frais >= SEUIL_STOCK:
            msgs.append(f"{frais} candidats en attente de jugement (seuil {SEUIL_STOCK}) "
                        f"— un fichier de revue est dû (python3 review.py export)")
        # Garde-fou de périmètre : une source qui se met à rendre des publications hors périmètre fait BONDIR
        # le nombre de `fort` rétrogradées POUR CETTE SOURCE. On compare à la veille, source par source (ces
        # candidats restent dans la file tant qu'une passe /lance ne les a pas jugés : le total ne dit rien, et
        # une baisse ailleurs ne doit pas masquer une hausse ici).
        perim = stats.get("perimetre") if isinstance(stats.get("perimetre"), dict) else None
        if perim is not None:
            retrogrades = int(perim.get("retrogrades") or 0)
            par_lane = {str(k): int(v) for k, v in (perim.get("retrogrades_par_lane") or {}).items()}
            veille_lanes = prev.get("retrogrades_par_lane")
            veille = prev.get("retrogrades_perimetre")
            if isinstance(veille_lanes, dict):
                hausses = {k: v - int(veille_lanes.get(k) or 0) for k, v in par_lane.items()}
            elif isinstance(veille, int):                # état écrit avant le suivi par source : comparaison du total
                hausses = {"toutes sources": retrogrades - veille}
            else:
                hausses = {}
            fortes = {k: v for k, v in hausses.items() if v >= SEUIL_DERIVE}
            if fortes:
                msgs.append(f"{sum(fortes.values())} publications `fort` de plus qu'hier au rattachement non attesté "
                            f"({', '.join(f'{k} +{v}' for k, v in sorted(fortes.items()))} ; {retrogrades} en tout : "
                            f"{par_lane}) — elles ne sont PAS publiées. Soit la source rend des publications qui ne "
                            f"sont pas du périmètre, soit la vérification n'a pas pu se faire (OpenAlex ou dépôt institutionnel muets, "
                            f"quota) : lire la ligne [périmètre] du journal du jour")
            elif retrogrades:
                print(f"[alertes] INFO garde-fou de périmètre : {retrogrades} publication(s) `fort` en attente de "
                      f"jugement faute de rattachement attesté {par_lane or ''}")

    # Publication automatique massive (bilan écrit par integrate_daily_det.py).
    # `en_attente` : ce que l'intégration a ajouté depuis le dernier contrôle d'alertes (ce script ne tourne
    # qu'après une publication réussie : ces ajouts viennent donc de partir en ligne). Lu, puis remis à zéro.
    try:
        bilan = json.loads(BILAN_INTEGRATION.read_text("utf-8"))
        if isinstance(bilan, dict):
            attente = bilan.get("en_attente")
            if not isinstance(attente, dict):            # bilan écrit avant ce champ : celui du jour seulement
                attente = ({"corpus": bilan.get("corpus"), "media": bilan.get("media")}
                           if bilan.get("date") == aujourdhui else {})
            n_pub, n_med = int(attente.get("corpus") or 0), int(attente.get("media") or 0)
            n_ent = int(attente.get("entites") or 0)
            if n_pub + n_med + n_ent >= SEUIL_AJOUTS and bilan.get("premiere"):
                # Instance neuve : le premier remplissage publie d'un coup tout ce qui est prouvé. Pas d'alerte, mais
                # la ligne le dit, pour qu'on sache que le seuil ne s'est pas appliqué ce jour-là.
                print(f"[alertes] INFO premier remplissage d'une instance neuve : {n_pub + n_med + n_ent} ressources "
                      f"publiées automatiquement ({n_pub} publications, {n_med} médias, {n_ent} fiches projets, formations, structures ou personnes) — "
                      f"l'alerte de publication massive (seuil {SEUIL_AJOUTS}) ne s'applique pas à ce premier passage")
            elif n_pub + n_med + n_ent >= SEUIL_AJOUTS:
                msgs.append(f"{n_pub + n_med + n_ent} ressources publiées automatiquement depuis le dernier contrôle "
                            f"({n_pub} publications, {n_med} médias, {n_ent} fiches projets, formations, structures ou personnes ; seuil "
                            f"{SEUIL_AJOUTS}) — d'ordinaire 0 à 3 par jour : vérifier qu'une source n'a pas dérivé (les "
                            f"5 et 6.11.2026 : 98 publications en deux jours, dont 93 retirées ensuite faute de lien "
                            f"avec l'institution)")
            if n_pub + n_med + n_ent or "en_attente" not in bilan:
                bilan["en_attente"] = {"corpus": 0, "media": 0, "entites": 0}
                _ecrire_atomique(BILAN_INTEGRATION, json.dumps(bilan, ensure_ascii=False, indent=1))
    except (OSError, ValueError, TypeError):
        pass                                   # pas de bilan (intégration non lancée) : rien à signaler

    # (V3 : même format de ligne que run_daily_vm.sh et build_cartographie.py — « ALERTE AAAA-MM-JJ HH:MM:SS : … »)
    horo = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for m in msgs:
        print(f"ALERTE {horo} : [check_alertes] {m}")
    if msgs:
        ALERTES.parent.mkdir(exist_ok=True)
        with ALERTES.open("a", encoding="utf-8") as fh:
            for m in msgs:
                fh.write(f"ALERTE {horo} : [check_alertes] {m}\n")
    else:
        print("[alertes] RAS")

    PREV.parent.mkdir(exist_ok=True)
    etat = {"date": aujourdhui, "counts": counts, "last_nonzero": last_nz}
    if retrogrades is not None:
        etat["retrogrades_perimetre"] = retrogrades
        etat["retrogrades_par_lane"] = par_lane
    _ecrire_atomique(PREV, json.dumps(etat, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
