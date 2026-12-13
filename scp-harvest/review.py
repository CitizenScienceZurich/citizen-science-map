#!/usr/bin/env python3
"""Review file: what the cron did not publish on its own, decided by the institution's team in Excel.

    python3 review.py export [--out file.xlsx]      # writes <data>/review/review-<date>.xlsx
    python3 review.py import file.xlsx [--dry]      # checks the decisions, then applies them
    python3 review.py apply <review id> [--dry]     # applies the decisions saved in the admin view (admin_server.py)

The daily integration publishes only what is judged `fort` AND tied to a listed organisation by a proof (connection.py).
Everything else is for people to decide: borderline candidates, strong candidates without a proof (projects found
outside the lists, registry entries that only mention an organisation, publications whose affiliation is not
attested), media items naming no organisation. The tool never decides these.

The workbook has three sheets:
  To decide                   one row per candidate; Decision = publish, borderline (published, marked as less
                              certain), reject (not shown again), or empty (stays in the queue, asked again later).
  Published automatically     what the cron published since the last review; Decision = keep or remove (a removal
                              is a traced correction, listed publicly among the removals, never a deletion).
  Read me                     how to fill it in, and the frozen copy of the candidates it was made from.

The import refuses the whole file if one decision is not one of the words above, or if a row cannot be found again
(a key edited by hand, a file of another institution). Nothing is written then. Otherwise it writes the decisions
as a judgments file and runs appliquer_jugements.py on it, which makes copies of every file it changes first.
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from instance.paths import DATA  # noqa: E402
from instance import runtime as rt, xlsx  # noqa: E402
import connection  # noqa: E402
import duplicates  # noqa: E402
import people  # noqa: E402
import structures  # noqa: E402
from appliquer_jugements import ids_medias, ndoi, nrm, nurl  # noqa: E402

CANDIDATES = "cs_allsources_candidats.json"
FOLDER = "review"
SHEET_DECIDE, SHEET_PUBLISHED, SHEET_README = "To decide", "Published automatically", "Read me"
DECIDE_HEADER = ["Decision", "Note", "Type", "Title", "Link", "Organisation", "Connection", "Verdict", "Why",
                 "Source", "Date", "Summary", "Key", "Other versions", "Possible duplicate of"]
PUBLISHED_HEADER = ["Decision", "Note", "Type", "Title", "Link", "Organisation", "Proof", "Published", "Key",
                    "Possible duplicate of"]
DECIDE_CHOICES = ["publish", "borderline", "reject"]
PUBLISHED_CHOICES = ["keep", "remove"]
# Words accepted at import, in the three languages of the frontend (accents and case ignored).
WORDS = {
    "publish": "GARDER", "publier": "GARDER", "veroffentlichen": "GARDER", "veroeffentlichen": "GARDER",
    "garder": "GARDER",
    "borderline": "LIMITE", "limite": "LIMITE", "grenzfall": "LIMITE",
    "reject": "ECARTER", "rejeter": "ECARTER", "ecarter": "ECARTER", "ablehnen": "ECARTER",
}
WORDS_PUBLISHED = {
    "keep": "GARDER", "garder": "GARDER", "behalten": "GARDER",
    "remove": "ECARTER", "retirer": "ECARTER", "ecarter": "ECARTER", "entfernen": "ECARTER",
}
KIND = {"project": "project", "trial": "clinical trial", "training": "training", "publication": "publication",
        "preprint": "preprint", "dataset": "dataset", "code": "software", "news": "media: news",
        "blog": "media: blog", "social": "media: social post", "video": "media: video", "event": "media: event",
        "podcast": "media: podcast", "person": "person",
        "structure": "structure"}
ORDER = {"project": 0, "data": 2, "corpus": 1, "media": 3, "autre": 4}
VERDICT = {"fort": "strong", "limite": "borderline", "sans_resume": "no summary"}


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").strip().lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _read(name: str, default):
    try:
        return json.loads((DATA / name).read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _org_name(org_id: str) -> str:
    o = next((o for o in rt.INST.organisations if o.id == org_id), None)
    return o.name if o else (org_id or "")


def _existing() -> tuple[duplicates.Index, set, set, duplicates.Similar]:
    """What is already in the sources (addresses and their other language versions, titles, DOIs): a candidate
    published since the harvest, or rejected before, is not asked. And the published titles, to flag look-alikes."""
    urls, titles, dois, similar = duplicates.Index(), set(), set(), duplicates.Similar()
    for name, key, title in (("cs_corpus_publications.json", "publications", "title"),
                             ("cs_media_evenements.json", "items", "title"),
                             ("cartographie_donnees.json", "entities", "name")):
        for x in (_read(name, {}) or {}).get(key) or []:
            if isinstance(x, dict):
                urls.add(x)
                if x.get(title):
                    titles.add(nrm(x[title]))
                    similar.add(x[title], f"published: « {x[title]} » {x.get('url') or ''}".strip(),
                                close=key == "entities")
                if x.get("doi"):
                    dois.add(ndoi(x["doi"]))
    for x in (_read("cs_allsources_ecartes.json", {}) or {}).get("items") or []:     # rejected at an earlier review
        if isinstance(x, dict) and x.get("url"):
            urls.add(x)
    return urls, titles, dois, similar


def _why_not(it: dict, bucket: str) -> str:
    """Why a candidate was not published automatically, in words for the reviewer."""
    found = connection.proof(it, bucket)
    if found:
        if connection.card_type(it, bucket) not in rt.INST.types:
            return f"proof: {found['proof']} — but this card type is not published automatically"
        return f"proof: {found['proof']}"
    crawl = it.get("crawl") or {}
    if crawl.get("outside_lists"):
        return f"no proof: page outside the lists, linked from a listed site ({crawl.get('found_via') or 'link'})"
    per = it.get("scp_perimetre") or {}
    if per.get("statut") and per.get("statut") != "atteste":
        detail = per.get("raison") or ", ".join(per.get("institutions") or []) or ""
        return f"no proof: affiliation {per['statut'].replace('_', ' ')}" + (f" ({detail})" if detail else "")
    named = rt.INST.matcher.in_text(f"{it.get('title') or ''} ; {it.get('snippet') or ''}")
    if named:
        return f"no proof: {named[0].name} is only named in the text"
    return "no proof: no listed organisation found"


def _organisation(it: dict, bucket: str) -> str:
    found = connection.proof(it, bucket)
    if found and found.get("organisation"):
        return _org_name(found["organisation"])
    ids = [i for i in it.get("institutions") or [] if i]
    return ", ".join(dict.fromkeys(_org_name(i) for i in ids))


def _key(it: dict, bucket: str) -> str:
    return f"{bucket}:{it.get('id') or nurl(it.get('url'))}"


def _published_rows() -> list[list[str]]:
    """Cards the cron published and nobody has reviewed yet (no `revu_le`), without the ones already removed."""
    removed = set(((_read("retours_scp_overrides.json", {}) or {}).get("exclusions") or {}).keys())
    rows = []
    for e in (_read("cartographie_donnees.json", {}) or {}).get("entities") or []:
        if (isinstance(e, dict) and str(e.get("source_run") or "").startswith("daily") and not e.get("revu_le")
                and e.get("id") not in removed):
            rows.append(["", "", {"formation": "training", "personne": "person", "unité": "structure", "réseau": "structure",
                                  "infrastructure": "structure", "dispositif": "structure"}.get(e.get("type"), "project"),
                         e.get("name"), e.get("url"),
                         e.get("affiliation") or _org_name(e.get("institution") or ""),
                         (e.get("connection") or {}).get("proof") or e.get("evidence") or "",
                         str(e.get("source_run") or "")[6:], e.get("id")])
    for p in (_read("cs_corpus_publications.json", {}) or {}).get("publications") or []:
        if (isinstance(p, dict) and "(quotidien-auto)" in str(p.get("source") or "") and not p.get("revu_le")
                and f"corp-{p.get('id')}" not in removed):
            rows.append(["", "", p.get("kind") or "publication", p.get("title"), p.get("url") or (
                f"https://doi.org/{ndoi(p.get('doi'))}" if p.get("doi") else ""), "", p.get("perimetre_preuve") or "",
                "", f"corp-{p.get('id')}"])
    mits = (_read("cs_media_evenements.json", {}) or {}).get("items") or []
    for m, mid in zip(mits, ids_medias(mits)):
        if (isinstance(m, dict) and mid and str(m.get("source_run") or "").startswith("daily") and not m.get("revu_le")
                and mid not in removed):
            lien = m.get("connection") or {}
            rows.append(["", "", KIND.get(m.get("etype") or "", "media"), m.get("title"), m.get("url"),
                         _org_name(lien.get("organisation") or ""), lien.get("proof") or "",
                         str(m.get("source_run") or "")[6:], mid])
    similar = duplicates.Similar()                  # two cards of the cron for one thing (a grant and its project page)
    for r in rows:
        r.append("\n".join(similar.match(r[3] or "", close=r[2] in ("project", "training"))))
        similar.add(r[3] or "", f"« {r[3]} » {r[4] or ''}".strip(), close=r[2] in ("project", "training"))
    return rows


def _person_decision(c: dict, tier: str, note: str, motif: str, today: str) -> dict:
    """A person of the review file → the « personnes » section of a judgments file (appliquer_jugements.py)."""
    org = next(iter(c.get("organisations") or []), "")
    res = c.get("resources") or []
    proof = f"Published at the review of {today}" + (
        f", tied to {_org_name(org)} on {len(res)} resource{'s' if len(res) != 1 else ''} of the map" if org else "")
    return {"tier": tier, "type": "personne", "name": c.get("name"), "person_key": c.get("key"),
            "url": c.get("url") or "",          # a profile from the researcher list; the build adds ORCID or OpenAlex
            "institution": org, "affiliation": c.get("affiliation") or (_org_name(org) if org else ""),
            "people": [c.get("name")],
            "evidence": proof, "connection": {"organisation": org, "proof": proof, "resources": res} if org else None,
            "orcid": c.get("orcid") or "", "oa_id": c.get("openalex") or "", "source": "people",
            "motif": motif, "motif_rejet": motif}


def _structure_decision(c: dict, tier: str, motif: str, today: str) -> dict:
    """A structure of the review file → the « projets » section of a judgments file (appliquer_jugements.py)."""
    if c.get("kind") == "listed":
        card = structures.listed_card(c, "", "", today)
    else:
        card = structures.partner_card(structures.Candidate(c["key"], c.get("name") or "", c.get("country") or "",
                                                            {r.get("id"): r for r in c.get("resources") or []}), "", "")
        card["evidence"] = card["connection"]["proof"] = f"Partner of a resource of the map, confirmed at the review of {today}"
    card.pop("id", None)
    card.pop("source_run", None)
    return {**card, "tier": tier, "structure_key": c["key"], "motif": motif, "motif_rejet": motif}


def _row(header: list[str], values: list) -> dict:
    return {h: ("" if v is None else str(v)) for h, v in zip(header, values)}


def snapshot() -> dict:
    """Freezes the queue (the harvest rewrites it every morning: decisions are matched against this copy) and returns
    the review: its id, the frozen files, the rows to decide and the cards published automatically, as dicts keyed by
    the column names of the workbook. The review is also kept as review/review-<id>.json for the admin view."""
    src = DATA / CANDIDATES
    if not src.exists():
        raise SystemExit(f"No candidates yet ({src} is missing): run a harvest first.")
    cand = json.loads(src.read_text("utf-8"))
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = DATA / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    frozen = f"{FOLDER}/candidats-{stamp}.json"
    shutil.copyfile(src, DATA / frozen)

    urls, titles, dois, similar = _existing()
    todo = []
    for bucket, items in (cand.get("candidats") or {}).items():
        for it in items:
            if not isinstance(it, dict) or not it.get("url"):
                continue
            if urls.find(it) or nrm(it.get("title")) in titles or (it.get("doi") and ndoi(it["doi"]) in dois):
                continue                         # published since the harvest, or rejected before
            todo.append((ORDER.get(bucket, 5), -(it.get("scp_score") or 0), bucket, it))
    todo.sort(key=lambda r: (r[0], r[1], str(r[3].get("title") or "")))
    # Certain duplicates (the page in another language, another version of a record) make one row: the first one,
    # strongest; the others are listed in « Other versions » and get the same decision at import.
    rows, merged = [], 0
    for group in duplicates.groups([it for _o, _s, _b, it in todo]):
        _o, _s, bucket, it = todo[group[0]]
        others = [todo[i][3].get("url") for i in group[1:]]
        merged += len(others)
        text = (it.get("abstract") or it.get("snippet") or "").strip()
        close = bucket == "project"
        maybe = similar.match(it.get("title") or "", close=close)
        rows.append(_row(DECIDE_HEADER, [
            "", "", KIND.get(it.get("type") or "", it.get("type") or bucket), it.get("title"), it.get("url"),
            _organisation(it, bucket), _why_not(it, bucket),
            VERDICT.get(it.get("scp_verdict") or "", it.get("scp_verdict") or ""), it.get("scp_motif") or "",
            it.get("source") or "", it.get("date") or (str(it["year"]) if it.get("year") else ""),
            text[:600], _key(it, bucket), "\n".join(others), "\n".join(maybe)]))
        similar.add(it.get("title") or "", f"« {it.get('title')} » {it.get('url')}", close=close)
    # People the integration did not publish (people.py): one resource only, or named on pages without confirmation.
    frozen_people = f"{FOLDER}/personnes-{stamp}.json"
    waiting = _read(people.CANDIDATES, {}) or {}
    (DATA / frozen_people).write_text(json.dumps(waiting, ensure_ascii=False, indent=1), "utf-8")
    n_people = 0
    for c in waiting.get("people") or []:
        if not isinstance(c, dict) or not c.get("key"):
            continue
        res = c.get("resources") or []
        link = c.get("url") or (f"https://orcid.org/{c['orcid']}" if c.get("orcid") else "") or next(
            (r.get("url") for r in res if r.get("url")), "")
        rows.append(_row(DECIDE_HEADER, [
            "", "", "person", c.get("name"), link, ", ".join(_org_name(o) for o in c.get("organisations") or []),
            f"no proof: {c.get('why') or ''}", "", "", "people", "",
            "\n".join(f"{people.HOW.get(r.get('how'), r.get('how'))} ({r.get('role') or ''}): « {r.get('title')} » "
                      f"{r.get('url') or ''}" for r in res)[:1500],
            f"people:{c['key']}", "", ""]))
        n_people += 1
    # Structures (structures.py): partners of one SNSF grant, organisations of the lists without a card.
    frozen_structures = f"{FOLDER}/structures-{stamp}.json"
    waiting_s = _read(structures.CANDIDATES, {}) or {}
    (DATA / frozen_structures).write_text(json.dumps(waiting_s, ensure_ascii=False, indent=1), "utf-8")
    n_structures = 0
    for c in waiting_s.get("structures") or []:
        if not isinstance(c, dict) or not c.get("key"):
            continue
        res = c.get("resources") or []
        summary = c.get("comment") or "\n".join(
            f"{structures.LABELS.get(r.get('how'), r.get('how'))} ({r.get('role') or 'partner'}): « {r.get('title')} » "
            f"{r.get('url') or ''}" for r in res)
        rows.append(_row(DECIDE_HEADER, [
            "", "", "structure", c.get("name"), c.get("url") or "",
            _org_name(c.get("organisation") or "") if c.get("kind") == "listed" else "outside the lists",
            f"{'list' if c.get('kind') == 'listed' else 'no proof'}: {c.get('why') or ''}", "", "",
            "lists" if c.get("kind") == "listed" else "partners", "", summary[:1500],
            f"structure:{c['key']}", "", ""]))
        n_structures += 1
    review = {"id": stamp, "made": datetime.datetime.now().isoformat(timespec="seconds"),
              "frozen": {"candidates": frozen, "people": frozen_people, "structures": frozen_structures},
              "decide": rows, "published": [_row(PUBLISHED_HEADER, r) for r in _published_rows()],
              "merged": merged, "people": n_people, "structures": n_structures}
    (folder / f"review-{stamp}.json").write_text(json.dumps(review, ensure_ascii=False, indent=1), "utf-8")
    return review


def load(review_id: str) -> dict | None:
    """A review made by snapshot(), by its id (None if unknown)."""
    if not review_id.replace("-", "").isdigit():
        return None
    return _read(f"{FOLDER}/review-{review_id}.json", None)


def latest() -> dict | None:
    """The most recent review made by snapshot() (None if there is none yet)."""
    found = sorted((DATA / FOLDER).glob("review-*.json"))
    return load(found[-1].stem[len("review-"):]) if found else None


def export(out: Path | None, review: dict | None = None) -> Path:
    review = review or snapshot()
    rows = [[r.get(h, "") for h in DECIDE_HEADER] for r in review["decide"]]
    published = [[r.get(h, "") for h in PUBLISHED_HEADER] for r in review["published"]]
    frozen = review["frozen"]
    name = rt.INST.meta.get("short_name") or rt.INST.id
    readme = [
        [f"Review file of {name}, made on {review['made'][:10]} from {len(rows)} candidates."],
        ["The map publishes on its own only what is judged strong AND tied to a listed organisation by a proof."],
        ["Everything here is for you to decide. Nothing is decided by the tool."],
        [""],
        [f"Sheet « {SHEET_DECIDE} »: in the Decision column write publish, borderline or reject."],
        ["  publish = shown on the map; borderline = shown, marked as less certain; reject = not shown, not asked again."],
        ["  Empty = undecided: the row stays in the queue and comes back in a later file."],
        ["  The Note column is optional: it is kept as the reason of the decision."],
        ["  « Other versions »: the same page in another language, or another version of the same record. The decision"],
        ["  applies to all of them; only the row's own link is shown on the map."],
        ["  « Possible duplicate of »: a published card or another row with a similar title. Check it before publishing;"],
        ["  successive grants of one project or a preprint and its article are not always duplicates. You decide."],
        [f"Sheet « {SHEET_PUBLISHED} »: what the map published on its own since the last review."],
        ["  keep = confirmed; remove = taken off the map, listed publicly among the removals with your note."],
        [""],
        ["Do not change the Key column or the sheet names. Rows can be sorted and filtered freely."],
        ["Send the file back to the map's operator, who runs: python3 review.py import <file>,"],
        ["or upload it in the admin view of the map (Review, « Upload a filled workbook »)."],
        [""],
        ["People (Type « person »): publish = a person card, linked to the resources listed in Summary."],
        ["  reject = never proposed again. The map publishes a person on its own when on the researcher list, or tied"],
        ["  to a listed organisation on two resources (SNSF record, publication affiliation, confirmed page)."],
        ["Structures (Type « structure »): a site of your lists (is it a unit doing participatory research?), or an"],
        ["  organisation named as partner of one grant. publish = a structure card; reject = never proposed again."],
        [""],
        [f"candidates: {frozen['candidates']}"],
        [f"people: {frozen['people']}"],
        [f"structures: {frozen['structures']}"],
    ]
    out = out or DATA / FOLDER / f"review-{review['id']}.xlsx"
    xlsx.write(out, [
        {"name": SHEET_DECIDE, "header": DECIDE_HEADER, "rows": rows,
         "widths": [12, 24, 14, 60, 40, 28, 50, 11, 40, 22, 11, 80, 20, 40, 50], "choices": {0: DECIDE_CHOICES}},
        {"name": SHEET_PUBLISHED, "header": PUBLISHED_HEADER, "rows": published,
         "widths": [12, 24, 14, 60, 40, 28, 50, 11, 16, 50], "choices": {0: PUBLISHED_CHOICES}},
        {"name": SHEET_README, "header": ["How to use this file"], "rows": readme, "widths": [120]},
    ])
    merged, n_people, n_structures = review["merged"], review["people"], review["structures"]
    flagged = sum(1 for r in rows if r[-1]) + sum(1 for r in published if r[-1])
    print(f"[review] {out}: {len(rows)} candidates to decide, {len(published)} cards published automatically to check"
          + (f" ({merged} other versions merged into their row, {flagged} rows flagged as possible duplicates)"
             if merged or flagged else "") + (f"; {n_people} of the candidates are people" if n_people else "")
          + (f"; {n_structures} are structures" if n_structures else ""))
    return out


def _table(sheet, header: list[str]) -> tuple[dict[str, int], list]:
    if not sheet.rows:
        raise SystemExit(f"REFUSED: sheet « {sheet.name} » is empty — nothing was written")
    first = sheet.rows[0]
    cols = {(v or "").strip(): k for k, v in first.cells.items()}
    missing = [h for h in ("Decision", "Note", "Key", "Title", "Link") if h in header and h not in cols]
    if missing:
        raise SystemExit(f"REFUSED: sheet « {sheet.name} » has no column {', '.join(missing)} — nothing was written")
    return cols, sheet.rows[1:]


class Refused(Exception):
    """The decisions cannot be applied as a whole; nothing was written."""


def _frozen_ok(name: str) -> bool:
    return bool(name) and name.startswith(f"{FOLDER}/") and ".." not in name and (DATA / name).exists()


def decide(frozen: dict, decided: list[dict], reviewed: list[dict], dry: bool, user: str = "",
           capture: bool = False, label: str = "") -> dict:
    """Applies review decisions, whatever they come from (the workbook, the admin view).

    frozen    the files the review was made from: {"candidates": …, "people": …, "structures": …} (snapshot());
    decided   rows to decide: {"where", "decision", "key", "note", "other_versions"}; an empty decision = undecided;
    reviewed  published cards: {"where", "decision", "link", "note"};
    user      who decided (admin view), kept in the reason of each decision; a row's own "user" wins.
    Refuses the whole set (Refused, nothing written) if one decision is not a known word or a row cannot be found.
    Otherwise writes review/decisions-<stamp>.json and runs appliquer_jugements.py on it. Returns its exit code, the
    counts and, with capture, what it printed."""
    if not _frozen_ok(frozen.get("candidates") or ""):
        raise Refused(f"the candidates this review was made from ({frozen.get('candidates') or 'not named'}) are not "
                      f"in {DATA / FOLDER} — was it made by another installation? Nothing was written")
    name = frozen["candidates"]
    cand = json.loads((DATA / name).read_text("utf-8"))
    by_key = {_key(it, b): (b, it) for b, items in (cand.get("candidats") or {}).items()
              for it in items if isinstance(it, dict)}
    if _frozen_ok(frozen.get("people") or ""):
        for c in (json.loads((DATA / frozen["people"]).read_text("utf-8")).get("people") or []):
            if isinstance(c, dict) and c.get("key"):
                by_key[f"people:{c['key']}"] = ("people", c)
    if _frozen_ok(frozen.get("structures") or ""):
        for c in (json.loads((DATA / frozen["structures"]).read_text("utf-8")).get("structures") or []):
            if isinstance(c, dict) and c.get("key"):
                by_key[f"structure:{c['key']}"] = ("structures", c)
    by_url = {}
    for b, it in by_key.values():
        by_url.setdefault(nurl(it.get("url")), (b, it))

    errors, judged = [], {"documents": [], "projets": [], "personnes": [], "revue_publie": []}
    undecided = 0
    today = datetime.date.today().strftime("%d.%m.%Y")
    by = f" (by {user})" if user else ""
    for r in decided:
        word = _plain(r.get("decision") or "")
        key = (r.get("key") or "").strip()
        if not word:
            undecided += bool(key)
            continue
        tier = WORDS.get(word)
        if not tier:
            errors.append(f"{r.get('where')}: « {r.get('decision')} » (expected {', '.join(DECIDE_CHOICES)})")
            continue
        if key not in by_key:
            errors.append(f"{r.get('where')}: key « {key} » is not in {name}")
            continue
        bucket, it = by_key[key]
        note = (r.get("note") or "").strip()
        motif = (note or f"review of {today}") + (f" (by {r['user']})" if r.get("user") else by)
        if bucket == "people":
            judged["personnes"].append(_person_decision(it, tier, note, motif, today))
            continue
        if bucket == "structures":
            judged["projets"].append(_structure_decision(it, tier, motif, today))
            continue
        versions = []
        for link in (r.get("other_versions") or "").split():
            if nurl(link) not in by_url:
                errors.append(f"{r.get('where')}: other version « {link} » is not in {name}")
            else:
                versions.append(by_url[nurl(link)])
        # the other versions are never cards of their own: rejected with the row, otherwise remembered as versions
        for vb, v in versions:
            why = motif if tier == "ECARTER" else f"other version of {it.get('url')}"
            if vb == "project":
                judged["projets"].append({"tier": "ECARTER", "name": v.get("title"), "url": v.get("url"),
                                          "motif": why, "motif_rejet": why})
            else:
                judged["documents"].append({"tier": "ECARTER", "url": v.get("url"), "titre": v.get("title"),
                                            "motif": why})
        if bucket == "project":
            found = connection.proof(it, bucket) or {}
            org = found.get("organisation") or next(iter(it.get("institutions") or []), "")
            text = (it.get("abstract") or it.get("snippet") or "").strip()
            judged["projets"].append({
                "tier": tier, "name": it.get("title"), "url": it.get("url"),
                "type": "formation" if it.get("type") == "training" else structures.work_type(
                    it.get("title") or "", it.get("url") or "") if it.get("type") == "structure" else "projet",
                "institution": org, "affiliation": _org_name(org) if org else "",
                "description": text[:600] + ("…" if len(text) > 600 else ""),
                "evidence": found.get("proof") or f"decided at the review of {today}" + (f": {note}" if note else ""),
                "connection": found or None, "source": it.get("source"), "date": it.get("date"),
                "persons": people.of_candidate(it), "people": people.names(people.of_candidate(it)),
                "partners": structures.partners_of(it),
                "year": it.get("year"), "motif": motif, "motif_rejet": motif,
                "alternates": [v.get("url") for _b, v in versions if v.get("url")]
                + list((it.get("crawl") or {}).get("alternates") or [])})
        else:
            judged["documents"].append({"tier": tier, "url": it.get("url"), "titre": it.get("title"), "motif": motif})

    for r in reviewed:
        word = _plain(r.get("decision") or "")
        if not word:
            continue
        tier = WORDS_PUBLISHED.get(word)
        link = (r.get("link") or "").strip()
        if not tier:
            errors.append(f"{r.get('where')}: « {r.get('decision')} » (expected {', '.join(PUBLISHED_CHOICES)})")
            continue
        if not link:
            errors.append(f"{r.get('where')}: no link")
            continue
        note = (r.get("note") or "").strip()
        judged["revue_publie"].append({"tier": tier, "url": link, "motif": (note or f"review of {today}")
                                       + (f" (by {r['user']})" if r.get("user") else by)})

    if errors:
        raise Refused(f"{len(errors)} row(s) cannot be read — nothing was written. Correct them and import again:\n"
                      + "\n".join(f"  {e}" for e in errors[:30])
                      + (f"\n  … and {len(errors) - 30} more" if len(errors) > 30 else ""))
    n = {k: len(v) for k, v in judged.items()}
    summary = (f"[review] {label}: {n['documents']} documents, {n['projets']} projects and trainings, "
               f"{n['personnes']} people decided, "
               f"{n['revue_publie']} published cards reviewed, {undecided} rows left undecided (they come back later)")
    if not capture:
        print(summary, flush=True)
    out = DATA / FOLDER / f"decisions-{datetime.datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(judged, ensure_ascii=False, indent=1), "utf-8")
    cmd = [sys.executable, str(HERE / "appliquer_jugements.py"), str(out), "--candidats", name] + (["--dry"] if dry else [])
    done = subprocess.run(cmd, cwd=HERE, capture_output=capture, text=True)
    return {"code": done.returncode, "counts": n, "undecided": undecided, "decisions": str(out.relative_to(DATA)),
            "summary": summary, "output": (done.stdout or "") + (done.stderr or "") if capture else ""}


def import_(path: Path, dry: bool) -> int:
    try:
        sheets = {s.name: s for s in xlsx.read(path)}
    except (OSError, xlsx.XlsxError) as exc:
        raise SystemExit(f"REFUSED: {path} cannot be read ({exc}) — nothing was written")
    if any(n not in sheets for n in (SHEET_DECIDE, SHEET_PUBLISHED, SHEET_README)):
        raise SystemExit(f"REFUSED: {path} is not a review file (sheets {SHEET_DECIDE}, {SHEET_PUBLISHED}, "
                         f"{SHEET_README} expected) — nothing was written")

    def named(prefix: str) -> str:
        return next((r.cells.get(0, "").split(":", 1)[1].strip() for r in sheets[SHEET_README].rows
                     if r.cells.get(0, "").startswith(f"{prefix}:")), "")
    frozen = {"candidates": named("candidates"), "people": named("people"), "structures": named("structures")}
    if not _frozen_ok(frozen["candidates"]):
        raise SystemExit(f"REFUSED: the candidates this file was made from ({frozen['candidates'] or 'not named'}) are "
                         f"not in {DATA / FOLDER} — was it made by another installation? Nothing was written")
    cols, rows = _table(sheets[SHEET_DECIDE], DECIDE_HEADER)
    decided = [{"where": f"{SHEET_DECIDE} row {r.number}", "decision": r.cells.get(cols["Decision"], ""),
                "key": r.cells.get(cols["Key"], ""), "note": r.cells.get(cols["Note"], ""),
                "other_versions": r.cells.get(cols["Other versions"], "") if "Other versions" in cols else ""}
               for r in rows]
    cols, rows = _table(sheets[SHEET_PUBLISHED], PUBLISHED_HEADER)
    reviewed = [{"where": f"{SHEET_PUBLISHED} row {r.number}", "decision": r.cells.get(cols["Decision"], ""),
                 "link": r.cells.get(cols["Link"], ""), "note": r.cells.get(cols["Note"], "")} for r in rows]
    try:
        return decide(frozen, decided, reviewed, dry, label=path.name)["code"]
    except Refused as exc:
        print(f"REFUSED: {exc}")
        return 1


# ---------------------------------------------------------------------------------------------- admin view (drafts)
# Decisions taken in the admin view are saved row by row in review/draft-<id>.json, then applied together.

def _draft_path(review_id: str) -> Path:
    return DATA / FOLDER / f"draft-{review_id}.json"


def draft(review_id: str) -> dict:
    """The decisions saved so far for a review: {"decide": {key: row}, "published": {link: row}, "applied": …}."""
    d = _read(f"{FOLDER}/draft-{review_id}.json", None) or {}
    return {"decide": d.get("decide") or {}, "published": d.get("published") or {}, "applied": d.get("applied") or ""}


def save_draft(review_id: str, d: dict) -> None:
    path = _draft_path(review_id)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)


def carry_over(old_id: str, new: dict) -> int:
    """A new review keeps the decisions of the previous one that were never applied, for the rows it still has."""
    old = draft(old_id)
    if old["applied"]:
        return 0
    keys = {r.get("Key") for r in new["decide"]}
    links = {r.get("Link") for r in new["published"]}
    d = {"decide": {k: v for k, v in old["decide"].items() if k in keys},
         "published": {k: v for k, v in old["published"].items() if k in links}, "applied": ""}
    if d["decide"] or d["published"]:
        save_draft(new["id"], d)
    return len(d["decide"]) + len(d["published"])


def apply_draft(review_id: str, dry: bool, capture: bool = False) -> dict:
    """Applies the decisions saved in the admin view for a review (decide()), and marks them applied."""
    review = load(review_id)
    if not review:
        raise Refused(f"review {review_id} is unknown")
    d = draft(review_id)
    if d["applied"]:
        raise Refused(f"the decisions of review {review_id} were already applied on {d['applied']}")
    decided = [{"where": f"row « {r.get('Title')} »", "key": r.get("Key"), "other_versions": r.get("Other versions"),
                **{k: d["decide"][r.get("Key")].get(k, "") for k in ("decision", "note", "user")}}
               for r in review["decide"] if r.get("Key") in d["decide"]]
    reviewed = [{"where": f"published card « {r.get('Title')} »", "link": r.get("Link"),
                 **{k: d["published"][r.get("Link")].get(k, "") for k in ("decision", "note", "user")}}
                for r in review["published"] if r.get("Link") in d["published"]]
    if not any(r["decision"] for r in decided + reviewed):
        raise Refused("no decision saved yet")
    done = decide(review["frozen"], decided, reviewed, dry, capture=capture, label=f"review {review_id}")
    if done["code"] == 0 and not dry:
        d["applied"] = datetime.datetime.now().isoformat(timespec="seconds")
        save_draft(review_id, d)
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="action", required=True)
    e = sub.add_parser("export", help="write the review file")
    e.add_argument("--out", type=Path)
    i = sub.add_parser("import", help="apply a filled-in review file")
    i.add_argument("file", type=Path)
    i.add_argument("--dry", action="store_true", help="check and show what would change, write nothing")
    p = sub.add_parser("apply", help="apply the decisions saved in the admin view for a review")
    p.add_argument("review_id")
    p.add_argument("--dry", action="store_true", help="check and show what would change, write nothing")
    a = ap.parse_args()
    if a.action == "export":
        export(a.out)
    elif a.action == "apply":
        try:
            sys.exit(apply_draft(a.review_id, a.dry)["code"])
        except Refused as exc:
            print(f"REFUSED: {exc}")
            sys.exit(1)
    else:
        sys.exit(import_(a.file, a.dry))


if __name__ == "__main__":
    main()
