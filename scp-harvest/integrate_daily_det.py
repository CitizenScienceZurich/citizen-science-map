#!/usr/bin/env python3
"""Intégration DÉTERMINISTE quotidienne (sans claude) — modèle Observatoire IA.

Règle de publication (décembre 2026) : un candidat est publié par le cron s'il est jugé `fort` par le critère de
pertinence v2 (scp_pertinence) ET rattaché à une organisation des listes par une preuve (connection.py : page d'un site
listé, institution porteuse dans les données du bailleur, affiliation attestée d'une publication, organisation nommée
dans un média). Publications, jeux de données, médias, projets et formations ; chaque fiche garde sa preuve. Les types
de fiches et les niveaux publiés automatiquement viennent de instance.toml ([publication] types, auto). Tout le reste
(`limite`, `fort` sans preuve, projets trouvés hors des listes) attend le fichier de revue décidé par l'équipe de
l'institution (review.py export / import) : l'outil ne tranche jamais ces cas.

Le verdict `fort` exige un terme CŒUR du lexique dans le titre ou le vrai résumé,
non neutralisé par un motif d'exclusion, dans le périmètre — mesuré
à 83 % de précision sur 1490 items jugés à la main (audit 2026-08-08), contre 77 %
pour l'ancienne règle « ≥1 terme fort du glossaire », qui acceptait en outre en
aveugle tout item d'une source dite « garantie ».

Garde-fou de périmètre (14.11.2026) : une PUBLICATION n'est intégrée que si son rattachement
à l'institution est attesté (`scp_perimetre.statut == "atteste"`, posé par la
moisson : affiliation déclarée, OpenAlex par DOI, ou notice dans IRIS — qui atteste le lien même quand OpenAlex
connaît d'autres affiliations). Sans
cette preuve elle reste dans le fichier de candidats pour la passe « lance », même jugée `fort`
— c'est ce contrôle qui manquait quand OpenAIRE a fait intégrer 98 publications les 5 et 6 novembre
2026, dont 93 sans lien établi avec elle. Les médias ne sont pas concernés.

Sources protégées : si l'une des trois sources est illisible ou vide alors qu'elle ne devrait pas
l'être, RIEN n'est écrit (code 1) — y ajouter une ressource ferait passer une source vidée pour
une source saine, et le build publierait une page amputée.

Le bilan est écrit dans logs/derniere_integration.json, lu par check_alertes.py (alerte si le cron
publie d'un coup un nombre inhabituel de ressources). `en_attente` y cumule les ajouts tant que le
contrôle d'alertes ne les a pas vus : un build en échec suivi d'une reprise ne les fait pas oublier.
Usage : python3 integrate_daily_det.py [--candidats cs_allsources_candidats.json] [--run daily_AAAA-MM-JJ]
"""
from __future__ import annotations
import argparse, json, os, re, sys, unicodedata
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
from instance import runtime as rt  # noqa: E402
import connection  # noqa: E402
from appliquer_jugements import THEMES, proche  # noqa: E402
import duplicates  # noqa: E402
import people  # noqa: E402
import structures  # noqa: E402
BILAN = DATA / "logs" / "derniere_integration.json"
DERNIERE_PUBLICATION = DATA / "backups" / "derniere-publication"     # copie des sources, faite par publier.py


def lire_source(nom: str, cle: str):
    """Lit une source et sa liste d'items. → (objet, liste) ; arrête tout (code 1) si le fichier est illisible, si
    la liste manque, ou si elle est VIDE alors que la dernière publication en avait (source vidée par accident).
    Une liste vide est admise tant que rien n'a jamais été publié : c'est une instance neuve."""
    chemin = DATA / nom
    try:
        objet = json.loads(chemin.read_text("utf-8"))
        liste = objet[cle]
        if not isinstance(liste, list):
            raise ValueError(f"« {cle} » n'est pas une liste")
    except Exception as exc:                  # noqa: BLE001
        print(f"[det] ARRÊT : source {nom} illisible ({exc.__class__.__name__}: {str(exc)[:120]}) — rien n'a été "
              f"intégré. La rétablir : cp backups/derniere-publication/{nom} . (dernière version publiée)")
        sys.exit(1)
    if not liste:
        try:
            avant = json.loads((DERNIERE_PUBLICATION / nom).read_text("utf-8")).get(cle) or []
        except Exception:                     # noqa: BLE001 — aucune publication antérieure connue
            avant = []
        if avant:
            print(f"[det] ARRÊT : source {nom} vide alors que la dernière publication en comptait {len(avant)} — rien "
                  f"n'a été intégré. La rétablir : cp backups/derniere-publication/{nom} .")
            sys.exit(1)
    return objet, liste

def nrm(s):
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()
def norm_doi(d): return (d or "").lower().replace("https://doi.org/", "").strip()

def ecrire_atomique(path: Path, texte: str) -> None:
    """Fichier temporaire du même dossier puis os.replace : un arrêt en cours d'écriture ne laisse jamais une
    source tronquée (depuis le 14.11.2026 il n'y a plus de copie des sources dans le dossier servi pour la
    rétablir le lendemain)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(texte, "utf-8")
    os.replace(tmp, path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidats", default="cs_allsources_candidats.json")
    ap.add_argument("--run", default="daily_det")
    a = ap.parse_args()
    cand = json.loads((DATA / a.candidats).read_text("utf-8")).get("candidats", {})

    # Niveaux publiés sans revue (instance.toml, [publication] auto) : « strong » = `fort`, « medium » = aussi `limite`.
    niveaux = {"fort"} | ({"limite"} if "medium" in rt.INST.auto_levels else set())
    if "strong" not in rt.INST.auto_levels and "medium" not in rt.INST.auto_levels:
        niveaux = set()
    types_publies = set(rt.INST.types)
    a_revoir: list[tuple[str, dict]] = []        # `fort` sans preuve de rattachement : au fichier de revue

    def strong(bucket):
        # `scp_verdict` est la sortie du critère v2 ; `scp_evidence == "strong"` est
        # son alias historique. On accepte les deux : un fichier de candidats produit
        # avant l'audit reste lisible.
        return [it for it in cand.get(bucket, [])
                if it.get("scp_verdict") in niveaux or
                (not it.get("scp_verdict") and it.get("scp_evidence") == "strong" and "fort" in niveaux)]

    def preuve(it, bucket):
        """Preuve de rattachement, si le type de fiche est publié par cette institution ; sinon None (revue)."""
        if connection.card_type(it, bucket) not in types_publies:
            return None
        return connection.proof(it, bucket)

    # ---- lecture des deux sources AVANT toute écriture : si l'une est abîmée, aucune n'est touchée ----
    cp = DATA / "cs_corpus_publications.json"
    mp = DATA / "cs_media_evenements.json"
    corpus, pubs = lire_source(cp.name, "publications")
    media, mit = lire_source(mp.name, "items")
    dp = DATA / "cartographie_donnees.json"
    try:
        donnees = json.loads(dp.read_text("utf-8"))
        if not isinstance(donnees, dict):
            raise ValueError("la racine n'est pas un objet")
        if not isinstance(donnees.setdefault("entities", []), list):
            raise ValueError("« entities » n'est pas une liste")
    except Exception as exc:                  # noqa: BLE001
        print(f"[det] ARRÊT : source {dp.name} illisible ({exc.__class__.__name__}: {str(exc)[:120]}) — rien n'a été "
              f"intégré. La rétablir : cp backups/derniere-publication/{dp.name} . (dernière version publiée)")
        sys.exit(1)

    # ---- corpus (publications) ----
    seen_doi = {norm_doi(p.get("doi")) for p in pubs if p.get("doi")}
    seen_title = {nrm(p.get("title")) for p in pubs}
    nxt = max((int(re.search(r"(\d+)$", p["id"]).group(1)) for p in pubs if re.search(r"(\d+)$", p["id"])), default=0) + 1
    n_corpus = 0
    sans_perimetre = []                 # publications `fort` au rattachement non attesté : laissées à « lance »
    for bucket, it in [("corpus", x) for x in strong("corpus")] + [("data", x) for x in strong("data")]:
        dn, tn = norm_doi(it.get("doi")), nrm(it.get("title"))
        if (dn and dn in seen_doi) or (tn and tn in seen_title):
            continue
        if (it.get("scp_perimetre") or {}).get("statut") != "atteste":
            sans_perimetre.append(it)
            continue
        if not preuve(it, bucket):                # type de fiche non publié par l'institution
            a_revoir.append((bucket, it))
            continue
        if dn: seen_doi.add(dn)
        seen_title.add(tn)
        kind = {"dataset": "dataset", "code": "code", "preprint": "preprint"}.get(it.get("type"), "publication")
        pubs.append({"id": f"pub-{nxt:03d}", "title": it.get("title"), "authors": it.get("authors") or [],
                     "year": it.get("year"), "doi": it.get("doi"), "url": it.get("url"),
                     "source": f"{it.get('source')} (quotidien-auto)", "kind": kind,
                     "scp_tier": "GARDER",   # verdict `fort` → tier assumé (re-seuillable)
                     "scp_motif": it.get("scp_motif", ""),
                     "phrases": (it.get("scp_core") or it.get("keywords") or [])[:6],
                     # preuve du rattachement, gardée avec la publication : le fichier de candidats est réécrit
                     # chaque matin, et sans elle on ne saurait plus dire pourquoi le cron l'a publiée
                     "perimetre_preuve": str((it.get("scp_perimetre") or {}).get("preuve") or ""),
                     # auteur·es dont l'affiliation propre est une organisation des listes (people.py)
                     **({"authorships": lies} if (lies := it.get("authorships")
                                                  or (it.get("scp_perimetre") or {}).get("auteurs_lies")) else {})})
        nxt += 1; n_corpus += 1
    corpus["n"] = len(pubs)
    ecrire_atomique(cp, json.dumps(corpus, ensure_ascii=False, indent=1))

    # ---- médias ----
    seen_u = {m.get("url") for m in mit}
    seen_t = {nrm(m.get("title")) for m in mit}
    n_media = 0
    for it in strong("media"):
        if it.get("url") in seen_u or nrm(it.get("title")) in seen_t:
            continue
        # un média à DOI devient une fiche « publication » dans le build : même barrière que les publications
        if norm_doi(it.get("doi")) and (it.get("scp_perimetre") or {}).get("statut") != "atteste":
            sans_perimetre.append(it)
            continue
        lien = preuve(it, "media")
        if not lien and connection.card_type(it, "media") in types_publies:
            lien = connection.project_named(it, donnees["entities"])   # nomme un projet ou une structure de la carte
        if not lien:                              # ni organisation des listes ni fiche de la carte nommée : revue
            a_revoir.append(("media", it))
            continue
        seen_u.add(it.get("url")); seen_t.add(nrm(it.get("title")))
        yr = it.get("year")
        if not yr and it.get("date"):                       # date non numérique → ne crashe plus
            mdy = re.search(r"(?:19|20)\d{2}", str(it.get("date")))
            yr = int(mdy.group(0)) if mdy else None
        mit.append({"source": it.get("source"), "title": it.get("title"), "url": it.get("url"),
                    "doi": it.get("doi"), "year": yr,
                    "authors": it.get("authors") or [], "snippet": (it.get("snippet") or "")[:300],
                    "etype": it.get("type"), "institutions": it.get("institutions") or [],
                    "scp_tier": "GARDER", "scope_ok": True, "source_run": a.run,
                    "scp_motif": it.get("scp_motif", ""), "connection": lien})
        n_media += 1
    media["n"] = len(mit)

    # ---- projets et formations ----
    # Fiches nouvelles de cartographie_donnees.json, comme celles d'une passe de jugement (appliquer_jugements.py),
    # avec la preuve de rattachement. Doublon : même adresse à la langue près, une autre version linguistique annoncée
    # par la page (duplicates.py), ou nom très proche d'une fiche existante.
    ents = donnees["entities"]
    noms = [e.get("name", "") for e in ents if isinstance(e, dict)]
    urls_e = duplicates.Index(e for e in ents if isinstance(e, dict) and e.get("url"))
    nxt_e = max((int(m.group(1)) for e in ents if isinstance(e, dict)
                 for m in [re.search(r"(\d+)$", str(e.get("id") or ""))] if m), default=0) + 1
    n_ent, doublons, completees = 0, 0, 0
    # Fiches déjà publiées d'un subside FNS ou d'un projet européen : leurs personnes et leurs partenaires sont relus
    # dans l'instantané de la source (la moisson ne repropose pas ce qui est publié), une fois.
    par_url = {}
    for nom in ("snapshots/snf_grants.json", "snapshots/cordis_projects.json"):
        try:
            for x in json.loads((DATA / nom).read_text("utf-8")):
                if isinstance(x, dict) and x.get("url"):
                    par_url[x["url"]] = x
        except (OSError, ValueError):
            pass
    for e in ents:
        x = par_url.get(e.get("url")) if isinstance(e, dict) and e.get("type") in ("projet", "formation") else None
        if not x:
            continue
        ppl = [dict(p, how="snsf", sure=True) for p in x.get("people") or []
               if isinstance(p, dict) and p.get("name") and p.get("organisation")]
        if ppl and "persons" not in e:
            e["persons"] = ppl
            e["people"] = list(dict.fromkeys(list(e.get("people") or []) + people.names(ppl)))
            completees += 1
        part = structures.partners_of(x)
        if part and "partners" not in e:
            e["partners"] = part
            completees += 1

    for it in strong("project"):
        if not connection.ENTITY_TYPES.get(it.get("type") or ""):
            continue
        deja = urls_e.find(it)
        if deja or proche(it.get("title") or "", noms):
            doublons += 1
            # une fiche du cron publiée avant que la moisson ne relève les personnes : elle les reçoit maintenant
            liees, partenaires = people.of_candidate(it), structures.partners_of(it)
            if isinstance(deja, dict) and str(deja.get("source_run") or "").startswith("daily"):
                if liees and not deja.get("persons"):
                    deja["persons"] = liees
                    deja["people"] = list(dict.fromkeys(list(deja.get("people") or []) + people.names(liees)))
                    completees += 1
                if partenaires and not deja.get("partners"):
                    deja["partners"] = partenaires
                    completees += 1
            continue
        lien = preuve(it, "project")
        if not lien:
            a_revoir.append(("project", it))
            continue
        org = next((o for o in rt.INST.organisations if o.id == lien["organisation"]), None)
        texte = (it.get("abstract") or it.get("snippet") or "").strip()
        liees = people.of_candidate(it)
        ents.append({"id": f"csp-{nxt_e:03d}",
                     "type": {"training": "formation", "structure": structures.work_type(it.get("title") or "", it.get("url") or "")
                              }.get(connection.ENTITY_TYPES[it["type"]], "projet"),
                     "name": it.get("title"), "institution": lien["organisation"], "faculty": "",
                     "affiliation": org.name if org else "", "domain": "",
                     "description": texte[:600] + ("…" if len(texte) > 600 else ""),
                     "people": people.names(liees), **({"persons": liees} if liees else {}),
                     **({"partners": partenaires} if (partenaires := structures.partners_of(it)) else {}),
                     "url": it.get("url") or "", "evidence": lien["proof"], "connection": lien,
                     "confidence": 0.85, "source": it.get("source"), "source_run": a.run,
                     "scp_motif": it.get("scp_motif", ""), "theme": "formes", "theme_label": THEMES["formes"],
                     "year": it.get("year"), "date": it.get("date"),
                     **({"alternates": it["crawl"]["alternates"]} if (it.get("crawl") or {}).get("alternates") else {})})
        noms.append(it.get("title") or "")
        urls_e.add(it)
        nxt_e += 1
        n_ent += 1
    if doublons:
        print(f"[det] {doublons} projet(s) ou formation(s) `fort` déjà présent(s) sous une adresse ou un nom proche : non ajouté(s)")
    if completees:
        print(f"[det] {completees} fiche(s) du cron complétée(s) par les personnes que la moisson y relève désormais")

    # ---- personnes ----
    # Même règle que les projets (people.py) : publiée si elle est sur la liste des chercheur·es de l'institution, ou
    # rattachée à une organisation des listes sur au moins deux ressources publiées (requérant·e FNS, affiliation
    # d'une publication, page d'un site listé confirmée). Une seule ressource, ou des pages seulement : fichier de revue.
    n_pers = 0
    en_revue = []
    cles, orcids = people.existing(ents)
    try:
        refusees = people.rejected(json.loads((DATA / "cs_allsources_ecartes.json").read_text("utf-8")).get("items") or [])
    except (OSError, ValueError):
        refusees = set()
    for c in sorted(people.collect(ents, pubs).by_key.values(), key=lambda c: (-len(c.resources), c.name)):
        if c.key in cles or (c.orcid and c.orcid in orcids) or c.key in refusees:
            continue
        verdict, pourquoi = c.decision()
        if verdict == "publish" and "person" in types_publies and "fort" in niveaux:
            ents.append(people.card(c, f"csp-{nxt_e:03d}", a.run))
            cles.add(c.key)
            nxt_e += 1
            n_pers += 1
        elif verdict:
            en_revue.append(people.as_candidate(c, pourquoi if verdict == "review" else
                                                "person cards are not published automatically by this institution"))
    people.write_candidates(DATA / people.CANDIDATES, en_revue)
    if n_pers or en_revue:
        print(f"[det] personnes : +{n_pers} fiche(s) publiée(s), {len(en_revue)} au fichier de revue")
    n_ent += n_pers

    # ---- organisations partenaires et sites des listes (structures.py) ----
    # Partenaire nommé dans la fiche du bailleur (FNS, CORDIS) de deux ressources publiées ou plus : fiche « organisation
    # partenaire », reliée à elles. Partenaire d'un seul subside FNS, et organisation des listes sans fiche : revue.
    n_struct = 0
    s_revue = []
    deja_s = structures.existing(ents)
    try:
        refusees_s = structures.rejected(json.loads((DATA / "cs_allsources_ecartes.json").read_text("utf-8")).get("items") or [])
    except (OSError, ValueError):
        refusees_s = set()
    for c in sorted(structures.collect(ents).values(), key=lambda c: (-len(c.resources), c.name)):
        if c.key in deja_s or c.key in refusees_s:
            continue
        verdict, pourquoi = c.decision()
        if verdict == "publish" and "structure" in types_publies and "fort" in niveaux:
            ents.append(structures.partner_card(c, f"csp-{nxt_e:03d}", a.run))
            deja_s.add(c.key)
            nxt_e += 1
            n_struct += 1
        elif verdict:
            s_revue.append(structures.as_candidate(c, pourquoi if verdict == "review" else
                                                   "structure cards are not published automatically by this institution"))
    s_revue += [x for x in structures.from_lists(ents) if x["key"] not in refusees_s]
    structures.write_candidates(DATA / structures.CANDIDATES, s_revue)
    if n_struct or s_revue:
        print(f"[det] structures : +{n_struct} organisation(s) partenaire(s) publiée(s), {len(s_revue)} au fichier de revue")
    n_ent += n_struct

    ecrire_atomique(mp, json.dumps(media, ensure_ascii=False, indent=1))

    # ---- horodatage « dernière nouveauté » -------------------------------------
    # meta.date alimente l'étiquette « MAJ » de la page (app.js). On ne l'AVANCE
    # que si l'intégration déterministe a réellement ajouté du contenu ce jour-là
    # (sinon, en saturation, la page afficherait une fausse nouveauté quotidienne).
    # La date vient du nom du run (daily_AAAA-MM-JJ) : déterministe, alignée cron.
    if (n_corpus + n_media + n_ent + completees) > 0:
        mday = re.search(r"\d{4}-\d{2}-\d{2}", a.run or "")
        if mday:
            donnees.setdefault("meta", {})["date"] = mday.group(0)
            print(f"[det] meta.date -> {mday.group(0)} (nouveauté intégrée)")
        ecrire_atomique(dp, json.dumps(donnees, ensure_ascii=False, indent=1))

    if sans_perimetre:
        print(f"[det] {len(sans_perimetre)} publication(s) `fort` NON intégrée(s) : rattachement au périmètre "
              f"non attesté — laissée(s) à la passe « lance » : "
              + " | ".join(str(it.get("title") or "")[:60] for it in sans_perimetre[:5])
              + (" | …" if len(sans_perimetre) > 5 else ""))
    if a_revoir:
        par = {}
        for b, _it in a_revoir:
            par[b] = par.get(b, 0) + 1
        print(f"[det] {len(a_revoir)} candidat(s) `fort` sans preuve de rattachement à une organisation des listes "
              f"({', '.join(f'{k} {v}' for k, v in sorted(par.items()))}) — au fichier de revue (review.py export)")

    # Bilan (écriture atomique), lu par check_alertes.py. `en_attente` cumule ce qui a été intégré depuis le
    # dernier contrôle d'alertes : si le build ou la publication échouent, ces ajouts restent dans les sources et
    # partiront en ligne à la reprise — l'alerte de publication massive doit encore les compter ce jour-là.
    jour = re.search(r"\d{4}-\d{2}-\d{2}", a.run or "")
    try:
        ancien = json.loads(BILAN.read_text("utf-8")).get("en_attente") or {}
        attente = {k: int(ancien.get(k) or 0) for k in ("corpus", "media", "entites")}
    except Exception:                         # noqa: BLE001 — pas de bilan, ou bilan d'avant ce champ
        attente = {"corpus": 0, "media": 0, "entites": 0}
    attente = {"corpus": attente["corpus"] + n_corpus, "media": attente["media"] + n_media,
               "entites": attente["entites"] + n_ent}
    BILAN.parent.mkdir(exist_ok=True)
    # `premiere` : rien n'a encore jamais été publié (instance neuve) — l'alerte de publication massive ne s'applique
    # pas à ce premier remplissage, check_alertes.py le dit au lieu d'alerter.
    ecrire_atomique(BILAN, json.dumps({"date": jour.group(0) if jour else date.today().isoformat(), "run": a.run,
                                       "corpus": n_corpus, "media": n_media, "entites": n_ent,
                                       "sans_perimetre": len(sans_perimetre), "a_revoir": len(a_revoir),
                                       "premiere": not (DERNIERE_PUBLICATION / "cartographie_donnees.json").exists(),
                                       "en_attente": attente},
                                      ensure_ascii=False, indent=1))

    print(f"[det] +{n_corpus} corpus +{n_media} médias +{n_ent} projets, formations, structures et personnes (verdict `fort`, rattachement "
          f"prouvé) | le reste attend le fichier de revue")

if __name__ == "__main__":
    main()
