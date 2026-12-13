#!/usr/bin/env bash
# Jobs started from the admin view (admin_server.py), besides run_daily_vm.sh and run_snapshots_vm.sh:
#
#   run_job_vm.sh crawl [<site id>]     crawl of the listed sites (or of one, now), integration, build (not published)
#   run_job_vm.sh publish               build and publication (publier.py, its checks; never --force)
#   run_job_vm.sh apply <review id>     decisions saved in the admin view (review.py apply), build, publication
#   run_job_vm.sh import <file.xlsx>    a filled review workbook (review.py import), build, publication
#
# Same lock as the cron (logs/.passage.verrou), but never waits: if another run holds it, the job stops at once.
# Refused while a deployment is in progress. Output on stdout (the admin server writes it to logs/admin-<job>-*.log).
set -uo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
SCP_INSTANCE="${SCP_INSTANCE:-$(cat ../.instance 2>/dev/null)}"
export SCP_INSTANCE
[ -n "$SCP_INSTANCE" ] || { echo "STOP: unknown institution (SCP_INSTANCE, or the .instance file next to scp-harvest/)" >&2; exit 1; }
DATA="${SCP_DATA:-$(cd .. && pwd)/data/$(basename "$SCP_INSTANCE")}"
export SCP_DATA="$DATA"
mkdir -p "$DATA/logs"
JOB="${1:-}"

if command -v flock >/dev/null 2>&1; then
  exec 9> "$DATA/logs/.passage.verrou"
  flock -n 9 || { echo "STOP: another run holds the lock (logs/.passage.verrou); nothing was done"; exit 3; }
fi
[ -d "$DATA/backups/.deploiement-en-cours" ] && { echo "STOP: a deployment is in progress; nothing was done"; exit 3; }

step() { echo; echo "[$(date "+%F %T")] $*"; }
build_publish() {
  step "build"; python3 build_cartographie.py || { echo "FAILED: build — the live page is unchanged"; exit 1; }
  step "publication"; python3 publier.py || { echo "REFUSED: publication — the live page is unchanged"; exit 1; }
}

case "$JOB" in
  crawl)
    if [ -n "${2:-}" ]; then export SCP_CRAWL_FOCUS="$2"; fi
    step "crawl${2:+ of $2}"; SCP_LANES_HEBDO=1 python3 harvest_allsources_cs.py --merge --only crawl || { echo "FAILED: crawl"; exit 1; }
    step "integration"; python3 integrate_daily_det.py --run "crawl_$(date +%F)" || { echo "FAILED: integration"; exit 1; }
    step "build"; python3 build_cartographie.py || { echo "FAILED: build"; exit 1; }
    echo; echo "Built, not published: publish from the admin view after a look at the review." ;;
  publish)
    build_publish ;;
  apply)
    [ -n "${2:-}" ] || { echo "STOP: no review id"; exit 2; }
    step "decisions of review $2"; python3 review.py apply "$2" || { echo "FAILED: decisions not applied"; exit 1; }
    build_publish ;;
  import)
    [ -f "${2:-}" ] || { echo "STOP: no workbook"; exit 2; }
    step "workbook $(basename "$2")"; python3 review.py import "$2" || { echo "FAILED: workbook not applied"; exit 1; }
    build_publish ;;
  *) echo "STOP: unknown job « $JOB » (crawl, publish, apply, import)"; exit 2 ;;
esac
step "done"
