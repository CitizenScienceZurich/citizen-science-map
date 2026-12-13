"""Régénère config/cordis_projects.json — projets-cadres UE du périmètre SCP (snapshot STABLE).

Même motif que build_snf_grants_scp.py : la lane `cordis` (harvest/cordis.py) est un pur
lecteur de snapshot ; sans config/cordis_projects.json elle renvoie [] → « [cordis] 0 items
en 0s » (audit 2026-07-02).

Adapté du gabarit Observatoire IA (tools/build_cordis.py) : le filtre thématique n'est plus
un filtre de lexique IA (retiré du dépôt) mais la règle SCP (≥1 terme FORT du glossaire, ou
≥2 termes MOYENS distincts) — obligatoire car « CORDIS (UE) » est dans QUERY_GUARANTEED.

Source : dumps complets CORDIS, un ZIP par programme-cadre (project.csv + organization.csv).
On ne retient que les projets ayant ≥1 participant parmi les organisations de l'institution — cf. common.detect_institutions sur les `name` d'organisation.

Usage : python3 tools/build_cordis_scp.py
"""
from __future__ import annotations

import csv
import tempfile
import shutil
import io
import json
import os
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import harvest.common as common  # noqa: E402

csv.field_size_limit(10 ** 7)

PROGRAMMES = {"Horizon Europe": "HORIZONprojects-csv", "H2020": "h2020projects-csv", "FP7": "fp7projects-csv",
              "FP6": "fp6projects-csv"}

from instance import runtime as rt  # noqa: E402
import scp_pertinence as pertinence  # noqa: E402  (critère v2)



def write_snapshot(path, data, label) -> bool:
    """Écriture atomique + garde-fou anti-régression : REFUSE un snapshot qui fondrait
    sous 70 % de l'existant (dump CORDIS partiel, programme en échec, schéma changé).
    Même règle que common.write_json_atomic côté Observatoire IA."""
    old = 0
    if path.exists():
        try:
            old = len(json.loads(path.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            old = 0
    if old and len(data) < 0.7 * old:
        print(f"→ ÉCRITURE REFUSÉE pour {label} : {len(data)} entrées contre {old} en place "
              f"(< 70 %). Snapshot conservé — source probablement dégradée, enquêter.")
        return False
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return True


# Sujets/topics Horizon explicitement consacrés à la science avec et pour la société
# (SwafS, Science with and for Society ; missions « citizen engagement »). Comme
# l'instrument Agora du FNS, c'est un critère STRUCTUREL : un projet déposé sur un
# topic SwafS est participatif par appel, quel que soit le vocabulaire de son résumé.
TOPICS_SCP = re.compile(r"(swafs|science[- ]with[- ]and[- ]for[- ]society|"
                        r"citizen[- ]engagement|citizen[- ]science)", re.I)


def scp_evidence(titre: str, texte: str, insts) -> tuple[str | None, str]:
    """Critère de pertinence v2 — jugé sur le titre + l'objectif complet du projet.

    L'ancien critère (≥1 terme fort du glossaire) faisait de CORDIS une source à très
    faible précision : le boilerplate des projets européens (« public engagement »,
    « co-creation », « open science ») déclenchait un terme fort sur des projets sans
    aucune dimension participative — c'est le motif « terme du glossaire INCIDENT »
    qui revient 188 fois dans cs_allsources_ecartes.json.
    """
    v = pertinence.juger(titre, texte, lane="cordis", institutions=insts)
    return {"fort": "strong", "limite": "medium2"}.get(v.verdict), v.motif


def _read_csv(zf: zipfile.ZipFile, name: str):
    """Trouve <name>.csv (parfois sous csv/) et le lit en DictReader (;)."""
    cand = [n for n in zf.namelist() if n.endswith(name + ".csv")]
    if not cand:
        return
    with zf.open(cand[0]) as fh:                    # au fil de la lecture, sans tout charger en mémoire
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig", newline=""), delimiter=";")


def process(prog: str, url: str):
    # archive téléchargée dans un fichier temporaire (disque) et non en mémoire : ZipFile a besoin d'un accès direct
    tmp = tempfile.TemporaryFile()
    with urllib.request.urlopen(url, timeout=900) as r:
        shutil.copyfileobj(r, tmp, 1 << 20)
    zf = zipfile.ZipFile(tmp)
    proj_insts, scope_pids = {}, set()
    for row in _read_csv(zf, "organization"):
        pid = row.get("projectID")
        det = common.detect_institutions(row.get("name") or "")
        if det:
            proj_insts.setdefault(pid, set()).update(det)
            scope_pids.add(pid)
    # participants outside the lists of the projects in scope: partner organisations (structures.py)
    partners: dict[str, list] = {}
    for row in _read_csv(zf, "organization"):
        pid = row.get("projectID")
        if pid in scope_pids and not common.detect_institutions(row.get("name") or ""):
            name = (row.get("name") or "").strip()
            if name and len(partners.setdefault(pid, [])) < 60:
                partners[pid].append({"name": name[:200], "role": (row.get("role") or "participant").strip().lower(),
                                      "how": "cordis", **({"country": row["country"].strip()}
                                                          if (row.get("country") or "").strip() else {})})
    out = []
    for row in _read_csv(zf, "project"):
        pid = row.get("id")
        if pid not in scope_pids:
            continue
        title = (row.get("title") or "").strip()
        obj = (row.get("objective") or "").strip()
        kw = row.get("keywords") or ""
        if not title:
            continue
        insts = sorted(proj_insts.get(pid, set()))
        topics = " ".join(filter(None, (row.get("topics"), row.get("masterCall"),
                                        row.get("subCall"), row.get("legalBasis"))))
        ev, motif = scp_evidence(title, " ".join(filter(None, (obj, kw))), insts)
        if not ev and TOPICS_SCP.search(topics):
            ev, motif = "medium2", f"topic UE dédié science-société : {topics[:80]}"
        if not ev:
            continue
        out.append({
            "type": "project", "source": "CORDIS (UE)", "source_type": "project",
            "title": title, "url": rt.endpoint("cordis", "page") + pid, "snippet": obj,
            "date": (row.get("startDate") or "")[:10],
            "doi": (row.get("grantDoi") or None),
            "institutions": insts,
            "acronym": row.get("acronym") or "", "programme": prog, "keywords": kw,
            "scp_gate": ev, "scp_motif": motif, "topics": topics[:200], "partners": partners.get(pid, []),
            "text_for_match": " ".join([title, obj, kw]),
        })
    print(f"  {prog}: {len(scope_pids)} projets du périmètre → {len(out)} retenus (glossaire)")
    return out


def main():
    entries = []
    for prog, name in PROGRAMMES.items():
        try:
            entries.extend(process(prog, rt.endpoint("cordis") % name))
        except Exception as exc:                        # noqa: BLE001 — un dump absent ne doit pas tout casser
            print(f"  {prog}: ECHEC ({exc.__class__.__name__}: {exc}) — programme sauté")
    seen, dedup = set(), []
    for e in entries:
        if e["url"] in seen:
            continue
        seen.add(e["url"])
        dedup.append(e)
    dedup.sort(key=lambda e: e["date"], reverse=True)
    p = common.DATA / "snapshots" / "cordis_projects.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if write_snapshot(p, dedup, "cordis_projects.json"):
        print(f"→ {p} : {len(dedup)} projets UE retenus")


if __name__ == "__main__":
    main()
