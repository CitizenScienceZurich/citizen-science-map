"""People: who becomes a person card, and on what proof. Same rule as projects: strong and proven, else review.

A person is tied to a listed organisation by one of these records, each attached to a resource of the map:

  researcher list     a row of the institution's list (instance.toml, [people] file): the institution says so.
  SNSF                applicant, co-applicant or project partner of a grant, with a listed organisation as their
                      institution in the SNSF persons data (not in the abstract).
  OpenAlex            author of a publication whose own affiliation, in OpenAlex, is a listed organisation (by ROR, or
                      by one of its names). Co-authors from elsewhere are never tied.
  crawled page        named as project lead, team member or contact on a page of a listed site (crawl.py reads the
                      name after a label of defaults/crawl.toml [people], or from the page's structured data).

Publication (integrate_daily_det.py, every morning): a person is published when on the list, or when tied on at least
MIN_RESOURCES distinct resources of the map — and, if every tie comes from page text, when one of them is confirmed
(structured data, the person's e-mail address or a link to their profile on the page). One tie only, or ties from page
text alone: the person waits in the review file (review.py), like a project without proof. The tool never decides
those. A person card shows the proof in « Why listed? ».

Names are compared by `key`: tokens without accents, case or titles, sorted (« Muster, Anna » = « Prof. Dr. Anna
Muster »), the same key as the build's. Two names with one ORCID are one person.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field

from instance import config
from instance import runtime as rt
from instance.text import norm, variants

MIN_RESOURCES = 2
CANDIDATES = "cs_personnes_candidats.json"           # written by the integration, read by the review file
COLON_ROLES = ("contact", "team", "member")      # these labels count only when followed by a colon
ROLES = ("lead", "applicant", "co-applicant", "partner", "team", "contact", "author", "member")

_RULES = config.crawl_rules().get("people", {})
_TITLES = {norm(t) for t in _RULES.get("titles", [])} | {"prof", "pr", "dr", "pd"}
_NOT_NAMES = {norm(w) for w in _RULES.get("not_names", [])}
PARTICLES = {"von", "van", "de", "da", "di", "du", "della", "delle", "del", "des", "le", "la", "der", "den", "ten",
             "ter", "dos", "das", "zu", "zur", "af", "y", "e", "dal", "dei", "degli", "st"}
_UP = "A-ZÀ-ÖØ-ÞĀ-Ž"
_LOW = "a-zß-öø-ÿā-ž"
# one name token: « Anna », « Anne-Marie », « O'Neill », « McDonald », « A. », or a lower-case particle
_TOKEN = rf"(?:[{_UP}][{_LOW}]*['’]?[{_UP}]?[{_LOW}]+(?:-[{_UP}][{_LOW}'’]+)*|[{_UP}][{_LOW}]*[{_UP}][{_LOW}]+|[{_UP}]\.(?:-[{_UP}]\.)?)"
_PARTICLE = "|".join(sorted(PARTICLES, key=len, reverse=True))
_TITLE_RX = r"(?:(?i:" + "|".join(sorted((re.escape(t) for t in _TITLES), key=len, reverse=True)) + r")\.?\s+)"
_NAME = rf"{_TITLE_RX}*({_TOKEN}(?:\s+(?:(?:{_PARTICLE})\s+)*{_TOKEN}){{1,3}})"
NAME_RX = re.compile(_NAME)
_SEP = re.compile(r"^\s*(?:,|;|/|&|\+|\band\b|\bund\b|\bet\b|\bsowie\b|\bas well as\b)\s*", re.I)


# ------------------------------------------------------------------------------------------------ names
def _plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def clean(raw: str) -> str:
    """Display form: no titles, no role or affiliation after a dash or in brackets, « Last, First » → « First Last »."""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    s = re.split(r"\s+[—–-]\s+|\s*\(|\s*\|", s)[0].strip(" ,;")
    m = re.fullmatch(r"([^,]+),\s*([^,]+)", s)
    if m and len(m.group(2).split()) <= 3:
        s = f"{m.group(2).strip()} {m.group(1).strip()}"
    toks = s.split()
    while toks and norm(toks[0]) in _TITLES and len(toks) > 2:
        toks.pop(0)
    while len(toks) > 2 and norm(toks[-1]) in _TITLES:
        toks.pop()
    return " ".join(toks)


def key(name: str) -> str:
    """Order-insensitive key of a name, the build's `pkey`: « Muster, Anna » = « Anna Muster » = « Dr. Anna Muster »."""
    base = re.sub(r"\s*\(.*$", "", name or "").replace(",", " ")
    base = re.sub(r"(?<![\w])(?:Prof|Pr|Dr|Dre|PD|Pd)\.?\s+", " ", base)
    s = _plain(base).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(sorted(s.split()))


def plausible(name: str) -> bool:
    """A person's name: two to five words, letters only, at least two of them longer than an initial, none of the
    words that start a sentence or name an organisation (defaults/crawl.toml [people] not_names)."""
    toks = name.split()
    if not 2 <= len(toks) <= 5 or len(name) > 60 or re.search(r"[0-9@/:]", name):
        return False
    long_ = [t for t in toks if len(t.strip(".")) > 1 and t.lower() not in PARTICLES]
    if len(long_) < 2:
        return False
    if any(norm(t) in _NOT_NAMES or norm(t) in _TITLES for t in long_):
        return False
    return not rt.INST.matcher.in_text(name)


# ------------------------------------------------------------------------------------------------ pages
_ROLE_WORDS = {role: [norm(w) for w in words] for role, words in (_RULES.get("roles") or {}).items()}
_LABEL_RX = re.compile(
    r"(?<![0-9a-z])(" + "|".join(sorted({re.escape(w).replace(r"\ ", r"\s+") for ws in _ROLE_WORDS.values() for w in ws},
                                        key=len, reverse=True))
    + r")(?![0-9a-z])") if _ROLE_WORDS else None
_ROLE_OF = {w: role for role, ws in _ROLE_WORDS.items() for w in ws}
_PERSON_TYPES = {"Person"}
_PERSON_KEYS = ("author", "contributor", "creator", "founder", "member", "employee", "contactPoint", "accountablePerson",
                "director", "principalInvestigator", "sponsor", "funder", "organizer", "editor")


def _ld_people(blocks: list) -> list[dict]:
    """Persons of the page's structured data (schema.org Person under author, member, contactPoint…)."""
    out = []

    def walk(v, role="", depth=0):
        if depth > 6 or len(out) > 40:
            return
        if isinstance(v, list):
            for x in v[:50]:
                walk(x, role, depth + 1)
        elif isinstance(v, dict):
            t = v.get("@type")
            types = {str(x).rsplit("/", 1)[-1] for x in (t if isinstance(t, list) else [t]) if x}
            if types & _PERSON_TYPES:
                n = v.get("name") or " ".join(filter(None, (v.get("givenName"), v.get("familyName"))))
                if isinstance(n, str) and plausible(clean(n)):
                    out.append({"name": clean(n), "role": role or "member", "sure": True,
                                **({"orcid": _orcid(v.get("sameAs") or v.get("identifier"))} if _orcid(
                                    v.get("sameAs") or v.get("identifier")) else {})})
            for k in _PERSON_KEYS + ("@graph", "mainEntity", "about", "subjectOf"):
                if k in v:
                    walk(v[k], {"author": "author", "contactPoint": "contact", "principalInvestigator": "lead",
                                "director": "lead", "accountablePerson": "lead"}.get(k, role or "member"), depth + 1)

    for b in blocks:
        walk(b)
    return out


def _orcid(v) -> str:
    for s in (v if isinstance(v, list) else [v]):
        m = re.search(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", str(s or ""))
        if m:
            return m.group(1)
    return ""


def _confirmed(name: str, emails: set[str], links: list[tuple[str, str]]) -> bool:
    """The page links the person: their e-mail address (anna.muster@, amuster@, a.muster@) or a link whose text is
    their name and whose address contains their family name."""
    toks = [norm(t) for t in name.split() if norm(t) and norm(t) not in PARTICLES]
    if len(toks) < 2:
        return False
    first, last = toks[0], toks[-1].replace(" ", "")
    lasts = {last} | {v.replace(" ", "") for v in variants(name.split()[-1])}
    for local in emails:
        parts = [p for p in re.split(r"[._-]", local) if p]
        if (parts and parts[-1] in lasts and (parts[0] == first or parts[0] == first[0] or len(parts) == 1)) \
                or local in {first[0] + la for la in lasts}:
            return True
    k = key(name)
    for url, text in links:
        if text and key(clean(text)) == k and any(la and la in norm(url).replace(" ", "") for la in lasts):
            return True
    return False


def on_page(text: str, html: str, links: list[tuple[str, str]], ld_blocks: list) -> list[dict]:
    """People a page names as lead, team or contact: [{name, role, sure}]. `sure`: structured data, or the page also
    gives the person's e-mail address or a link to their profile. Text without accents is read in the original case:
    a name is capitalised words after a label (« Projektleitung: Prof. Dr. Anna Muster, Beat Beispiel »)."""
    found: dict[str, dict] = {}
    for p in _ld_people(ld_blocks):
        found.setdefault(key(p["name"]), p)
    if _LABEL_RX:
        emails = {m.group(1).lower() for m in re.finditer(r"(?i)(?:mailto:)?([a-z0-9._-]{2,40})@[a-z0-9-]+(?:\.[a-z0-9-]+)+",
                                                           html[:3_000_000])}
        plain = _plain(text)                     # same length as `text` for Latin letters: positions map back
        low = plain.lower()
        same = len(plain) == len(text)
        for m in _LABEL_RX.finditer(re.sub(r"[^0-9a-z]", " ", low) if same else ""):
            role = _ROLE_OF.get(" ".join(m.group(1).split()), "member")
            pos = m.end()
            rest = text[pos:pos + 400]
            if role in COLON_ROLES and not re.match(r"\s*(?:\([^)]{0,30}\)\s*)?[:：]", rest):
                continue                                  # « Kontakt » in a menu; « Kontakt: Anna Muster » counts
            rest = re.sub(r"^[\s:：\-–—]*(?:\(?[a-zA-Zäöüéèà]{1,12}\)?\s*:\s*)?", "", rest)   # « Projektleitung (Medizin): »
            for _ in range(8 if role in ("team", "member") else 4):
                mm = NAME_RX.match(rest)
                if not mm:
                    break
                name = clean(mm.group(1))
                if not plausible(name):
                    break
                k = key(name)
                if k not in found:
                    found[k] = {"name": name, "role": role, "sure": _confirmed(name, emails, links)}
                rest = rest[mm.end():]
                rest = re.sub(r"^\s*\([^)]{0,80}\)", "", rest)                  # « (Klinik) », « (Leitung) »
                rest = re.sub(r"^\s*,\s*(?:[A-Z][^,;]{0,60}?(?:Institut|Department|Departement|Klinik|Zentrum|Centre|"
                              r"Center|University|Universität|Université)[^,;]{0,60})", "", rest)
                sep = _SEP.match(rest)
                if not sep:
                    break
                rest = rest[sep.end():]
    return list(found.values())[:20]


# ------------------------------------------------------------------------------------------------ records
def _printed(raw: str) -> str:
    """An affiliation as printed, without e-mail addresses (« … Switzerland (jan.doe@geo.example.ch) »)."""
    s = re.sub(r"\(?\s*(?:e-?mail:?\s*)?[\w.+-]+@[\w-]+(?:\.[\w-]+)+\s*\)?", " ", raw, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" ,;.")[:240]


def from_openalex(work: dict) -> list[dict]:
    """Authors of an OpenAlex work whose own institution is a listed organisation: [{name, orcid, openalex,
    organisations}]. The ROR decides; an institution without ROR counts by one of the organisation's names."""
    out = []
    for au in (work or {}).get("authorships") or []:
        if not isinstance(au, dict) or not isinstance(au.get("author"), dict):
            continue
        orgs = []
        for inst in au.get("institutions") or []:
            if not isinstance(inst, dict):
                continue
            o = rt.INST.matcher.by_ror(inst.get("ror") or "") if inst.get("ror") else None
            if not o and isinstance(inst.get("display_name"), str):
                named = rt.INST.matcher.in_text(inst["display_name"])
                o = named[0] if named else None
            if o and o.id not in orgs:
                orgs.append(o.id)
        name = clean(au["author"].get("display_name") or "")
        if orgs and plausible(name):
            # the department as printed in the publication, when it names a listed organisation: read by the build's
            # unit rules (faculty, institute)
            raw = next((r for r in au.get("raw_affiliation_strings") or []
                        if isinstance(r, str) and rt.INST.matcher.in_text(r)), "")
            out.append({"name": name, "orcid": _orcid(au["author"].get("orcid")),
                        "openalex": str(au["author"].get("id") or "").rsplit("/", 1)[-1], "organisations": orgs,
                        **({"affiliation": _printed(raw)} if raw else {})})
    return out


def of_candidate(item: dict) -> list[dict]:
    """Ties a candidate brings to its card (`persons`): SNSF people of the record, people named on a page of a listed
    site. [{name, role, organisation, how, sure, orcid?}]."""
    out = [dict(p) for p in item.get("persons") or [] if isinstance(p, dict) and p.get("name") and p.get("organisation")]
    crawl = item.get("crawl") or {}
    if crawl.get("organisation") and not crawl.get("outside_lists"):
        for p in crawl.get("people") or []:
            if isinstance(p, dict) and p.get("name") and not any(key(p["name"]) == key(x["name"]) for x in out):
                out.append({"name": p["name"], "role": p.get("role") or "member", "organisation": crawl["organisation"],
                            "how": "page", "sure": bool(p.get("sure")), **({"orcid": p["orcid"]} if p.get("orcid") else {})})
    return out[:20]


def names(persons: list[dict]) -> list[str]:
    """Names shown on the card (`people`): leads and applicants first."""
    order = {r: i for i, r in enumerate(("lead", "applicant", "co-applicant", "contact", "partner", "team", "member"))}
    return list(dict.fromkeys(clean(p["name"]) for p in sorted(persons, key=lambda p: order.get(p.get("role"), 9))))


# ------------------------------------------------------------------------------------------------ researcher list
def researcher_list() -> list[dict]:
    """Rows of the institution's researcher list (instance.toml [people] file), checked by `instance check`:
    [{name, orcid, openalex, organisation, url, where}]. No list: []."""
    return list(rt.INST.people)


# ------------------------------------------------------------------------------------------------ candidates
@dataclass
class Candidate:
    key: str
    name: str
    orcid: str = ""
    openalex: str = ""
    url: str = ""
    listed: str = ""                                     # where on the researcher list, if there
    organisations: list[str] = field(default_factory=list)
    affiliations: dict[str, int] = field(default_factory=dict)   # department as printed → times seen
    resources: dict[str, dict] = field(default_factory=dict)   # resource id → {title, url, role, how, sure}

    @property
    def sure(self) -> bool:
        return any(r.get("how") != "page" or r.get("sure") for r in self.resources.values())

    def decision(self) -> tuple[str, str]:
        """("publish" | "review" | "", reason)."""
        n = len(self.resources)
        if self.listed:
            return "publish", "on the researcher list"
        if n >= MIN_RESOURCES and self.sure:
            return "publish", f"tied to a listed organisation on {n} resources"
        if n >= MIN_RESOURCES:
            return "review", f"named on {n} pages of listed sites, never confirmed (no e-mail, profile link or record)"
        if n == 1:
            return "review", "tied to a listed organisation on one resource only"
        return "", ""

    def proof(self) -> str:
        """English proof sentence written on the card (coded for translation by the build: EVIDENCE_CODES)."""
        org = _org_name(self.organisations[0]) if self.organisations else ""
        if self.listed:
            return f"On the researcher list of {rt.INST.meta.get('short_name') or rt.INST.id} ({self.listed})"
        return f"Tied to {org} on {len(self.resources)} resources of the map"


HOW = {"snsf": "SNSF grant", "openalex": "publication affiliation", "page": "page of a listed site",
       "list": "researcher list", "record": "funder record"}


def _org_name(org_id: str) -> str:
    o = next((o for o in rt.INST.organisations if o.id == org_id), None)
    return o.name if o else org_id


class Pool:
    """All people tied to a listed organisation, merged by name key and ORCID."""

    def __init__(self):
        self.by_key: dict[str, Candidate] = {}
        self._orcid: dict[str, str] = {}

    def _get(self, name: str, orcid: str = "") -> Candidate | None:
        name = clean(name)
        k = key(name)
        if not k or not plausible(name):
            return None
        if orcid and orcid in self._orcid and self._orcid[orcid] != k:
            k = self._orcid[orcid]
        c = self.by_key.get(k)
        if c is None:
            c = self.by_key[k] = Candidate(k, name)
        if orcid:
            c.orcid = c.orcid or orcid
            self._orcid.setdefault(orcid, k)
        return c

    def add(self, name: str, *, resource: str, title: str = "", url: str = "", role: str = "", how: str,
            organisation: str = "", orcid: str = "", openalex: str = "", sure: bool = False,
            affiliation: str = "") -> Candidate | None:
        c = self._get(name, orcid)
        if c is None:
            return None
        if affiliation:
            c.affiliations[affiliation] = c.affiliations.get(affiliation, 0) + 1
        if openalex and not c.openalex:
            c.openalex = openalex
        if organisation and organisation not in c.organisations:
            c.organisations.append(organisation)
        r = c.resources.setdefault(resource, {"title": title, "url": url, "role": role, "how": how, "sure": sure})
        if how != "page" and r["how"] == "page":                 # a record is better than a page
            r.update(how=how, role=role or r["role"])
        r["sure"] = r["sure"] or sure
        return c

    def listed(self, row: dict) -> Candidate | None:
        c = self._get(row["name"], row.get("orcid") or "")
        if c is None:
            return None
        c.listed = row.get("where") or "researcher list"
        c.openalex = c.openalex or row.get("openalex") or ""
        c.url = row.get("url") or c.url
        if row.get("organisation") and row["organisation"] not in c.organisations:
            c.organisations.insert(0, row["organisation"])
        return c


def collect(entities: list[dict], publications: list[dict], roster: list[dict] | None = None) -> Pool:
    """People of the published sources: ties stored on projects and trainings (`persons`), on publications
    (`authorships`), and the researcher list."""
    pool = Pool()
    for row in roster if roster is not None else researcher_list():
        pool.listed(row)
    for e in entities:
        if not isinstance(e, dict) or e.get("type") in ("personne", "chercheur·e"):
            continue
        for p in e.get("persons") or []:
            if isinstance(p, dict) and p.get("name") and p.get("organisation"):
                pool.add(p["name"], resource=str(e.get("id")), title=e.get("name") or "", url=e.get("url") or "",
                         role=p.get("role") or "", how=p.get("how") or "record", organisation=p["organisation"],
                         orcid=p.get("orcid") or "", sure=bool(p.get("sure")))
    for pub in publications:
        if not isinstance(pub, dict):
            continue
        for a in pub.get("authorships") or []:
            if isinstance(a, dict) and a.get("name") and a.get("organisations"):
                pool.add(a["name"], resource=f"corp-{pub.get('id')}", title=pub.get("title") or "",
                         url=pub.get("url") or "", role="author", how="openalex", organisation=a["organisations"][0],
                         orcid=a.get("orcid") or "", openalex=a.get("openalex") or "", sure=True,
                         affiliation=a.get("affiliation") or "")
    return pool


def existing(entities: list[dict]) -> tuple[set[str], set[str]]:
    """Keys and ORCIDs of the person cards already in the sources."""
    keys, orcids = set(), set()
    for e in entities:
        if isinstance(e, dict) and e.get("type") in ("personne", "chercheur·e"):
            keys.add(key(e.get("name") or ""))
            if e.get("orcid"):
                orcids.add(str(e["orcid"]))
    return keys, orcids


def rejected(items: list[dict]) -> set[str]:
    """Keys of the people rejected at an earlier review (cs_allsources_ecartes.json, `person_key`)."""
    return {x["person_key"] for x in items if isinstance(x, dict) and x.get("person_key")}


def card(c: Candidate, cid: str, run: str) -> dict:
    """A person card of cartographie_donnees.json (the build adds links, unit, theme, reliability)."""
    org = c.organisations[0] if c.organisations else ""
    url = c.url              # profile given by the researcher list; otherwise the build links ORCID or OpenAlex
    printed = max(c.affiliations, key=lambda a: (c.affiliations[a], -len(a))) if c.affiliations else ""
    return {"id": cid, "type": "personne", "name": c.name, "institution": org,
            "affiliation": printed or (_org_name(org) if org else ""),
            "faculty": "", "domain": "", "description": "", "people": [c.name], "url": url,
            "evidence": c.proof(), "confidence": 0.85, "source": "people", "source_run": run,
            **({"orcid": c.orcid} if c.orcid else {}), **({"oa_id": c.openalex} if c.openalex else {}),
            "connection": {"organisation": org, "proof": c.proof(),
                           "resources": [{"id": rid, **r} for rid, r in c.resources.items()][:30]}}


def as_candidate(c: Candidate, why: str) -> dict:
    """A person waiting for the review file."""
    return {"key": c.key, "name": c.name, "orcid": c.orcid, "openalex": c.openalex, "url": c.url,
            "organisations": c.organisations, "why": why,
            "affiliation": max(c.affiliations, key=c.affiliations.get) if c.affiliations else "",
            "resources": [{"id": rid, **r} for rid, r in c.resources.items()][:30]}


def write_candidates(path, people: list[dict]) -> None:
    import os
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"n": len(people), "people": people}, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)
