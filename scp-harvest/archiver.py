#!/usr/bin/env python3
"""Daily archive of an installation's data, with retention (run_daily_vm.sh, before the harvest).

    python3 archiver.py                      # → data/<id>/backups/archives/donnees-2026-12-01.tgz
    python3 archiver.py --verifier FICHIER   # reads an archive to the end and checks every JSON file in it

Archived: what cannot be rebuilt (cards, publications, media, corrections, decisions, review files). Not: logs, the raw
harvest, snapshots and the last build, which the next run makes again. Kept: the last 14 days, then the first archive of
each month for a year. An archive replaces the one of the same day only once it is complete and readable.

To restore one: stop cron, extract it in the data folder, then build_cartographie.py and publier.py (README § 6).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import tarfile
from pathlib import Path

from instance.paths import DATA

DOSSIER = DATA / "backups" / "archives"
JOURS, MOIS = 14, 12
HORS = {"logs", "backups", "snapshots", "web", "crawl", "cs_allsources_bruts.json"}


def verifier(fichier: Path) -> int:
    """Reads the whole archive; → number of files. Raises if something in it is unreadable."""
    n = 0
    with tarfile.open(fichier, "r:gz") as t:
        for m in t:
            if not m.isfile():
                continue
            contenu = t.extractfile(m).read()
            if m.name.endswith(".json"):
                json.loads(contenu)
            n += 1
    if not n:
        raise ValueError("empty archive")
    return n


def a_effacer(noms: list[str], aujourdhui: datetime.date) -> list[str]:
    """Names of the archives to delete. Anything not named like an archive is left alone."""
    dates = {}
    for nom in noms:
        m = re.fullmatch(r"donnees-(\d{4}-\d{2}-\d{2})\.tgz", nom)
        if m:
            try:
                dates[datetime.date.fromisoformat(m.group(1))] = nom
            except ValueError:
                pass
    garder = {d for d in dates if (aujourdhui - d).days < JOURS}
    premiers: dict = {}
    for d in sorted(dates):
        premiers.setdefault((d.year, d.month), d)
    garder |= {d for (a, m), d in premiers.items() if (aujourdhui.year - a) * 12 + aujourdhui.month - m < MOIS}
    return [dates[d] for d in sorted(dates) if d not in garder]


def archiver(aujourdhui: datetime.date) -> Path:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    cible = DOSSIER / f"donnees-{aujourdhui.isoformat()}.tgz"
    tmp = cible.with_name(cible.name + ".tmp")
    try:
        with tarfile.open(tmp, "w:gz") as t:
            for p in sorted(DATA.iterdir()):
                if p.name not in HORS and not p.name.startswith(".") and not p.name.endswith(".tmp") and not p.is_symlink():
                    t.add(p, arcname=p.name)
        verifier(tmp)
        os.chmod(tmp, 0o600)
        os.replace(tmp, cible)
    finally:
        tmp.unlink(missing_ok=True)
    for nom in a_effacer([p.name for p in DOSSIER.iterdir()], aujourdhui):
        (DOSSIER / nom).unlink()
    return cible


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verifier", type=Path)
    a = ap.parse_args()
    try:
        if a.verifier:
            print(f"[archive] {a.verifier} : {verifier(a.verifier)} fichier(s), lisible")
        else:
            c = archiver(datetime.date.today())
            print(f"[archive] {c} — {c.stat().st_size} octets, {len(list(DOSSIER.glob('donnees-*.tgz')))} archive(s) gardée(s)")
    except (OSError, ValueError, tarfile.TarError, EOFError) as exc:
        print(f"[archive] ÉCHEC : {exc.__class__.__name__} : {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
