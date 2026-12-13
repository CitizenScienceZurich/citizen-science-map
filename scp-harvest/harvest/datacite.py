"""Source DataCite — datasets, logiciels, preprints (DOI), par affiliation des créateurs.

Interrogée par ROR ET par nom : environ deux tiers des dépôts n'ont pas d'identifiant ROR dans leur affiliation.
Dédup par DOI au merge. API gratuite, sans clé.
"""

from __future__ import annotations

from harvest import common
from instance import runtime as rt

TYPE_MAP = {"dataset": ("dataset", "repository"), "software": ("code", "code"),
            "preprint": ("preprint", "preprint"), "text": ("publication", "repository"),
            "collection": ("dataset", "repository")}
MAX_PAGES = 4


def _emit(items, seen, matcher, org_id, data):
    for rec in data.get("data", []):
        a = rec.get("attributes", {}) or {}
        doi = (a.get("doi") or "").lower()
        if not doi or doi in seen:
            continue
        seen.add(doi)
        titles = a.get("titles") or []
        title = (titles[0].get("title") if titles else "") or ""
        if not title:
            continue
        rtype = ((a.get("types") or {}).get("resourceTypeGeneral") or "").lower()
        itype, stype = TYPE_MAP.get(rtype, ("dataset", "repository"))
        # DataCite ne contribue que jeux de données, code et préprints.
        if itype == "publication":
            continue
        # Bruit figshare : "Additional file N of <article>" = matériel supplémentaire
        # d'un article, pas un output autonome.
        if title.strip().lower().startswith("additional file"):
            continue
        descs = a.get("descriptions") or []
        snippet = descs[0].get("description", "") if descs else ""
        creators = [c.get("name") for c in (a.get("creators") or []) if c.get("name")][:12]
        # Affiliations que la notice DataCite donne à ses créateur·rices (noms et identifiants ROR) : relues ici pour
        # servir de preuve de rattachement à scp_perimetre — la requête filtrait dessus, mais une requête n'est pas
        # une preuve (OpenAIRE, novembre 2026).
        affs = [x for c in (a.get("creators") or []) if isinstance(c, dict)
                for x in (c.get("affiliation") or []) if isinstance(x, dict)]
        aff_noms = " ; ".join(str(x.get("name") or "") for x in affs if x.get("name"))[:4000]
        aff_rors = sorted({str(x.get("affiliationIdentifier") or "").rstrip("/").rsplit("/", 1)[-1] for x in affs
                           if "ror" in str(x.get("affiliationIdentifierScheme") or x.get("affiliationIdentifier") or "").lower()} - {""})
        it = common.build_item(
            matcher, type=itype, source="DataCite", source_type=stype,
            title=title.strip(), url=a.get("url") or f"https://doi.org/{doi}",
            date_raw=str(a.get("publicationYear") or ""), snippet=snippet,
            authors=creators, doi=doi, extra_inst=rt.ids_in(aff_noms) or [org_id],
            text_for_match=f"{title} {snippet}")
        if it:
            it["affiliation"], it["affiliation_ror"] = aff_noms, aff_rors
            items.append(it)


def run(keywords, matcher, sources_cfg=None):
    items, seen = [], set()
    for org in rt.INST.organisations:
        clauses = [f'creators.affiliation.affiliationIdentifier:"https://ror.org/{org.ror}"'] if org.ror else []
        clauses += [f'creators.affiliation.name:"{n}"' for n in org.names]
        for clause in clauses:
            q = f"{clause} AND {rt.quoted(rt.medium(30))}"
            url = rt.endpoint("datacite")
            params = {"affiliation": "true", "query": q, "page[size]": 100, "page[cursor]": 1}
            for _ in range(MAX_PAGES):
                data = common.http_get_json(url, params=params, throttle=0.5)
                if not isinstance(data, dict):
                    break
                _emit(items, seen, matcher, org.id, data)
                nxt = (data.get("links") or {}).get("next")
                if not nxt or not data.get("data"):
                    break
                url, params = nxt, None   # links.next porte déjà les params
    print(f"  [datacite] → {len(items)} datasets/logiciels/preprints (ROR + nom)")
    return items
