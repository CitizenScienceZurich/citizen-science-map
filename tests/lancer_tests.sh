#!/usr/bin/env bash
# Suite de tests de la cartographie SCP (pipeline scp-harvest/, site statique scp/ et données construites).
#
#   tests/lancer_tests.sh          copie scp/ et scp-harvest/ dans un dossier temporaire, y lance le build, sert
#                                  le site sur 127.0.0.1 (port libre), puis lance toutes les suites : celle du
#                                  pipeline, hors ligne (test_pipeline.py), puis celles du site ;
#   tests/lancer_tests.sh <URL>    lance les mêmes contrôles, en lecture seule, sur le site <URL>
#                                  (ex. https://service-recherche.unil.ch/scp/) : rien n'est écrit sur le serveur.
#
# Variables facultatives :
#   SCP_PYTHON        Python qui a Playwright (défaut : python3) ;
#   SCP_PYTHON_BUILD  Python du build (3.11 ou plus récent ; défaut : SCP_PYTHON) ;
#   SCP_SUITES        suites à lancer, séparées par des espaces (défaut : toutes) ;
#   SCP_JOURNAUX      dossier des journaux (défaut : un dossier temporaire, indiqué à la fin) ;
#   SCP_CAPTURES      dossier où écrire des captures d'écran ;
#   SCP_GARDER=1      garder la copie construite (mode local) au lieu de l'effacer.
# Code de sortie : 0 si tous les contrôles passent, 1 si au moins un échoue, 2 si les tests n'ont pas pu être lancés.
set -u

ICI="$(cd "$(dirname "$0")" && pwd)"
DEPOT="$(dirname "$ICI")"
PY="${SCP_PYTHON:-python3}"
if [ -n "${SCP_PYTHON_BUILD:-}" ]; then PYB="$SCP_PYTHON_BUILD"; else PYB="$PY"; fi
# Suites du site, sur données génériques (tests/fixtures/site/).
TOUTES="test_site.py test_toutes_les_fiches.py test_clavier.py"
# La suite du pipeline teste le code du dépôt, pas un site : elle ne passe qu'en mode local, et en premier.
[ $# -eq 0 ] && TOUTES="test_pipeline.py test_deploy.py test_crawl.py test_review.py test_people.py test_structures.py test_units.py test_vocab.py test_i18n.py test_admin.py test_admin_site.py test_assistant.py $TOUTES"
SUITES="${SCP_SUITES:-$TOUTES}"

case "${1:-}" in
  -h|--help|--aide) awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"; exit 0 ;;
esac

stop() { echo "ERREUR : $*" >&2; exit 2; }

"$PY" -c 'import playwright.sync_api' 2>/dev/null \
  || stop "Playwright pour Python est introuvable avec « $PY » (pip install playwright, puis python3 -m playwright install chromium ; ou SCP_PYTHON=…)."

TMP="$(mktemp -d "${TMPDIR:-/tmp}/scp-tests.XXXXXX")" || stop "mktemp a échoué"
JOURNAUX="${SCP_JOURNAUX:-$(mktemp -d "${TMPDIR:-/tmp}/scp-tests-journaux.XXXXXX")}"
mkdir -p "$JOURNAUX"
SRV_PID=""
nettoyer() {
  [ -n "$SRV_PID" ] && kill "$SRV_PID" 2>/dev/null
  if [ "${SCP_GARDER:-}" = "1" ]; then echo "copie gardée : $TMP"; else rm -rf "$TMP"; fi
}
trap nettoyer EXIT
trap 'exit 2' INT TERM

if [ $# -eq 0 ]; then
  # ---------------------------------------------------------------- mode local : copie, build, service
  echo "▶ copie de scp/ et scp-harvest/ dans $TMP"
  (cd "$DEPOT" && tar cf - --exclude='__pycache__' \
      scp scp-harvest defaults tests/fixtures/site) | (cd "$TMP" && tar xf -) \
    || stop "copie impossible depuis $DEPOT"
  echo "▶ build ($("$PYB" -V 2>&1)) : cd scp-harvest && build_cartographie.py"
  # institution et données d'essai (tests/instances.py, tests/fixtures/site) : celles d'une installation n'entrent pas dans git
  export SCP_CONTEXT="$TMP/context" SCP_INSTANCE=pilot
  DONNEES="$TMP/data/pilot"
  "$PYB" -c "import sys; sys.dont_write_bytecode = True; sys.path.insert(0, '$ICI'); import instances; instances.write('$TMP/context')" \
    && (cd "$TMP/scp-harvest" && "$PYB" -m instance init) && cp "$TMP"/tests/fixtures/site/*.json "$DONNEES/" || stop "données d'essai"
  if ! (cd "$TMP/scp-harvest" && "$PYB" build_cartographie.py) > "$JOURNAUX/build.txt" 2>&1; then
    tail -20 "$JOURNAUX/build.txt"; stop "le build a échoué (journal : $JOURNAUX/build.txt)"
  fi
  grep -E '^→ web/data/cartographie.json' "$JOURNAUX/build.txt" | sed 's/^/  /'
  mkdir -p "$TMP/scp/data"
  cp "$DONNEES/web/data/cartographie.json" "$DONNEES/web/data/exclusions.json" "$TMP/scp/data/" \
    || stop "données construites introuvables dans $DONNEES/web/data/"
  PORT="$("$PY" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"
  "$PY" -m http.server "$PORT" --bind 127.0.0.1 --directory "$TMP/scp" > "$JOURNAUX/serveur.txt" 2>&1 &
  SRV_PID=$!
  BASE="http://127.0.0.1:$PORT/"
  "$PY" - "$BASE" <<'EOF' || stop "le serveur local ne répond pas (journal : $JOURNAUX/serveur.txt)"
import sys, time, urllib.request
for _ in range(50):
    try:
        urllib.request.urlopen(sys.argv[1], timeout=2).read(); sys.exit(0)
    except Exception:
        time.sleep(0.2)
sys.exit(1)
EOF
  export SCP_JSON="$TMP/scp/data/cartographie.json" SCP_EXCL="$TMP/scp/data/exclusions.json"
  export SCP_ROSTER="${SCP_ROSTER:-$TMP/scp-harvest/cs_chercheurs.json}"
  MODE="local (copie construite du dépôt)"
else
  # ---------------------------------------------------------------- site distant, lecture seule
  BASE="$1"
  case "$BASE" in */) ;; *.html|*.htm) BASE="${BASE%/*}/" ;; *) BASE="$BASE/" ;; esac
  mkdir -p "$TMP/donnees"
  echo "▶ téléchargement des données servies par $BASE (lecture seule)"
  "$PY" - "$BASE" "$TMP/donnees" <<'EOF' || stop "données injoignables sur $BASE"
import sys, urllib.request
base, out = sys.argv[1], sys.argv[2]
for nom in ('cartographie.json', 'exclusions.json'):
    req = urllib.request.Request(base + 'data/' + nom, headers={'User-Agent': 'scp-tests'})
    with urllib.request.urlopen(req, timeout=120) as r, open(f'{out}/{nom}', 'wb') as f:
        f.write(r.read())
EOF
  export SCP_JSON="$TMP/donnees/cartographie.json" SCP_EXCL="$TMP/donnees/exclusions.json"
  MODE="site distant, lecture seule"
fi
export SCP_BASE="$BASE" SCP_PYTHON_BUILD="$PYB" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
N_FICHES="$("$PY" -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["entities"]))' "$SCP_JSON" 2>/dev/null || echo '?')"
echo "▶ site testé : $BASE — $MODE — $N_FICHES fiches"

PIRE=0; RESUME=""; FICHIERS=()
for s in $SUITES; do
  [ -f "$ICI/$s" ] || { echo "suite inconnue : $s"; PIRE=2; continue; }
  echo; echo "================================================================ $s"
  t0=$(date +%s)
  FICHIERS+=("$JOURNAUX/${s%.py}.txt")
  (cd "$ICI" && "$PY" "$s") 2>&1 | tee "$JOURNAUX/${s%.py}.txt"
  code=${PIPESTATUS[0]}
  duree=$(( $(date +%s) - t0 ))
  bilan="$(grep '^BILAN' "$JOURNAUX/${s%.py}.txt" | tail -1 | sed 's/^BILAN [^:]*: //')"
  # suites sans ligne BILAN (lignes « ok » / « FAIL ») : le bilan se compte ; sans aucun contrôle, elle s'est interrompue
  n_ok=$(grep -cE '^(OK|ok) ' "$JOURNAUX/${s%.py}.txt"); n_ko=$(grep -cE '^(KO|FAIL) ' "$JOURNAUX/${s%.py}.txt")
  [ -n "$bilan" ] || { [ $((n_ok + n_ko)) -gt 0 ] && bilan="$n_ok OK, $n_ko KO"; } || bilan="interrompue (code $code), voir le journal"
  [ "$code" -ne 0 ] && [ "$code" -ne 1 ] && [ "$code" -ne 2 ] && code=1
  [ "$code" -gt "$PIRE" ] && PIRE=$code
  etat="ok"; [ "$code" -ne 0 ] && etat="ÉCHEC"
  RESUME="$RESUME$(printf '  %-5s %-38s %s  [%ss]' "$etat" "$s" "$bilan" "$duree")
"
done

echo; echo "================================================================ RÉSUMÉ"
echo "site : $BASE ($MODE, $N_FICHES fiches)"
printf '%s' "$RESUME"
journaux() { [ ${#FICHIERS[@]} -gt 0 ] && cat "${FICHIERS[@]}" 2>/dev/null; }
TOT="$(journaux | grep -cE '^(OK|ok) ')"; KO="$(journaux | grep -cE '^(KO|FAIL) ')"; SAUT="$(journaux | grep -c '^SAUT')"
echo "total : $TOT OK, $KO KO, $SAUT SAUT — journaux : $JOURNAUX"
if journaux | grep -q '^NOTE réseau'; then echo; journaux | grep '^NOTE réseau' | cut -c1-240; fi
if [ "$KO" -gt 0 ]; then echo; echo "contrôles en échec :"; journaux | grep -E '^(KO|FAIL) ' | cut -c1-240; fi
[ "$PIRE" -eq 0 ] && [ "$KO" -gt 0 ] && PIRE=1
exit $PIRE
