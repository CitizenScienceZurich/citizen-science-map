#!/usr/bin/env python3
"""Applique les jugements d'une passe de lecture aux fichiers sources et, pour un retrait du déjà-publié, aux
corrections tracées (retours_scp_overrides.json).

Entrée : un JSON produit par le workflow de jugement, de la forme
    {documents: [...], projets: [...], personnes: [...],
     revue_publie: [...], repechages: [...]}

Ce script ne décide rien : il écrit ce qui a été jugé, en refusant les doublons.
Avant d'écrire, il copie chaque fichier modifié dans backups/ (non suivi par git).
Format du fichier de jugements et déroulé complet : docs/passe-lance.md.

Usage : python3 appliquer_jugements.py jugements.json [--dry]
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
NIVEAUX = ("GARDER", "LIMITE", "ECARTER")                 # les seuls niveaux d'une décision
SECTIONS = ("documents", "projets", "personnes", "revue_publie", "repechages")
# Horodatage du jour : les sauvegardes et l'étiquette « MAJ » de la page en dépendent.
# Une constante figée avait daté du 8 août une intégration faite le 9.
_AUJ = datetime.date.today()
STAMP = _AUJ.strftime("%Y%m%d")
JOUR = _AUJ.isoformat()
LE = _AUJ.strftime("%d.%m.%Y")          # date des textes publics (motifs), comme le reste des corrections
THEMES = {"formes": "Formes et enjeux de la recherche participative",
          "sante": "Santé communautaire, partenariat patient & PPI",
          "enviro": "Biodiversité, environnement & territoire",
          "democratie": "Démocratie, délibération & participation locale",
          "humanites": "Humanités, mémoire & patrimoine",
          "sts": "Science-société & STS"}


def nrm(s: str | None) -> str:
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def ndoi(d: str | None) -> str:
    return (d or "").lower().replace("https://doi.org/", "").strip()


def nurl(u: str | None) -> str:
    u = (u or "").lower().strip().rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", u)


def sauver(p: Path, etape: str) -> None:
    """Copie de sécurité dans backups/ (hors de git, hors du dossier servi)."""
    if p.exists():
        (DATA / "backups").mkdir(exist_ok=True)
        shutil.copyfile(p, DATA / "backups" / f"{p.name}.avant-{etape}-{STAMP}")


def lire_items(nom: str) -> list:
    """Items d'un fichier de travail facultatif (repêchages, candidats de la liste des chercheur·es) :
    absent ou illisible → liste vide, la section correspondante des jugements est alors sans effet."""
    try:
        d = json.loads((DATA / nom).read_text("utf-8"))
    except (OSError, ValueError):
        return []
    items = d.get("items") if isinstance(d, dict) else d
    return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []


# --------------------------------------------------------------------------- #
# Anti-doublon : ni l'URL ni le nom exact ne suffisent (audit du 2026-08-07 —
# CIPAST et Biodiversity Genomics Europe existaient sous un autre libellé).
# --------------------------------------------------------------------------- #

# Libellé de source d'un item repêché : le réservoir des écartés ne garde que la lane d'origine.
LANE_LIBELLE = {"openalex": "OpenAlex", "europepmc": "Europe PMC", "openaire": "OpenAIRE", "zenodo": "Zenodo",
                "datacite": "DataCite", "crossref_ppr": "Crossref (préprint)", "preprints": "Europe PMC (préprint)"}


def proche(nom: str, existants: list[str], seuil_seq=0.6, seuil_jac=0.4) -> str | None:
    a = nrm(nom)
    if not a:
        return None
    ta = set(a.split())
    for b_brut in existants:
        b = nrm(b_brut)
        if not b:
            continue
        if difflib.SequenceMatcher(None, a, b).ratio() >= seuil_seq:
            return b_brut
        tb = set(b.split())
        if ta and tb and len(ta & tb) / len(ta | tb) >= seuil_jac:
            return b_brut
    return None


def index_candidats(fichier: str = "cs_allsources_candidats.json") -> dict[str, dict]:
    """url normalisée → item brut de la moisson (pour récupérer titre/auteurs/année).

    Le fichier est paramétrable : le cron réécrit `cs_allsources_candidats.json` à
    05:00, si bien qu'un jugement produit sur une moisson antérieure ne retrouverait
    plus ses items. On applique alors les verdicts contre la copie de cette moisson-là.
    """
    chemin = DATA / fichier
    if not chemin.exists():                     # instance neuve : aucune moisson encore, seules les fiches s'appliquent
        print(f"  ({fichier} absent : aucune décision « documents » ne retrouvera son candidat)")
        return {}
    d = json.loads(chemin.read_text("utf-8"))
    out = {}
    for items in d["candidats"].values():
        for it in items:
            if it.get("url"):
                out[nurl(it["url"])] = it
    return out


def _texte(v):
    """Comme `as_str` du build : texte → lui-même ; liste → sa première chaîne non vide ; nombre → texte ; sinon None."""
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return next((x for x in v if isinstance(x, str) and x.strip()), None)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return None


def ids_medias(mits: list) -> list:
    """Identifiant de la carte de chaque média, calculé comme le build (`build_cartographie.py`, partie « MÉDIAS ») :
    sur les médias qui ne sont pas au niveau ECARTER, dans l'ordre du fichier, `med-` + empreinte de l'adresse (à
    défaut du titre, de la position), puis un « x » de plus pour chaque enregistrement précédent de même empreinte.
    None pour un média ECARTER (pas de carte). Un retrait vise ainsi TOUS les enregistrements d'une adresse."""
    vus, out, i = set(), [], 0
    for m in mits:
        if not isinstance(m, dict) or m.get("scp_tier") == "ECARTER":
            out.append(None)
            continue
        mk = (_texte(m.get("url")) or _texte(m.get("title")) or str(i)).strip().lower()
        mid = "med-" + hashlib.md5(mk.encode("utf-8")).hexdigest()[:10]
        while mid in vus:
            mid += "x"
        vus.add(mid)
        out.append(mid)
        i += 1
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("verdicts")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--candidats", default="cs_allsources_candidats.json",
                    help="moisson contre laquelle les verdicts ont été rendus")
    a = ap.parse_args()
    V = json.loads(Path(a.verdicts).read_text("utf-8"))
    # Un niveau inconnu (faute de frappe : « Ecarter », « ÉCARTER »…) vaudrait « garder » et publierait l'élément :
    # on refuse le fichier entier avant d'écrire quoi que ce soit.
    inconnus = [f"{section} n° {i + 1} : {v.get('tier')!r}" for section in SECTIONS
                for i, v in enumerate(V.get(section) or []) if not isinstance(v, dict) or v.get("tier") not in NIVEAUX]
    if inconnus:
        raise SystemExit(f"REFUS : {len(inconnus)} décision(s) au niveau inconnu (attendu : {', '.join(NIVEAUX)}) — rien "
                         f"n'a été écrit : " + " ; ".join(inconnus[:10]) + (" ; …" if len(inconnus) > 10 else ""))
    cand = index_candidats(a.candidats)
    rapport: dict[str, int] = {}

    # ---------------- 1. documents (publications + médias) -------------------
    cp, mp = DATA / "cs_corpus_publications.json", DATA / "cs_media_evenements.json"
    corpus = json.loads(cp.read_text("utf-8"))
    media = json.loads(mp.read_text("utf-8"))
    pubs, mits = corpus["publications"], media["items"]
    vus_doi = {ndoi(p.get("doi")) for p in pubs if p.get("doi")}
    vus_t = {nrm(p.get("title")) for p in pubs}
    vus_u = {nurl(m.get("url")) for m in mits} | {nurl(p.get("url")) for p in pubs}
    nxt = max((int(re.search(r"(\d+)$", p["id"]).group(1))
               for p in pubs if re.search(r"(\d+)$", p["id"])), default=0) + 1
    n_pub = n_med = 0
    sans_candidat = []                          # décisions dont l'adresse n'est pas (ou plus) dans la file
    for v in V.get("documents", []):
        if v.get("tier") == "ECARTER":
            continue
        it = cand.get(nurl(v.get("url")))
        if not it:
            sans_candidat.append(str(v.get("url")))
            continue
        if (ndoi(it.get("doi")) and ndoi(it["doi"]) in vus_doi) \
                or nrm(it.get("title")) in vus_t or nurl(it.get("url")) in vus_u:
            continue
        vus_t.add(nrm(it.get("title")))
        vus_u.add(nurl(it.get("url")))
        if it.get("doi"):
            vus_doi.add(ndoi(it["doi"]))
        if it.get("type") in ("news", "blog", "social", "video", "event", "podcast"):
            mits.append({"source": it.get("source"), "title": it.get("title"),
                         "url": it.get("url"), "doi": it.get("doi"), "year": it.get("year"),
                         "authors": it.get("authors") or [],
                         "snippet": (it.get("abstract") or it.get("snippet") or "")[:300],
                         "etype": it.get("type"), "institutions": it.get("institutions") or [],
                         "scp_tier": v["tier"], "scp_motif": v.get("motif", ""),
                         "scope_ok": True, "source_run": f"lance-{JOUR}"})
            n_med += 1
        else:
            kind = {"dataset": "dataset", "code": "code",
                    "preprint": "preprint"}.get(it.get("type"), "publication")
            pubs.append({"id": f"pub-{nxt:03d}", "title": it.get("title"),
                         "authors": it.get("authors") or [], "year": it.get("year"),
                         "doi": it.get("doi"), "url": it.get("url"),
                         "source": f"{it.get('source')} (lance-{JOUR})", "kind": kind,
                         "scp_tier": v["tier"], "scp_motif": v.get("motif", ""),
                         "phrases": (it.get("scp_core") or [])[:4]})
            nxt += 1
            n_pub += 1
    rapport["publications"] = n_pub
    rapport["medias"] = n_med

    # ---------------- 2. repêchages du réservoir -----------------------------
    n_rep = 0
    rep_src = {nurl(x.get("url")): x for x in lire_items("cs_reservoir_repeches.json")}
    for v in V.get("repechages", []):
        if v.get("tier") == "ECARTER":
            continue
        it = rep_src.get(nurl(v.get("url")))
        if not it or nrm(it.get("title")) in vus_t or ndoi(it.get("doi")) in vus_doi:
            continue
        vus_t.add(nrm(it.get("title")))
        # Le réservoir n'a ni auteurs ni année (completer_metadonnees.py les retrouve par DOI) et, à défaut
        # de `source`, seulement la lane d'origine : jamais « None (repêchage-…) » dans une source.
        origine = (it.get("source") or LANE_LIBELLE.get(it.get("lane") or "") or it.get("lane")
                   or "réservoir des écartés")
        pubs.append({"id": f"pub-{nxt:03d}", "title": it.get("title"), "authors": it.get("authors") or [],
                     "year": it.get("year"), "doi": it.get("doi"), "url": it.get("url"),
                     "source": f"{origine} (repêchage-{JOUR})",
                     "kind": "publication", "scp_tier": v["tier"],
                     "scp_motif": v.get("motif", ""),
                     "phrases": ((it.get("scp") or {}).get("core") or [])[:4]})
        nxt += 1
        n_rep += 1
    rapport["repeches"] = n_rep

    # ---------------- 3. revue du déjà publié --------------------------------
    # ECARTER est un retrait : comme tout retrait, il s'écrit dans les corrections tracées (retours_scp_overrides.json,
    # section « exclusions », catégorie « ecartes_tri_pertinence », avec son motif), et les sources ne sont pas
    # touchées ; le build retire la fiche et la range, avec ce motif, parmi les ressources écartées par le tri de
    # pertinence. GARDER et LIMITE ne retirent rien : ils restent le verdict du tri, porté par le champ scp_tier des
    # sources (avec l'ancien niveau dans scp_tier_avant et le motif dans tier_motif).
    op = DATA / "retours_scp_overrides.json"
    ov = json.loads(op.read_text("utf-8")) if op.exists() else {}
    excl = ov.setdefault("exclusions", {}) if isinstance(ov, dict) else None
    if not isinstance(excl, dict):
        raise SystemExit(f"ERREUR : {op.name} n'a pas la forme attendue (objet avec une section « exclusions ») — rien n'a été écrit")
    dp = DATA / "cartographie_donnees.json"
    don = json.loads(dp.read_text("utf-8"))
    ents = don["entities"]
    par_url = {}
    for e in ents:                                # projets et formations : la carte porte l'identifiant de la fiche
        if isinstance(e, dict) and e.get("url"):
            par_url.setdefault(nurl(e.get("url")), []).append((e.get("id"), e))
    for p in pubs:
        par_url.setdefault(nurl(p.get("url")), []).append((f"corp-{p.get('id')}" if p.get("id") else None, p))
    for m, mid in zip(mits, ids_medias(mits)):    # mêmes identifiants que les cartes du build
        par_url.setdefault(nurl(m.get("url")), []).append((mid, m))
    n_rev = n_retraits = 0
    retraits_sans_carte = []
    for v in V.get("revue_publie", []):
        for cid, p in par_url.get(nurl(v.get("url")), []):
            if v.get("tier") == "ECARTER":
                if not cid:
                    retraits_sans_carte.append(str(v.get("url")))
                elif cid not in excl:
                    excl[cid] = {"categorie": "ecartes_tri_pertinence",
                                 "motif": f"écartée à la revue du {LE} : {v.get('motif', '')}".rstrip(" :")}
                    n_retraits += 1
            else:
                p["revu_le"] = JOUR                # gardée : le prochain fichier de revue ne la propose plus
                if "scp_tier" in p and p.get("scp_tier") != v.get("tier"):
                    p["scp_tier_avant"] = p.get("scp_tier")
                    p["scp_tier"] = v["tier"]
                    p["tier_motif"] = f"revue {JOUR} : {v.get('motif','')}"
                    n_rev += 1
    rapport["retierages"] = n_rev
    rapport["retraits_revue"] = n_retraits

    corpus["n"] = len(pubs)
    media["n"] = len(mits)

    # ---------------- 4. entités (projets + personnes) -----------------------
    import duplicates                            # importe nrm/proche d'ici : chargé à l'usage
    noms = [e.get("name", "") for e in ents]
    urls_e = duplicates.Index(e for e in ents if e.get("url"))
    nxt_e = max((int(re.search(r"(\d+)$", e["id"]).group(1))
                 for e in ents if re.search(r"(\d+)$", e["id"])), default=0) + 1
    n_ent, doublons = 0, []
    fiches = ([(f, "projet") for f in V.get("projets", [])]
              + [(f, "personne") for f in V.get("personnes", [])])      # le type par défaut suit la section
    import people                                # personnes : même nom à l'ordre et aux titres près, ou même ORCID
    cles_p, orcids_p = people.existing(ents)
    for f, type_defaut in fiches:
        if f.get("tier") == "ECARTER" or not f.get("name"):
            continue
        if (f.get("type") or type_defaut) == "personne":
            if people.key(f["name"]) in cles_p or (f.get("orcid") and f["orcid"] in orcids_p):
                doublons.append((f["name"], "personne déjà présente (même nom ou même ORCID)"))
                continue
            cles_p.add(people.key(f["name"]))
        else:
            if urls_e.find(f):
                doublons.append((f["name"], "url déjà présente (à la langue près)"))
                continue
            jum = proche(f["name"], noms)
            if jum:
                doublons.append((f["name"], f"proche de « {jum} »"))
                continue
        th = f.get("theme") if f.get("theme") in THEMES else "formes"
        conf = f.get("confidence")
        conf = float(conf) if isinstance(conf, (int, float)) else (
            0.85 if f.get("tier") == "GARDER" else 0.6)
        ents.append({"id": f"csp-{nxt_e:03d}", "type": f.get("type") or type_defaut,
                     "name": f["name"], "institution": f.get("institution") or "",
                     "faculty": f.get("faculty") or "", "affiliation": f.get("affiliation") or "",
                     "domain": f.get("domain") or "", "description": f.get("description") or "",
                     "people": f.get("people") or [], "url": f.get("url") or "",
                     "evidence": f.get("evidence") or "", "confidence": conf,
                     "source_run": f"lance-{JOUR}", "theme": th, "theme_label": THEMES[th],
                     "year": f.get("year"),
                     **{k: f[k] for k in ("source", "connection", "date", "alternates", "persons", "orcid", "oa_id",
                                          "partners", "partner_of", "country") if f.get(k)}})
        noms.append(f["name"])
        urls_e.add(f)
        nxt_e += 1
        n_ent += 1
    rapport["entites"] = n_ent
    rapport["doublons_refuses"] = len(doublons)

    # ---------------- 5. écartés mémorisés -----------------------------------
    ep = DATA / "cs_allsources_ecartes.json"
    ec = json.loads(ep.read_text("utf-8"))
    connus = {(x.get("url") or "") + (x.get("title") or "") for x in ec["items"]}
    n_ec = 0
    rejets = ([(v, v.get("motif")) for v in V.get("documents", []) if v.get("tier") == "ECARTER"]
              + [(v, v.get("motif")) for v in V.get("repechages", []) if v.get("tier") == "ECARTER"]
              + [(f, f.get("motif_rejet") or "écarté à la relecture")
                 for f in list(V.get("projets", [])) + list(V.get("personnes", []))
                 if f.get("tier") == "ECARTER"])
    ecartes_sans_titre = []                     # ECARTER sans titre ni candidat : non mémorisé, donc re-proposé demain
    for v, motif in rejets:
        it = cand.get(nurl(v.get("url")), {})
        titre = v.get("titre") or v.get("name") or it.get("title") or ""
        k = (v.get("url") or "") + titre
        if not titre:
            ecartes_sans_titre.append(str(v.get("url")))
            continue
        if k in connus:
            continue
        connus.add(k)
        ec["items"].append({"vid": it.get("id"), "title": titre, "url": None if v.get("person_key") or v.get("structure_key") else v.get("url"),
                            "doi": it.get("doi"), "source": it.get("source"),
                            "lane": it.get("harvest_lane"),
                            # une personne refusée n'est plus proposée (integrate_daily_det.py, people.rejected)
                            **({"person_key": v["person_key"]} if v.get("person_key") else {}),
                            **({"structure_key": v["structure_key"]} if v.get("structure_key") else {}),
                            "raison": f"lance {JOUR} (relecture du résumé) : {motif}"})
        n_ec += 1
    ec["n"] = len(ec["items"])
    rapport["ecartes_memorises"] = n_ec

    # ---------------- écriture ----------------------------------------------
    rapport["documents_sans_candidat"] = len(sans_candidat)
    rapport["ecartes_non_memorises"] = len(ecartes_sans_titre)

    def dire_sans_candidat():
        """Décisions qui n'ont rien pu faire : jamais passées sous silence."""
        if sans_candidat:
            print(f"  ATTENTION : {len(sans_candidat)} décision(s) « documents » sans candidat dans la file (adresse absente "
                  f"de {a.candidats} — file rapatriée depuis ? l'ancienne est dans backups/cs_allsources_candidats."
                  f"avant-instantane.json, à passer par --candidats) : " + " | ".join(u[:70] for u in sans_candidat[:8]))
        if ecartes_sans_titre:
            print(f"  ATTENTION : {len(ecartes_sans_titre)} décision(s) ECARTER non mémorisée(s) : ni « titre » dans la décision, "
                  f"ni candidat dans la file ; elles seront re-proposées : " + " | ".join(u[:70] for u in ecartes_sans_titre[:8]))
        if retraits_sans_carte:
            print(f"  ATTENTION : {len(retraits_sans_carte)} retrait(s) « revue_publie » sans identifiant de carte (ni adresse "
                  f"ni titre) : non écrit(s) : " + " | ".join(u[:70] for u in retraits_sans_carte[:8]))

    if a.dry:
        print("[à blanc]", json.dumps(rapport, ensure_ascii=False))
        for n, r in doublons[:15]:
            print(f"  doublon refusé : {n[:60]} — {r}")
        dire_sans_candidat()
        return
    for p in (cp, mp, dp, ep, op):
        sauver(p, "jugements")
    if n_retraits:                                   # même mise en forme que le fichier ; le reste ne bouge pas
        tmp = op.with_name(op.name + ".tmp")
        tmp.write_text(json.dumps(ov, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, op)
    cp.write_text(json.dumps(corpus, ensure_ascii=False, indent=1), "utf-8")
    mp.write_text(json.dumps(media, ensure_ascii=False, indent=1), "utf-8")
    # « MAJ » de la page = date de la dernière nouveauté : on ne l'avance que si quelque chose a été ajouté.
    if n_pub + n_med + n_rep + n_ent > 0:
        don.setdefault("meta", {})["date"] = JOUR
    dp.write_text(json.dumps(don, ensure_ascii=False, indent=1), "utf-8")
    ep.write_text(json.dumps(ec, ensure_ascii=False, indent=1), "utf-8")
    print("[appliqué]", json.dumps(rapport, ensure_ascii=False))
    for n, r in doublons[:15]:
        print(f"  doublon refusé : {n[:60]} — {r}")
    dire_sans_candidat()
    print(f"  corpus {len(pubs)} | médias {len(mits)} | entités {len(ents)} | "
          f"écartés {ec['n']}")


if __name__ == "__main__":
    main()
