#!/usr/bin/env python3
"""Remet la référence de comparaison des alertes sur le passage du CRON du jour.

`check_alertes` compare le passage du jour à `logs/lane_counts_prev.json` : volumes par lane, et nombre de
publications `fort` retenues par le garde-fou de périmètre, par source. Un passage lancé à la main jusqu'au
contrôle d'alertes (run_daily_vm.sh, ou check_alertes.py seul) écrase cette référence : le 2026-08-09, trois
alertes « lane tombée à 0 » et une « chute de volume » ont été déclenchées par des passages de nuit — pendant
lesquels le quota OpenAlex était épuisé — et non par une panne. Une alerte fausse est pire qu'une absence
d'alerte : elle apprend à ne plus les lire. On repose donc la référence d'après le passage du cron du jour.

`run_daily_vm.sh` ajoute au journal du jour (`logs/daily_AAAA-MM-JJ.log`) chaque passage, celui du cron comme
ceux lancés à la main, chacun ouvert par la ligne « [AAAA-MM-JJ HH:MM:SS] === MAJ QUOTIDIENNE SCP … ». Le passage du
cron est celui qui a commencé à l'heure du cron (05:00 dans la crontab du README) ou dans les dix minutes qui
suivent ; `--heure` en donne une autre. Les passages manuels du même journal ne comptent pas.

Usage (dans scp-harvest/, le jour même) : python3 reset_alertes.py [--heure HH:MM]
"""
import argparse
import ast
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
HEURE_CRON = "05:00"            # heure du passage quotidien dans la crontab (README, § 3)
TOLERANCE_MIN = 10              # le cron lance le passage à l'heure dite ; l'en-tête suit à quelques secondes près
_DEBUT = re.compile(r"^\[\d{4}-\d\d-\d\d (\d\d):(\d\d):\d\d\] === MAJ QUOTIDIENNE", re.M)


def passages(texte: str) -> list:
    """Journal du jour → [(heure de début « HH:MM », texte du passage)], dans l'ordre du journal."""
    debuts = list(_DEBUT.finditer(texte))
    return [(f"{m.group(1)}:{m.group(2)}", texte[m.start():debuts[i + 1].start() if i + 1 < len(debuts) else len(texte)])
            for i, m in enumerate(debuts)]


def passage_du_cron(texte: str, heure: str = HEURE_CRON):
    """Le premier passage commencé à `heure` ou dans les TOLERANCE_MIN minutes suivantes → (début, texte), sinon None."""
    h, m = (int(x) for x in heure.split(":"))
    for debut, bloc in passages(texte):
        hh, mm = (int(x) for x in debut.split(":"))
        if 0 <= (hh * 60 + mm) - (h * 60 + m) < TOLERANCE_MIN:
            return debut, bloc
    return None


def lire_journal(texte: str):
    """Texte d'UN passage quotidien → (volumes par lane, rétrogradées en tout | None, rétrogradées par lane)."""
    counts = {}
    for m in re.finditer(r"^\[([a-z_0-9]+)\] (\d+) items en", texte, re.M):
        counts[m.group(1)] = int(m.group(2))
    # Lanes hebdomadaires : le cron les « saute » en reportant leur dernière récolte ; c'est ce nombre qui compte
    # (les mettre à 0 ferait croire le lendemain à une source revenue de zéro, puis retombée).
    for m in re.finditer(r"^\[([a-z_0-9]+)\] sautée[^\n]*", texte, re.M):
        n = re.search(r"— (\d+) items reportés", m.group(0))
        counts.setdefault(m.group(1), int(n.group(1)) if n else 0)
    retro, par_lane = None, {}
    lignes = re.findall(r"^\s*\[périmètre\] \d+ publications candidates[^\n]*— (\d+) `fort` rétrogradée\(s\) en `limite`([^\n]*)", texte, re.M)
    if lignes:
        retro = int(lignes[-1][0])
        suite = lignes[-1][1].strip()
        if suite.startswith("{"):
            try:
                par_lane = {str(k): int(v) for k, v in ast.literal_eval(suite).items()}
            except (ValueError, SyntaxError):
                par_lane = {}
    return counts, retro, par_lane


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Repose la référence des alertes sur le passage du cron du jour.")
    ap.add_argument("--heure", default=HEURE_CRON, help=f"heure de début du passage du cron, HH:MM (défaut {HEURE_CRON})")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", a.heure):
        print(f"heure illisible : {a.heure!r} (attendu HH:MM, par exemple 05:00)")
        return 2
    log = DATA / "logs" / f"daily_{date.today().isoformat()}.log"
    if not log.exists():
        print(f"pas de journal du cron pour aujourd'hui ({log.name})")
        return 1
    texte = log.read_text("utf-8", errors="replace")
    trouve = passage_du_cron(texte, a.heure)
    if trouve is None:
        vus = ", ".join(d for d, _ in passages(texte)) or "aucun"
        print(f"aucun passage commencé vers {a.heure} dans {log.name} (passages du jour : {vus}) — référence "
              f"inchangée. Si le cron tourne à une autre heure : python3 reset_alertes.py --heure HH:MM")
        return 1
    debut, bloc = trouve
    counts, retro, par_lane = lire_journal(bloc)
    p = DATA / "logs" / "lane_counts_prev.json"
    try:
        prev = json.loads(p.read_text("utf-8")) if p.exists() else {}
    except ValueError:
        prev = {}
    prev.update({"date": date.today().isoformat(), "counts": counts,
                 "note": f"référence reposée d'après le passage du cron de {debut} (les passages manuels ne comptent pas)"})
    if retro is not None:
        prev["retrogrades_perimetre"], prev["retrogrades_par_lane"] = retro, par_lane
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(prev, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, p)
    print(f"[alertes] référence reposée sur le passage de {debut} ({log.name}) — {len(counts)} lanes, "
          f"{sum(counts.values())} items" + (f", {retro} publication(s) retenue(s) par le garde-fou" if retro is not None else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
