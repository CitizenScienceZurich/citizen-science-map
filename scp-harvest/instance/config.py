"""Loads and validates context/<id>/instance.toml and the files it names.

Every problem is collected and reported at once, with the file and the key. An unknown key is an error: a typing
mistake must not silently switch a setting off.
"""
from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import organisations as org
from . import xlsx
from .text import norm

REPO = Path(__file__).resolve().parents[2]
LANGUAGES = ("fr", "de", "en")
CARD_TYPES = ("project", "structure", "person", "publication", "media", "training")
LEVELS = ("strong", "medium", "context")
VOCABULARY = ("core", "core-soft", "context", "actor", "process", "strong", "medium", "search")


class ConfigError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("\n".join(errors))


# key → (type, required). A dict is a table, a one-element list is an array of that type.
TEXTS = {"fr": (str, False), "de": (str, False), "en": (str, False)}
SCHEMA = {
    "instance": ({"id": (str, True), "name": (TEXTS, True), "tagline": (TEXTS, False), "operator": (str, False),
                  "short_name": (str, True), "site_url": (str, True),
                  "contact_email": (str, True), "home_url": (str, False), "logo": (str, False),
                  "timezone": (str, False), "country": (str, False), "languages": ([str], True), "default_language": (str, True),
                  "content_languages": ([str], True)}, True),
    "lists": ([{"file": (str, True), "sheet": (str, False),
                "columns": ({"name": ([str], True), "url": ([str], True), "comment": ([str], False),
                             "status": ([str], False)}, True)}], True),
    "organisations": ([{"match": (str, True), "id": (str, False), "names": ([str], False), "ambiguous": ([str], False),
                        "ror": (str, False), "unit": (str, False), "scope": (str, False), "crawl": (bool, False),
                        "priority_hosts": ([str], False)}], False),
    "recognition": ({"context_terms": ([str], False), "excluded_names": ([str], False), "partner_names": ([str], False),
                     "ambiguous_in_free_text": ([str], False), "institutional_hosts": ([str], False)}, False),
    "units": ([{"id": (str, True), "label": (TEXTS, True), "short": (TEXTS, False), "description": (TEXTS, False),
                "terms": ([str], False), "weak_terms": ([str], False), "faculty_names": ([str], False),
                "kind": (str, False), "academic_home": (str, False), "help": (str, False)}], False),
    "keywords": ({"file": (str, False), "use_defaults": (bool, False)}, False),
    "people": ({"file": (str, False), "sheet": (str, False)}, False),
    "tags": ({"file": (str, False)}, False),
    "channels": ({"bluesky": ([{"handle": (str, True), "organisation": (str, False)}], False),
                  "youtube": ([{"channel_id": (str, True), "name": (str, True), "organisation": (str, False)}], False),
                  "rss": ([{"url": (str, True), "name": (str, True), "organisation": (str, False)}], False)}, False),
    "press": ([{"host": (str, True), "languages": ([str], False)}], False),
    "sources": ({"disabled": ([str], False)}, False),
    "crawl": ({"pages_per_site": (int, False), "minutes_per_run": (int, False), "delay_seconds": (float, False),
               "follow_outgoing": (bool, False), "outgoing_pages": (int, False), "max_depth": (int, False)}, False),
    "publication": ({"auto": ([str], False), "types": ([str], False)}, False),
    "repository": ({"api": (str, False), "configuration": (str, False), "record_url": (str, False), "lanes": ([str], False),
                    "source": (str, False), "institution_field": (str, False)}, False),
    "vocabulary": ({"file": (str, False)}, False),
}
DEFAULT_CRAWL = {"pages_per_site": 500, "minutes_per_run": 180, "delay_seconds": 1.0, "follow_outgoing": True,
                 "outgoing_pages": 150, "max_depth": 6}


@dataclass
class Keyword:
    term: str
    language: str
    level: str


@dataclass
class Instance:
    id: str
    folder: Path
    data: dict                                   # the validated content of instance.toml
    organisations: list[org.Organisation]
    keywords: list[Keyword]
    warnings: list[str] = field(default_factory=list)
    people: list[dict] = field(default_factory=list)      # rows of the researcher list ([people] file)

    def __post_init__(self):
        r = self.data.get("recognition", {})
        self.matcher = org.Matcher(self.organisations, r.get("excluded_names", []), r.get("context_terms", []))
        self.crawl = {**DEFAULT_CRAWL, **self.data.get("crawl", {})}
        p = self.data.get("publication", {})
        self.auto_levels = p.get("auto", ["strong"])
        self.types = p.get("types", list(CARD_TYPES))

    @property
    def meta(self) -> dict:
        return self.data["instance"]

    def vocabulary(self, *lists: str, languages=None) -> list[str]:
        """Terms of the named lists (shared vocabulary, then the institution's own), without duplicates. An own keyword
        of level strong counts as core, strong and search, medium as context and medium, context as context."""
        wanted, out, seen = set(lists), [], set()
        rows = default_keywords() if self.data.get("keywords", {}).get("use_defaults", True) else [
            r for r in default_keywords() if r[0] in ("actor", "process")]
        own = {"strong": ("core", "strong", "search"), "medium": ("context", "medium"), "context": ("context",)}
        rows = [(li, k.language, k.term) for k in self.keywords for li in own[k.level]] + rows
        for li, lang, term in rows:
            if li in wanted and (languages is None or lang in languages) and norm(term) not in seen:
                seen.add(norm(term))
                out.append(term)
        return out

    @property
    def user_agent(self) -> str:
        """Honest identification of the harvest: who, where to read about it, whom to write to."""
        return f"{self.id}-participatory-science-map/1.0 (+{self.meta['site_url']}; {self.meta['contact_email']})"


# ------------------------------------------------------------------------------------------- schema check

def _check(value, spec, where: str, errors: list[str]) -> None:
    if isinstance(spec, dict):
        if not isinstance(value, dict):
            errors.append(f"{where}: a table is expected")
            return
        for k in value:
            if k not in spec:
                errors.append(f"{where}: unknown key « {k} » (known: {', '.join(spec)})")
        for k, (sub, required) in spec.items():
            if k in value:
                _check(value[k], sub, f"{where}.{k}" if where else k, errors)
            elif required:
                errors.append(f"{where + '.' if where else ''}{k}: missing")
    elif isinstance(spec, list):
        if not isinstance(value, list):
            errors.append(f"{where}: a list is expected")
            return
        for i, v in enumerate(value, 1):
            _check(v, spec[0], f"{where}[{i}]", errors)
    elif spec is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{where}: a number is expected")
    elif not isinstance(value, spec) or (spec is int and isinstance(value, bool)):
        errors.append(f"{where}: {spec.__name__} expected, {type(value).__name__} found")
    elif spec is str and not value.strip():
        errors.append(f"{where}: empty")


def _web(value: str) -> bool:
    try:
        org.split_url(value)
        return True
    except ValueError:
        return False


def _inside(folder: Path, name: str, where: str, errors: list[str]) -> Path | None:
    """A file of the instance folder: no path out of it, and it must exist."""
    p = (folder / name).resolve()
    if not p.is_relative_to(folder.resolve()):
        errors.append(f"{where}: « {name} » is outside the instance folder")
    elif not p.is_file():
        errors.append(f"{where}: file « {name} » not found in {folder}")
    else:
        return p
    return None


# ------------------------------------------------------------------------------------------- loading

def find(instance: str | None = None) -> Path:
    """Folder of an instance: an explicit path, or an id looked up in context/ (SCP_CONTEXT to move it)."""
    value = instance or os.environ.get("SCP_INSTANCE") or ""
    if not value and (REPO / ".instance").is_file():              # a server holds one institution
        value = (REPO / ".instance").read_text("utf-8").strip()
    if not value:
        raise ConfigError(["no instance chosen: set SCP_INSTANCE to an id of context/ or to a folder"])
    if "/" in value or value.startswith("."):
        folder = Path(value).expanduser()
    else:
        folder = Path(os.environ.get("SCP_CONTEXT") or REPO / "context") / value
    if not (folder / "instance.toml").is_file():
        raise ConfigError([f"{folder / 'instance.toml'}: not found"])
    return folder


# Sites added in the admin view (admin_server.py): kept in the data folder, which deployments never touch.
ADMIN_SITES = "sites.json"
ADMIN_FILE = "admin view"


def sites_path(folder: Path) -> Path:
    """data/<id>/sites.json of an instance (the data folder as instance.paths finds it; paths imports this module)."""
    value = os.environ.get("SCP_DATA", "").strip()
    return (Path(value).expanduser() if value else REPO / "data" / folder.resolve().name) / ADMIN_SITES


def admin_sites(folder: Path) -> list[dict]:
    import json
    try:
        d = json.loads(sites_path(folder).read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [x for x in (d.get("sites") or []) if isinstance(x, dict) and x.get("name") and x.get("url")]


def _add_sites(rows, details, orgs, errors, warnings, sites) -> list:
    """The sites of the admin view, after the lists, one by one. A site that would make an error or cover the same
    pages as an organisation already there is skipped with a warning: a later row of the lists never breaks the
    harvest."""
    base_e, base_w, accepted = set(errors), set(warnings), []
    for i, s in enumerate(sites, 1):
        row = org.ListRow(ADMIN_FILE, "sites", i, "", str(s["name"]).strip(), str(s["url"]).strip(),
                          str(s.get("comment") or ""), "")
        same = next((o for o in orgs if norm(o.name) == norm(row.name) or o.id == org.slug(row.name)), None)
        if same:
            warnings.append(f"site « {row.name} » of the admin view not used: the lists already have « {same.name} »")
            continue
        o2, e2, w2 = org.build(rows + accepted + [row], details)
        new = [x for x in e2 if x not in base_e] + [x for x in w2 if x not in base_w]
        if new:
            warnings.append(f"site « {row.name} » of the admin view not used: {new[0].split(': ', 1)[-1]}")
            continue
        accepted.append(row)
        orgs = o2
    return orgs


def load(instance: str | None = None, sites: list[dict] | None = None) -> Instance:
    """sites: the sites of the admin view to use instead of data/<id>/sites.json (to check one before saving it)."""
    folder = find(instance)
    file = folder / "instance.toml"
    try:
        data = tomllib.loads(file.read_text("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError([f"{file}: {exc}"]) from exc
    errors: list[str] = []
    _check(data, SCHEMA, "", errors)
    if errors:                                   # the rest relies on the shape being right
        raise ConfigError([f"instance.toml: {e}" for e in errors])
    warnings: list[str] = []
    _check_values(data, folder, errors)
    rows = []
    for i, li in enumerate(data["lists"], 1):
        path = _inside(folder, li["file"], f"lists[{i}].file", errors)
        if path:
            try:
                rows += org.read_list(path, li["columns"], li.get("sheet", ""))
            except (xlsx.XlsxError, org.ListError) as exc:
                errors.append(str(exc))
    orgs, e, w = org.build(rows, data.get("organisations", []))
    # rows that could not be read would make every [[organisations]] table look orphaned: report the cause only
    errors += e if rows or not errors else []
    warnings += w
    if not errors:
        orgs = _add_sites(rows, data.get("organisations", []), orgs, e, warnings,
                          admin_sites(folder) if sites is None else sites)
    if not orgs and not errors:
        errors.append("the lists contain no organisation")
    ids = {o.id for o in orgs}
    for kind, entries in data.get("channels", {}).items():
        for c in entries:
            if c.get("organisation") and c["organisation"] not in ids and orgs:
                errors.append(f"channels.{kind}: unknown organisation « {c['organisation']} » (known: {', '.join(sorted(ids))})")
    keywords = []
    k = data.get("keywords", {})
    if k.get("file"):
        path = _inside(folder, k["file"], "keywords.file", errors)
        if path:
            try:
                keywords = read_keywords(path)
            except (xlsx.XlsxError, org.ListError) as exc:
                errors.append(str(exc))
    if data.get("tags", {}).get("file"):
        _inside(folder, data["tags"]["file"], "tags.file", errors)
    if data.get("vocabulary", {}).get("file"):
        _inside(folder, data["vocabulary"]["file"], "vocabulary.file", errors)
    people = []
    p = data.get("people", {})
    if p.get("file"):
        path = _inside(folder, p["file"], "people.file", errors)
        if path:
            try:
                people = read_people(path, p.get("sheet", ""), orgs)
            except (xlsx.XlsxError, org.ListError) as exc:
                errors.append(str(exc))
    if errors:
        raise ConfigError(errors)
    return Instance(data["instance"]["id"], folder, data, orgs, keywords, warnings, people)


def _check_values(data: dict, folder: Path, errors: list[str]) -> None:
    m = data["instance"]
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", m["id"]):
        errors.append("instance.id: lower-case letters, digits and hyphens only")
    elif m["id"] != folder.resolve().name:
        errors.append(f"instance.id « {m['id']} » differs from the folder name « {folder.resolve().name} »")
    for key in ("languages", "content_languages"):
        bad = [x for x in m[key] if x not in LANGUAGES]
        if bad or not m[key] or len(set(m[key])) != len(m[key]):
            errors.append(f"instance.{key}: one or more of {', '.join(LANGUAGES)}, each once")
    if m["default_language"] not in m["languages"]:
        errors.append("instance.default_language: must be one of instance.languages")
    for lang in m["languages"]:
        if lang not in m["name"]:
            errors.append(f"instance.name.{lang}: missing (language offered by the site)")
    for key in ("site_url", "home_url"):
        if key in m and not _web(m[key]):
            errors.append(f"instance.{key}: web address expected")
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", m["contact_email"]):
        errors.append("instance.contact_email: ASCII e-mail address expected")
    if "logo" in m:
        _inside(folder, m["logo"], "instance.logo", errors)
    if "timezone" in m:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(m["timezone"])
        except Exception:                        # noqa: BLE001 — unknown name, bad path, missing database
            errors.append(f"instance.timezone: unknown time zone « {m['timezone']} »")
    if "country" in m and not re.fullmatch(r"[A-Z]{2}", m["country"]):
        errors.append("instance.country: two capital letters (ISO code)")
    for o in data.get("press", []):
        if not _web("https://" + o["host"]) or "/" in o["host"]:
            errors.append(f"press « {o['host']} »: host name expected")
        if set(o.get("languages", [])) - set(LANGUAGES):
            errors.append(f"press « {o['host']} »: languages are {', '.join(LANGUAGES)}")
    known = {x["id"] for x in catalogue()}
    for sid in data.get("sources", {}).get("disabled", []):
        if sid not in known:
            errors.append(f"sources.disabled: unknown source « {sid} » (known: {', '.join(sorted(known))})")
    units = [u["id"] for u in data.get("units", [])]
    for u in data.get("units", []):
        if units.count(u["id"]) > 1:
            errors.append(f"units: id « {u['id']} » is used twice")
        if u.get("kind") and u["kind"] not in ("faculty", "centre", "hospital"):
            errors.append(f"units « {u['id']} »: kind « {u['kind']} » (faculty, centre or hospital)")
        if u.get("help") and u["help"] not in ("mediation",):
            errors.append(f"units « {u['id']} »: help « {u['help']} » (known: mediation)")
        if u.get("academic_home") and u["academic_home"] not in units:
            errors.append(f"units « {u['id']} »: unknown academic_home « {u['academic_home']} »")
        for lang in m["languages"]:
            if lang not in u["label"]:
                errors.append(f"units « {u['id']} »: label.{lang} missing")
    rors: dict[str, str] = {}
    for o in data.get("organisations", []):
        if o.get("scope") and o["scope"] not in org.SCOPES:
            errors.append(f"[[organisations]] « {o['match']} »: scope is one of {', '.join(org.SCOPES)}")
        if o.get("ror"):
            if not re.fullmatch(r"0[a-hj-km-np-tv-z0-9]{6}[0-9]{2}", o["ror"]):
                errors.append(f"[[organisations]] « {o['match']} »: « {o['ror']} » is not a ROR identifier")
            elif o["ror"] in rors:
                errors.append(f"[[organisations]] « {o['match']} »: ROR {o['ror']} already used by « {rors[o['ror']]} »")
            rors.setdefault(o["ror"], o["match"])
        if o.get("unit") and o["unit"] not in units:
            errors.append(f"[[organisations]] « {o['match']} »: unknown unit « {o['unit']} »")
    for c in data.get("channels", {}).get("rss", []):
        if not _web(c["url"]):
            errors.append(f"channels.rss « {c['name']} »: web address expected")
    for c in data.get("channels", {}).get("youtube", []):
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", c["channel_id"]):
            errors.append(f"channels.youtube « {c['name']} »: channel_id is « UC » and 22 characters, not the @handle")
    c = data.get("crawl", {})
    for key, low, high in (("pages_per_site", 1, 20_000), ("minutes_per_run", 1, 720), ("delay_seconds", 0.5, 60),
                           ("outgoing_pages", 0, 2_000), ("max_depth", 1, 12)):
        if key in c and not low <= c[key] <= high:
            errors.append(f"crawl.{key}: between {low} and {high}")
    p = data.get("publication", {})
    for key, known in (("auto", ("strong", "medium")), ("types", CARD_TYPES)):
        for v in p.get(key, []):
            if v not in known:
                errors.append(f"publication.{key}: unknown value « {v} » (known: {', '.join(known)})")


def catalogue() -> list[dict]:
    """The shared source catalogue (defaults/sources.toml)."""
    return tomllib.loads((REPO / "defaults" / "sources.toml").read_text("utf-8"))["source"]


def crawl_rules() -> dict:
    """How the crawler reads pages (defaults/crawl.toml): words of the three languages, files and hosts it skips."""
    return tomllib.loads((REPO / "defaults" / "crawl.toml").read_text("utf-8"))


def default_keywords() -> list[tuple[str, str, str]]:
    """(list, language, term) rows of the shared vocabulary (defaults/keywords.tsv)."""
    out = []
    for n, line in enumerate((REPO / "defaults" / "keywords.tsv").read_text("utf-8").splitlines(), 1):
        if not line or line.startswith("#") or line == "list\tlanguage\tterm":
            continue
        row = tuple(line.split("\t"))
        if len(row) != 3 or row[0] not in VOCABULARY or row[1] not in LANGUAGES or not norm(row[2]):
            raise ConfigError([f"defaults/keywords.tsv, line {n}: « list<tab>language<tab>term » expected"])
        out.append(row)
    return out


def read_keywords(path: Path) -> list[Keyword]:
    """Sheet with the columns term, language, level (header in the first row)."""
    out, problems = [], []
    seen = set()
    for sheet in xlsx.read(path):
        if sheet.hidden or not sheet.rows:
            continue
        head = {norm(v): c for c, v in sheet.rows[0].cells.items()}
        if not {"term", "language", "level"} <= set(head):
            problems.append(f"{path.name}, sheet « {sheet.name} »: the first row must be « term | language | level »")
            continue
        for row in sheet.rows[1:]:
            term, lang, level = (row.cells.get(head[k], "").strip() for k in ("term", "language", "level"))
            if not term and not lang and not level:
                continue
            where = f"{path.name}, sheet « {sheet.name} », row {row.number}"
            lang, level = lang.lower(), level.lower()
            if not norm(term):
                problems.append(f"{where}: no term")
            elif lang not in LANGUAGES:
                problems.append(f"{where}: language « {lang} » (known: {', '.join(LANGUAGES)})")
            elif level not in LEVELS:
                problems.append(f"{where}: level « {level} » (known: {', '.join(LEVELS)})")
            elif (norm(term), lang) in seen:
                problems.append(f"{where}: « {term} » appears twice")
            else:
                seen.add((norm(term), lang))
                out.append(Keyword(term, lang, level))
    if problems:
        raise org.ListError("\n".join(problems))
    return out


# Columns of the researcher list: the first row names them, in one of these words (accents and case ignored).
PEOPLE_COLUMNS = {
    "name": ("name", "full name", "person", "researcher", "nom", "personne", "chercheur", "chercheuse", "name vorname",
             "vorname name", "forscherin", "forscher", "person name"),
    "orcid": ("orcid", "orcid id"),
    "openalex": ("openalex", "openalex id"),
    "organisation": ("organisation", "organization", "institution", "unit", "unite", "einheit", "affiliation"),
    "url": ("url", "profile", "profil", "web", "webseite", "page", "link", "lien"),
}


def read_people(path: Path, sheet: str, orgs: list) -> list[dict]:
    """Researcher list: one person per row; columns name (required), orcid, openalex, organisation (a name or id of
    the lists), url. → [{name, orcid, openalex, organisation, url, where}]."""
    out, problems, seen = [], [], {}
    by_name = {}
    for o in orgs:
        for n in [o.id, o.name] + list(o.names):
            by_name.setdefault(norm(n), o.id)
    for sh in xlsx.read(path):
        if sh.hidden or not sh.rows or (sheet and sh.name != sheet):
            continue
        head = {}
        for c, v in sh.rows[0].cells.items():
            for col, words in PEOPLE_COLUMNS.items():
                if norm(v) in words and col not in head:
                    head[col] = c
        if "name" not in head:
            problems.append(f"{path.name}, sheet « {sh.name} »: no name column in the first row "
                            f"(one of: {', '.join(PEOPLE_COLUMNS['name'][:4])}…)")
            continue
        for row in sh.rows[1:]:
            v = {k: (row.cells.get(c, "") or "").strip() for k, c in head.items()}
            if not any(v.values()):
                continue
            where = f"{path.name}, sheet « {sh.name} », row {row.number}"
            orcid = re.search(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", v.get("orcid", ""))
            org_id = by_name.get(norm(v.get("organisation", ""))) if v.get("organisation") else ""
            if not v.get("name") or len(v["name"].split()) < 2:
                problems.append(f"{where}: « {v.get('name', '')} » is not a first and last name")
            elif v.get("orcid") and not orcid:
                problems.append(f"{where}: ORCID « {v['orcid']} » is not of the form 0000-0000-0000-0000")
            elif v.get("organisation") and org_id is None:
                problems.append(f"{where}: organisation « {v['organisation']} » is not in the lists")
            elif v.get("url") and not _web(v["url"]):
                problems.append(f"{where}: url « {v['url']} » is not a web address")
            elif norm(v["name"]) in seen:
                problems.append(f"{where}: « {v['name']} » is already on {seen[norm(v['name'])]}")
            else:
                seen[norm(v["name"])] = where
                out.append({"name": v["name"], "orcid": orcid.group(0) if orcid else "",
                            "openalex": v.get("openalex", "").rsplit("/", 1)[-1], "organisation": org_id or "",
                            "url": v.get("url", ""), "where": where})
    if problems:
        raise org.ListError("\n".join(problems))
    return out
