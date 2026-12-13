"""Publication rule: is a candidate connected to an organisation of the lists, and by what proof?

The daily integration (integrate_daily_det.py) publishes a candidate only when it is judged `fort` AND this module finds
a proof that ties it to a listed organisation. Everything else waits for the review file decided by the institution's
team (review.py). The proof is written on the card, so that anyone can see later why the cron published it.

What counts as a proof, by kind of candidate:

  publication, dataset, media item with a DOI
      the perimeter guard attested the affiliation (scp_perimetre: affiliation read in the source, OpenAlex by DOI,
      institutional repository). A source's own claim is never enough: that is the OpenAIRE lesson of November 2026.
  project, training, structure, clinical trial
      the page is on a site of the lists (crawler: `crawl.organisation`), or the funder's or registry's own record
      names the organisation as holder, participant or sponsor (SNSF, CORDIS, ClinicalTrials.gov: `connection`, set
      by the adapter from the record's institution fields, not from the description).
  media item without a DOI
      a listed organisation is named in its title or summary (a place name alone does not count), or a project,
      training or structure of the map is named there by its full distinctive name (`project_named`).

Not proofs: a project page on a site outside the lists, even if it names an organisation (outgoing links of the
crawler); a description in a national registry that mentions an organisation; a query limited to the institution.
Those candidates go to review.
"""
from __future__ import annotations

from instance import runtime as rt

PUBLICATION_BUCKETS = ("corpus", "data")
ENTITY_TYPES = {"project": "project", "trial": "project", "training": "training",       # candidate type → card type
                "structure": "structure"}


def card_type(item: dict, bucket: str) -> str:
    """Card type of the instance's `publication.types` setting this candidate would become."""
    if bucket in PUBLICATION_BUCKETS:
        return "publication"
    if bucket == "media":
        return "publication" if _doi(item) else "media"
    return ENTITY_TYPES.get(item.get("type") or "", "")


def _doi(item: dict) -> str:
    d = item.get("doi")
    return d.strip() if isinstance(d, str) else ""


def _organisation(org_id: str):
    return next((o for o in rt.INST.organisations if o.id == org_id), None)


def proof(item: dict, bucket: str) -> dict | None:
    """{"organisation": id, "proof": sentence} when the candidate is connected to a listed organisation, else None."""
    if bucket in PUBLICATION_BUCKETS or (bucket == "media" and _doi(item)):
        p = item.get("scp_perimetre") or {}
        if p.get("statut") != "atteste":
            return None
        named = rt.INST.matcher.in_text(str(p.get("preuve") or ""))
        insts = [i for i in item.get("institutions") or [] if _organisation(i)]
        org = named[0].id if named else (insts[0] if insts else "")
        return {"organisation": org, "proof": str(p.get("preuve") or "affiliation attested")}

    if bucket == "media":
        named = rt.INST.matcher.in_text(f"{item.get('title') or ''} ; {item.get('snippet') or ''}")
        if not named:
            return None
        return {"organisation": named[0].id, "proof": f"names {named[0].name}"}

    if not ENTITY_TYPES.get(item.get("type") or ""):
        return None
    crawl = item.get("crawl") or {}
    if crawl.get("organisation") and not crawl.get("outside_lists"):
        o = _organisation(crawl["organisation"])
        if o:
            return {"organisation": o.id,
                    "proof": f"page on {o.host}, a site of the list (« {o.name} », {o.row.where})"}
    given = item.get("connection") or {}
    if given.get("organisation") and given.get("proof") and _organisation(given["organisation"]):
        return {"organisation": given["organisation"], "proof": str(given["proof"])}
    return None


def from_record(org_ids, source: str, role: str) -> dict | None:
    """Proof for an adapter whose record names the organisation in a structured field (holder, participant,
    sponsor): the first listed organisation, in list order."""
    known = [o for o in rt.INST.organisations if o.id in set(org_ids or [])]
    if not known:
        return None
    o = min(known, key=lambda o: o.priority)
    return {"organisation": o.id, "proof": f"{source} record: {o.name} {role}"}


def project_named(item: dict, entities: list[dict]) -> dict | None:
    """Proof for a media item: it names, in its title or summary, a card of the map (project, training, structure) by
    a distinctive name: the card's whole name or the part before a dash or colon (duplicates.names; never a head that
    only names a field, « Citizen Science – … »), of two words and twelve letters at least, or its acronym in brackets
    (four characters, three capitals), written as such."""
    import re
    import duplicates
    raw = f"{item.get('title') or ''} ; {item.get('snippet') or ''}"
    text = f" {duplicates.nrm(raw)} "
    for e in entities:
        if not isinstance(e, dict) or e.get("type") not in ("projet", "formation", "unité", "réseau", "infrastructure",
                                                            "dispositif", "structure"):
            continue
        name = str(e.get("name") or "")
        acr = [a for a in re.findall(r"\(([A-Z][A-Za-z0-9-]{3,})\)", name) if sum(c.isupper() for c in a) >= 3]
        found = any(len(n) >= 12 and len(n.split()) >= 2 and not duplicates._is_generic(n) and f" {n} " in text
                    for n in duplicates.names(name)) or \
            any(re.search(rf"(?<![A-Za-z0-9]){re.escape(a)}(?![A-Za-z0-9])", raw) for a in acr)
        if found:
            org = e.get("institution") if _organisation(e.get("institution") or "") else ""
            return {"organisation": org, "proof": f"names « {name} », a card of the map"}
    return None
