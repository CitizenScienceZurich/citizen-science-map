#!/usr/bin/env python3
"""Reference texts the build publishes in French, by translation key (v11, interface in French, German and English).

The interface shows them as published in French and by their key in the other languages (scp/i18n/de.json, en.json).
scp/i18n/build-fr.json is the French they were translated from: tests/test_i18n.py fails when the build's text changes
and that file was not updated, so that a changed rule or definition is not left with an outdated translation.

    python3 tools/textes_build.py            # differences between the build and scp/i18n/build-fr.json
    python3 tools/textes_build.py --write    # after updating de.json and en.json: record the new French
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
SNAPSHOT = HERE.parent / "scp" / "i18n" / "build-fr.json"


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s).lower())
    return re.sub(r"[^a-z0-9]+", "-", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip("-")


def texts() -> dict[str, str]:
    import build_cartographie as B
    out = {}
    for t in B.META_TYPES:
        for f in ("label", "plural", "description"):
            out[f"type.{t['key']}.{f}"] = t[f]
    for _t, entries in B.SOUS_TYPES.items():
        for v, d in entries:
            out[f"subtype.{slug(v)}"] = v
            out[f"subtype.{slug(v)}.def"] = d
    for k in ("usage", "haute", "moyenne", "faible"):
        out[f"fiab.{k}"] = B.META_FIABILITE[k]
    ids = {"en cours": "ongoing", "à venir": "upcoming", "terminé": "ended", None: "nd"}
    for s in B.META_STATUTS:
        out[f"statut.{ids.get(s['valeur'], s['valeur'])}.desc"] = s["description"]
    for k, v in B.EXCL_LIBELLES.items():
        out[f"excl.{k}"] = v
    for k, label, _terms in B.THEMES:
        out[f"theme.{k}.label"] = label
    for k, d in B.THEME_DESC.items():
        out[f"theme.{k}.description"] = d
    # the rules as templates: {inst}, {fbm}, {home}, {home_names}, {hospitals}, {examples} are filled by the interface
    # from meta.instance (the same in every language), so that the texts are those of any institution
    out["rule.poles"], out["rule.poles_fbm"], out["rule.themes"] = (B.POLE_REGLE_MODELE, B.POLE_REGLE_FBM_MODELE,
                                                                    B.THEME_REGLE_MODELE)
    inst = B.INST
    return {k: re.sub(rf"(?<![\w-]){re.escape(inst)}(?![\w-])", "{inst}", v) if isinstance(v, str) else v
            for k, v in out.items()}


def main() -> int:
    now = texts()
    if "--write" in sys.argv:
        SNAPSHOT.write_text(json.dumps(now, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")
        print(f"{SNAPSHOT}: {len(now)} texts")
        return 0
    old = json.loads(SNAPSHOT.read_text("utf-8")) if SNAPSHOT.exists() else {}
    changed = sorted(k for k in now.keys() | old.keys() if now.get(k) != old.get(k))
    for k in changed:
        print(f"{k}\n  was: {old.get(k)!r}\n  now: {now.get(k)!r}")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
