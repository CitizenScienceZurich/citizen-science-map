"""Source ClinicalTrials.gov (API v2) — essais portés par une organisation de l'institution."""

from __future__ import annotations

import connection
from harvest import common
from instance import runtime as rt


def run(keywords, matcher, sources_cfg=None):
    items, seen = [], set()
    for org, spons in [(o, n) for o in rt.INST.organisations for n in o.names]:
        params = {"query.spons": spons, "query.term": " OR ".join(f'"{t}"' for t in rt.medium(24)), "pageSize": 100,
                  "format": "json"}
        data = common.http_get_json(rt.endpoint("trials"), params=params, throttle=0.5)
        studies = (data or {}).get("studies", []) if isinstance(data, dict) else []
        for st in studies:
            ps = st.get("protocolSection", {}) or {}
            ident = ps.get("identificationModule", {}) or {}
            nct = ident.get("nctId")
            if not nct or nct in seen:
                continue
            seen.add(nct)
            title = ident.get("briefTitle") or ident.get("officialTitle")
            if not title:
                continue
            summary = (ps.get("descriptionModule", {}) or {}).get("briefSummary", "")
            lead = ((ps.get("sponsorCollaboratorsModule", {}) or {}).get("leadSponsor", {}) or {}).get("name", "")
            date = ((ps.get("statusModule", {}) or {}).get("startDateStruct", {}) or {}).get("date", "")
            sponsors = (ps.get("sponsorCollaboratorsModule", {}) or {})
            named = " ; ".join([lead] + [c.get("name", "") for c in sponsors.get("collaborators", []) or []])
            insts = rt.ids_in(named)
            if not insts:                        # la recherche par promoteur est floue : le nom doit vraiment y être
                continue
            text = f"{title} {summary}"
            it = common.build_item(
                matcher, type="trial", source="ClinicalTrials.gov", source_type="trial",
                title=title, url=rt.endpoint("trials", "page") + nct, date_raw=date,
                snippet=summary, authors=[lead] if lead else None,
                extra_inst=insts, text_for_match=text)
            if it:
                it["connection"] = connection.from_record(insts, "ClinicalTrials.gov", "is lead sponsor or collaborator")
                items.append(it)
    print(f"  [trials] → {len(items)} essais cliniques")
    return items
