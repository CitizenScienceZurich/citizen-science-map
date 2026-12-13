"""The institution's units (« pôles ») and how the build recognises them, from instance.toml and defaults/units.toml.

instance.toml, one [[units]] table per unit, in display order:

    id, label, short, description    key and texts by language (the build works with the French label, or the English)
    terms                            names of the unit and of its institutes: a mention says « this unit » (force 2)
    weak_terms                       words of its field (« psycholog », « medizin »): count only without a precise
                                     mention (force 1), never as a partner
    faculty_names                    names of the whole faculty without a precise institute (« Faculty of Medicine »):
                                     with a hospital of `academic_home`, the hospital leads (medicine–hospital rule)
    academic_home                    for a hospital: the faculty it belongs to academically
    kind                             « faculty » (default), « centre » (a competence centre named explicitly), or
                                     « hospital » (implied by academic_home)

[recognition] in instance.toml adds partner_names (organisations around the institution that are partners, never
units: a city, a canton, a neighbouring university), ambiguous_in_free_text (mentions read in a unit or affiliation
field but not in a free text) and institutional_hosts (sites that publish for institutions: not media outlets).
excluded_names (names that are not the institution) also count as external organisations.

defaults/units.toml holds what every institution shares: names of external organisations (universities, research
institutes, associations, foundations, administrations…). A shared name that is one of the institution's own names
is dropped: a university is external to every other institution, never to itself.

A term is plain text, compared without accents or case, from the start of a word (« psycholog » covers psychology,
Psychologie); an acronym (« ABC », « KiTa »: no space, two capitals or more) only as a whole word.
"""
from __future__ import annotations

import re
import tomllib
import unicodedata

from instance import config
from instance import runtime as rt


def nrm_p(s: str) -> str:
    """The build's normalisation of unit and affiliation fields: lower case, no accents, parentheses and list
    separators kept."""
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9();/,+]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _acronym(term: str) -> bool:
    return " " not in term.strip() and sum(c.isupper() for c in term) >= 2 and len(term) <= 8


def pattern(term: str) -> str:
    """Regular expression of a term on normalised text (preceded by the build's « not after a letter or digit »)."""
    p = re.escape(nrm_p(term)).replace(r"\ ", " ")
    return p + r"\b" if _acronym(term) else p


def _text(t, *langs) -> str:
    if isinstance(t, str):
        return t
    for lang in langs + ("fr", "en", "de"):
        if (t or {}).get(lang):
            return t[lang]
    return ""


SHARED = tomllib.loads((config.REPO / "defaults" / "units.toml").read_text("utf-8"))
_REC = rt.INST.data.get("recognition", {})
SHORT = rt.INST.meta["short_name"]

UNITS = rt.INST.data.get("units", [])
LABEL = {u["id"]: _text(u["label"]) for u in UNITS}                  # id → French label (the build's pole value)
EXTERNAL = "Partenaires externes"
UNIDENTIFIED = f"{SHORT} – rattachement non identifié"
HOSPITAL_IDS = [u["id"] for u in UNITS if u.get("academic_home") or u.get("kind") == "hospital"]
HOSPITAL = LABEL[HOSPITAL_IDS[0]] if HOSPITAL_IDS else None
_home = next((u.get("academic_home") for u in UNITS if u["id"] in HOSPITAL_IDS and u.get("academic_home")), None)
ACADEMIC_HOME = LABEL.get(_home) if _home else None
CENTRES = {LABEL[u["id"]]: u for u in UNITS if u.get("kind") == "centre"}
FACULTIES = {LABEL[u["id"]] for u in UNITS if u["id"] not in HOSPITAL_IDS and u.get("kind", "faculty") == "faculty"}
INSTITUTION_UNITS = {LABEL[u["id"]] for u in UNITS if u["id"] not in HOSPITAL_IDS}     # faculties and centres


def meta_poles() -> list[dict]:
    """META_POLES: the units in order, then external partners and the fallback."""
    out = [{"label": LABEL[u["id"]], "short": _text(u.get("short") or u["label"]),
            "description": _text(u.get("description") or u["label"]), "key": u["id"]} for u in UNITS]
    hosp = f" et de ses {LABEL[HOSPITAL_IDS[0]].lower()}" if HOSPITAL_IDS else ""
    out.append({"label": EXTERNAL, "short": "Partenaires ext.", "key": "external",
                "description": f"Organisations hors de l'{SHORT}{hosp} : autres hautes écoles, associations, musées, villes "
                               "et cantons, fondations… Comme tout pôle, il compte chaque ressource où une telle "
                               "organisation est porteuse ou partenaire (à distinguer du sous-type « organisation "
                               "partenaire » et du périmètre « Partenaire externe »)."})
    out.append({"label": UNIDENTIFIED, "short": "Non identifié", "key": "unidentified",
                "description": f"Ressource liée à l'{SHORT} dont l'unité porteuse n'a pas pu être identifiée (aucune unité, "
                               "affiliation ou personne recensée exploitable). Ce n'est pas un pôle en soi : c'est le "
                               "repli, qu'on cherche à réduire."})
    return out


# ------------------------------------------------------------------------------------------- own names
def own_names() -> list[str]:
    """Every name of the listed organisations (the institution, its hospitals, its centres)."""
    out = []
    for o in rt.INST.organisations:
        for n in [o.name] + list(o.names) + list(o.ambiguous):
            if n and n not in out:
                out.append(n)
    return out


OWN = own_names()
_OWN_NORM = {nrm_p(n) for n in OWN}
HOSPITAL_ORGS = [o for o in rt.INST.organisations if o.unit and o.unit in HOSPITAL_IDS]
HOSPITAL_NAMES = [n for o in HOSPITAL_ORGS for n in [o.name] + list(o.names) + list(o.ambiguous) if n]
_hosp_norm = {nrm_p(n) for n in HOSPITAL_NAMES}
INSTITUTION_NAMES = [n for n in OWN if nrm_p(n) not in _hosp_norm]


def names_rx(names) -> re.Pattern:
    """Any of these names, on normalised text (nrm), as whole words."""
    alts = sorted({re.escape(" ".join(re.sub(r"[^a-z0-9]+", " ", nrm_p(n)).split())) for n in names if nrm_p(n)},
                  key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(?:" + ("|".join(alts) or "(?!)") + r")(?![a-z0-9])")


def _is_own(pat: str) -> bool:
    rx = re.compile(pat)
    return any(rx.fullmatch(n) for n in _OWN_NORM)


# ------------------------------------------------------------------------------------------- rules
def pole_rules() -> list[tuple[str, str, int]]:
    """(regular expression, pole, force) for find_poles, in the order of the units, then external organisations."""
    rules = []
    for u in UNITS:
        for t in u.get("terms") or []:
            rules.append((pattern(t), LABEL[u["id"]], 2))
        for t in u.get("weak_terms") or []:
            rules.append((pattern(t), LABEL[u["id"]], 1))
    ext = [pattern(t) for t in list(_REC.get("partner_names") or []) + list(_REC.get("excluded_names") or [])]
    ext += [p for p in SHARED["external"]["pole_patterns"] if not _is_own(p)]
    for p in dict.fromkeys(ext):
        rules.append((p, EXTERNAL, 2))
    return rules


def external_patterns() -> list[str]:
    """Named external organisations (« Why this unit » cites them): shared patterns, own names dropped, and the
    institution's partner and excluded names."""
    pats = [p for p in SHARED["external"]["patterns"] if not _is_own(p)]
    pats += [re.escape(" ".join(re.sub(r"[^a-z0-9]+", " ", nrm_p(t)).split()))
             for t in list(_REC.get("partner_names") or []) + list(_REC.get("excluded_names") or [])]
    return list(dict.fromkeys(pats))


def faculty_names() -> set[str]:
    """Names of the academic home faculty as a whole (medicine–hospital rule), normalised."""
    return {nrm_p(n) for u in UNITS if _home and u["id"] == _home for n in u.get("faculty_names") or []}


def ambiguous_in_free_text() -> set[str]:
    """Mentions read in a unit or affiliation field, not in a free text: as configured, else the acronyms."""
    if "ambiguous_in_free_text" in _REC:
        return {nrm_p(t) for t in _REC["ambiguous_in_free_text"]}
    return {nrm_p(t) for u in UNITS for t in (u.get("terms") or []) if _acronym(t)}


def institution_names_rx() -> re.Pattern:
    """Names of faculties, institutes and hospitals: never read as a theme (« Faculty of Science » is not a subject)."""
    names = [t for u in UNITS for t in (u.get("terms") or []) + (u.get("faculty_names") or []) if " " in t.strip()]
    names += HOSPITAL_NAMES
    return names_rx(names)


def institutional_hosts() -> tuple[str, ...]:
    hosts = [o.host for o in rt.INST.organisations if o.host]
    hosts += list(_REC.get("institutional_hosts") or []) + list(SHARED["external"].get("institutional_hosts") or [])
    return tuple(dict.fromkeys(h.removeprefix("www.") for h in hosts))


def publishers_rx() -> re.Pattern:
    """An institution publishing (not a media outlet): own names, excluded and partner names."""
    return names_rx(OWN + list(_REC.get("excluded_names") or []) + list(_REC.get("partner_names") or []))
