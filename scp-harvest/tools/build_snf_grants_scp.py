"""Régénère config/snf_grants.json — subsides FNS du périmètre SCP (snapshot STABLE).

Pourquoi ce fichier : la lane `snf` de harvest_allsources_cs.py est un pur LECTEUR de
snapshot (harvest/snf.py) ; sans config/snf_grants.json elle renvoie [] — c'est la cause
de « [snf] 0 items en 0s » depuis la mise en service du cron quotidien (audit 2026-07-02).

Adapté du gabarit Observatoire IA (tools/build_snf_grants.py) sur deux points :
  1. PÉRIMÈTRE — toute ResearchInstitution/Institute qui nomme une organisation de l'institution.
  2. FILTRE THÉMATIQUE — le gabarit IA utilisait un filtre de lexique IA (retiré du dépôt).
     Ici c'est le critère de pertinence v2 (scp_pertinence.juger), appliqué au titre +
     au résumé scientifique + AU RÉSUMÉ GRAND PUBLIC. Ce filtre est OBLIGATOIRE : sans
     lui, ce sont les ~6500 subsides du périmètre qui inonderaient les candidats.

     Révision 2026-08-08 (audit) — trois changements :
       * les « lay summaries » entrent dans le texte jugé : 3253 des 6474 subsides du
         périmètre n'ont AUCUN résumé scientifique, et c'est dans le résumé grand
         public que la participation du public est décrite ;
       * le jugement passe au critère v2 : l'ancien retenait 218 subsides dont 188 ont
         ensuite été écartés à la main comme « terme du glossaire INCIDENT » (indexation
         disciplinaire) — un taux de faux positifs de 86 % ;
       * l'instrument **Agora** du FNS (dialogue science-société) entre en entier, par
         un critère STRUCTUREL et non lexical : 38 subsides du périmètre, dont 26 que
         le filtre lexical ne voyait pas.

Les entrées produites arrivent dans le bucket `project` des candidats, donc JAMAIS
intégrées automatiquement : elles attendent une passe « lance ».

Usage : python3 tools/build_snf_grants_scp.py   (à relancer périodiquement, cf. cron hebdo)
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))                          # la VM a son propre harvest/
import harvest.common as common  # noqa: E402

csv.field_size_limit(10 ** 7)
from instance import runtime as rt  # noqa: E402

BASE = rt.endpoint("snf")
# Roles of the SNSF persons data that tie a person to a grant (people.py); employees are not listed as people.
PERSON_ROLES = {"ResponsibleApplicantGrantNumber": "applicant", "CoApplicantGrantNumber": "co-applicant",
                "ProjectPartnerGrantNumber": "partner", "PracticePartnerGrantNumber": "partner",
                "ContactPersonGrantNumber": "contact", "ApplicantAbroadGrantNumber": "applicant"}
# Roles whose organisation, when it is outside the lists, is a partner organisation of the grant (structures.py).
PARTNER_ROLES = {"ProjectPartnerGrantNumber": "project partner", "PracticePartnerGrantNumber": "practice partner"}
_ROLE_COLS = ["ResponsibleApplicantGrantNumber", "CoApplicantGrantNumber",
              "ProjectPartnerGrantNumber", "PracticePartnerGrantNumber",
              "EmployeeGrantNumber", "ContactPersonGrantNumber", "ApplicantAbroadGrantNumber"]

import scp_pertinence as pertinence  # noqa: E402  (critère v2)

# Instrument FNS entièrement dédié au dialogue science-société : tout subside Agora
# du périmètre entre dans le vivier, même si son résumé n'emploie aucun terme du
# glossaire — c'est un critère STRUCTUREL (l'instrument), pas lexical. Ils arrivent
# en `limite` : Agora finance aussi de la médiation descendante, qui n'est pas de la
# recherche participative ; la passe « lance » tranche. 38 subsides du périmètre au
# 2026-08-08, dont 26 que le filtre lexical seul ne voyait pas.
INSTRUMENTS_SCP = ("agora",)


def write_snapshot(path, data, label) -> bool:
    """Écriture atomique + garde-fou anti-régression : on REFUSE un snapshot qui
    fondrait sous 70 % de l'existant (export amputé, CSV tronqué, changement de
    schéma silencieux) — même règle que common.write_json_atomic côté Observatoire IA.
    L'ancien snapshot est conservé : une lane qui relit des données un peu vieilles
    vaut mieux qu'une lane vidée par une source dégradée."""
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


def scp_evidence(titre: str, texte: str, insts) -> tuple[str | None, str]:
    """Critère v2 : jugé sur le titre + le résumé (scientifique ET grand public)."""
    v = pertinence.juger(titre, texte, lane="snf", institutions=insts)
    return {"fort": "strong", "limite": "medium2"}.get(v.verdict), v.motif


def _stream(name):
    """Lignes du jeu de données, LUES AU FIL du téléchargement : le fichier entier ne tient pas en mémoire sur une
    petite machine (avant : octets + texte décodé + copie, tués par le noyau sur 512 Mo, 2026-11-27).
    newline="" : les résumés contiennent des sauts de ligne entre guillemets."""
    with urllib.request.urlopen(BASE % name, timeout=900) as r:
        yield from csv.DictReader(io.TextIOWrapper(r, encoding="utf-8-sig", newline=""), delimiter=";")


def _in_scope(*texts: str) -> list[str]:
    return common.detect_institutions(" ; ".join(texts))


def main():
    keep, n_scope, n_rows = {}, 0, 0
    for row in _stream("grants_with_abstracts"):
        n_rows += 1
        insts = _in_scope(row.get("ResearchInstitution") or "", row.get("Institute") or "")
        if not insts:
            continue
        n_scope += 1
        gid = str(row.get("GrantNumber") or "").strip()
        title = (row.get("TitleEnglish") or row.get("Title") or "").strip()
        if not gid or not title:
            continue
        abstract = (row.get("Abstract") or "").strip()
        kw = row.get("Keywords") or ""
        # RÉSUMÉS GRAND PUBLIC : 3253 des 6474 subsides du périmètre n'ont AUCUN
        # résumé scientifique, mais 2807 ont un « lay summary » — et c'est
        # précisément là que la dimension participative est décrite. Les ignorer
        # revenait à juger la moitié du corpus FNS sur son seul titre.
        lay = " ".join(filter(None, (
            row.get("LaySummaryLead_En"), row.get("LaySummary_En"),
            row.get("LaySummaryLead_Fr"), row.get("LaySummary_Fr"),
            row.get("LaySummaryLead_De"), row.get("LaySummary_De"))))
        instrument = (row.get("FundingInstrumentPublished") or "")
        agora = any(i in instrument.lower() for i in INSTRUMENTS_SCP)
        ev, motif = scp_evidence(f"{title} {row.get('Title') or ''}",
                                 " ".join(filter(None, (abstract, kw, lay))), insts)
        if agora and not ev:
            ev, motif = "medium2", f"instrument FNS {instrument.strip()} (dialogue science-société)"
        if not ev:
            continue
        keep[gid] = {
            "title": title, "keywords": kw, "snippet": (abstract or lay)[:6000],
            "authors": [row["ResponsibleApplicantName"]] if row.get("ResponsibleApplicantName") else [],
            "date": row.get("EffectiveGrantStartDate") or (row.get("CallDecisionYear") or ""),
            "url": rt.endpoint("snf", "page") + gid, "doi": None,
            "scp_gate": ev, "scp_motif": motif, "instrument": instrument.strip(),
            "lay_summary": lay[:4000], "_inst": set(insts), "people": [], "partners": [],
            "_inst_text": " ".join([row.get("ResearchInstitution") or "", row.get("Institute") or ""]),
            "text_for_match": " ".join([title, abstract, kw, lay]),
        }
    print(f"  subsides lus : {n_rows} | périmètre SCP : {n_scope} | retenus (glossaire) : {len(keep)}")

    # co-détection des partenaires via persons.csv (tous les rôles → institutions)
    for p in _stream("persons"):
        affil = " ; ".join([p.get("Institute") or "", p.get("ResearchInstitution") or ""])
        if not affil.strip():
            continue
        det = common.detect_institutions(affil)
        if not det:
            # a project or practice partner outside the lists: a partner organisation of the grant (structures.py)
            org_name = (p.get("ResearchInstitution") or "").strip() or (p.get("Institute") or "").strip()
            for col in PARTNER_ROLES:
                for gid in (p.get(col) or "").split(";"):
                    gid = gid.strip()
                    if gid in keep and org_name and not any(x["name"] == org_name for x in keep[gid]["partners"]):
                        keep[gid]["partners"].append({"name": org_name[:200], "role": PARTNER_ROLES[col], "how": "snsf",
                                                      **({"country": p["InstituteCountry"].strip()}
                                                         if (p.get("InstituteCountry") or "").strip() else {})})
            continue
        name = " ".join(filter(None, ((p.get("FirstName") or "").strip(), (p.get("LastName") or "").strip())))
        orcid = (p.get("ORCID") or "").strip()
        for col in _ROLE_COLS:
            for gid in (p.get(col) or "").split(";"):
                gid = gid.strip()
                if gid in keep:
                    keep[gid]["_inst"].update(det)
                    # the person, with a listed organisation as their institution in the SNSF data (people.py)
                    if col in PERSON_ROLES and name and not any(x["name"] == name for x in keep[gid]["people"]):
                        keep[gid]["people"].append({"name": name, "role": PERSON_ROLES[col], "organisation": det[0],
                                                    **({"orcid": orcid} if orcid else {})})

    out = []
    for e in sorted(keep.values(), key=lambda e: str(e["date"]), reverse=True):
        e["institutions"] = sorted(e.pop("_inst"))
        e.pop("_inst_text", None)
        out.append(e)

    p = common.DATA / "snapshots" / "snf_grants.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not write_snapshot(p, out, "snf_grants.json"):
        return
    from collections import Counter
    ic = Counter(i for e in out for i in e["institutions"])
    gc = Counter(e["scp_gate"] for e in out)
    print(f"→ {p} : {len(out)} subsides | preuve {dict(gc)} | institutions {dict(ic.most_common())}")


if __name__ == "__main__":
    main()
