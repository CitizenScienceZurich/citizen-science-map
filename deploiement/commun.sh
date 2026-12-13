# Fonctions communes à deployer.sh et sauvegarder_donnees.sh (ne pas lancer directement).
RACINE_DEPOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Réglages : deploiement/config.env, ou le fichier désigné par SCP_CONFIG (pour une seconde instance, un essai).
CONFIG="${SCP_CONFIG:-$RACINE_DEPOT/deploiement/config.env}"
# Ce qu'un déploiement envoie, et rien d'autre : le code (suivi par git) et le dossier de l'institution (hors de git).
CODE="scp scp-harvest defaults admin"   # admin/ : vue d'administration, servie par nginx derrière son propre mot de passe
arret() { echo "ARRÊT : $*" >&2; exit 1; }

[ -f "$CONFIG" ] || arret "réglages absents — copier deploiement/config.exemple.env en deploiement/config.env et l'adapter"
# shellcheck disable=SC1090
. "$CONFIG"
: "${SCP_SERVEUR:?SCP_SERVEUR manquant dans config.env}" "${SCP_RACINE:=.}" "${SCP_URL:?SCP_URL manquant dans config.env}" "${SCP_INSTANCE:?SCP_INSTANCE manquant dans config.env (nom du dossier de context/)}"
case "$SCP_INSTANCE" in ""|*[!a-z0-9-]*) arret "SCP_INSTANCE (« $SCP_INSTANCE ») : identifiant d'un dossier de context/ (minuscules, chiffres, tirets)" ;; esac
# Données de l'installation : seul le serveur y écrit. Les déploiements y gardent leur verrou et leurs sauvegardes.
DONNEES="data/$SCP_INSTANCE"
# Marque laissée par chaque déploiement réussi : le commit en place et l'empreinte des fichiers envoyés.
MARQUE="$DONNEES/backups/deploiement-en-place"
# SCP_RACINE est recopié tel quel dans des commandes distantes : ni espace, ni guillemet, ni caractère du shell.
case "$SCP_URL" in */) ;; *) SCP_URL="$SCP_URL/" ;; esac     # la barre oblique finale est ajoutée si elle manque
case "$SCP_RACINE" in *[!A-Za-z0-9._/~-]*) arret "SCP_RACINE (« $SCP_RACINE ») ne doit contenir que des lettres, chiffres, points, tirets et barres obliques" ;; esac

ssh_() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$SCP_SERVEUR" "$@"; }

empreinte() {   # empreinte SHA-256 d'un fichier local
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

empreinte_distante() {   # empreinte SHA-256 d'un fichier du serveur (chemin relatif à SCP_RACINE), vide s'il n'existe pas
  ssh_ "cd $SCP_RACINE && [ -f '$1' ] && sha256sum '$1' | cut -d' ' -f1 || true"
}

fichiers_contexte() {   # fichiers du dossier de l'institution à envoyer (ni fichiers cachés, ni verrous d'Excel)
  (cd "$RACINE_DEPOT" && find "context/$SCP_INSTANCE" -type f -not -name '.*' -not -name '~$*') \
    | python3 -c 'import sys, unicodedata; sys.stdout.reconfigure(encoding="utf-8"); sys.stdin.reconfigure(encoding="utf-8"); sys.stdout.write(unicodedata.normalize("NFC", sys.stdin.read()))' \
    | LC_ALL=C sort
}

controle_marque() {   # le dépôt local part-il bien de ce qui est en place sur le serveur ? (arrêt sinon, sauf ECRASER=1)
  # --silencieux : pas de ligne quand tout va bien (second contrôle, verrou de déploiement tenu)
  local etat commit modifies probleme="" silencieux="${1:-}"
  etat=$(ssh_ "cd $SCP_RACINE && if [ -f $MARQUE.commit ] && [ -f $MARQUE.sha256 ]; then cut -d' ' -f1 $MARQUE.commit; LC_ALL=C sha256sum -c $MARQUE.sha256 2>/dev/null | grep -v ': OK\$' || true; else echo ABSENTE; fi")
  commit=$(echo "$etat" | head -1)
  if [ "$commit" = "ABSENTE" ]; then
    [ -n "$silencieux" ] || echo "   (pas de marque de déploiement sur le serveur : premier déploiement avec ces scripts, contrôle du commit en place sauté)"
    return 0
  fi
  if ! git cat-file -e "$commit^{commit}" 2>/dev/null; then
    probleme="le serveur porte le commit $(echo "$commit" | cut -c1-9), inconnu de ce clone : quelqu'un a déployé depuis un autre clone — récupérer son travail (git pull) avant de déployer"
  elif ! git merge-base --is-ancestor "$commit" HEAD; then
    probleme="le serveur porte le commit $(echo "$commit" | cut -c1-9), qui n'est pas dans l'histoire de ce que vous déployez : déployer reviendrait en arrière — fusionner ce commit d'abord"
  fi
  modifies=$(echo "$etat" | sed -n '2,$p' | sed -n 's/: FAILED.*$//p')
  if [ -z "$probleme" ] && [ -n "$modifies" ]; then
    probleme="$(echo "$modifies" | wc -l | tr -d ' ') fichier(s) envoyés ont été modifiés ou supprimés directement sur le serveur depuis le dernier déploiement ($(echo "$modifies" | head -5 | tr '\n' ' ')) : reporter ces changements dans le dépôt, sinon ils seront écrasés"
  fi
  if [ -z "$probleme" ]; then
    [ -n "$silencieux" ] || echo "   commit en place sur le serveur : $(echo "$commit" | cut -c1-9), ancêtre de ce qui est déployé ; fichiers du dépôt intacts sur le serveur"
  elif [ "${ECRASER:-}" = "1" ]; then
    echo "   attention (ECRASER=1, on passe outre) : $probleme"
  else
    arret "$probleme (ECRASER=1 pour passer outre ; la sauvegarde garde l'état actuel du serveur)"
  fi
}

orphelins_serveur() {   # fichiers du serveur qui ne viennent ni du dépôt ni de l'exploitation (.gitignore) → sortie standard
  local t; t=$(mktemp -d)
  ssh_ "cd $SCP_RACINE && find $CODE context \\( -type f -o -type l \\) -not -path '*/__pycache__/*' 2>/dev/null" | LC_ALL=C sort > "$t/serveur"
  { git -c core.quotePath=false ls-files $CODE; fichiers_contexte; } | LC_ALL=C sort > "$t/depot"
  LC_ALL=C comm -23 "$t/serveur" "$t/depot" > "$t/hors_depot"
  git check-ignore --no-index --stdin < "$t/hors_depot" 2>/dev/null | LC_ALL=C sort > "$t/exploitation" || true
  LC_ALL=C comm -23 "$t/hors_depot" "$t/exploitation"
  rm -rf "$t"
}

passage_en_cours() {   # un passage de la veille (cron ou lancé à la main) tourne-t-il dans cette instance ? → ses processus
  # Reconnu au dossier de travail des processus (les scripts du cron se placent dans scp-harvest/), pas à l'heure :
  # un passage ralenti par une panne peut déborder des fenêtres ci-dessous (le 5.11.2026 : fin à 06:03).
  # Le verrou des passages (data/<id>/logs/.passage.verrou), tenu par les deux scripts du cron et par une restauration, est
  # testé aussi : il couvre un passage qu'on ne reconnaîtrait pas à ses processus.
  ssh_ "d=\$(cd $SCP_RACINE/scp-harvest 2>/dev/null && pwd -P) || exit 0
    if command -v flock >/dev/null 2>&1 && [ -d \"\$d/../$DONNEES/logs\" ] && ! flock -n \"\$d/../$DONNEES/logs/.passage.verrou\" true 2>/dev/null; then
      echo 'verrou des passages tenu ($DONNEES/logs/.passage.verrou : passage du cron ou restauration)'
    fi
    for p in \$(pgrep -u \"\$(id -un)\" -f 'run_(daily|snapshots)_vm[.]sh|harvest_allsources_cs[.]py|integrate_daily_det[.]py|publier[.]py|build_cartographie[.]py' 2>/dev/null); do
      [ \"\$(readlink /proc/\$p/cwd 2>/dev/null)\" = \"\$d\" ] && tr '\\0' ' ' < /proc/\$p/cmdline | cut -c1-80
    done; true"
}

hors_fenetre_cron() {   # passages du cron (05:00–05:45 chaque jour, 03:30–04:10 le dimanche) ; refus avec marge : 04:50–05:50, 03:20–04:20
  local quand jour h en_cours
  quand=$(ssh_ "date '+%u %H%M'"); jour=${quand% *}; h=${quand#* }
  [ "${FORCER:-}" = "1" ] && return 0
  en_cours=$(passage_en_cours)
  [ -z "$en_cours" ] || arret "un passage de la veille est en cours sur le serveur ($(echo "$en_cours" | head -1 | sed 's/ *$//')) — réessayer quand il sera fini (FORCER=1 pour passer outre)."
  if [ "$h" -ge 0450 ] && [ "$h" -le 0550 ]; then
    arret "il est $h sur le serveur : le cron quotidien tourne entre 04:50 et 05:50. Réessayer après (FORCER=1 pour passer outre)."
  fi
  if [ "$jour" = "7" ] && [ "$h" -ge 0320 ] && [ "$h" -le 0420 ]; then
    arret "il est $h, dimanche, sur le serveur : le cron hebdomadaire tourne entre 03:20 et 04:20. Réessayer après (FORCER=1 pour passer outre)."
  fi
  return 0
}
