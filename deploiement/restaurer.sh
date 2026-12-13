#!/bin/bash
# Remet le CODE et le dossier de l'institution dans l'état d'avant un déploiement. Ne touche jamais aux données : elles
# n'appartiennent qu'au serveur, et un déploiement ne les modifie pas.
#
# deployer.sh dépose une copie de ce script à côté de chaque sauvegarde et la lance lui-même, avec
# --deploiement-interrompu, quand un déploiement s'arrête avant d'être vérifié. Pour revenir sur un déploiement réussi,
# sur le serveur, dans le dossier de l'instance :
#
#     bash data/<institution>/backups/avant-deploiement-<date>.restaurer.sh
#
# La page publiée : remise telle qu'elle était si rien n'a été intégré depuis la sauvegarde (déploiement interrompu) ;
# sinon reconstruite par le code restauré, à partir des données actuelles.
#
# Refuse (code 1, rien n'est changé) pendant un passage du cron, dont il tient ensuite le verrou jusqu'à la fin ; pendant
# un déploiement ; et, avec --deploiement-interrompu, si le verrou de déploiement n'est pas celui de cette sauvegarde.
set -u
moi="${BASH_SOURCE[0]}"
nom="$(basename "$moi" .restaurer.sh)"
cd "$(dirname "$moi")" || exit 1
sauvegardes="$(pwd -P)"
cd ../../.. || exit 1                                   # le dossier de l'instance : celui qui contient scp/ et data/
donnees="${sauvegardes#"$(pwd -P)"/}"; donnees="${donnees%/backups}"
sauvegarde="$donnees/backups/$nom.tgz"; ajouts="$donnees/backups/$nom.ajouts.txt"; produits="$donnees/backups/$nom.produits.tgz"
[ -f "$sauvegarde" ] && [ -f "$ajouts" ] && [ -f "$produits" ] || { echo "sauvegarde introuvable : $sauvegarde (avec .ajouts.txt et .produits.tgz)" >&2; exit 1; }
VERROU="$donnees/backups/.deploiement-en-cours"
VERROU_PRIS=0; RESTAURATION_PRISE=0
trap '[ "$RESTAURATION_PRISE" = 1 ] && rmdir "$VERROU/restauration" 2>/dev/null; [ "$VERROU_PRIS" = 1 ] && rm -rf "$VERROU"' EXIT
refus() { echo "REFUS : $* — rien n'a été restauré." >&2; exit 1; }
if command -v flock >/dev/null 2>&1; then
  mkdir -p "$donnees/logs"
  exec 9> "$donnees/logs/.passage.verrou"
  flock -n 9 || refus "un passage du cron est en cours (verrou $donnees/logs/.passage.verrou). Réessayer après sa fin"
fi
if [ "${1:-}" = "--deploiement-interrompu" ]; then
  [ -d "$VERROU" ] || refus "aucun déploiement interrompu ($VERROU absent). Pour revenir sur un déploiement réussi : bash $moi (sans option)"
  proprietaire=$(cat "$VERROU/sauvegarde" 2>/dev/null || true)
  [ "$proprietaire" = "$nom" ] || refus "le verrou de déploiement n'est pas celui du déploiement de cette sauvegarde ($nom) : $([ -n "$proprietaire" ] && echo "il appartient à $proprietaire, dont il faut lancer le script de restauration" || echo "il a été posé avant toute sauvegarde, donc rien n'a été écrit : vérifier qu'aucun déploiement ne tourne, puis rm -r $VERROU")"
  mkdir "$VERROU/restauration" 2>/dev/null || refus "une autre restauration de ce déploiement tourne déjà ($VERROU/restauration)"
  RESTAURATION_PRISE=1
  reconstruire=0
  [ -z "$(find "$donnees/logs" -maxdepth 1 -name derniere_integration.json -newer "$sauvegarde" 2>/dev/null)" ] || reconstruire=1
else
  mkdir "$VERROU" 2>/dev/null || refus "un déploiement est en cours ($VERROU, posé le $(cat "$VERROU/depuis" 2>/dev/null)). S'il a été interrompu sans pouvoir se terminer : bash $moi --deploiement-interrompu, puis rm -r $VERROU"
  VERROU_PRIS=1
  echo "$(date '+%F %T') (restauration lancée à la main)" > "$VERROU/depuis"
  reconstruire=1
fi
# Un build ou une publication du déploiement interrompu tournent peut-être encore (connexion perdue) : les arrêter,
# sinon ils publieraient après la restauration. Reconnus à leur dossier de travail (lu dans /proc : Linux).
ici="$(cd scp-harvest && pwd -P)"
for p in $(pgrep -u "$(id -un)" -f 'build_cartographie[.]py|publier[.]py' 2>/dev/null); do
  if [ "$(readlink "/proc/$p/cwd" 2>/dev/null)" = "$ici" ]; then
    kill "$p" 2>/dev/null && echo "   arrêté : processus $p (build ou publication en cours)"
  fi
done
sleep 1
rm -f scp/data/*.tmp "$donnees"/web/data/*.tmp
gzip -t "$sauvegarde" && gzip -t "$produits" || refus "sauvegarde abîmée"
tar xzf "$sauvegarde" || { echo "extraction de $sauvegarde impossible" >&2; exit 1; }
while read -r f; do
  [ -z "$f" ] || rm -f "$f"
done < "$ajouts"
rm -rf "context/.recu-${nom#avant-deploiement-}"; rm -f "$donnees/backups/.envoyes.${nom#avant-deploiement-}"*
echo "   code et configuration restaurés ; $(wc -l < "$ajouts" | tr -d ' ') fichier(s) ajouté(s) par le déploiement retiré(s)"
if [ "$reconstruire" = 0 ]; then
  # exactement les produits d'avant : ce qui n'existait pas est retiré
  rm -f scp/data/cartographie.json scp/data/exclusions.json
  rm -rf "$donnees/web" "$donnees/backups/derniere-publication"
  tar xzf "$produits" || { echo "extraction de $produits impossible" >&2; exit 1; }
  echo "   page publiée et dernier build remis"
else
  rm -f "$donnees/backups/deploiement-en-place.sha256" "$donnees/backups/deploiement-en-place.commit"
  (cd scp-harvest && unset SCP_INSTANCE SCP_CONTEXT SCP_DATA SCP_SITE && export PYTHONDONTWRITEBYTECODE=1 \
    && python3 build_cartographie.py | tail -2 && python3 publier.py) \
    || { echo "!! code restauré, mais le build ou la publication échouent : la page en ligne est celle d'avant la restauration" >&2; exit 1; }
  echo "   page reconstruite et publiée par le code restauré, avec les données actuelles"
fi
