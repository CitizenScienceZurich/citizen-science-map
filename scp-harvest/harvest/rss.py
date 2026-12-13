"""Source RSS/Atom — flux de l'institution (instance.toml) et flux partagés (catalogue des sources).

- Flux d'une organisation : gardé si un terme participatif y est. - Autre flux : il faut aussi qu'une organisation soit nommée.
"""

from __future__ import annotations

from harvest import common, feedparse
from instance import runtime as rt


def run(keywords, matcher, sources_cfg=None):
    feeds = (rt.INST.data.get("channels", {}).get("rss", [])
             + [f for f in rt.CATALOGUE["rss"].get("feeds", [])])
    items = []
    for feed in feeds:
        url = feed.get("url")
        name = feed.get("name", "RSS")
        inst = feed.get("organisation")          # None pour les médias
        ftype = feed.get("type", "news")
        if not url:
            continue
        xml = common.http_get(url, throttle=0.4, timeout=12, retries=2)
        entries = feedparse.parse(xml or "")
        kept = 0
        for e in entries:
            if not e["title"] or not e["link"]:
                continue
            text = f"{e['title']} {common.clean_html(e['summary'])}"
            kw = matcher.match(text)
            if not kw:
                continue
            insts = common.detect_institutions(text)
            if not inst and not insts:
                continue  # média : pas d'institution mentionnée → on jette
            it = common.build_item(
                matcher,
                type=ftype,
                source=name,
                source_type="institutional" if inst else "news",
                title=e["title"],
                url=e["link"],
                date_raw=e["published"],
                snippet=e["summary"],
                authors=[e["author"]] if e.get("author") else None,
                image=e["image"],
                extra_inst=[inst] if inst else None,
                text_for_match=text,
            )
            if it:
                items.append(it)
                kept += 1
        if entries:
            print(f"    [rss] {name}: {kept}/{len(entries)} retenus")
    print(f"  [rss] → {len(items)} items")
    return items
