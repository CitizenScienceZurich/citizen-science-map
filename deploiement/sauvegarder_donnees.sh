#!/bin/bash
# Télécharge une copie des données du serveur (lecture seule là-bas).
#
#   bash deploiement/sauvegarder_donnees.sh              → sauvegardes/<institution>/donnees-<date>.tgz, vérifiée
#   bash deploiement/sauvegarder_donnees.sh --utiliser   et la met en place ici, dans data/<institution>/ (l'ancien
#                                                        dossier local est gardé à côté : data/<institution>.avant-<date>)
#
# Contient les fiches, les corrections, la file de jugement et les alertes ; pas les moissons brutes, les instantanés ni le
# dernier build, que le serveur refait. Rien de local n'est jamais renvoyé : les données n'appartiennent qu'au serveur.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/commun.sh"
cd "$RACINE_DEPOT"
MODE="${1:-}"
case "$MODE" in ""|--utiliser) ;; *) arret "option inconnue : $MODE" ;; esac
hors_fenetre_cron                                                # pas pendant qu'un passage écrit
TS=$(date +%Y%m%d-%H%M%S)
DOSSIER="sauvegardes/$SCP_INSTANCE"; FICHIER="$DOSSIER/donnees-$TS.tgz"
mkdir -p "$DOSSIER"; chmod 700 sauvegardes
trap 'rm -f "$FICHIER.tmp"' EXIT
ssh_ "set -e; cd $SCP_RACINE/$DONNEES; tar czf - --exclude=./backups --exclude=./snapshots --exclude=./web --exclude=./cs_allsources_bruts.json --exclude='*.tmp' --exclude='./logs/.*' ." > "$FICHIER.tmp" || arret "téléchargement impossible"
(cd scp-harvest && SCP_CONTEXT="$RACINE_DEPOT/context" SCP_INSTANCE="$SCP_INSTANCE" PYTHONDONTWRITEBYTECODE=1 "${PYTHON:-python3}" archiver.py --verifier "$RACINE_DEPOT/$FICHIER.tmp") || arret "la copie téléchargée est illisible"
chmod 600 "$FICHIER.tmp"; mv "$FICHIER.tmp" "$FICHIER"
echo "Copie des données : $FICHIER ($(wc -c < "$FICHIER" | tr -d ' ') octets)"
if [ "$MODE" = "--utiliser" ]; then
  if [ -d "$DONNEES" ]; then mv "$DONNEES" "$DONNEES.avant-$TS"; echo "   dossier local précédent gardé : $DONNEES.avant-$TS"; fi
  mkdir -p "$DONNEES"; tar xzf "$FICHIER" -C "$DONNEES"
  echo "   données du serveur en place dans $DONNEES"
fi
