"""Source FNS : relit l'instantané écrit par tools/build_snf_grants_scp.py (export statique, sans API)."""

from __future__ import annotations

import json
import time

import connection
from harvest import common

CONFIG = common.DATA / "snapshots"


def run(keywords, matcher, sources_cfg=None):
    p = CONFIG / "snf_grants.json"
    if not p.exists():
        # Ne JAMAIS échouer en silence : sans snapshot la lane rendait [] et le log
        # affichait « 0 items en 0s », indiscernable d une vraie absence de résultat
        # (lane morte non détectée pendant des semaines — audit 2026-07-02).
        print(f"  [snf] ATTENTION snapshot ABSENT ({p}) — lane INACTIVE ; "
              f"regenerer avec python3 tools/build_snf_grants_scp.py")
        return []
    age_j = (time.time() - p.stat().st_mtime) / 86400
    if age_j > 60:
        print(f"  [snf] ATTENTION snapshot vieux de {age_j:.0f} jours — "
              f"regenerer avec python3 tools/build_snf_grants_scp.py")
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
        snippet = e.get("snippet") or ""
        it = common.build_item(
            matcher,
            type="project", source="FNS/SNSF", source_type="project",
            title=title, url=url, date_raw=e.get("date") or None,
            snippet=snippet,
            authors=list(e.get("authors") or []) or None,
            doi=e.get("doi") or None,
            extra_inst=list(e.get("institutions") or []),
            text_for_match=e.get("text_for_match") or f"{title} {snippet}",
        )
        if it:
            # the grant's research institution, or a participant's affiliation, from the SNSF data (not the abstract)
            it["connection"] = connection.from_record(e.get("institutions"), "SNSF grant",
                                                      "is the research institution or a participant's affiliation")
            # applicants, co-applicants, partners and contacts whose SNSF institution is a listed organisation
            ppl = [p for p in e.get("people") or [] if isinstance(p, dict) and p.get("name") and p.get("organisation")]
            if ppl:
                it["persons"] = [{**p, "how": "snsf", "sure": True} for p in ppl]
            if e.get("partners"):                 # organisations outside the lists named in the record (structures.py)
                it["partners"] = [dict(x) for x in e["partners"] if isinstance(x, dict) and x.get("name")]
            items.append(it)

    print(f"  [snf] → {len(items)} subsides (instantané)")
    return items
