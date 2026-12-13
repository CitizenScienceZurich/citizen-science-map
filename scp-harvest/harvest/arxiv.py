"""Source arXiv — préprints : institutions cherchées dans tous les champs, puis titre ou résumé participatif.
(L'affiliation arXiv est éparse.)
"""

from __future__ import annotations

from harvest import common, feedparse
from instance import runtime as rt


def run(keywords, matcher, sources_cfg=None, max_results=200):
    params = {
        "search_query": rt.quoted(rt.names(4), "all:"),
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": max_results,
    }
    xml = common.http_get(rt.endpoint("arxiv"), params=params, throttle=3.0, timeout=60)  # arXiv lent
    entries = feedparse.parse(xml or "")
    items = []
    for e in entries:
        text = f"{e['title']} {common.clean_html(e['summary'])}"
        kw = matcher.match(text)
        if not kw:
            continue
        it = common.build_item(
            matcher,
            type="preprint",
            source="arXiv",
            source_type="preprint",
            title=e["title"].replace("\n", " ").strip(),
            url=e["link"],
            date_raw=e["published"],
            snippet=e["summary"],
            authors=[e["author"]] if e.get("author") else None,
            text_for_match=text,
        )
        if it:
            items.append(it)
    print(f"  [arxiv] → {len(items)} preprints")
    return items
