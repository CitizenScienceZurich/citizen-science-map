"""Source Google News RSS — presse : nom d'une organisation ET phrase participative, dans les langues de l'institution, plus
les médias de sa liste (instance.toml, [[press]]).
"""

from __future__ import annotations

import urllib.parse

from harvest import common, feedparse
from instance import runtime as rt

def _strip_source(title: str):
    if " - " in title:
        head, src = title.rsplit(" - ", 1)
        if 2 <= len(src) <= 40:
            return head.strip(), src.strip()
    return title, "Google News"


def _queries():
    """(request, language of the edition, organisation) — every group of phrases for the main organisations, the first
    group for the others, and all organisations together on each press site."""
    groups = {lang: [" OR ".join(f'"{t}"' for t in c) for c in rt.chunks(terms[:12], 4)]
              for lang, terms in rt.lead().items()}
    qs = []
    for rank, org in enumerate(o for o in rt.INST.organisations if o.names):
        who = rt.quoted(org.names[:5])
        for lang, gs in groups.items():
            qs += [(f"{who} ({g})", lang, org.id) for g in (gs if rank < 3 else gs[:1])]
    everyone = rt.quoted(rt.names(2)[:10])
    for press in rt.INST.data.get("press", []):
        for lang in press.get("languages") or rt.LANGS:
            if groups.get(lang):
                qs.append((f"{everyone} ({' OR '.join(groups[lang][:2])}) site:{press['host']}", lang, None))
    return qs


def run(keywords, matcher, sources_cfg=None):
    items, seen = [], set()
    for q, lang, inst in _queries():
        url = f"{rt.endpoint('googlenews')}?q={urllib.parse.quote(q)}&hl={lang}"
        if rt.INST.meta.get("country"):
            url += f"&gl={rt.INST.meta['country']}&ceid={rt.INST.meta['country']}:{lang}"
        xml = common.http_get(url, throttle=3.0)
        for e in feedparse.parse(xml or ""):
            link = e["link"]
            if not link or link in seen:
                continue
            seen.add(link)
            title, src = _strip_source(e["title"])
            text = f"{title} {common.clean_html(e['summary'])}"
            it = common.build_item(
                matcher, type="news", source="Google News", source_type="news",
                title=title, url=link, date_raw=e["published"], snippet=e["summary"],
                lang=lang, image=e["image"],
                extra_inst=[inst] if inst else None,
                text_for_match=text,
            )
            if not it:
                continue
            # Précision : écarter les actus « recherche seule » — ni institution du
            # périmètre détectée (titre/extrait/requête) ni terme participatif local.
            if not (it["institutions"] or it["keywords"]):
                continue
            it["media"] = src
            items.append(it)
    print(f"  [googlenews] → {len(items)} actualités")
    return items
