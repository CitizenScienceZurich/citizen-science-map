"""Source YouTube (recherche) — vidéos de n'importe quelle chaîne dont le titre ou la chaîne nomme une organisation et dont
le titre contient un terme participatif. Dédup par adresse au merge.
"""

from __future__ import annotations

import urllib.parse

from harvest import common
from instance import runtime as rt
from harvest.bluesky import queries
from harvest.youtube import _find_json, _txt, _rel_to_date, HDRS, WATCH

def _search(q):
    html = common.http_get(rt.endpoint("youtube_search") + "?search_query=" + urllib.parse.quote(q),
                           throttle=0.6, headers=HDRS)
    d = _find_json(html or "", "ytInitialData")
    out = []

    def walk(n):
        if isinstance(n, dict):
            if n.get("videoId") and "title" in n:
                t = _txt(n.get("title"))
                owner = _txt(n.get("ownerText")) or _txt(n.get("longBylineText"))
                if t:
                    out.append((n["videoId"], t, owner, _txt(n.get("publishedTimeText"))))
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    if d:
        walk(d)
    return out


def run(keywords, matcher, sources_cfg=None):
    items, seen = [], set()
    for q in queries(3, 2, 1):
        try:
            res = _search(q)
        except Exception:  # noqa: BLE001
            res = []
        for vid, title, owner, rel in res:
            if vid in seen:
                continue
            insts = common.detect_institutions_content(title + " " + owner)
            if not (insts and matcher.match(title)):
                continue
            seen.add(vid)
            it = common.build_item(
                matcher, type="video", source="YouTube (recherche)", source_type="video",
                title=title, url=WATCH.format(vid=vid), date_raw=_rel_to_date(rel), snippet="",
                extra_inst=insts, text_for_match=title + " " + owner)
            if it:
                items.append(it)
    print(f"  [youtube_search] → {len(items)} vidéos (toutes chaînes)")
    return items
