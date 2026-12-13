"""Source Zenodo — jeux de données, logiciels, posters (gratuit, live).

Outputs de recherche qui ne sont PAS des articles de revue.

⚠️ L'affiliation Zenodo est tokenisée → la requête ramène aussi les institutions voisines. On RE-FILTRE localement
sur les affiliations pour ne garder que les organisations de l'institution.
"""

from __future__ import annotations

import time

from harvest import common
from instance import runtime as rt

# resource_type Zenodo → type d'item de la plateforme
TYPE_MAP = {"dataset": "dataset", "software": "dataset", "image": "dataset",
            "video": "video", "poster": "dataset", "presentation": "dataset",
            "preprint": "preprint", "publication": "publication"}


def run(keywords, matcher, sources_cfg=None, from_year=2015, size=100, max_pages=8):
    items, seen = [], set()
    for names in rt.chunks(rt.names(), 8):
        items += _search(matcher, f"creators.affiliation:{rt.quoted(names)} AND {rt.quoted(rt.medium(30))}", seen, size, max_pages)
    print(f"  [zenodo] → {len(items)} datasets/logiciels/outputs")
    return items


def _search(matcher, query, seen, size, max_pages):
    items = []
    page = 1
    while page <= max_pages:
        params = {"q": query, "size": size, "page": page, "sort": "mostrecent"}
        data = None
        for attempt in range(3):     # Zenodo renvoie parfois un 400 transitoire
            data = common.http_get_json(rt.endpoint("zenodo"), params=params, throttle=1.0)
            if isinstance(data, dict):
                break
            time.sleep(3 * (attempt + 1))
        hits = (data or {}).get("hits", {}).get("hits", []) if isinstance(data, dict) else []
        if not hits:
            break
        for h in hits:
            md = h.get("metadata", {})
            title = md.get("title")
            if not title:
                continue
            creators = md.get("creators", [])
            affils = [c.get("affiliation", "") for c in creators if c.get("affiliation")]
            insts = common.detect_institutions(" ; ".join(affils))
            if not insts or h.get("id") in seen:
                continue
            seen.add(h.get("id"))

            rtype = (md.get("resource_type") or {}).get("type", "")
            doi = h.get("doi")
            url = (h.get("links", {}).get("self_html")
                   or h.get("doi_url") or f"{rt.endpoint('zenodo', 'page')}{h.get('id')}")
            desc = common.clean_html(md.get("description", ""))
            it = common.build_item(
                matcher,
                type=TYPE_MAP.get(rtype, "dataset"),
                source="Zenodo",
                source_type="repository",
                title=title,
                url=url,
                date_raw=md.get("publication_date"),
                snippet=desc,
                authors=[c.get("name") for c in creators if c.get("name")][:12],
                doi=doi,
                lang=(md.get("language") or "")[:2],
                extra_inst=insts,
                text_for_match=f"{title} {desc}",
            )
            if it:
                it["zenodo_type"] = rtype
                # affiliations déclarées par les créateur·rices : preuve de rattachement lue par scp_perimetre
                it["affiliation"] = " ; ".join(affils)[:4000]
                items.append(it)
        if len(hits) < size:
            break
        page += 1
    return items
