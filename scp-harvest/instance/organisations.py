"""Organisations of an institution: the rows of the partners' Excel lists, completed by instance.toml.

The Excel file stays the only place where an organisation or a site is added: an [[organisations]] table of
instance.toml completes a row (official names, identifiers, scope) and must match one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import xlsx
from .text import norm, variants

SCOPES = ("domain", "host", "path")
_ACRONYM = re.compile(r"\(([^()]{2,15})\)\s*$")


class ListError(ValueError):
    """A list does not have the announced columns, or a row cannot be used."""


@dataclass
class ListRow:
    """One organisation as the partner wrote it."""
    file: str
    sheet: str
    number: int
    group: str            # header of the block the row stands in
    name: str
    url: str
    comment: str = ""
    status: str = ""

    @property
    def where(self) -> str:
        return f"{self.file}, sheet « {self.sheet} », row {self.number}"


@dataclass
class Organisation:
    id: str
    name: str                                            # as written in the list
    url: str
    scope: str
    host: str                                            # without « www. »
    path: str
    priority: int                                        # 0 = first of the first list
    row: ListRow
    names: list[str] = field(default_factory=list)       # full names: enough to recognise an affiliation
    ambiguous: list[str] = field(default_factory=list)   # acronyms: count only next to a context term
    ror: str = ""
    unit: str = ""
    priority_hosts: list[str] = field(default_factory=list)
    crawl: bool = True
    configured: bool = False

    def covers(self, host: str, path: str) -> bool:
        if self.scope == "domain":
            return host == self.host or host.endswith("." + self.host)
        if host != self.host:
            return False
        if self.scope == "host":
            return True
        base = self.path.rstrip("/")
        stem = re.sub(r"\.x?html?$", "", base)           # « /agrovet.html » also covers « /agrovet/… »
        return path.rstrip("/") == base or path.rstrip("/") == stem or path.startswith(stem + "/")

    @property
    def precision(self) -> tuple[int, int]:
        """The most precise organisation wins: path, then host, then the longest domain."""
        return SCOPES.index(self.scope), len(self.path) if self.scope == "path" else len(self.host)


def split_url(url: str) -> tuple[str, str, str]:
    """(scheme, host without « www. » and in ASCII, path) of an http(s) address; ValueError otherwise."""
    p = urlsplit(url.strip())
    if p.scheme.lower() not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError(f"not a web address: {url!r}")
    host = p.hostname.rstrip(".").lower()
    if not host.isascii():
        host = host.encode("idna").decode("ascii")
    if "." not in host or host.rsplit(".", 1)[-1].isdigit() or ":" in host:
        raise ValueError(f"not a public host name: {url!r}")
    return p.scheme.lower(), host.removeprefix("www."), unquote(p.path) or "/"


def clean_url(url: str) -> str:
    """A cell without a scheme (« www.example.org ») is a web address too."""
    url = url.strip()
    return url if re.match(r"[a-z][a-z0-9+.-]*:", url, re.I) else "https://" + url


def default_scope(host: str) -> str:
    """« example.ch » covers its subdomains; « institute.example.ch » covers only itself."""
    return "domain" if host.count(".") == 1 else "host"


# ------------------------------------------------------------------------------------------- reading a list

def read_list(path: Path, columns: dict[str, list[str]], sheet: str = "") -> list[ListRow]:
    """Rows of a partner's list. A header row may come back further down (a new block): the header of its name column
    becomes the group of the rows below it."""
    wanted = {role: {norm(x) for x in labels} for role, labels in columns.items()}
    sheets = [s for s in xlsx.read(path) if not sheet or s.name == sheet]
    if not sheets:
        raise ListError(f"{path.name}: sheet « {sheet} » not found" if sheet else f"{path.name}: no sheet")
    out, found_header = [], False
    for s in sheets:
        if s.hidden and not sheet:
            continue
        at: dict[str, int] = {}
        group = ""
        for row in s.rows:
            header = {role: next((c for c, v in row.cells.items() if norm(v) in labels), None)
                      for role, labels in wanted.items()}
            if header["name"] is not None and header["url"] is not None:
                at = {role: c for role, c in header.items() if c is not None}
                group, found_header = row.cells[at["name"]], True
                continue
            if not at or row.hidden:
                continue
            get = lambda role: row.cells.get(at[role], "") if role in at else ""      # noqa: E731
            name, url = get("name"), get("url")
            # the text shown and the link behind it can differ: an address that is visible is the one people read
            if not _looks_like_url(url):
                url = row.links.get(at["url"], "") or url
            if not name and not url:
                continue
            out.append(ListRow(path.name, s.name, row.number, group, name, url, get("comment"), get("status")))
    if not found_header:
        raise ListError(f"{path.name}: no header row with a name column ({', '.join(columns['name'])}) and a web "
                        f"address column ({', '.join(columns['url'])})")
    return out


def _looks_like_url(v: str) -> bool:
    try:
        split_url(clean_url(v))
        return " " not in v.strip()
    except ValueError:
        return False


def slug(name: str) -> str:
    return "-".join(norm(_ACRONYM.sub("", name)).split())[:60] or "organisation"


def build(rows: list[ListRow], details: list[dict]) -> tuple[list[Organisation], list[str], list[str]]:
    """(organisations in list order, errors, warnings)."""
    errors, warnings, out = [], [], []
    by_name: dict[str, dict] = {}
    for d in details:
        key = norm(d["match"])
        if key in by_name:
            errors.append(f"[[organisations]] « {d['match']} » is described twice")
        by_name[key] = d
    used, ids, places = set(), {}, {}
    for row in rows:
        if not row.name:
            errors.append(f"{row.where}: web address without a name")
            continue
        try:
            _scheme, host, path = split_url(clean_url(row.url))
        except ValueError as exc:
            errors.append(f"{row.where} ({row.name}): {exc}")
            continue
        d = by_name.get(norm(row.name), {})
        if d:
            used.add(norm(row.name))
        scope = d.get("scope") or default_scope(host)
        if scope == "path" and path.strip("/") == "":
            errors.append(f"{row.where} ({row.name}): scope « path » needs an address with a path")
        m = _ACRONYM.search(row.name)
        bare = _ACRONYM.sub("", row.name).strip()
        acronym = [m.group(1).strip()] if m and " " not in m.group(1).strip() else []
        org = Organisation(
            id=d.get("id") or slug(row.name), name=row.name, url=clean_url(row.url), scope=scope, host=host, path=path,
            priority=len(out), row=row, names=list(d["names"]) if "names" in d else [bare],
            ambiguous=list(d["ambiguous"]) if "ambiguous" in d else acronym,
            ror=d.get("ror", ""), unit=d.get("unit", ""), crawl=d.get("crawl", True), configured=bool(d),
            priority_hosts=[h.lower().removeprefix("www.") for h in d.get("priority_hosts", [])])
        for h in org.priority_hosts:
            if not org.covers(h, "/"):
                errors.append(f"[[organisations]] « {row.name} »: priority host {h} is outside its scope")
        if org.id in ids:
            errors.append(f"{row.where}: « {row.name} » gets the same id as « {ids[org.id]} » ({org.id}); set id in instance.toml")
        ids.setdefault(org.id, row.name)
        place = (org.scope, org.host, org.path if org.scope == "path" else "")
        if place in places:
            warnings.append(f"{row.where}: « {row.name} » covers the same pages as « {places[place]} »; the first one wins")
        places.setdefault(place, row.name)
        out.append(org)
    for key, d in by_name.items():
        if key not in used:
            errors.append(f"[[organisations]] « {d['match']} » matches no row of the lists (the lists decide; check the spelling)")
    return out, errors, warnings


# ------------------------------------------------------------------------------------------- recognising

class Matcher:
    """Finds the organisations named in an affiliation, or that own a web page."""

    def __init__(self, organisations: list[Organisation], excluded: list[str], context: list[str]):
        self.organisations = organisations
        self._ror = {o.ror: o for o in organisations if o.ror}
        self._names: dict[str, tuple[Organisation | None, bool]] = {}     # name → (organisation, ambiguous?)
        for n in excluded:                                                # excluded names win over everything
            for v in variants(n):
                self._names[v] = (None, False)
        for o in organisations:
            for n in o.names:
                for v in variants(n):
                    self._names.setdefault(v, (o, False))
        for o in organisations:
            for n in o.ambiguous:
                for v in variants(n):
                    self._names.setdefault(v, (o, True))
        # longest first: at one position, « x university of applied sciences » is read before « x university »
        keys = sorted(self._names, key=lambda k: (-len(k), k))
        self._rx = re.compile(r"(?<![0-9a-z])(?:" + "|".join(map(re.escape, keys)) + r")(?![0-9a-z])") if keys else None
        self._context = {v for c in context for v in variants(c)}

    def in_text(self, text: str) -> list[Organisation]:
        """Organisations named in a text, in order. An acronym counts only if what remains of the text, once every
        recognised or excluded name is removed, contains a context term, or if a full name is also present."""
        # list separators keep two affiliations apart, so that a name is never read across them
        t = " | ".join(norm(p) for p in re.split(r"[;|\n]", text or ""))
        if not self._rx:
            return []
        hits = [(m.group(0), *self._names[m.group(0)]) for m in self._rx.finditer(t)]
        rest = f" {' '.join(self._rx.sub(' ', t).replace('|', ' ').split())} "
        sure = any(o and not amb for _n, o, amb in hits) or any(f" {c} " in rest for c in self._context)
        out = []
        for _name, org, amb in hits:
            if org and org not in out and (not amb or sure):
                out.append(org)
        return out

    def near(self, text: str) -> bool:
        """An organisation is named, or the place is: once every excluded name is removed, a context term remains."""
        if self.in_text(text):
            return True
        t = norm(text)
        rest = f" {' '.join((self._rx.sub(' ', t) if self._rx else t).split())} "
        return any(f" {c} " in rest for c in self._context)

    def by_ror(self, ror: str) -> Organisation | None:
        return self._ror.get(str(ror or "").rstrip("/").rsplit("/", 1)[-1].lower())

    def by_url(self, url: str) -> Organisation | None:
        try:
            _s, host, path = split_url(url)
        except ValueError:
            return None
        found = [o for o in self.organisations if o.covers(host, path)]
        return max(found, key=lambda o: (o.precision, -o.priority)) if found else None
