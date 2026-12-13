"""Europe PMC: publications whose authors declare an affiliation with one of the institution's organisations."""
from __future__ import annotations

from datetime import date

from harvest import common
from instance import runtime as rt

SOURCE = "Europe PMC"


def _collect(matcher, source_id, clause, item_type, source, page_size, max_pages):
    items, seen = [], set()
    for names in rt.chunks(rt.names(), 5):              # long lists of names time out on their side
        query = f"{rt.quoted(names, 'AFF:')} AND {rt.quoted(rt.medium())} AND {clause}"
        cursor = "*"
        for _ in range(max_pages):
            data = common.http_get_json(rt.endpoint(source_id), throttle=0.5, timeout=90, params={
                "query": query, "format": "json", "pageSize": page_size, "resultType": "core", "cursorMark": cursor})
            results = (data.get("resultList") or {}).get("result", []) if isinstance(data, dict) else []
            for r in results:
                key = (r.get("source"), r.get("id"))
                if not r.get("title") or key in seen:
                    continue
                seen.add(key)
                it = _item(matcher, r, source_id, item_type, source)
                if it:
                    items.append(it)
            cursor = data.get("nextCursorMark") if isinstance(data, dict) else None
            if not cursor or len(results) < page_size:
                break
    return items


def _item(matcher, r, source_id, item_type, source):
    title, doi, abstract = r["title"], r.get("doi"), r.get("abstractText") or ""
    url = (f"https://doi.org/{doi}" if doi else r.get("pageUrl")
           or f"{rt.endpoint(source_id, 'page')}{r.get('source')}/{r.get('id')}")
    affs = [r.get("affiliation") or ""]
    for au in (r.get("authorList") or {}).get("author") or []:
        for af in (au.get("authorAffiliationDetailsList") or {}).get("authorAffiliation", []):
            affs.append(af.get("affiliation") or "")
    aff_text = " ; ".join(a for a in affs if a)           # « ; »: two affiliations never run together
    it = common.build_item(
        matcher, type=item_type, source=source, source_type="repository", title=title.rstrip("."), url=url,
        date_raw=r.get("firstPublicationDate"), snippet=abstract, doi=doi, lang=r.get("language", ""),
        authors=[a.strip() for a in (r.get("authorString") or "").split(",") if a.strip()][:12],
        extra_inst=rt.ids_in(aff_text), text_for_match=f"{title} {abstract}")
    if it:
        it["affiliation"] = aff_text[:4000]               # declared by the authors: proof read by scp_perimetre
    return it


def run(keywords, matcher, sources_cfg=None, from_year=2008, page_size=100, max_pages=15):
    items = _collect(matcher, "europepmc", f"(FIRST_PDATE:[{from_year}-01-01 TO {date.today().year + 1}-12-31])",
                     "publication", SOURCE, page_size, max_pages)
    print(f"  [europepmc] → {len(items)} publications")
    return items
