"""OpenAIRE Graph (v2): publications, datasets and software filtered by ROR on their side.

Their filter proves nothing: in November 2026 they returned other universities' articles under an institution's
identifier. No organisation is claimed here; scp_perimetre checks every publication.
"""
from __future__ import annotations

from harvest import common
from instance import runtime as rt

TYPES = {"publication": ("publication", "repository"), "dataset": ("dataset", "repository"), "software": ("code", "code")}
PAGE_SIZE, MAX_PAGES, SEARCHES = 100, 3, 24


def _doi(rec):
    for block in [rec] + list(rec.get("instances") or []):
        for p in block.get("pids") or []:
            if (p.get("scheme") or "").lower() == "doi" and p.get("value"):
                return p["value"].replace("https://doi.org/", "").lower()
    return None


def _url(rec, doi):
    return next((u for i in rec.get("instances") or [] for u in i.get("urls") or [] if u),
                f"https://doi.org/{doi}" if doi else None)


def run(keywords, matcher, sources_cfg=None, from_year=2008):
    if not rt.rors():
        print("  [openaire] aucune organisation n'a d'identifiant ROR : source non interrogée")
        return []
    items, seen = [], set()
    for otype, (itype, stype) in TYPES.items():
        for kw in rt.medium(SEARCHES):
            cursor = "*"
            for _ in range(MAX_PAGES):
                params = [("search", kw), ("type", otype), ("fromPublicationDate", f"{from_year}-01-01"),
                          ("pageSize", PAGE_SIZE), ("cursor", cursor)] + [("rorId", r) for r in rt.rors()]
                data = common.http_get_json(rt.endpoint("openaire"), params=params, throttle=0.4)
                results = data.get("results") or [] if isinstance(data, dict) else []
                for rec in results:
                    title, doi = rec.get("mainTitle"), _doi(rec)
                    url = _url(rec, doi)
                    if rec.get("id") in seen or not title or not url:
                        continue
                    seen.add(rec.get("id"))
                    subjects = [(s.get("subject") or {}).get("value") or "" for s in rec.get("subjects") or []]
                    it = common.build_item(
                        matcher, type=itype, source="OpenAIRE", source_type=stype, title=title, url=url,
                        date_raw=rec.get("publicationDate"), doi=doi,
                        snippet=rec.get("description") or " ".join(subjects[:8]),
                        authors=[a.get("fullName") for a in rec.get("authors") or [] if a.get("fullName")][:12],
                        text_for_match=f"{title} {' '.join(subjects)}")
                    if it:
                        items.append(it)
                cursor = (data.get("header") or {}).get("nextCursor") if isinstance(data, dict) else None
                if not cursor or len(results) < PAGE_SIZE:
                    break
    print(f"  [openaire] → {len(items)} produits (publications, jeux de données, logiciels)")
    return items
