"""Source Préprints Crossref (posted-content) — complète Europe PMC (medRxiv, bioRxiv) avec les autres serveurs indexés
par Crossref : Research Square, ChemRxiv, Authorea, eLife… Type posted-content seulement. API gratuite, sans clé.
"""

from __future__ import annotations

import re

from harvest import common
from instance import runtime as rt

MAILTO = common.CONTACT
_EXCL_PREFIX = ("10.1101/", "10.64898/")          # bioRxiv/medRxiv/openRxiv → déjà via Europe PMC


def run(keywords, matcher, sources_cfg=None, rows=80, max_pages=8):
    items, seen = [], set()
    for aff in rt.names():
        offset = 0
        for _ in range(max_pages):
            params = {"filter": "type:posted-content", "query.affiliation": aff,
                      "query.title": " ".join(rt.medium(12)), "rows": rows, "offset": offset, "mailto": MAILTO}
            data = common.http_get_json(rt.endpoint("crossref_ppr"), params=params, throttle=0.6, timeout=20)
            its = ((data or {}).get("message") or {}).get("items", []) if isinstance(data, dict) else []
            if not its:
                break
            for r in its:
                doi = (r.get("DOI") or "").lower()
                if not doi or doi in seen or doi.startswith(_EXCL_PREFIX):
                    continue
                # une affiliation d'auteur doit vraiment nommer une organisation de l'institution
                aff_text = " ; ".join(
                    a.get("name", "") for au in (r.get("author") or [])
                    for a in (au.get("affiliation") or []) if a.get("name"))
                insts = common.detect_institutions(aff_text)
                if not insts:
                    continue
                seen.add(doi)
                title = (r.get("title") or [""])[0]
                if not title:
                    continue
                abstract = re.sub("<[^>]+>", " ", r.get("abstract") or "")
                authors = [f"{au.get('given','')} {au.get('family','')}".strip()
                           for au in (r.get("author") or [])][:12]
                dp = (((r.get("published") or {}).get("date-parts") or [[None]])[0]) or [None]
                date = "-".join(f"{x:02d}" if i else str(x) for i, x in enumerate(dp) if x) if dp[0] else ""
                it = common.build_item(
                    matcher, type="preprint", source="Crossref (préprint)",
                    source_type="repository", title=title.strip(),
                    url=f"https://doi.org/{doi}", date_raw=date, snippet=abstract[:300],
                    authors=authors, doi=doi, extra_inst=insts,
                    text_for_match=f"{title} {abstract}")
                if it:
                    # texte d'affiliation déclaré par les auteur·es : preuve de rattachement lue par scp_perimetre
                    it["affiliation"] = aff_text.strip()[:4000]
                    items.append(it)
            offset += rows
            if len(its) < rows:
                break
    print(f"  [crossref_ppr] → {len(items)} préprints (Crossref posted-content, hors medRxiv/bioRxiv)")
    return items
