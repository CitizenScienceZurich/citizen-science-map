#!/bin/bash
# Met en ligne l'état validé du dépôt (HEAD) et le dossier de l'institution, puis reconstruit et publie sur le serveur.
#
#   bash deploiement/deployer.sh                 # déploiement normal
#   bash deploiement/deployer.sh --a-blanc       # tous les contrôles, rien n'est écrit sur le serveur
#   bash deploiement/deployer.sh --installation  # première installation : scp/ et scp-harvest/ absents ou vides
#
# Envoyé : le code suivi par git (scp/, scp-harvest/, defaults/, admin/) et context/<institution>/, que git ne suit pas.
# Après l'envoi, le service de la vue d'administration (scp-admin.service, infra/setup_server.sh) est redémarré.
# JAMAIS envoyé, lu ni remplacé : les données (data/<institution>/ sur le serveur), qui n'appartiennent qu'à lui.
# Étapes : contrôles en lecture seule → verrou et sauvegarde → envoi → build et publication par le Python du serveur →
# vérifications sur le serveur, puis en ligne.
#
# Tout arrêt après la sauvegarde et avant la vérification — échec d'une étape, interruption — lance la restauration de
# l'état précédent (restaurer.sh, déposé à côté de la sauvegarde). Serveur injoignable : la commande à lancer est affichée.
#
# Codes de sortie : 0 = déployé et vérifié en ligne ; 1 = arrêt, rien n'a changé ou l'état précédent est restauré ;
# 2 = le serveur est à jour, mais le site public ne le reflète pas, ou laisse lire un fichier privé ; 130 = interrompu.
# Réglages ponctuels : FORCER=1 (malgré la fenêtre du cron ou un passage en cours), ECRASER=1 (le serveur porte un commit
# inconnu ou des fichiers modifiés sur place), PYTHON=… (Python local, 3.11 ou plus récent).
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/commun.sh"
cd "$RACINE_DEPOT"
MODE="${1:-}"
[ $# -le 1 ] || arret "une seule option à la fois : $*"
case "$MODE" in ""|--a-blanc|--installation) ;; *) arret "option inconnue : $MODE" ;; esac
PY="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1
TMPL=$(mktemp -d); trap 'rm -rf "$TMPL"' EXIT

echo "== 0. contrôles (lecture seule)"
[ -z "$(git status --porcelain --untracked-files=no)" ] || arret "le dépôt a des modifications non validées (git status) — faire un commit d'abord"
NON_SUIVIS=$(git status --porcelain --untracked-files=normal -- $CODE | grep '^??' || true)
[ -z "$NON_SUIVIS" ] || { echo "   attention : fichiers non suivis par git, donc NON envoyés :"; echo "$NON_SUIVIS" | sed 's/^/     /'; }
COMMIT=$(git rev-parse HEAD)
echo "   dépôt : $(git rev-parse --short HEAD) — $(git log -1 --format=%s | cut -c1-80)"
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || arret "Python 3.11 ou plus récent nécessaire ici (PYTHON=…)"
(cd scp-harvest && SCP_CONTEXT="$RACINE_DEPOT/context" "$PY" -m instance check "$SCP_INSTANCE" > "$TMPL/check" 2>&1) || { cat "$TMPL/check" >&2; arret "configuration de l'institution « $SCP_INSTANCE » invalide — rien n'a été écrit"; }
fichiers_contexte > "$TMPL/contexte"
echo "   institution : $SCP_INSTANCE, configuration valide, $(wc -l < "$TMPL/contexte" | tr -d ' ') fichier(s) à envoyer"
hors_fenetre_cron
ssh_ "python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'" || arret "le serveur n'a pas Python 3.11 ou plus récent (ou n'est pas joignable)"
EN_PLACE=$(ssh_ "cat $SCP_RACINE/.instance 2>/dev/null || true")
[ -z "$EN_PLACE" ] || [ "$EN_PLACE" = "$SCP_INSTANCE" ] || arret "ce serveur porte l'institution « $EN_PLACE », pas « $SCP_INSTANCE » : une installation, une institution (vérifier config.env)"
JOUR=$(ssh_ "date +%F")
deja_la() { ssh_ "cd $SCP_RACINE 2>/dev/null && find scp scp-harvest -mindepth 1 -print -quit 2>/dev/null || true"; }
if [ "$MODE" = "--installation" ]; then
  DEJA=$(deja_la)
  [ -z "$DEJA" ] || arret "$SCP_RACINE/${DEJA%%/*} n'est pas vide sur le serveur ($DEJA) : ce n'est pas une première installation."
else
  [ -n "$EN_PLACE" ] || arret "aucune installation reconnue sur le serveur ($SCP_RACINE/.instance absent) : --installation pour la première"
  controle_marque
  # Un déploiement n'efface jamais un fichier retiré du dépôt. On le signale.
  ORPHELINS=$(orphelins_serveur)
  [ -z "$ORPHELINS" ] || { echo "   attention : $(echo "$ORPHELINS" | wc -l | tr -d ' ') fichier(s) du serveur ne viennent ni du dépôt ni de l'exploitation (à supprimer là-bas s'ils sont obsolètes) :"; echo "$ORPHELINS" | head -20 | sed 's/^/     /'; }
fi
"$PY" - <<'PY_' || arret "un fichier Python ne se compile pas"
import pathlib
for p in pathlib.Path("scp-harvest").rglob("*.py"):
    compile(p.read_text("utf-8"), str(p), "exec")
PY_
command -v node >/dev/null 2>&1 && node --check scp/app.js && node --check scp/i18n.js && node --check admin/admin.js
"$PY" -c 'import json, pathlib; [json.loads(p.read_text("utf-8")) for d in ("scp/i18n", "admin/i18n") for p in pathlib.Path(d).glob("*.json")]' \
  || arret "un fichier de textes de l'interface (scp/i18n/*.json, admin/i18n/*.json) est illisible"
bash -n scp-harvest/run_daily_vm.sh && bash -n scp-harvest/run_snapshots_vm.sh && bash -n scp-harvest/run_job_vm.sh && bash -n deploiement/restaurer.sh
# Build d'essai, ici, sur des données neuves : un code qui ne tourne pas est vu avant d'être envoyé.
(cd scp-harvest && export SCP_INSTANCE SCP_CONTEXT="$RACINE_DEPOT/context" SCP_DATA="$TMPL/essai" \
  && "$PY" -m instance init > /dev/null && "$PY" build_cartographie.py > "$TMPL/build" 2>&1) || { tail -5 "$TMPL/build" >&2; arret "le build d'essai échoue — rien n'a été envoyé"; }
echo "   build d'essai : réussi"
[ "$MODE" = "--a-blanc" ] && { echo "À blanc : contrôles réussis, rien n'a été écrit sur le serveur."; exit 0; }

TS=$(date +%Y%m%d-%H%M%S)
NOM="avant-deploiement-$TS"
SAUV="$DONNEES/backups/$NOM.tgz"
AJOUTS="$DONNEES/backups/$NOM.ajouts.txt"            # fichiers que ce déploiement crée sur le serveur
PRODUITS="$DONNEES/backups/$NOM.produits.tgz"        # dernier build et page publiée, que le déploiement réécrit
RESTAURER="$DONNEES/backups/$NOM.restaurer.sh"
ENVOYES="$DONNEES/backups/.envoyes.$TS"              # liste des fichiers envoyés, le temps du déploiement
VERROU="$DONNEES/backups/.deploiement-en-cours"      # dossier-verrou : un seul déploiement à la fois, aucun passage du cron
RECU="context/.recu-$TS"                             # dossier de l'institution, le temps de le vérifier sur place
SAUVEGARDE_FAITE=0; INSTALLATION_COMMENCEE=0; TERMINE=0; VERROU_POSE=0
# Restauration à la SORTIE du script, quelle qu'en soit la cause, tant que le déploiement n'est pas vérifié. (Un piège
# ERR ne suffirait pas : bash ne le transmet pas aux fonctions, et c'est dans ssh_ que les étapes échouent.)
a_la_sortie() {
  local code=$?
  trap '' INT TERM HUP                                           # une seconde interruption ne coupe pas la restauration
  rm -rf "$TMPL"
  if [ "$INSTALLATION_COMMENCEE" = 1 ] && [ "$TERMINE" = 0 ]; then
    echo "!! installation interrompue (code $code) : sur le serveur, supprimer $SCP_RACINE/scp et $SCP_RACINE/scp-harvest (vides avant), puis relancer" >&2
  fi
  if [ "$SAUVEGARDE_FAITE" = 1 ] && [ "$TERMINE" = 0 ]; then
    echo "!! ARRÊT avant la fin (code $code) — restauration de l'état précédent" >&2
    if ssh_ "bash $SCP_RACINE/$RESTAURER --deploiement-interrompu" >&2; then
      echo "   état précédent restauré" >&2
    else
      echo "!! restauration NON faite (serveur injoignable ?). Le serveur est peut-être dans un état intermédiaire." >&2
      echo "   Dès que possible, sur le serveur, dans $SCP_RACINE :   bash $RESTAURER --deploiement-interrompu   puis   rm -r $VERROU" >&2
      return 0                                                   # le verrou reste : rien d'autre ne doit partir avant
    fi
  fi
  if [ "$VERROU_POSE" = 1 ]; then
    ssh_ "rm -rf $SCP_RACINE/$VERROU $SCP_RACINE/$RECU" || echo "!! verrou de déploiement non retiré : sur le serveur, rm -r $SCP_RACINE/$VERROU" >&2
  fi
}
trap a_la_sortie EXIT
trap 'exit 130' INT TERM HUP
# `mkdir` crée le dossier-verrou ou échoue s'il existe, sans intervalle entre les deux.
if ! ssh_ "mkdir -p $SCP_RACINE/$DONNEES/backups && chmod 700 $SCP_RACINE/data && mkdir $SCP_RACINE/$VERROU 2>/dev/null && echo \"\$(date '+%F %T')\" > $SCP_RACINE/$VERROU/depuis"; then
  DEPUIS=$(ssh_ "cat $SCP_RACINE/$VERROU/depuis 2>/dev/null" || true)
  [ -n "$DEPUIS" ] || arret "verrou de déploiement impossible à poser sur le serveur ($SCP_RACINE/$VERROU) : connexion ou droits à vérifier — rien n'a été écrit"
  arret "un autre déploiement est en cours sur le serveur (verrou $SCP_RACINE/$VERROU, posé le $DEPUIS) — rien n'a été écrit. Attendre sa fin ; s'il a été interrompu sans pouvoir se terminer, vérifier l'état du serveur puis supprimer ce dossier."
fi
VERROU_POSE=1
# Refaits verrou tenu : un autre déploiement a pu se terminer, un passage du cron commencer pendant les contrôles.
if [ "$MODE" = "--installation" ]; then
  DEJA=$(deja_la); [ -z "$DEJA" ] || arret "$SCP_RACINE/${DEJA%%/*} n'est plus vide sur le serveur ($DEJA) — rien n'a été écrit."
else
  controle_marque --silencieux
fi
if [ "${FORCER:-}" != "1" ]; then
  EN_COURS=$(passage_en_cours)
  [ -z "$EN_COURS" ] || arret "un passage de la veille vient de commencer sur le serveur — rien n'a été envoyé. Réessayer quand il sera fini"
fi
{ git -c core.quotePath=false ls-files $CODE; cat "$TMPL/contexte"; echo .instance; } | ssh_ "cat > $SCP_RACINE/$ENVOYES"
if [ "$MODE" != "--installation" ]; then
  echo "== 1. sauvegarde sur le serveur → $SCP_RACINE/$SAUV"
  # le verrou dit à quelle sauvegarde il appartient : seule la restauration de CE déploiement peut s'en servir
  ssh_ "echo $NOM > $SCP_RACINE/$VERROU/sauvegarde && cat > $SCP_RACINE/$RESTAURER" < deploiement/restaurer.sh
  # existants → dans la sauvegarde ; absents → notés : une restauration les retire. Le dossier actuel de l'institution
  # est sauvegardé en entier (l'envoi le remplace).
  ssh_ "set -e; cd $SCP_RACINE; : > $AJOUTS
    { while read -r f; do if [ -f \"\$f\" ]; then echo \"\$f\"; else echo \"\$f\" >> $AJOUTS; fi; done < $ENVOYES
      find context/$SCP_INSTANCE -type f 2>/dev/null || true; } | LC_ALL=C sort -u > $ENVOYES.existants
    tar czf $SAUV -T $ENVOYES.existants; gzip -t $SAUV
    find scp/data $DONNEES/web $DONNEES/backups/derniere-publication -type f 2>/dev/null > $ENVOYES.produits || true
    tar czf $PRODUITS -T $ENVOYES.produits; gzip -t $PRODUITS; rm -f $ENVOYES.existants $ENVOYES.produits
    chmod 600 $SAUV $PRODUITS
    echo \"   \$(wc -c < $SAUV | tr -d ' ') octets ; \$(wc -l < $AJOUTS | tr -d ' ') fichier(s) que ce déploiement ajoute\""
  SAUVEGARDE_FAITE=1
else
  echo "== 1. première installation dans $SCP_RACINE"
  INSTALLATION_COMMENCEE=1
  ssh_ "mkdir -p $SCP_RACINE/scp/data"
fi

echo "== 2. envoi du code et du dossier de l'institution"
git archive HEAD $CODE | ssh_ "tar xf - -C $SCP_RACINE"
# Le dossier de l'institution arrive à part, est vérifié par le code qui vient d'arriver, puis remplace l'ancien en entier
# (un fichier retiré ici disparaît là-bas). Il n'est lisible que par le compte du service.
"$PY" - "$TMPL/contexte" > "$TMPL/contexte.tar" <<'PY_'
# (Python plutôt que tar : celui de macOS décompose les accents des noms, que Linux ne recompose pas)
import os, sys, tarfile, unicodedata
noms = open(sys.argv[1], encoding="utf-8").read().splitlines()
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as t:
    for n in noms:
        i = t.gettarinfo(n, arcname=unicodedata.normalize("NFC", n))
        i.uid = i.gid = 0; i.uname = i.gname = ""; i.mode = 0o600
        with open(n, "rb") as f:
            t.addfile(i, f)
PY_
ssh_ "set -e; cd $SCP_RACINE; mkdir -p $RECU; chmod 700 context; tar xf - -C $RECU --strip-components=1
  (cd scp-harvest && PYTHONDONTWRITEBYTECODE=1 python3 -m instance check ../$RECU/$SCP_INSTANCE > /dev/null)
  rm -rf context/$SCP_INSTANCE; mv $RECU/$SCP_INSTANCE context/$SCP_INSTANCE; rmdir $RECU; echo $SCP_INSTANCE > .instance" < "$TMPL/contexte.tar"

echo "== 3. build et publication sur le serveur (date des statuts : $JOUR)"
ssh_ "set -e -o pipefail; cd $SCP_RACINE/scp-harvest; unset SCP_INSTANCE SCP_CONTEXT SCP_DATA SCP_SITE; export PYTHONDONTWRITEBYTECODE=1
  python3 -m instance init; SCP_DATE_STATUT=$JOUR python3 build_cartographie.py 2>&1 | tail -4; python3 publier.py"

echo "== 4. vérifications"
N_CARTES=$(ssh_ "cd $SCP_RACINE && python3 -c \"import json; print(len(json.load(open('$DONNEES/web/data/cartographie.json', encoding='utf-8'))['entities']))\"")
case "$N_CARTES" in ""|*[!0-9]*) echo "!! build du serveur illisible" >&2; exit 1 ;; esac
for f in cartographie.json exclusions.json; do
  CONSTRUIT=$(empreinte_distante "$DONNEES/web/data/$f"); PUBLIE=$(empreinte_distante "scp/data/$f")
  [ -n "$CONSTRUIT" ] && [ "$CONSTRUIT" = "$PUBLIE" ] || { echo "!! $f : la page publiée n'est pas le build du serveur" >&2; exit 1; }
done
echo "   serveur : $N_CARTES fiche(s), page publiée identique au build"
# Vue d'administration : son service relit le code envoyé. Absent (serveur préparé avant elle) : signalé, pas bloquant.
if ssh_ "systemctl cat scp-admin.service >/dev/null 2>&1"; then
  if ssh_ "sudo -n systemctl restart scp-admin.service"; then echo "   vue d'administration : service redémarré"
  else echo "   attention : vue d'administration non redémarrée (sudo -n systemctl restart scp-admin.service refusé ; voir infra/setup_server.sh)"; fi
else
  echo "   vue d'administration : service absent sur ce serveur (relancer infra/setup_server.sh pour l'installer)"
fi
TERMINE=1                                                        # vérifié sur le serveur : plus de restauration à la sortie
ssh_ "set -e; cd $SCP_RACINE; while read -r f; do sha256sum \"\$f\"; done < $ENVOYES > $MARQUE.sha256.tmp
  echo '$COMMIT déployé le $(date "+%F %T")' > $MARQUE.commit; mv $MARQUE.sha256.tmp $MARQUE.sha256; rm -f $ENVOYES" \
  || echo "   attention : marque du déploiement non écrite sur le serveur (le prochain déploiement ne pourra pas vérifier le commit en place)"
TMP="$TMPL/ligne"; mkdir "$TMP"; EN_LIGNE_KO=0
for f in index.html app.js i18n.js style.css i18n/fr.json i18n/de.json i18n/en.json; do
  http=$(curl -s -m 90 -o "$TMP/f" -w '%{http_code}' "$SCP_URL$f" || true)
  if [ "$http" = "401" ] && [ "${SCP_AUTH:-}" = "on" ]; then echo "   en ligne : $f derrière le mot de passe d'aperçu (SCP_AUTH=on) : comparaison sautée"
  elif [ "$http" != "200" ]; then echo "   !! en ligne : $f injoignable (réponse HTTP ${http:-aucune}) — vérifier SCP_URL et le serveur web"; EN_LIGNE_KO=1
  elif [ "$(empreinte "$TMP/f")" = "$(empreinte "scp/$f")" ]; then echo "   en ligne : $f identique"
  else echo "   !! en ligne : $f DIFFÉRENT de ce qui a été déployé (un cache devant le serveur ? à examiner)"; EN_LIGNE_KO=1; fi
done
# Ni la configuration ni les données ne doivent être lisibles par une adresse.
# La vue d'administration ne doit jamais répondre sans son mot de passe.
for f in admin/ admin/admin.js admin/api/status; do
  http=$(curl -s -m 30 -o /dev/null -w '%{http_code}' "$SCP_URL$f" || true)
  case "$http" in 401|403|404) ;; *) echo "   !! en ligne : $SCP_URL$f répond $http sans mot de passe d'administration — revoir nginx (infra/setup_server.sh)"; EN_LIGNE_KO=1 ;; esac
done
for f in context/$SCP_INSTANCE/instance.toml $DONNEES/cs_corpus_publications.json .instance scp-harvest/publier.py; do
  for base in "$SCP_URL" "${SCP_URL}../"; do
    http=$(curl -s -m 30 --path-as-is -o /dev/null -w '%{http_code}' "$base$f" || true)
    [ "$http" != "200" ] || { echo "   !! en ligne : $base$f est LISIBLE — revoir la configuration du serveur web"; EN_LIGNE_KO=1; }
  done
done
if [ "$EN_LIGNE_KO" = 1 ]; then
  echo "!! Le serveur est à jour (vérifié sur place), MAIS voir les lignes « !! » ci-dessus. Rien n'est restauré." >&2
  exit 2
fi
if [ "$MODE" = "--installation" ]; then
  echo "Installation faite ($N_CARTES fiches). Reste à faire à la main : le serveur web et les deux lignes de cron (voir README)."
else
  echo "Déployé et vérifié en ligne. Pour revenir en arrière, sur le serveur, dans $SCP_RACINE : bash $RESTAURER"
fi
