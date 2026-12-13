"""Structures: units and partner organisations, on what proof. Same rule as projects and people: strong and proven,
else review.

Three ways a structure comes in:

  structure page      the crawler finds a page of a listed site that describes a centre, lab, network or platform
                      (defaults/crawl.toml [structure]); judged strong, it is published like a project (connection.py:
                      a page of a listed site), as a unit, network or platform by the words of its name and address.
  partner             an organisation outside the lists named as partner in the funder's own record of a published
                      resource: SNSF project or practice partner (persons data), CORDIS participant. Published as a
                      « partner organisation » card when it is partner of MIN_RESOURCES resources of the map or more,
                      linked to them, if one of them is an SNSF grant. Partners known only from CORDIS are fellow
                      members of European consortia: two projects or more wait in the review file, one is not
                      proposed. A partner of one SNSF grant waits in the review file. Placeholders of the funders'
                      data (« Unassignable – NA ») are never names.
  listed site         each organisation of the lists that has no card yet is proposed once in the review file as a
                      unit (the lists name sites to read, not all of them units of participatory research): the
                      institution's team decides.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from instance import runtime as rt
from instance.text import norm

MIN_RESOURCES = 2
CANDIDATES = "cs_structures_candidats.json"          # written by the integration, read by the review file
EXTERNAL = "Partenaire externe"                      # the build's perimeter of an organisation outside the lists
# legal forms and articles that do not distinguish two organisations
_FORMS = r"\b(?:ag|sa|gmbh|e v|ev|ltd|inc|llc|bv|nv|srl|sarl|spa|ug|kg|the|der|die|das|la|le|les|l)\b"
LABELS = {"snsf": "SNSF", "cordis": "CORDIS"}      # names of the records, the same in every language


def key(name: str) -> str:
    """Comparison key of an organisation name: no accents, case, punctuation or legal form."""
    return " ".join(re.sub(_FORMS, " ", norm(name)).split())


def work_type(name: str, url: str = "") -> str:
    """Working type of a structure page for the build: network, platform or unit, by the words of its name and
    address."""
    t = f" {norm(name)} {norm(url)} "
    # German compounds (« Bürgernetzwerk », « Datenplattform ») end with the word
    if re.search(r"(?:netzwerk|netzwerke|verbund|allianz) | (?:network|networks|reseau|reseaux|alliance|consortium) ", t):
        return "réseau"
    if re.search(r"(?:plattform|portal|infrastruktur|observatorium) | (?:platform|plateforme|portail|infrastructure|"
                 r"observatory|observatoire|app) ", t):
        return "infrastructure"
    return "unité"


# ------------------------------------------------------------------------------------------------ partners
@dataclass
class Candidate:
    key: str
    name: str
    country: str = ""
    resources: dict[str, dict] = field(default_factory=dict)    # resource id → {title, url, how, role}

    def decision(self) -> tuple[str, str]:
        """Published: partner of MIN_RESOURCES resources, one of them at least an SNSF grant (a project or practice
        partner, chosen for the project). Partners known only from CORDIS are fellow members of European consortia:
        two projects or more go to review, one is not proposed."""
        n = len(self.resources)
        snsf = any(r["how"] == "snsf" for r in self.resources.values())
        if n >= MIN_RESOURCES and snsf:
            return "publish", f"partner of {n} resources of the map"
        if n >= MIN_RESOURCES:
            return "review", f"member of {n} European consortia with the institution, never a partner of an SNSF grant"
        if n == 1 and snsf:
            return "review", "partner of one resource only"
        return "", ""

    def proof(self) -> str:
        hows = sorted({LABELS.get(r["how"], r["how"]) for r in self.resources.values()})
        return f"Partner of {len(self.resources)} resources of the map in their funders' records ({', '.join(hows)})"


def _listed(name: str) -> bool:
    return bool(rt.INST.matcher.in_text(name))


# What a funder's data writes when there is no organisation (SNSF: « Unassignable – NA », « Non-profit organisations
# (libraries, museums, foundations) and public administration »): never a name.
_PLACEHOLDER = re.compile(r"unassignable|^n ?a$|not applicable|unknown|unbekannt|inconnu|keine angabe|non profit "
                          r"organisations|private (?:person|individual)|privatperson|einzelperson|^other$|^andere$|^autre$")
_LOWER = {"de", "der", "des", "du", "la", "le", "les", "of", "the", "and", "for", "per", "di", "del", "della", "y", "et",
          "und", "fur", "für", "zu", "zur", "von", "van", "a", "e", "i", "o", "en", "do", "da", "dos", "das", "am", "im"}


def usable(name: str) -> bool:
    n = norm(name)
    return len(n) >= 3 and bool(re.search(r"[a-z]{2}", n)) and not _PLACEHOLDER.search(n)


def display(name: str) -> str:
    """A name written in capitals (CORDIS) in ordinary case; short words in capitals stay so (« ECSA », « EV »)."""
    name = " ".join(name.split())
    if name != name.upper():
        return name
    out = []
    for i, w in enumerate(name.split(" ")):
        lw = w.lower()
        if lw in _LOWER:
            out.append(lw if i else w.capitalize())
        elif len(w.strip("-().,")) <= 4:
            out.append(w)
        else:
            out.append("-".join(p[:1] + p[1:].lower() for p in w.split("-")))
    return " ".join(out)


def collect(entities: list[dict]) -> dict[str, Candidate]:
    """Partner organisations named on the published projects and trainings (`partners`)."""
    pool: dict[str, Candidate] = {}
    for e in entities:
        if not isinstance(e, dict) or e.get("type") not in ("projet", "formation"):
            continue
        for p in e.get("partners") or []:
            if not isinstance(p, dict) or not p.get("name") or not usable(p["name"]) or _listed(p["name"]):
                continue
            k = key(p["name"])
            if len(k) < 3:
                continue
            c = pool.setdefault(k, Candidate(k, display(p["name"]), p.get("country") or ""))
            c.resources.setdefault(str(e.get("id")), {"title": e.get("name") or "", "url": e.get("url") or "",
                                                      "how": p.get("how") or "record", "role": p.get("role") or ""})
    return pool


def existing(entities: list[dict]) -> set[str]:
    """Keys of the structure cards already in the sources (and of their other names)."""
    out = set()
    for e in entities:
        if isinstance(e, dict) and e.get("type") in ("unité", "réseau", "infrastructure", "dispositif", "structure"):
            out.add(key(e.get("name") or ""))
            out.add(key(re.split(r"\s*[(—–]", e.get("name") or "")[0]))
            for n in e.get("autres_noms") or []:
                out.add(key(n))
    return out


def rejected(items: list[dict]) -> set[str]:
    """Keys of the structures rejected at an earlier review (cs_allsources_ecartes.json, `structure_key`)."""
    return {x["structure_key"] for x in items if isinstance(x, dict) and x.get("structure_key")}


def partner_card(c: Candidate, cid: str, run: str) -> dict:
    """A partner organisation card of cartographie_donnees.json, linked to its resources (`partner_of`)."""
    return {"id": cid, "type": "unité", "name": c.name, "institution": EXTERNAL, "faculty": "", "affiliation": "",
            "domain": EXTERNAL, "description": "", "people": [], "url": "", "evidence": c.proof(),
            "confidence": 0.85, "source": "partners", "source_run": run, "partner_of": list(c.resources)[:40],
            **({"country": c.country} if c.country else {}),
            "connection": {"organisation": "", "proof": c.proof(),
                           "resources": [{"id": rid, **r} for rid, r in c.resources.items()][:40]}}


def as_candidate(c: Candidate, why: str) -> dict:
    return {"key": c.key, "kind": "partner", "name": c.name, "country": c.country, "why": why,
            "resources": [{"id": rid, **r} for rid, r in c.resources.items()][:40]}


# ------------------------------------------------------------------------------------------------ listed sites
def from_lists(entities: list[dict]) -> list[dict]:
    """Organisations of the lists without a structure card yet: proposed once, as units, in the review file."""
    have = existing(entities)
    out = []
    for o in rt.INST.organisations:
        names = [o.name] + list(o.names)
        if any(key(n) in have for n in names):
            continue
        out.append({"key": f"list:{o.id}", "kind": "listed", "name": o.name, "url": o.url, "organisation": o.id,
                    "why": f"site of the list ({o.row.where}): is it a unit doing participatory research?",
                    "comment": o.row.comment or "", "group": o.row.group or ""})
    return out


def listed_card(c: dict, cid: str, run: str, today: str) -> dict:
    """A unit card for an organisation of the lists the institution's team confirmed."""
    o = next((o for o in rt.INST.organisations if o.id == c.get("organisation")), None)
    proof = f"Site of the list, confirmed at the review of {today}"
    return {"id": cid, "type": "unité", "name": c.get("name"), "institution": c.get("organisation") or "",
            "faculty": "", "affiliation": o.name if o else "", "domain": "", "description": c.get("comment") or "",
            "people": [], "url": c.get("url") or "", "evidence": proof, "confidence": 0.85, "source": "lists",
            "source_run": run, "connection": {"organisation": c.get("organisation") or "", "proof": proof}}


def write_candidates(path, items: list[dict]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"n": len(items), "structures": items}, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


# ------------------------------------------------------------------------------------------------ records
def partners_of(item: dict) -> list[dict]:
    """Partners a candidate brings to its card (`partners`): from the SNSF or CORDIS record, organisations outside
    the lists."""
    out, seen = [], set()
    for p in item.get("partners") or []:
        if isinstance(p, dict) and p.get("name") and usable(p["name"]) and not _listed(p["name"]) \
                and key(p["name"]) not in seen:
            seen.add(key(p["name"]))
            out.append(dict(p))
    return out[:40]
