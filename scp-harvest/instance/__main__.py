"""Checks an institution's configuration.

    python3 -m instance check [ID|FOLDER] [--online]     validates everything; --online also opens each listed site
    python3 -m instance suggest-ror [ID|FOLDER]          proposes ROR identifiers (a person decides; writes nothing)
    python3 -m instance init [ID|FOLDER]                 creates the data folder and its missing files; overwrites nothing
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

from . import config


def get(url: str, agent: str, timeout: int = 20) -> tuple[int, str, bytes]:
    """(HTTP code, final address, first bytes); code 0 and the reason when there is no answer."""
    req = urllib.request.Request(url, headers={"User-Agent": agent})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.geturl(), r.read(2_000_000)
    except urllib.error.HTTPError as exc:
        return exc.code, url, b""
    except Exception as exc:                          # noqa: BLE001 — DNS, TLS, timeout: reported, never fatal
        return 0, f"{exc.__class__.__name__}: {exc}"[:120], b""


def check(inst: config.Instance, online: bool) -> int:
    m = inst.meta
    print(f"Instance « {inst.id} » — {m['name'].get(m['default_language'])} — {m['site_url']}")
    print(f"  interface: {', '.join(m['languages'])} (default {m['default_language']}); "
          f"searches in: {', '.join(m['content_languages'])}; harvest identifies itself as {inst.user_agent}")
    print(f"  {len(inst.organisations)} organisations, {len(inst.data.get('units', []))} units, "
          f"{len(inst.keywords)} own keywords, card types: {', '.join(inst.types)}")
    print(f"  researcher list: " + (f"{len(inst.people)} people ({inst.data['people']['file']})" if inst.data.get("people", {}).get("file")
                                    else "none (people come from records and pages only)"))
    group, down = None, 0
    for o in inst.organisations:
        if o.row.group != group:
            group = o.row.group
            print(f"\n  [{group}]")
        reach = {"domain": f"{o.host} and subdomains", "host": f"{o.host} only", "path": f"{o.host}{o.path} only"}[o.scope]
        print(f"  {o.priority + 1:>3}. {o.name}  →  {reach}" + ("" if o.crawl else "  (not crawled)"))
        notes = [f"list says: {o.row.status}"] if o.row.status else []
        notes.append(f"ROR {o.ror}" if o.ror else "no ROR")
        notes.append("names: " + " / ".join(o.names) + (f" (acronym: {', '.join(o.ambiguous)})" if o.ambiguous else ""))
        if online and o.crawl:
            code, final, _ = get(o.url, inst.user_agent)
            moved = ""
            if code and not (inst.matcher.by_url(final) or o) is o:
                moved = f", now belongs to another organisation: {final}"
            elif code and inst.matcher.by_url(final) is None:
                moved = f", redirects outside its scope: {final}"
            notes.append(f"site answers {code}{moved}" if code else f"NO ANSWER ({final})")
            down += code == 0 or code >= 400 or bool(moved)
        print("       " + "; ".join(notes))
    for c in inst.warnings:
        print(f"  warning: {c}")
    statuses = Counter(o.row.status for o in inst.organisations if o.row.status)
    if statuses:
        print("\n  permission column: " + ", ".join(f"{k}: {v}" for k, v in statuses.most_common()) + " (reported only)")
    missing = [o.name for o in inst.organisations if not o.ror]
    if missing:
        print(f"  {len(missing)} without ROR (recognised by name only): {', '.join(missing)}")
    if down:
        print(f"  {down} site(s) to look at")
    # vocabulary of the field (defaults/*.toml) and the institution's own additions ([vocabulary] file)
    import vocab
    try:
        problems = vocab.check(inst)
    except Exception as exc:                          # noqa: BLE001 — unreadable TOML: reported, never a crash
        problems = [f"vocabulary: {exc}"]
    own = inst.data.get("vocabulary", {}).get("file")
    print(f"  vocabulary: defaults/ ({', '.join(vocab.FILES)})" + (f" + {own}" if own else ""))
    if problems:
        print(f"\n{len(problems)} vocabulary problem(s):")
        for p_ in problems:
            print(f"  - {p_}")
        return 1
    print("\nConfiguration valid.")
    return 0


def suggest_ror(inst: config.Instance) -> int:
    base = tomllib.loads((config.REPO / "defaults" / "services.toml").read_text("utf-8"))["ror"]["search"]
    for o in inst.organisations:
        if o.ror:
            continue
        print(f"{o.name}  ({o.host})")
        code, why, body = get(base + "?" + urllib.parse.urlencode({"query": o.names[0] if o.names else o.name}), inst.user_agent)
        try:
            items = json.loads(body).get("items", [])[:3] if code == 200 else None
        except ValueError:
            items = None
        if items is None:
            print(f"    no usable answer ({code or why})")
            continue
        for it in items:
            names = [n["value"] for n in it.get("names", []) if "ror_display" in n.get("types", [])]
            sites = [x["value"] for x in it.get("links", []) if x.get("type") == "website"]
            places = [x.get("geonames_details", {}).get("name", "") for x in it.get("locations", [])]
            same = any(inst.matcher.by_url(s) is o for s in sites)
            print(f"    {'same site →' if same else '           '} {it.get('id', '').rsplit('/', 1)[-1]}  "
                  f"{'/'.join(names)}, {'/'.join(places)}  {' '.join(sites)}")
        if not items:
            print("    nothing found")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="instance", description="Checks an institution's configuration.")
    ap.add_argument("command", choices=("check", "suggest-ror", "init"))
    ap.add_argument("instance", nargs="?", help="id in context/, or folder (default: SCP_INSTANCE)")
    ap.add_argument("--online", action="store_true", help="also open each listed site")
    a = ap.parse_args(argv)
    try:
        inst = config.load(a.instance)
    except config.ConfigError as exc:
        print(f"{len(exc.errors)} problem(s):", file=sys.stderr)
        for e in exc.errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    if a.command == "init":
        os.environ["SCP_INSTANCE"] = str(inst.folder)
        try:
            from . import paths
        except config.ConfigError as exc:
            print(exc, file=sys.stderr)
            return 1
        created = paths.init()
        print(f"{paths.DATA}: " + (f"created {', '.join(created)}" if created else "complete, nothing to create"))
        return 0
    return check(inst, a.online) if a.command == "check" else suggest_ror(inst)


if __name__ == "__main__":
    sys.exit(main())
