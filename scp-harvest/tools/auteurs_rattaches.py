#!/usr/bin/env python3
"""Adds to published publications the authors tied to a listed organisation (people.py), read in OpenAlex by DOI.

The daily integration stores them on every new publication (`authorships`). Publications published before that have
none, so their authors could not become person cards. This tool reads them once: OpenAlex by DOI, in batches of 40
(about one request per 40 publications). A publication OpenAlex does not know keeps no `authorships` and is asked
again on the next run; one it knows gets the list, possibly empty, and is not asked again.

    python3 tools/auteurs_rattaches.py           # writes cs_corpus_publications.json (copy in backups/ first)
    python3 tools/auteurs_rattaches.py --dry     # says what it would add, writes nothing
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402
from harvest import common  # noqa: E402
import scp_perimetre as perimetre  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    path = DATA / "cs_corpus_publications.json"
    corpus = json.loads(path.read_text("utf-8"))
    pubs = [p for p in corpus.get("publications") or [] if isinstance(p, dict)]
    todo = {}
    for p in pubs:
        d = perimetre.norm_doi(p.get("doi"))
        if d and "authorships" not in p:
            todo.setdefault(d, []).append(p)
    print(f"[authors] {len(pubs)} publications, {len(todo)} DOI without authors read yet")
    if not todo:
        return 0
    res = perimetre.verifier_openalex(list(todo), common.http_get_json, common.CONTACT)
    known = added = people = 0
    for d, ps in todo.items():
        r = res.get(d) or {}
        if r.get("statut") == "inconnu" and "auteurs_lies" not in r:
            continue                                   # not in OpenAlex, or no answer: asked again next time
        known += 1
        tied = r.get("auteurs_lies") or []
        for p in ps:
            p["authorships"] = tied
        if tied:
            added += 1
            people += len(tied)
    print(f"[authors] OpenAlex knows {known} of {len(todo)}; {added} publications have {people} authors tied to a "
          f"listed organisation")
    if a.dry:
        return 0
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    (DATA / "backups").mkdir(exist_ok=True)
    shutil.copyfile(path, DATA / "backups" / f"cs_corpus_publications.avant-auteurs-{stamp}.json")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(corpus, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)
    print(f"[authors] {path} written (copy: backups/cs_corpus_publications.avant-auteurs-{stamp}.json)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
