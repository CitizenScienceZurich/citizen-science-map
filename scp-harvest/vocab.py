"""Field vocabulary of the tool, out of the code: defaults/<file>.toml, shared by every institution, completed or trimmed
by the institution's own context/<id>/vocabulary.toml (instance.toml [vocabulary] file).

A list is a TOML table whose keys are languages: `all` (terms of several languages, or none in particular), `fr`, `en`,
`de`. `terms(file, "status", "ended")` gives them in this order: all, fr, en, de, then the institution's additions, less
its removals. Depending on the list, an entry is a plain term (compared as the build compares terms) or a fragment of a
regular expression (the list's comment in the file says which); `alt()` joins fragments as alternatives.

    defaults/relevance.toml      is it participatory research? (scp_pertinence.py)
    defaults/themes.toml         themes of the cards (build)
    defaults/status.toml         ongoing, ended, pilot phase… (build)
    defaults/subtypes.toml       events, tools (build)
    defaults/media.toml          outlets, press titles, hosts (build)
    defaults/organisations.toml  how texts name organisations and partners (build)

Records (`[[core_patterns]]` in relevance.toml: a pattern and the reason shown to reviewers) are read with `records()`;
the institution's file may add records of the same name. Its lists take the keys `add` and `remove`:

    [status.ended]
    add = ["fertiggestellt"]
    remove = ["clos"]
"""
from __future__ import annotations

import re
import tomllib
from functools import lru_cache

from instance import config

LANGS = ("all", "fr", "en", "de")
FILES = ("relevance", "themes", "status", "subtypes", "media", "organisations")


class VocabularyError(ValueError):
    pass


@lru_cache(maxsize=None)
def _shared(file: str) -> dict:
    return tomllib.loads((config.REPO / "defaults" / f"{file}.toml").read_text("utf-8"))


def _read_own(inst) -> dict:
    f = (inst.data.get("vocabulary") or {}).get("file")
    if not f:
        return {}
    return tomllib.loads((inst.folder / f).read_text("utf-8"))


@lru_cache(maxsize=None)
def _own() -> dict:
    """The vocabulary file of the institution of this process (SCP_INSTANCE)."""
    from instance import runtime as rt
    return _read_own(rt.INST)


def _walk(d: dict, path: tuple) -> dict:
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
        if d is None:
            return {}
    return d if isinstance(d, dict) else {}


def table(file: str, *path: str) -> dict:
    """The raw table (for lists whose entries are not language lists: mappings, numbers)."""
    t = _walk(_shared(file), path)
    if not t and path:
        raise VocabularyError(f"defaults/{file}.toml: no table [{'.'.join(path)}]")
    return t


def terms(file: str, *path: str) -> list:
    """The entries of a list, every language, with the institution's additions and without its removals."""
    t = table(file, *path)
    out = [x for lang in LANGS for x in (t.get(lang) or [])]
    own = _walk(_own().get(file, {}), path)
    removed = set(own.get("remove") or [])
    out = [x for x in out if x not in removed] + [x for x in own.get("add") or [] if x not in out]
    return list(dict.fromkeys(out))


def records(file: str, name: str) -> list[dict]:
    """Records of a TOML array of tables ([[name]]: pattern, label…), then the institution's own records of that name."""
    shared = _shared(file).get(name)
    if not isinstance(shared, list):
        raise VocabularyError(f"defaults/{file}.toml: no records [[{name}]]")
    own = _own().get(file, {}).get(name) or []
    return [dict(r) for r in shared + (own if isinstance(own, list) else []) if isinstance(r, dict)]


def alt(file: str, *path: str) -> str:
    """Regular-expression fragments of a list joined as alternatives (without a group)."""
    return "|".join(terms(file, *path))


def check(inst=None) -> list[str]:
    """Problems of the shared files and of the institution's file: unknown language key, regular expression that does
    not compile, a table of the institution that the shared files do not have."""
    problems = []

    def visit(file, d, path, own=False):
        for k, v in d.items():
            if isinstance(v, dict):
                visit(file, v, path + (k,), own)
            elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                for r in v:
                    try:
                        re.compile(str(r.get("pattern") or ""))
                    except re.error as exc:
                        problems.append(f"{file}: [[{k}]] « {r.get('label')} » is not a valid expression ({exc})")
            elif isinstance(v, list):
                if own and k not in ("add", "remove"):
                    problems.append(f"{file}: [{'.'.join(path)}] key « {k} » (add or remove)")
                for x in v:
                    if isinstance(x, str):
                        try:
                            re.compile(x)
                        except re.error as exc:
                            problems.append(f"{file}: [{'.'.join(path)}] « {x} » is not a valid expression ({exc})")
                if own and not _walk(_shared(file), path):
                    problems.append(f"{file}: [{'.'.join(path)}] does not exist in defaults/{file}.toml")
    for f in FILES:
        visit(f, _shared(f), ())
    try:
        own = _read_own(inst) if inst is not None else _own()
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return problems + [f"vocabulary file: {exc}"]
    for f, d in own.items():
        if f not in FILES:
            problems.append(f"vocabulary: unknown file « {f} » (known: {', '.join(FILES)})")
        elif isinstance(d, dict):
            visit(f, d, (), own=True)
    return problems
