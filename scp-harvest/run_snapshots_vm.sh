#!/bin/bash
# PASSAGE HEBDOMADAIRE (cron du dimanche) : régénère les instantanés FNS et CORDIS lus par les lanes snf et
# cordis, puis moissonne les sources lentes. Ces lanes sont de purs lecteurs : sans ces fichiers elles
# renvoient [] (« 0 items en 0s »), ce qui les a laissées mortes de la mise en service du cron au 2026-08-07.
#
# Une étape en échec n'arrête pas les suivantes (l'ancien instantané, les anciens résultats restent en service),
# mais elle écrit une ligne ALERTE dans logs/alertes.log — le seul fichier à surveiller — et le script rend 1.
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
mkdir -p "$DATA/logs"
LOG="$DATA/logs/snapshots_$(date +%F).log"
ALERTES="$DATA/logs/alertes.log"
ECHECS=0

alerte() {   # visible dans le journal du passage ET cumulée dans le fichier court d'alertes
  echo "ALERTE $(date "+%F %T") : $*" | tee -a "$ALERTES"
  ECHECS=$((ECHECS + 1))
}

# Alertes par courriel (facultatif) : voir run_daily_vm.sh et le README.
ALERTES_AVANT=0                                # au tout premier passage, le fichier d'alertes n'existe pas encore
[ -f "$ALERTES" ] && ALERTES_AVANT=$(wc -l < "$ALERTES")
exec 8>&1                                      # la sortie du script, gardée : le reste part dans le journal du jour
dire_alertes() {
  [ "${SCP_ALERTES_COURRIEL:-}" = "1" ] && [ -f "$ALERTES" ] && tail -n "+$((ALERTES_AVANT + 1))" "$ALERTES" >&8
  return 0
}
trap dire_alertes EXIT

# Un seul passage à la fois : si le passage quotidien tourne encore, celui-ci attend sa fin (trois heures au plus).
if command -v flock >/dev/null 2>&1; then
  exec 9> "$DATA/logs/.passage.verrou"
  if ! flock -w 10800 9; then
    alerte "passage hebdomadaire annulé : un autre passage tient le verrou logs/.passage.verrou depuis plus de trois heures" >> "$LOG" 2>&1
    exit 1
  fi
fi
if [ -d "$DATA/backups/.deploiement-en-cours" ]; then            # déploiement en cours ou interrompu : voir run_daily_vm.sh
  alerte "passage hebdomadaire annulé : un déploiement est en cours ou a été interrompu (backups/.deploiement-en-cours) ; voir README § 6" >> "$LOG" 2>&1
  exit 1
fi

{
  echo "[$(date "+%F %T")] === REGEN SNAPSHOTS (FNS + CORDIS) ==="
  python3 tools/build_snf_grants_scp.py \
    || alerte "passage hebdomadaire : ECHEC de l'instantané FNS (tools/build_snf_grants_scp.py) — l'ancien reste en service, voir $LOG"
  python3 tools/build_cordis_scp.py \
    || alerte "passage hebdomadaire : ECHEC de l'instantané CORDIS (tools/build_cordis_scp.py) — l'ancien reste en service, voir $LOG"
  # Lanes à cadence hebdomadaire : coûteuses et sans variation quotidienne. Fusionnées dans la moisson (--merge)
  # pour que les passages quotidiens suivants les trouvent dans les bruts.
  SCP_LANES_HEBDO=1 python3 harvest_allsources_cs.py --merge --only citizenscience_eu crawl registries \
    || alerte "passage hebdomadaire : ECHEC des sources lentes (citizenscience_eu, crawl, registries) — leurs derniers résultats restent en service, voir $LOG"
  ls -la "$DATA/snapshots/snf_grants.json" "$DATA/snapshots/cordis_projects.json"
  if [ "$ECHECS" -gt 0 ]; then
    echo "[$(date "+%F %T")] === FIN ($ECHECS étape(s) en échec) ==="
  else
    echo "[$(date "+%F %T")] === FIN ==="
  fi
} >> "$LOG" 2>&1
[ "$ECHECS" -eq 0 ]
