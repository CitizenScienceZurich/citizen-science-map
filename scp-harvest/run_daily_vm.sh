#!/bin/bash
# MAJ QUOTIDIENNE SCP (VM) — déterministe, SANS claude (modèle Observatoire IA).
# moisson -> intégration strong (corpus+media) -> build -> publication VÉRIFIÉE de la page.
#
# 2026-08-07 : la publication passe par publier.py (JSON valide + seuil de non-régression
# de 70 % + os.replace atomique) au lieu d'un `cp -f` aveugle qui comptait les entités APRÈS
# coup ; et check_alertes.py écrit des lignes ALERTE dans logs/alertes.log (une lane qui
# tombe à 0, le quota OpenAlex épuisé, le stock de candidats qui gonfle). Sans ça, les pannes
# restaient invisibles des semaines.
#
# NB : pas de `set -e` — chaque étape décide elle-même de l'arrêt (et de l'ALERTE) par son `|| { … }`.
# Code de sortie : 0 seulement si TOUT a réussi (y compris check_alertes.py) ; sinon 1 et une ALERTE.
set -uo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1     # le dossier de ce script, où qu'il soit installé
# Institution et dossier des données : mêmes règles que instance/paths.py (SCP_INSTANCE ou ../.instance ; SCP_DATA ou ../data/<id>).
SCP_INSTANCE="${SCP_INSTANCE:-$(cat ../.instance 2>/dev/null)}"
export SCP_INSTANCE
[ -n "$SCP_INSTANCE" ] || { echo "ARRÊT : institution inconnue (SCP_INSTANCE, ou le fichier .instance à côté de scp-harvest/)" >&2; exit 1; }
DATA="${SCP_DATA:-$(cd .. && pwd)/data/$(basename "$SCP_INSTANCE")}"
export SCP_DATA="$DATA"
# Lignes du cron (« --cron ») : le passage n'a lieu que si la mise à jour automatique est activée dans la vue
# d'administration (fichier data/<id>/schedule.on). Lancé à la main ou depuis la vue : toujours.
if [ "${1:-}" = "--cron" ] && [ ! -f "$DATA/schedule.on" ]; then exit 0; fi
mkdir -p "$DATA/logs" "$DATA/web/data"
LOG="$DATA/logs/daily_$(date +%F).log"
ALERTES="$DATA/logs/alertes.log"

alerte() {   # visible dans le log du jour ET cumulée dans le fichier court d'alertes
  echo "ALERTE $(date "+%F %T") : $*" | tee -a "$ALERTES"
}

# Alertes par courriel (facultatif) : avec SCP_ALERTES_COURRIEL=1, les alertes de CE passage sont aussi écrites sur
# la sortie du script, que cron envoie à l'adresse MAILTO de la crontab (voir README). Sans ce réglage : rien.
ALERTES_AVANT=0                                # au tout premier passage, le fichier d'alertes n'existe pas encore
[ -f "$ALERTES" ] && ALERTES_AVANT=$(wc -l < "$ALERTES")
exec 8>&1                                      # la sortie du script, gardée : le reste part dans le journal du jour
dire_alertes() {
  [ "${SCP_ALERTES_COURRIEL:-}" = "1" ] && [ -f "$ALERTES" ] && tail -n "+$((ALERTES_AVANT + 1))" "$ALERTES" >&8
  return 0
}
trap dire_alertes EXIT

# Un seul passage à la fois : si le passage hebdomadaire tourne encore (il a déjà duré jusqu'à 06:07), celui-ci
# attend sa fin, trois heures au plus. Sans `flock` (hors Linux), pas de verrou : le script tourne quand même.
if command -v flock >/dev/null 2>&1; then
  exec 9> "$DATA/logs/.passage.verrou"
  if ! flock -w 10800 9; then
    alerte "passage quotidien annulé : un autre passage tient le verrou logs/.passage.verrou depuis plus de trois heures — page live inchangée" >> "$LOG" 2>&1
    exit 1
  fi
fi
# Un déploiement en cours, ou interrompu sans avoir pu se restaurer (verrou laissé en place), laisse peut-être un
# mélange de deux versions : on ne tourne pas dessus.
if [ -d "$DATA/backups/.deploiement-en-cours" ]; then
  alerte "passage quotidien annulé : un déploiement est en cours ou a été interrompu (backups/.deploiement-en-cours, posé le $(cat "$DATA/backups/.deploiement-en-cours/depuis" 2>/dev/null)) — page live inchangée ; voir README § 6" >> "$LOG" 2>&1
  exit 1
fi

{
  echo "[$(date "+%F %T")] === MAJ QUOTIDIENNE SCP (déterministe) ==="
  # L'archive d'abord : l'état d'avant ce passage. Son échec n'empêche pas le passage, mais se voit.
  python3 archiver.py                                      || { alerte "archive quotidienne des données en échec (disque plein ?) — voir $LOG"; ARCHIVE_KO=1; }
  python3 harvest_allsources_cs.py                         || { alerte "ECHEC harvest — page live inchangée"; exit 1; }
  python3 integrate_daily_det.py --run "daily_$(date +%F)" || { alerte "ECHEC integrate — page live inchangée"; exit 1; }
  python3 build_cartographie.py                            || { alerte "ECHEC build — page live inchangée"; exit 1; }
  python3 publier.py                                       || { alerte "PUBLICATION REFUSÉE — page live conservée telle quelle"; exit 1; }
  # V3 (DECISIONS_V3 §A3.14) : un échec du contrôle d'alertes ne doit plus finir « au vert » (code 0, « FIN »,
  # aucune ALERTE) — la page est déjà publiée, mais les pannes de moisson ne sont plus surveillées.
  python3 check_alertes.py                                 || { alerte "contrôle d'alertes en panne (page déjà publiée) — check_alertes.py en échec, voir $LOG"; echo "[$(date "+%F %T")] === FIN (contrôle d'alertes en échec) ==="; exit 1; }
  echo "[$(date "+%F %T")] === FIN ==="
  [ "${ARCHIVE_KO:-0}" = 0 ] || exit 1
} >> "$LOG" 2>&1
