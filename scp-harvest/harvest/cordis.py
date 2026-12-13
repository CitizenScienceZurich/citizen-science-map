"""Source CORDIS : relit l'instantané écrit par tools/build_cordis_scp.py (dumps par programme-cadre)."""

from __future__ import annotations

import json
import time

import connection
from harvest import common

CONFIG = common.DATA / "snapshots"


def run(keywords, matcher, sources_cfg=None):
    p = CONFIG / "cordis_projects.json"
    if not p.exists():
        # Ne JAMAIS échouer en silence : sans snapshot la lane rendait [] et le log
        # affichait « 0 items en 0s », indiscernable d une vraie absence de résultat
        # (lane morte non détectée pendant des semaines — audit 2026-07-02).
        print(f"  [cordis] ATTENTION snapshot ABSENT ({p}) — lane INACTIVE ; "
              f"regenerer avec python3 tools/build_cordis_scp.py")
        return []
    age_j = (time.time() - p.stat().st_mtime) / 86400
    if age_j > 60:
        print(f"  [cordis] ATTENTION snapshot vieux de {age_j:.0f} jours — "
              f"regenerer avec python3 tools/build_cordis_scp.py")
    try:
        entries = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []

    items = []
    for e in entries:
        title = (e.get("title") or "").strip()
        url = (e.get("url") or "").strip()
        if not title or not url:
            continue
        obj = e.get("snippet") or ""
        prog = e.get("programme") or "UE"
        # le programme-cadre est ajouté à l'extrait affiché (sans polluer le matching).
        snippet = f"[{prog}] {obj}" if obj else f"[{prog}]"
        it = common.build_item(
            matcher,
            type=e.get("type") or "project",
            source=e.get("source") or "CORDIS (UE)",
            source_type=e.get("source_type") or "project",
            title=title,
            url=url,
            date_raw=e.get("date") or None,
            snippet=snippet,
            doi=e.get("doi") or None,
            extra_inst=list(e.get("institutions") or []),
            text_for_match=e.get("text_for_match") or f"{title} {obj}",
        )
        if it:
            # participants listed in the CORDIS data (organisation table), not names read in the objective
            it["connection"] = connection.from_record(e.get("institutions"), "CORDIS project", "is a participant")
            if e.get("partners"):                 # organisations outside the lists named in the record (structures.py)
                it["partners"] = [dict(x) for x in e["partners"] if isinstance(x, dict) and x.get("name")]
            items.append(it)

    print(f"  [cordis] → {len(items)} projets européens (instantané)")
    return items
