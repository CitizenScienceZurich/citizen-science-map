#!/usr/bin/env python3
"""Orchestrateur Phase 2 — assemble le jeu de données validé + le corpus + le lexique
en `web/data/cartographie.json` consommé par le frontend statique.

- 6 TYPES d'affichage (projet · structure · personne · publication · média · formation) ;
  chaque carte garde `type_orig` (catégorie source) et reçoit un `subtype` lisible,
- PÔLE porteur (liste FERMÉE de 15 pôles, attribution « porteur d'abord ») + `poles`
  (porteur + partenaires = implication) + `pole_basis` (pourquoi ce pôle),
- THÈME (7 clés) + `theme_terms` / `theme_basis` (quels mots-clés ont décidé),
- STATUT des projets (en cours / terminé / non déterminé) + période + source,
- « Pourquoi recensé ? » (`evidence`) et « pourquoi ce niveau de fiabilité »
  (`confidence_reason`) sur TOUTES les cartes,
- FACETTES (compteurs) et un GRAPHE (entités · personnes · thèmes, non publié).

Retours de l'Unité SCP (15.09.2026) appliqués selon CONTRAT_V1 (§1–§6), puis corrections
de l'audit (DECISIONS_V2, section A2), V3, V4 et V5 (DECISIONS_V5 §B5 : règle FBM appliquée partout, motifs
d'attribution affichés sans URL — « Attribution vérifiée : … » + *_source_url —, « Pourquoi recensé ? » sans jargon
de tri, alias de recherche `autres_noms`, organisations partenaires reliées, sous-type « organisation partenaire »,
meta.changements, meta.mediation, renvoi « voir la fiche » des retraits, ligne « Collecte » sans code de passe) et V6
(DECISIONS_V6 §B6 : pôle « Partenaires externes » ajouté dès qu'une organisation externe est nommée, exception « porteur externe »
appliquée, pas d'attribution par nom propre contre la fiche, thème fixé à la vérification motivé, égalités annoncées, règle des
thèmes publiée par étapes, garde-fou environnemental explicite, motifs affichés sans vocabulaire interne, personnes nommées
reliées, liens d'organisations partenaires corrigés, sous-type « cours / module », période des structures, inventaire de la
médiation publié). Les SOURCES ne sont jamais modifiées : toute correction
passe par une RÈGLE ci-dessous (appliquée aussi aux items récoltés chaque nuit) ou par
`retours_scp_overrides.json` (surcharges tracées, chacune avec un « motif »). `statuts_projets.json`
(statuts vérifiés à la main) est lu s'il existe ; en son absence le build fonctionne (statuts par
règles textuelles).

Annexes (surcharges, statuts vérifiés, liste des chercheur·es, pôles des publications) : ABSENTE → build
dégradé + ALERTE ; PRÉSENTE mais illisible ou de schéma invalide — racine, section OU une seule entrée
(entrée non-objet, valeur inconnue : pôle, thème, statut…) — → ALERTE et arrêt (code 1) AVANT toute
écriture : le cron garde alors la page en ligne telle quelle au lieu de publier une page privée de ses
corrections. V3 : les SOURCES requises (cartographie_donnees.json, cs_corpus_publications.json,
cs_media_evenements.json) absentes, illisibles ou vides → ALERTE et arrêt (code 1) : plus de page publiée
sans médias ni publications. Une carte sans nom ou sans type (titre vide récolté, fiche « lance »
incomplète) est écartée (`sans_titre`) avec ALERTE, jamais publiée : publier.py refuserait sinon TOUTE
la mise à jour, chaque nuit. Chaque ALERTE est affichée ET ajoutée à `logs/alertes.log` (même format
que run_daily_vm.sh).

Compatible Python 3.9 (serveur) : sortie identique octet pour octet à celle de Python 3.13.

    python3 build_cartographie.py        # → web/data/cartographie.json (+ graph.json, exclusions.json)
"""
from __future__ import annotations
import json, re, unicodedata, html, ast, urllib.parse, hashlib, datetime, os, difflib, sys
from pathlib import Path

RX_BBCODE = re.compile(r"\[/?(?:b|i|u|sup|sub)\]", re.I)   # V7 : « [b]Recherche-action[/b] » (corp-pub-310)

def clean_title(s):
    """Décode les entités HTML (jusqu'à 2 niveaux : certaines sources double-encodent
    « &amp;lt;p&amp;gt; ») et retire les balises d'un titre bibliographique."""
    s = html.unescape(html.unescape(s or ""))
    s = re.sub(r"<[^>]+>", " ", s)
    s = RX_BBCODE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    # titre coupé finissant sur un connecteur isolé (post tronqué) → ellipse
    s = re.sub(r"\s+(?:et|de|du|des|à|pour|sur|dans|avec|ou|la|le|les|un|une|au|aux|en|and|of|to|for|the)$", "…", s)
    # parenthèse / guillemet ouvrant non refermé (titre coupé) → on retire le segment pendant
    if s.count("(") > s.count(")"):
        s = re.sub(r"\s*\([^)]*$", "…", s).strip()
    if s.count("«") > s.count("»"):
        s = re.sub(r"\s*«[^»]*$", "…", s).strip()
    return s

def clean_dom(s, maxlen=160):
    """Retire le jargon de pipeline d'un libellé de domaine (concept OpenAlex, etc.),
    tronque proprement sur frontière de mot et ferme guillemets/parenthèses pendants."""
    s = re.sub(r"\s*\((?:[^)]*(?:toutes-sources|OpenAlex|concept|auteurs?|citation|sujet participatif|quotidien-auto)[^)]*)\)", "", s or "", flags=re.I)
    s = re.sub(r"\bd[ée]couverte\b[^,;]*", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" ,;·")
    if len(s) > maxlen:                                    # troncature sur frontière de mot
        cut = s[:maxlen]
        sp = cut.rfind(" ")
        s = (cut[:sp] if sp > maxlen * 0.6 else cut).rstrip(" ,;:·-") + "…"
    if s.count("«") > s.count("»"):                        # guillemet ouvrant pendant → retiré
        s = re.sub(r"\s*«[^»]*$", "…", s).strip()
    if s.count("(") > s.count(")"):                        # parenthèse ouvrante pendante → retirée
        s = re.sub(r"\s*\([^)]*$", "…", s).strip()
    return s

HERE = Path(__file__).resolve().parent
from instance.paths import DATA  # noqa: E402
WEB = DATA / "web"
(WEB / "data").mkdir(parents=True, exist_ok=True)

def nrm(s):
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

def nrm_p(s):
    """Comme `nrm`, mais GARDE les parenthèses et les séparateurs de liste (; / , +) :
    on doit savoir si une mention de pôle est un simple descripteur entre parenthèses
    (« Le ColLaboratoire (Direction institution d'origine) ») et dans quel segment de l'affiliation elle tombe."""
    s = (s or "").lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9();/,+]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def flip_name(nm):
    """« Nom, Prénom » → « Prénom Nom », SEULEMENT pour un nom propre à 2 parties
    (exactement une virgule, prénom court) — évite de mutiler un nom suivi d'un
    texte de rôle/affiliation (qui contient d'autres virgules)."""
    nm = (nm or "").strip()
    m = re.match(r"^([^,]+),\s*([^,]+)$", nm)
    if m and len(m.group(2).split()) <= 3 and len(nm) <= 60:
        return f"{m.group(2).strip()} {m.group(1).strip()}"
    return nm

def pkey(nm):
    """Clé personne order-insensible (tokens triés) → « Nom, Prénom » == « Prénom Nom »."""
    base = re.sub(r"\s*\(.*$", "", nm or "").replace(",", " ")
    # V9 : titres retirés (« Prof. Caroline Roberts (institution d'origine) » = « Roberts, Caroline », csp-328)
    base = re.sub(r"(?<![\w])(?:Prof|Pr|Dr|Dre|PD|Pd)\.?\s+", " ", base)
    return " ".join(sorted(nrm(base).split()))

def person_name(nm):
    """Nom d'affichage propre d'une personne : retire le rôle accolé (« — responsable… »)
    et l'affiliation entre parenthèses, puis « Nom, Prénom » → « Prénom Nom »."""
    nm = re.split(r"\s+[—–-]\s+", (nm or "").strip())[0]
    nm = re.sub(r"\s*\(.*$", "", nm).strip()
    return flip_name(nm)

# Particules de nom de famille : le nom commence à la 1re particule rencontrée après le
# prénom (« Christian von Plessen » → « von Plessen », « Laetitia Della Bianca » → « Della Bianca »).
PARTICLES = {"von", "van", "de", "da", "di", "du", "della", "delle", "del", "des", "le", "la",
             "der", "den", "ten", "ter", "dos", "das", "zu", "zur", "af"}

def split_name(raw):
    """→ (prénom(s), nom de famille). « Nom, Prénom » explicite (IRIS/Unisciences) prioritaire ;
    sinon particules gérées, initiales rattachées au prénom (« Anna E. B. Exemple »), et par
    défaut tout ce qui suit le 1er prénom = nom de famille (noms composés « Barjolle Musard »)."""
    raw = re.sub(r"\s*\(.*$", "", raw or "")
    raw = re.split(r"\s+[—–]\s+", raw.strip())[0].strip()
    if raw.count(",") == 1:
        last, first = [x.strip() for x in raw.split(",")]
        return first, last
    toks = raw.split()
    if len(toks) < 2:
        return "", raw
    for j in range(1, len(toks) - 1):
        if toks[j].lower() in PARTICLES:
            return " ".join(toks[:j]), " ".join(toks[j:])
    i = 1
    while i < len(toks) - 1 and re.fullmatch(r"[A-Z]\.?(?:-[A-Z]\.?)?", toks[i]):
        i += 1
    return " ".join(toks[:i]), " ".join(toks[i:])

def cle_tri_nom(fam, first):
    """Clé de tri « Nom Prénom » (champ `sort_name`). V4 (DECISIONS_V4 §B8) : les particules écrites en MINUSCULES au
    début du nom de famille sont ignorées pour le tri et reportées en fin de clé (« von Plessen » → sous P :
    « Plessen Christian von » ; « van der Meer » → sous M) ; une particule en capitale fait partie du nom (« Della
    Bianca », « Da Cunha » → sous D) et un nom composé garde sa 1re partie (« Crettaz von Roten » → sous C)."""
    toks = (fam or "").split()
    part = []
    while len(toks) > 1 and toks[0].islower() and toks[0] in PARTICLES:
        part.append(toks.pop(0))
    return " ".join(toks + ([first] if first else []) + part).strip()

def as_list(v):
    """Coerce une liste de personnes : certaines fiches la stockent en CHAÎNE
    (« ['Nom, Prénom'] ») → on parse en vraie liste."""
    if isinstance(v, list):                   # V2 : seules les chaînes comptent (un dict ou un nombre égaré
        return [x for x in v if isinstance(x, str) and x]   # n'est pas un nom de personne)
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("[") and s.endswith("]"):
            try:
                return [x for x in ast.literal_eval(s) if isinstance(x, str) and x]
            except Exception:
                pass
        return [s] if s else []
    return []

def alerte(msg):
    """ALERTE visible dans le log du jour (stdout) ET cumulée dans logs/alertes.log, au même format
    que la fonction alerte() de run_daily_vm.sh (« ALERTE AAAA-MM-JJ HH:MM:SS : … »). Avant, les
    « (ALERTE) » du build restaient dans le log du jour, que personne ne lit : une annexe corrompue
    faisait perdre toutes les corrections sans que check_alertes.py ne le signale. L'horodatage
    n'entre jamais dans le JSON publié (déterminisme de la sortie)."""
    line = f"ALERTE {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} : [build_cartographie] {msg}"
    print("   " + line)
    try:
        (DATA / "logs").mkdir(parents=True, exist_ok=True)
        with open(DATA / "logs" / "alertes.log", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError as exc:                    # disque plein / droits : l'alerte reste au moins affichée
        print(f"   (impossible d'écrire logs/alertes.log : {exc})")

class AnnexeInvalide(Exception):
    """Annexe PRÉSENTE mais illisible ou de schéma invalide, ou SOURCE requise absente / illisible / vide
    → arrêt du build (code 1), sans rien écrire. Le message dit quel fichier et pourquoi."""

def load_json(name, default, valider=None, absente="build en mode dégradé pour ce volet"):
    """Lecture d'un fichier annexe (surcharges, statuts vérifiés, liste des chercheur·es, pôles des publications).
    ABSENT → valeur par défaut + ALERTE (build dégradé : le contrat veut qu'il fonctionne encore).
    ILLISIBLE ou schéma invalide (`valider` renvoie un message d'erreur) → ALERTE + AnnexeInvalide :
    publier une page qui aurait perdu en silence toutes les corrections serait pire que la garder."""
    p = DATA / name
    if not p.exists():
        alerte(f"annexe {name} absente → {absente}")
        return default
    try:
        data = json.loads(p.read_text("utf-8"))
    except Exception as exc:                  # noqa: BLE001
        alerte(f"annexe {name} illisible ({exc.__class__.__name__}: {exc}) → build arrêté, page en ligne conservée")
        raise AnnexeInvalide(f"annexe {name} illisible")
    err = valider(data) if valider else None
    if err:
        alerte(f"annexe {name} de schéma invalide ({err}) → build arrêté, page en ligne conservée")
        raise AnnexeInvalide(f"annexe {name} de schéma invalide")
    return data

OV_SECTIONS = ("exclusions", "types", "poles", "themes", "medias", "noms", "alias_personnes", "affiliations", "fiches", "textes")
# V5 (DECISIONS_V5 §B5.8) : section « textes » = textes publiés tels quels dans meta (ex. « mediation » → meta.mediation,
# rubrique « Médiation et SCMS » de l'aide) : {clé: {texte, motif}}. Seules les clés connues sont admises (une clé mal
# orthographiée serait perdue en silence).
TEXTES_CONNUS = ("mediation",)
TEXTE_LONGUEUR_CONSEILLEE = 900
# V3 (DECISIONS_V3 §A3.6) : section « fiches » = corrections de champs d'une carte, quelle qu'elle soit (fiche
# vérifiée, publication, média) ; valeur null = champ retiré. `faculty` (unité indiquée par la source) est
# accepté en plus de la liste du TL : sans lui, « Pourquoi ce pôle » citait encore l'ancienne unité.
FICHE_CHAMPS_TEXTE = ("description", "affiliation", "faculty", "url")
# V4 (DECISIONS_V4 §B10) : section ÉTENDUE — `people` (personnes vérifiées sur la source, liste de noms), `evidence`
# (« Pourquoi recensé ? »), `subtype`, `confidence` (0–1), `fiabilite_motif` (« pourquoi ce niveau » affiché) et
# `verifie` (true : la fiche a été vérifiée à la main → lève le statut « signal automatique »).
FICHE_CHAMPS_V4 = ("evidence", "fiabilite_motif", "subtype", "people", "confidence", "verifie")
FICHE_CHAMPS = FICHE_CHAMPS_TEXTE + ("year", "date") + FICHE_CHAMPS_V4 + ("motif",)

def _motif_ok(v):
    return isinstance(v.get("motif"), str) and bool(v["motif"].strip())

def _pole_canonique(v):
    """Libellé de pôle utilisable dans une annexe : libellé canonique (ou ancienne valeur normalisable),
    jamais le repli « non identifié »."""
    return isinstance(v, str) and norm_pole(v) is not None

def erreurs_entrees_overrides(d):
    """V3 (DECISIONS_V3 §A3.3) : chaque ENTRÉE des surcharges est contrôlée. Une entrée qui n'est pas un objet,
    une valeur inconnue (pôle, partenaire, thème, type, classe de média) ou un champ mal typé rend l'annexe
    INVALIDE (arrêt, code 1) — avant, l'entrée était ignorée avec une ALERTE et la page publiée perdait la
    correction en silence (csp-237 retombait en GSE). → liste de messages (vide si conforme)."""
    err = []
    ymax = ref_date().year + 1
    types_connus = {nrm(k) for k in TYPE_MAP}
    for s in OV_SECTIONS:
        for k, v in sorted((d.get(s) or {}).items()):
            ou = f"{s}.{k}"
            if not isinstance(v, dict):
                err.append(f"{ou} : entrée de type {type(v).__name__}, objet attendu")
                continue
            if not _motif_ok(v):
                err.append(f"{ou} : « motif » absent ou vide (chaque surcharge est motivée)")
            if s == "poles":
                if not _pole_canonique(v.get("pole")):
                    err.append(f"{ou} : pôle inconnu {v.get('pole')!r}")
                parts = v.get("partenaires", [])
                if not isinstance(parts, list) or not all(_pole_canonique(x) for x in parts):
                    err.append(f"{ou} : partenaires invalides {parts!r} (liste de libellés de pôle attendue)")
            elif s == "themes":
                if not (isinstance(v.get("theme"), str) and v["theme"] in THEME_LABEL):
                    err.append(f"{ou} : thème inconnu {v.get('theme')!r}")
            elif s == "types":
                # V4 (§B7/B10) : `subtype` facultatif (libellé défini dans SOUS_TYPES) ; `type` facultatif s'il y a un
                # sous-type (on ne corrige alors que le sous-type).
                st = v.get("subtype")
                if "type" in v or st is None:
                    if not (isinstance(v.get("type"), str) and nrm(v["type"]) in types_connus):
                        err.append(f"{ou} : type inconnu {v.get('type')!r}")
                if st is not None:
                    aff_t = TYPE_MAP.get(v.get("type")) if isinstance(v.get("type"), str) else None
                    admis = {x for x, _d in SOUS_TYPES.get(aff_t, [])} if aff_t else SOUS_TYPES_VALEURS
                    st = SOUS_TYPES_ALIAS.get(st, st) if isinstance(st, str) else st   # V5 : ancien libellé accepté
                    if not (isinstance(st, str) and st in admis):
                        err.append(f"{ou} : sous-type inconnu {st!r}" + (f" pour le type {aff_t}" if aff_t else "")
                                   + " (valeurs admises : voir SOUS_TYPES)")
            elif s == "medias":
                if v.get("classe", "média") not in ("média", "publication", "exclu"):
                    err.append(f"{ou} : classe de média inconnue {v.get('classe')!r}")
                for f in ("subtype", "categorie"):
                    if f in v and v[f] is not None and not isinstance(v[f], str):
                        err.append(f"{ou} : « {f} » de type {type(v[f]).__name__}, texte attendu")
                if "url" in v and not (isinstance(v["url"], str) and v["url"].startswith("http")):
                    err.append(f"{ou} : « url » invalide {v.get('url')!r}")
                # V5 (§B5.11) : « voir » = id de la carte du projet documenté par ce média retiré (renvoi dans la notice)
                if "voir" in v and not (isinstance(v["voir"], str) and re.fullmatch(r"[\w.\-]+", v["voir"].strip() or "-!")):
                    err.append(f"{ou} : « voir » invalide {v.get('voir')!r} (identifiant de carte attendu)")
            elif s == "textes":
                if k not in TEXTES_CONNUS:
                    err.append(f"{ou} : clé de texte inconnue (admises : {', '.join(TEXTES_CONNUS)})")
                if not (isinstance(v.get("texte"), str) and v["texte"].strip()):
                    err.append(f"{ou} : « texte » absent ou vide")
                inconnus = sorted(set(v) - {"texte", "motif", "inventaire"})
                if inconnus:
                    err.append(f"{ou} : champ(s) inconnu(s) {inconnus} (autorisés : texte, motif, inventaire)")
                # V6 (DECISIONS_V6 §B6, §D7.1) : `inventaire` = activités examinées, publiées dans meta.<clé>.inventaire —
                # liste d'objets {nom, decision, raison, url (http(s) ou null), voir? (id de carte)}.
                inv = v.get("inventaire")
                if "inventaire" in v and not isinstance(inv, list):
                    err.append(f"{ou}.inventaire : liste d'objets attendue")
                for i, it in enumerate(inv if isinstance(inv, list) else []):
                    oi = f"{ou}.inventaire[{i}]"
                    if not isinstance(it, dict):
                        err.append(f"{oi} : entrée de type {type(it).__name__}, objet attendu")
                        continue
                    for f in ("nom", "decision", "raison"):
                        if not (isinstance(it.get(f), str) and it[f].strip()):
                            err.append(f"{oi} : « {f} » absent ou vide")
                    u = it.get("url")
                    if u is not None and not (isinstance(u, str) and re.match(r"https?://", u)):
                        err.append(f"{oi} : « url » invalide {u!r} (http(s) ou null)")
                    if "voir" in it and it["voir"] is not None and not (isinstance(it["voir"], str)
                                                                        and re.fullmatch(r"[\w.\-]+", it["voir"].strip() or "-!")):
                        err.append(f"{oi} : « voir » invalide {it.get('voir')!r} (identifiant de carte attendu)")
                    hors = sorted(set(it) - {"nom", "decision", "raison", "url", "voir"})
                    if hors:
                        err.append(f"{oi} : champ(s) inconnu(s) {hors} (autorisés : nom, decision, raison, url, voir)")
            elif s == "exclusions":
                for f in ("categorie", "garder", "voir"):
                    if f in v and not (isinstance(v[f], str) and v[f].strip()):
                        err.append(f"{ou} : « {f} » invalide {v.get(f)!r}")
                # V4 (§B10) : catégorie CONNUE (libellée dans EXCL_LIBELLES, dont la nouvelle « hors_perimetre ») —
                # une clé inventée s'afficherait telle quelle dans la liste publique des retraits.
                if isinstance(v.get("categorie"), str) and v["categorie"].strip() and v["categorie"] not in EXCL_LIBELLES:
                    err.append(f"{ou} : catégorie inconnue {v['categorie']!r} (admises : "
                               + ", ".join(sorted(EXCL_LIBELLES)) + ")")
            elif s == "noms":
                if not (isinstance(v.get("nom"), str) and v["nom"].strip()) or \
                        not isinstance(v.get("prenom", ""), str):
                    err.append(f"{ou} : « nom » / « prenom » invalides")
            elif s == "alias_personnes":
                if not (isinstance(v.get("nom_canonique"), str) and v["nom_canonique"].strip()):
                    err.append(f"{ou} : « nom_canonique » absent ou invalide")
            elif s == "affiliations":
                if not (isinstance(v.get("affiliation"), str) and v["affiliation"].strip()) or \
                        not isinstance(v.get("source", ""), str):
                    err.append(f"{ou} : « affiliation » / « source » invalides")
            elif s == "fiches":
                inconnus = sorted(set(v) - set(FICHE_CHAMPS))
                if inconnus:
                    err.append(f"{ou} : champ(s) inconnu(s) {inconnus} (autorisés : {', '.join(FICHE_CHAMPS)})")
                if len(set(v) & set(FICHE_CHAMPS[:-1])) == 0:
                    err.append(f"{ou} : aucun champ à corriger")
                for f in FICHE_CHAMPS_TEXTE:
                    if f in v and v[f] is not None and not (isinstance(v[f], str) and v[f].strip()):
                        err.append(f"{ou} : « {f} » doit être un texte non vide ou null")
                if "url" in v and isinstance(v["url"], str) and not v["url"].startswith("http"):
                    err.append(f"{ou} : « url » invalide {v['url']!r}")
                y = v.get("year")
                if "year" in v and y is not None and not (isinstance(y, int) and not isinstance(y, bool)
                                                          and 1900 <= y <= ymax):
                    err.append(f"{ou} : « year » invalide {y!r} (entier 1900–{ymax} ou null)")
                dt = v.get("date")
                if "date" in v and dt is not None and not (isinstance(dt, str) and iso_date(dt)):
                    err.append(f"{ou} : « date » invalide {dt!r} (AAAA-MM-JJ ou null)")
                # V4 (§B10) : champs étendus
                for f in ("evidence", "fiabilite_motif"):
                    if f in v and v[f] is not None and not (isinstance(v[f], str) and v[f].strip()):
                        err.append(f"{ou} : « {f} » doit être un texte non vide ou null")
                if "subtype" in v and v["subtype"] is not None and not (isinstance(v["subtype"], str)
                                                                        and SOUS_TYPES_ALIAS.get(v["subtype"], v["subtype"])
                                                                        in SOUS_TYPES_VALEURS):
                    err.append(f"{ou} : « subtype » inconnu {v['subtype']!r} (valeurs admises : voir SOUS_TYPES)")
                pp = v.get("people")
                if "people" in v and pp is not None and not (isinstance(pp, list) and
                                                             all(isinstance(x, str) and x.strip() for x in pp)):
                    err.append(f"{ou} : « people » doit être une liste de noms (textes non vides) ou null")
                cf = v.get("confidence")
                if "confidence" in v and not (isinstance(cf, (int, float)) and not isinstance(cf, bool) and 0 <= cf <= 1):
                    err.append(f"{ou} : « confidence » invalide {cf!r} (nombre entre 0 et 1)")
                if "verifie" in v and not isinstance(v["verifie"], bool):
                    err.append(f"{ou} : « verifie » invalide {v['verifie']!r} (true ou false)")
    # V4 (DECISIONS_V4 §B6) : section « lexique » = {"ajouts": [{theme, terme, titre_seulement?, liste?, motif}],
    # "retraits": [{theme, terme, motif}]} (listes, pas {id: …}).
    lx = d.get("lexique")
    if lx is not None:
        if not isinstance(lx, dict):
            err.append(f"lexique : section de type {type(lx).__name__}, objet {{ajouts, retraits}} attendu")
        else:
            for sens in sorted(set(lx) - {"ajouts", "retraits", "_meta"}):
                err.append(f"lexique.{sens} : clé inconnue (ajouts ou retraits attendus)")
            for sens in ("ajouts", "retraits"):
                L = lx.get(sens, [])
                if not isinstance(L, list):
                    err.append(f"lexique.{sens} : liste attendue")
                    continue
                for i, it in enumerate(L):
                    ou = f"lexique.{sens}[{i}]"
                    if not isinstance(it, dict):
                        err.append(f"{ou} : entrée de type {type(it).__name__}, objet attendu")
                        continue
                    if not _motif_ok(it):
                        err.append(f"{ou} : « motif » absent ou vide (chaque surcharge est motivée)")
                    if not (isinstance(it.get("theme"), str) and it["theme"] in THEME_LABEL and it["theme"] != "autres"):
                        err.append(f"{ou} : thème inconnu {it.get('theme')!r} (autres exclu : il n'a pas de mots-clés)")
                    if not (isinstance(it.get("terme"), str) and len(nrm(it["terme"])) >= 2):
                        err.append(f"{ou} : « terme » absent ou trop court {it.get('terme')!r}")
                    if "titre_seulement" in it and not isinstance(it["titre_seulement"], bool):
                        err.append(f"{ou} : « titre_seulement » doit valoir true ou false")
                    if "liste" in it and it["liste"] not in ("coeur", "methode"):
                        err.append(f"{ou} : « liste » invalide {it.get('liste')!r} (coeur ou methode, thème formes)")
    return err

def valider_overrides(d):
    """Schéma de retours_scp_overrides.json : racine dict, chaque section connue = dict {id: dict}, et
    (V3) chaque entrée conforme au format de sa section (voir `_meta.format`)."""
    if not isinstance(d, dict):
        return f"racine de type {type(d).__name__}, dict attendu"
    for s in OV_SECTIONS:
        if s in d and not isinstance(d[s], dict):
            return f"section « {s} » de type {type(d[s]).__name__}, dict attendu"
    err = erreurs_entrees_overrides(d)
    if err:
        return f"{len(err)} entrée(s) invalide(s) : " + " ; ".join(err[:6]) + (" ; …" if len(err) > 6 else "")
    return None

STATUTS_CONNUS = {"en cours": "en cours", "terminé": "terminé", "termine": "terminé", "à venir": "à venir",
                  "a venir": "à venir"}
STATUTS_NON_DETERMINES = (None, "", "null", "non déterminé", "non determine")

def valider_statuts(d):
    """Schéma de statuts_projets.json : racine dict avec « projets » = dict {id: dict} ; V3 : chaque entrée
    est un objet, son statut est connu (en cours | terminé | à venir | null), ses dates sont AAAA-MM-JJ."""
    if not isinstance(d, dict):
        return f"racine de type {type(d).__name__}, dict attendu"
    if not isinstance(d.get("projets"), dict):
        return f"« projets » de type {type(d.get('projets')).__name__}, dict attendu"
    err = []
    for k, v in sorted(d["projets"].items()):
        if not isinstance(v, dict):
            err.append(f"{k} : entrée de type {type(v).__name__}, objet attendu")
            continue
        s0 = v.get("statut")
        if not (s0 in STATUTS_NON_DETERMINES or (isinstance(s0, str) and s0.strip().lower() in STATUTS_CONNUS)):
            err.append(f"{k} : statut inconnu {s0!r}")
        for f in ("periode", "source", "url"):
            if v.get(f) is not None and not isinstance(v.get(f), str):
                err.append(f"{k} : « {f} » de type {type(v.get(f)).__name__}, texte attendu")
        for f in ("debut", "fin", "verifie_le"):
            if v.get(f) and not (isinstance(v.get(f), str) and iso_date(v.get(f))):
                err.append(f"{k} : date « {f} » invalide {v.get(f)!r} (AAAA-MM-JJ attendu)")
    if err:
        return f"{len(err)} entrée(s) invalide(s) : " + " ; ".join(err[:6]) + (" ; …" if len(err) > 6 else "")
    return None

def valider_poles_publications(d):
    """Schéma de poles_publications.json (annexe produite par E, DECISIONS_V3 §A3.13) :
    {"_meta": {...}, "publications": {id de carte: {pole, partenaires?, auteurs_unil?, affiliations, source?, doi?}}}."""
    if not isinstance(d, dict):
        return f"racine de type {type(d).__name__}, dict attendu"
    if not isinstance(d.get("publications"), dict):
        return f"« publications » de type {type(d.get('publications')).__name__}, dict attendu"
    err = []
    txts = lambda L: isinstance(L, list) and all(isinstance(x, str) and x.strip() for x in L)
    for k, v in sorted(d["publications"].items()):
        if not isinstance(v, dict):
            err.append(f"{k} : entrée de type {type(v).__name__}, objet attendu")
            continue
        if not _pole_canonique(v.get("pole")):
            err.append(f"{k} : pôle inconnu {v.get('pole')!r}")
        if not (isinstance(v.get("partenaires", []), list) and all(_pole_canonique(x) for x in v.get("partenaires", []))):
            err.append(f"{k} : partenaires invalides {v.get('partenaires')!r}")
        if not (txts(v.get("affiliations")) and v["affiliations"]):
            err.append(f"{k} : « affiliations » doit être une liste non vide de textes")
        if not txts(v.get("auteurs_unil", [])):
            err.append(f"{k} : « auteurs_unil » doit être une liste de textes")
        for f in ("source", "doi"):
            if v.get(f) is not None and not isinstance(v.get(f), str):
                err.append(f"{k} : « {f} » de type {type(v.get(f)).__name__}, texte attendu")
    if err:
        return f"{len(err)} entrée(s) invalide(s) : " + " ; ".join(err[:6]) + (" ; …" if len(err) > 6 else "")
    return None

# --- Normalisation DÉFENSIVE des items récoltés : un champ mal typé (auteurs en chaîne, URL en
#     liste, nombre à la place d'un texte…) ne doit ni faire tomber le cron ni faire perdre en silence
#     une personne ou un pôle. On corrige la forme, jamais le fond.
def as_str(v):
    """Texte ou None : liste → 1re chaîne non vide (URL en tableau) ; nombre → texte ; autre → None."""
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        for x in v:
            if isinstance(x, str) and x.strip():
                return x
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return None

def as_names(v):
    """Liste de noms : chaîne « A ; B » → [A, B] (le « ; » sépare des personnes, la virgule peut être
    celle de « Nom, Prénom ») ; liste → ses chaînes ; tout autre type (nombre, dict) → []."""
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("[") and s.endswith("]"):
            return as_list(s)
        return [x.strip() for x in re.split(r"\s*[;|]\s*", s) if x.strip()]
    if isinstance(v, (list, tuple)):
        return [x.strip() for x in v if isinstance(x, str) and x.strip()]
    return []

def as_year(v):
    """Année entière ou None (« 2021 », 2021.0, « 2021-05-03 » acceptés)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        m = re.match(r"\s*(\d{4})\b", v)
        return int(m.group(1)) if m else None
    return None

def norm_item(x, champs_texte, champs_noms=(), champs_listes=()):
    """Copie normalisée d'un item de source (dict) : textes → str/None, noms → liste, listes → liste."""
    y = dict(x)
    for f in champs_texte:
        if f in y and y[f] is not None and not isinstance(y[f], str):
            y[f] = as_str(y[f])
    for f in champs_noms:
        if f in y:
            y[f] = as_names(y[f])
    for f in champs_listes:
        if f in y and not isinstance(y[f], list):
            y[f] = [y[f]] if isinstance(y[f], str) and y[f] else []
        if f in y:
            y[f] = [s for s in y[f] if isinstance(s, str)]
    if "year" in y:
        y["year"] = as_year(y["year"])
    return y

# =====================================================================================
# §1 TYPES — 6 types d'affichage
# =====================================================================================
# Clé = type « de travail » (catégorie source, éventuellement surchargée) → type d'affichage.
TYPE_MAP = {"projet": "projet", "financement": "projet",
            "unité": "structure", "infrastructure": "structure", "dispositif": "structure",
            "initiative": "structure", "réseau": "structure", "structure": "structure",   # (type d'affichage écrit tel quel)
            "personne": "personne", "chercheur·e": "personne",
            "publication": "publication", "production": "publication",
            "média": "média", "formation": "formation"}
# V4 (DECISIONS_V4 §B7) : plus de sous-type « initiative » (non défini, jugé « pas très clair ») — une ancienne
# initiative devient « événement / rencontre » si c'en est un (règle RX_EVENEMENT), sinon « dispositif » (repli défini).
STRUCT_SUB = {"unité": "unité", "infrastructure": "infrastructure / plateforme", "dispositif": "dispositif",
              "initiative": "dispositif", "réseau": "réseau"}
# Infrastructure qui est un OUTIL (code, données, application, plateforme en ligne), pas une organisation (V3).
# Mots des sous-types (outil, événement) : defaults/subtypes.toml (vocab.py), sur texte normalisé (sans accents).
import vocab as _vocab
# Infrastructure qui est un OUTIL (code, données, application, plateforme en ligne), pas une organisation.
RX_OUTIL = re.compile(r"\b(" + _vocab.alt("subtypes", "tool") + r")\b")
# ÉVÉNEMENT / RENCONTRE : structure dont le NOM désigne une conférence, une journée, une rencontre ou une série de
# rencontres, ou dont la DESCRIPTION commence par le dire (« Journée co-organisée par… », « Eine Tagung… »).
RX_EVENEMENT = re.compile(r"\b(" + _vocab.alt("subtypes", "event", "name") + r")\b")
RX_EVENEMENT_DESC = re.compile(r"(?:" + _vocab.alt("subtypes", "event", "description") + r")")
# Sous-types publiés (meta.types[].subtypes = [{valeur, description}], seulement ceux réellement portés par une
# carte) et seuls admis dans les surcharges (`types.subtype`, `fiches.subtype`). Définitions de D2 (DECISIONS_V4 §D2 :
# _frag/D2.json, lignes « DEFINITION » du rapport, 24.09.2026) — texte seulement, réécrivable ici.
SOUS_TYPES = {
    "projet": [
        ("subside FNS",
         "Projet financé par un subside du Fonds national suisse, quel que soit l'instrument (encouragement de projets, Agora, Sinergia, PNR, Doc.CH, SOR4D / r4d, Scientific Exchanges pour une conférence, subside préparatoire PPI…), attesté par sa fiche publique data.snf.ch, qui donne aussi la période et l'état du subside. Remplace l'ancien libellé « subside / financement »."),
        ("projet européen",
         "Projet financé par un programme-cadre de l'Union européenne (FP6, Horizon 2020, Horizon Europe, IMI…), attesté par sa fiche CORDIS, qui donne la période ; l'institution ou un de ses hôpitaux universitaires y est participant ou partenaire."),
    ],
    "structure": [
        ("unité",
         "Entité organisationnelle permanente d'une institution (université, hôpitaux universitaires…) — laboratoire, groupe de recherche, centre, chaire, observatoire ou unité de service — dotée d'une équipe, qui mène ou accompagne des recherches participatives. Ex. : un centre de sciences citoyennes, un laboratoire ou une chaire qui mène des recherches participatives."),
        ("infrastructure / plateforme",
         "Ressource durable mise à disposition pour produire ou partager des connaissances avec des non-scientifiques : plateforme de mise en relation entre chercheur·es et partenaires de terrain, plateforme ou application en ligne, portail ou base de données, code, lieu (station de terrain). Ex. : plateforme de projets citoyens, Cochrane Crowd, portail de données participatif."),
        ("dispositif",
         "Mécanisme organisé et durable qui fait participer des personnes non académiques ou soutient des projets participatifs, sans être une organisation : comité ou conseil de patient·es ou d'usager·ères, assemblée citoyenne, programme d'accompagnement, fonds ou appel à projets, outil de décision partagée utilisé dans les soins, méthode d'action communautaire. Ex. : comité de patient·es d'un hôpital, assemblée citoyenne, programme d'accompagnement de projets."),
        ("réseau",
         "Regroupement durable d'organisations ou de personnes, membres ou signataires, qui promeut la recherche participative ou les sciences citoyennes et dont une entité de l'institution ou d'un hôpital universitaire est membre ou animatrice. Ex. : Schweiz forscht, Citizen Science Network Switzerland, European Citizen Science Association (ECSA)."),
        ("événement / rencontre",
         "Conférence, journée, forum citoyen ou série de rencontres, daté (ponctuel ou récurrent), qui réunit chercheur·es et public autour de la recherche participative ; c'en est un temps fort, pas une structure permanente. Ex. : CitSciHelvetia, une journée ou un festival de la science citoyenne."),
        # V5 (DECISIONS_V5 §B5.6) : « partenaire externe » renommé « organisation partenaire », pour ne plus se confondre
        # avec le périmètre « Partenaire externe » ni avec le pôle « Partenaires externes ».
        ("organisation partenaire",
         "Organisation extérieure à l'institution et à ses hôpitaux universitaires (association, fondation, ONG, haute école, administration, musée, collectif…) recensée parce qu'elle est partenaire nommée d'au moins une ressource de la cartographie, ou partenaire de terrain d'un projet mené par une personne recensée (co-requérante, terrain, co-organisatrice ou bailleur de fonds) ; elle ne mène pas forcément elle-même de recherche participative. Sa fiche la relie (« En lien ») aux ressources qui la citent, à celles dont elle est partenaire et aux personnes recensées avec qui elle mène ce projet. Ce sous-type décrit ce qu'est la fiche ; il ne se confond ni avec le périmètre « Partenaire externe » (ressource menée par une organisation hors de l'institution), ni avec le pôle « Partenaires externes » (toute ressource où une telle organisation est impliquée). Ex. : une autre haute école, une association de protection de la nature, une ville ou un canton."),
    ],
    "personne": [],
    "publication": [
        ("article",
         "Texte savant publié — article de revue, chapitre ou ouvrage (valeur par défaut des publications)."),
        ("jeu de données",
         "Données de recherche déposées dans un entrepôt (Zenodo, entrepôt institutionnel…), souvent produites avec les participant·es."),
        ("code",
         "Code informatique publié (GitHub, GitLab…) qui traite ou visualise des données participatives."),
        ("préprint",
         "Version d'un article diffusée avant évaluation par les pairs (bioRxiv, medRxiv, Research Square, OSF…)."),
        ("rapport",
         "Rapport, recommandations, note de synthèse (policy brief) ou boîte à outils publiés par une équipe ou une institution."),
        ("thèse",
         "Thèse de doctorat."),
        ("mémoire",
         "Mémoire de master ou de fin d'études."),
        ("création",
         "Œuvre issue d'une démarche participative ou de recherche-création (théâtre sonore, performance, exposition, film). Ex. : Toxicorama, « La montagne parle ! »."),
        ("ressource",
         "Outil, jeu, guide, protocole ou matériel réutilisable issu d'une recherche participative, ou captation publiée. Ex. : jeu PANORAMA, échelle P-PSY35, matériaux du mini-public délibératif au Népal."),
    ],
    "média": [
        ("presse",
         "Article d'un journal ou d'un site d'information (quotidien, hebdomadaire, agence)."),
        ("radio",
         "Émission ou chronique de radio."),
        ("télévision",
         "Reportage ou émission de télévision."),
        ("podcast",
         "Podcast éditorial produit par un média (les podcasts institutionnels de promotion ne sont pas retenus)."),
        ("vidéo",
         "Vidéo éditoriale d'un média (les captations institutionnelles ne sont pas retenues)."),
        ("magazine",
         "Article d'un magazine grand public (les magazines institutionnels ne sont pas retenus)."),
    ],
    "formation": [
        ("formation continue",
         "Certificat ou cours de formation continue (CAS, DAS…) destiné aux professionnel·les."),
        ("école d'été",
         "École d'été (ou d'hiver) de quelques jours pour étudiant·es, doctorant·es et jeunes chercheur·es."),
        # V6 (DECISIONS_V6 §B6.6) : « cours » → « cours / module », défini ; un cours crédité (ECTS) intégré à un cursus en
        # relève (csp-284 BIP CIVIS, 3 ECTS, était « formation » = « Autre formation courte », contraire à cette définition).
        ("cours / module",
         "Cours ou module d'enseignement : crédité (ECTS) et intégré à un cursus — bachelor, master, programme intensif d'une "
         "alliance universitaire comme CIVIS —, ou cours en ligne en accès libre."),
        ("atelier",
         "Atelier régulier de formation entre pairs."),
        ("formation",
         "Autre formation courte (journée ou demi-journées) qui ne relève pas des sous-types précédents."),
    ],
}
SOUS_TYPES_VALEURS = {v for L in SOUS_TYPES.values() for v, _d in L}
# V5 : anciens libellés de sous-type encore admis dans les surcharges (convertis) — un fragment écrit avant le renommage
# ne fait pas tomber le build.
SOUS_TYPES_ALIAS = {"partenaire externe": "organisation partenaire", "cours": "cours / module"}   # V6 : « cours » renommé
SUB_ORGA = "organisation partenaire"
META_TYPES = [
    {"key": "projet", "label": "Projet", "plural": "Projets",
     "description": "Projets de recherche participative en cours ou passés, y compris les subsides (FNS, UE, "
                    "fondations…) qui financent un projet. "
                    "Sous-type « subside FNS » ou « projet européen » quand le financement est attesté par la fiche "
                    "publique du bailleur (data.snf.ch, CORDIS) ; les projets financés autrement ("
                    "fondations, mandats publics, Promotion Santé Suisse…) ou dont le financement n'est pas "
                    "documenté n'ont pas de sous-type."},
    {"key": "structure", "label": "Structure", "plural": "Structures & dispositifs",
     # V5 (DECISIONS_V5 §B5.6) : la répartition des anciennes « initiatives » n'est plus affirmée ici — elle est CALCULÉE
     # sur les données à chaque build et ajoutée à la fin de cette description (phrase_initiatives, dans main()).
     "description": "Ce qui organise, accueille ou soutient la recherche participative : unités, infrastructures et "
                    "plateformes, dispositifs, réseaux, événements et rencontres, organisations partenaires (fusion "
                    "des anciennes catégories Unités, Infrastructures, Dispositifs, Initiatives et Réseaux)."},
    {"key": "personne", "label": "Personne", "plural": "Personnes",
     "description": "Chercheur·es et professionnel·les impliqué·es dans des activités de sciences citoyennes et "
                    "participatives (fiches vérifiées lors des passes de jugement)."},
    {"key": "publication", "label": "Publication", "plural": "Publications",
     "description": "Articles, ouvrages, rapports, thèses, mémoires, jeux de données, codes et ressources issus d'une "
                    "recherche participative ou portant sur elle (l'ancienne catégorie « Productions » y est fondue ; "
                    "les articles savants repérés par la veille médias y sont reclassés)."},
    {"key": "média", "label": "Média", "plural": "Médias",
     "description": "Uniquement de vrais passages médias : presse, radio, télévision, podcast et vidéo éditoriaux, "
                    "magazine. Les pages institutionnelles, agendas, blogs de projet, captations et posts de réseaux "
                    "sociaux ne sont pas retenus (comptés dans les exclusions)."},
    # V4 (DECISIONS_V4 §B11) : la participation citoyenne comme OBJET d'étude est un critère d'inclusion (csp-046,
    # csp-008 gardées par D2) — la définition affichée le dit.
    {"key": "formation", "label": "Formation", "plural": "Formations",
     "description": "Formations dédiées à la recherche participative, aux sciences citoyennes ou à la participation "
                    "citoyenne comme objet d'étude (CAS, écoles d'été, cours, ateliers). Les cours dont ce n'est pas "
                    "le sujet ne sont pas retenus."},
]
TYPE_ORDER = [t["key"] for t in META_TYPES]

# =====================================================================================
# §2 PÔLES — liste FERMÉE, attribution « porteur d'abord »
# =====================================================================================
# Les pôles sont les unités de l'institution (instance.toml [[units]], units.py), plus « Partenaires externes » et le repli
# « <nom court> – rattachement non identifié ».
import units as _units                          # unités de l'institution : instance.toml [[units]] (units.py)
INST = _units.SHORT                            # nom court de l'institution (par ex. « ABC ») : périmètre, textes
P_EXT = _units.EXTERNAL
P_NI = _units.UNIDENTIFIED
P_HOP = _units.HOSPITAL                        # hôpitaux universitaires (unité qui a une faculté de rattachement), ou None
P_MED = _units.ACADEMIC_HOME                   # faculté de rattachement des hôpitaux (règle faculté – hôpital), ou None
# Noms de la règle faculté de médecine – hôpital universitaire (« FBM » dans les textes de version)
P_FBM = P_MED
P_CHUV = P_UNISANTE = P_HOP
META_POLES = _units.meta_poles()
POLE_KEYS = {p_["label"]: p_["key"] for p_ in META_POLES}
POLE_LABELS = [p["label"] for p in META_POLES]
POLE_ORDER = {p: i for i, p in enumerate(POLE_LABELS)}
# Pôles de l'institution (facultés et centres, sans les hôpitaux) — nom gardé de l'instance d'origine.
POLES_UNIL = set(_units.INSTITUTION_UNITS)
# Règle faculté de médecine – hôpital universitaire (« règle FBM » de l'instance d'origine, même structure), publiée seule
# dans meta.poles_regle_fbm (citée telle quelle par l'aide) et dans meta.poles_regle.
# Variables des règles publiées (meta.instance.vars) : noms tirés d'instance.toml, les mêmes dans toutes les langues ;
# l'interface y ajoute {home}, libellé de la faculté de rattachement dans la langue choisie.
_home_u = next((u for u in _units.UNITS if _units._home and u["id"] == _units._home), {})
RULE_VARS = {"inst": INST, "home": P_MED or "", "home_id": _units._home or "",
             "home_names": ", ".join(_home_u.get("faculty_names") or []),
             "hospitals": ", ".join(o.name for o in _units.HOSPITAL_ORGS),
             "examples": ", ".join([next((t for t in u.get("terms") or [] if " " in t), "") for u in _units.UNITS
                                    if u["id"] not in _units.HOSPITAL_IDS and u.get("kind", "faculty") == "faculty"][:3]
                                   + [o.name for o in _units.HOSPITAL_ORGS][:1])}
RULE_VARS["examples"] = ", ".join(x for x in RULE_VARS["examples"].split(", ") if x)
# listes du vocabulaire citées par la règle des thèmes (defaults/themes.toml, media.toml) : les mêmes dans toutes les langues
RULE_VARS.update(env_strong=", ".join(_vocab.terms("themes", "env", "strong")),
                 env_strong_whole=", ".join(f"« {t} »" for t in _vocab.terms("themes", "env", "strong_whole")),
                 env_ambiguous=", ".join(_vocab.terms("themes", "env", "ambiguous")),
                 archives=", ".join(_vocab.terms("media", "press_archives") + _vocab.terms("media", "scholarly_hosts")[:1]))
def _regle(modele):
    return re.sub(r"\{(\w+)\}", lambda m: str(RULE_VARS.get(m.group(1), m.group(0))), modele)
POLE_REGLE_FBM_MODELE = ("{home} citée par son nom (« {home_names} »), sans unité précise, avec un hôpital universitaire "
                         "({hospitals}), dans la faculté ou dans l'affiliation, quel que soit l'ordre des mots : l'hôpital "
                         "porte la ressource et la {home}, sa faculté de rattachement académique, est toujours ajoutée comme "
                         "partenaire. Si un institut précis de la faculté est cité en premier, c'est la {home} qui porte, et "
                         "l'hôpital est partenaire.")
# Sans hôpital universitaire dans les unités, la règle n'existe pas.
POLE_REGLE_FBM = _regle(POLE_REGLE_FBM_MODELE) if (P_HOP and P_MED) else ""
POLE_REGLE_MODELE = ("Pôle porteur = 1re source concluante, dans cet ordre : (1) attribution vérifiée à la main (« Attribution vérifiée : … », "
              "avec son motif et sa source) ; (2) unité porteuse de la fiche (champ « faculté ») ; (3) 1er rattachement de "
              "l'affiliation ; (4) reste de l'affiliation ; (5) « porté par / coordonné par / rattaché à … » dans la "
              "description ; (6) personne recensée (fiche personne ou liste des chercheur·es suivi·es, requérant·e d'un "
              "subside FNS, auteur·e reconnu·e d'une publication) — si la fiche indique elle-même l'unité de cette personne "
              "pour cette ressource, l'unité indiquée prime ; (6b) publication : affiliation {inst} déclarée par ses auteur·es "
              "dans la publication elle-même (OpenAlex) ; (6c) subside : liste automatique « Institutions détectées », "
              "seulement si aucune personne requérante n'est reconnue ; (6d) publication ou média sans auteur·e reconnu·e ni "
              "affiliation déclarée : ressource recensée dont il est issu ou qu'il cite ; (7) institution ; (8) repli "
              "« rattachement non identifié ». "
              "{fbm} "
              "Dans un même champ, la 1re mention (position) l'emporte. Exception (porteur externe) : si la description, "
              "l'affiliation ou l'unité indiquée dit qu'une organisation externe a organisé, piloté, coordonné ou porté la "
              "ressource alors que l'affiliation ne nomme que l'équipe {inst} partenaire, le porteur est « Partenaires externes » "
              "et l'équipe {inst} est partenaire. Organisation externe nommée (autre haute école, association, "
              "ville, canton, fondation, musée… — hors {inst} et ses hôpitaux universitaires) : le pôle « Partenaires externes » "
              "est ajouté comme partenaire, sans changer le porteur, et « Pourquoi ce pôle » cite l'organisation ; une "
              "mention générique au pluriel ne nomme aucune organisation, et les bailleurs publics de la recherche (FNS, "
              "Innosuisse, Union européenne) ne sont pas des partenaires. Les autres pôles cités sont partenaires : le "
              "filtre « Pôle » et l'Analyse comptent l'implication (porteur ou partenaire). Pour une personne, le pôle est "
              "son rattachement (pas un « porteur ») ; une affiliation tirée d'OpenAlex, non vérifiée, n'est pas utilisée.")
# règle publiée : sans hôpital, la phrase de la règle faculté – hôpital disparaît
POLE_REGLE = re.sub(r"\s+", " ", _regle(POLE_REGLE_MODELE.replace("{fbm}", POLE_REGLE_FBM))).strip()

# Table de mots-clés → pôle. Motifs écrits sur le texte NORMALISÉ (minuscules, sans accents,
# ponctuation → espace). Force 2 = mention d'une unité précise ; force 1 = mention GÉNÉRIQUE
# (« Direction », « Rectorat », « médecine »…) qui ne sert qu'à défaut de mieux et ne crée jamais de
# partenaire. Rattachements vérifiés sur le site de l'institution d'origine le 2026-09-23 (cf. NOTES_EQUIPE.md) : DEE → FBM ;
# ESC et IDHEAP (et ses unités « Management de l'information », « Gestion des ressources humaines »,
# « Inégalités et intégration », « Politiques publiques et durabilité ») → FDCA ; CIRE hébergé par la
# FTSR ; Centre NUCLEUS et CIEL → Lettres ; Centre de compétences en durabilité → Rectorat.
# V2 (DECISIONS_V2 §A2.3) : « Interface étudiant·es » et l'« atelier transfacultaire » sont menés par
# l'USCP du Service de la recherche → Services centraux ; « Pyxis » est un lieu de la Ville de X
# (partenaire), pas le ColLaboratoire ; « comptoir » (une foire) et « notrehistoire » (plateforme
# RTS/FONSART) ne désignent pas la Faculté des Lettres ; « archéologie » seul est un indice FAIBLE
# (l'« Office cantonal d'archéologie du Valais » n'est pas la Faculté des Lettres).
# Table mots-clés → pôle : termes des unités (instance.toml [[units]] terms / weak_terms) puis organisations externes
# (instance.toml [recognition], defaults/units.toml). Force 2 = mention d'une unité précise ; force 1 = mention générique,
# qui ne sert qu'à défaut de mieux et ne crée jamais de partenaire (units.py).
POLE_RULES = _units.pole_rules()
_POLE_RX = [(re.compile(r"(?<![a-z0-9])(?:" + pat + r")"), (pl if isinstance(pl, tuple) else (pl,)), f)
            for pat, pl, f in POLE_RULES]

# V6 (DECISIONS_V6 §B6.1) : ORGANISATIONS EXTERNES NOMMÉES. Dès que la faculté, l'affiliation (y compris entre parenthèses)
# ou un motif « partenaires : … / en collaboration avec … » de la description nomme une organisation extérieure à l'institution d'origine, au
# hôpital universitaire, à centre universitaire de santé et à centre associé, le pôle « Partenaires externes » est ajouté aux pôles de la ressource (partenaire), sans changer
# le porteur. Avant : seules les mentions de la table des pôles HORS parenthèses comptaient — « partenaires (HEIG-VD, institution,
# Swiss LGBTIQ+ Panel) » (csp-172), « Université de Tel-Aviv » (csp-072), « Conexkt Sàrl » (csp-208), « Université Savoie
# Mont Blanc » (csp-240), « Swiss Biobanking Platform » (csp-026), « SIB Swiss Institute of Bioinformatics » (csp-275,
# csp-912986814), « EPFL-Idiap » (csp-328)… restaient sans ce pôle (ECARTS_V5, P18/P20). Motifs sur le texte normalisé (nrm) ;
# une mention GÉNÉRIQUE au pluriel (« des universités », « autres hautes écoles ») ne nomme aucune organisation. Les bailleurs
# publics de la recherche (FNS, Innosuisse, Union européenne) ne sont pas des partenaires : ils ne figurent pas ici (le
# sous-type « subside FNS » / « projet européen » dit déjà le financement) ; une fondation privée qui finance est nommée.
ORG_EXTERNE_MOTIFS = _units.external_patterns()     # defaults/units.toml et instance.toml [recognition] (units.py)
# Noms de l'institution (listes, instance.toml) : masqués avant de chercher une organisation externe (« University of
# X » n'est pas une université externe pour l'institution ; « une autre université » l'est).
RX_NOMS_PROPRES = _units.names_rx(_units.OWN)
RX_ORG_EXTERNE = re.compile(r"(?<![a-z0-9])(?:" + "|".join(ORG_EXTERNE_MOTIFS) + r")(?![a-z0-9])")

def orgs_externes(text):
    """V6 (§B6.1) : mentions d'organisations EXTERNES dans `text` (texte brut) → [(position, mention normalisée)], en
    comptant aussi celles de la table des pôles qui désignent « Partenaires externes » (entre parenthèses comprises)."""
    t = nrm(text)
    if not t:
        return []
    t = RX_NOMS_PROPRES.sub(lambda m: " " * len(m.group(0)), t)
    out = [(m.start(), m.group(0)) for m in RX_ORG_EXTERNE.finditer(t)]
    vus = {x[1] for x in out}
    for h in find_poles(text):
        if h["force"] == 2 and h["poles"][0] == "Partenaires externes":
            txt = nrm(h["txt"])
            if txt and txt not in vus:
                m = re.search(r"(?<![a-z0-9])" + re.escape(txt), t)
                out.append((m.start() if m else -1, txt))
    return sorted(out, key=lambda x: (x[0] < 0, x[0], x[1]))

# V6 (§B6.1) : rôle de PARTENAIRE déclaré pour l'équipe institution d'origine / hôpital universitaire / centre universitaire de santé / centre associé dans la faculté ou l'affiliation
# (« hôpital universitaire participant », « partenaire associé », « co-pilote du WP4 », « membre du consortium ») — texte normalisé.
RX_ROLE_PARTENAIRE = re.compile(r"(?<![a-z0-9])(?:" + _vocab.alt("organisations", "partner_role") + r")(?![a-z0-9])")
# Mention de l'institution (ou d'un de ses hôpitaux universitaires) avant l'organisation externe après « porté par… ».
RX_MENTION_INTERNE = RX_NOMS_PROPRES

# Mots et tournures des organisations : defaults/organisations.toml (vocab.py)
_ORG_GENERIQUE = set(_vocab.terms("organisations", "generic_names"))
_CITE_TETE = re.compile(r"^(?:" + _vocab.alt("organisations", "cite_heads") + r")+", re.I)
_MOTS_GENERIQUES_CITE = set(_vocab.terms("organisations", "generic_cite_words"))
_LIAISONS = set(_vocab.terms("organisations", "linking_words"))

def cite_mention(raw):
    """V8 (validation V7) : nom de la 1re organisation externe tel qu'écrit dans une phrase de description — son mot-clé, les
    mots en capitale qui le suivent (« syndicat SEV », « Université de La Havane », « Université d'Ottawa ») et, pour un mot
    générique, ceux qui le précèdent (« SAJIDA Foundation ») ; la ponctuation arrête le nom (« HESAV, IfaM Berne » → « HESAV »,
    « unité PSPS (Promotion… » → « unité PSPS ») ; « Côté IUCN par Gretchen Walters » → « IUCN »."""
    raw = raw or ""
    ext = orgs_externes(raw)
    if not ext:
        return None
    toks = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"[\wÀ-ÿ·+’'-]+|[(),;:/]", raw)]
    mots = [(k, a, b, w) for k, (a, b, w) in enumerate(toks) if not re.fullmatch(r"[(),;:/]", w)]
    plat = [(n, t) for n, (_k, _a, _b, w) in enumerate(mots) for t in nrm(w).split()]
    seq = [t for _n, t in plat]
    maj = lambda w: w[:1].isupper() or w[:1].isdigit() or (w[:2].lower() in ("d'", "d’", "l'", "l’") and w[2:3].isupper())
    for _pos, men in ext:
        mt = men.split()
        for j in range(len(seq) - len(mt) + 1):
            if seq[j:j + len(mt)] != mt:
                continue
            a, b = plat[j][0], plat[j + len(mt) - 1][0]           # indices dans `mots` (inclus)
            contigu = lambda n1, n2: mots[n2][0] == mots[n1][0] + 1   # aucun signe de ponctuation entre deux mots
            # un nom qui finit sur une liaison (« Direction générale de ») continue sur le mot suivant
            while b + 1 < len(mots) and contigu(b, b + 1) and nrm(mots[b][3]) in _LIAISONS | {"d", "l"}:
                b += 1
            while b + 1 < len(mots) and contigu(b, b + 1):
                nxt = mots[b + 1][3]
                if maj(nxt):
                    b += 1
                elif nrm(nxt) in _LIAISONS and b + 2 < len(mots) and contigu(b + 1, b + 2) and maj(mots[b + 2][3]) \
                        and not (nrm(nxt) == "et" and orgs_externes(mots[b + 2][3])):   # « … et l'Associazione » : 2e organisation
                    b += 2
                else:
                    break
            if men in _MOTS_GENERIQUES_CITE:
                while a > 0 and contigu(a - 1, a) and mots[a - 1][3][:1].isupper() and nrm(mots[a - 1][3]) not in _LIAISONS:
                    a -= 1
            elif re.match(r"(?:villes?|communes?|canton|etat|regions?) ", men):
                # collectivité précédée du nom du service (« Archives de la Ville de X »)
                k = a
                while k > 0 and contigu(k - 1, k) and nrm(mots[k - 1][3]) in ("de", "du", "des", "la", "le", "l", "d"):
                    k -= 1
                if k < a and k > 0 and contigu(k - 1, k) and mots[k - 1][3][:1].isupper():
                    a = k - 1
            cite = raw[mots[a][1]:mots[b][2]].strip(" ,;:")
            cite = re.sub(r"^(?:[LlDd]['’]\s*|(?:La|Le|Les|la|le|les)\s+(?=[A-ZÀ-Ý]))", "", cite)
            return short(cite[:1].upper() + cite[1:], 60) if cite else None
    return None

def segment_cite(raw, mention=None, couper=False):
    """Segment BRUT (tel qu'écrit dans la fiche) où figure la 1re organisation externe : pour la citer dans « Pourquoi ce
    pôle » (« Swiss Biobanking Platform », « Conexkt Sàrl », « Université de Tel-Aviv »). Séparateurs de liste, tirets,
    deux-points et parenthèses découpent ; les amorces (« partenaires : », « en collaboration avec la ») sont retirées."""
    segs = [x.strip(" .") for x in re.split(r"\s*[;,+/():]\s*|\s+[—–·-]\s+", raw or "")]
    segs = [x for x in segs if x and orgs_externes(x)]
    # (un titre de fonction — « Ancien professeur HES ordinaire », « Directrice de la recherche » — n'est pas le nom de
    #  l'organisation : un autre segment qui en nomme une passe devant)
    fonction = re.compile(r"(?i)^(?:" + _vocab.alt("organisations", "job_titles") + r")\b")
    segs = [x for x in segs if not fonction.match(x)] + [x for x in segs if fonction.match(x)]
    for seg in segs:
        # amorce sans organisation externe avant « avec » / « à » (« Consortium avec University of Basel », « Cœur du projet
        # à HEIG-VD », « Co-porté avec le réseau Neurodev de la HETSL ») → retirée
        for sep in (" avec ", " à ", " with "):
            i = seg.find(sep)
            if i > 0 and not orgs_externes(seg[:i]) and orgs_externes(seg[i + len(sep):]):
                seg = seg[i + len(sep):]
                break
        seg = _CITE_TETE.sub("", seg).strip()
        # liste « X et Y » (Y en capitale) : l'élément qui porte la mention, si aucune mention n'enjambe le « et »
        # (« hôpital universitaire et hôpital » → « hôpital » ; « Fondation Science et Cité » reste entier)
        morceaux = re.split(r"\s+(?:et|and|&)\s+(?=(?:(?:la|le|les|l['’])\s*)?[A-ZÀ-Ý])", seg)
        if len(morceaux) > 1 and sum(len(orgs_externes(x)) for x in morceaux) == len(orgs_externes(seg)):
            seg = _CITE_TETE.sub("", next(x for x in morceaux if orgs_externes(x))).strip()
        # (la suite de la phrase n'est pas le nom : « HETSL pour favoriser un débat… » → « HETSL ») — sauf si le nom
        #  se réduirait à un mot générique (« Fondation pour l'université d'origine »)
        m = re.search(r"\s+(?:" + _vocab.alt("organisations", "name_ends") + r")\b", seg, re.I)
        if m and nrm(seg[:m.start()]) not in _ORG_GENERIQUE and orgs_externes(seg[:m.start()]):
            seg = seg[:m.start()]
        # V7 : segment long (tiré d'une phrase de description) → coupé après le nom de l'organisation : son mot-clé et les
        # mots en capitale qui le suivent (« 3P des hôpital la première formation… » → « 3P des hôpital » ; « Fondation Science et
        # Cité » reste entier)
        if couper and len(seg) > 45:
            toks = re.findall(r"\S+", seg)
            for k in range(1, len(toks) + 1):
                if orgs_externes(" ".join(toks[:k])):
                    while k < len(toks):
                        nxt = toks[k].strip("(),;:")
                        if nxt[:1].isupper() or nxt[:1].isdigit():
                            k += 1
                        elif nxt.lower() in ("de", "du", "des", "d'", "la", "le", "les", "l'", "et", "pour") and k + 1 < len(toks) \
                                and toks[k + 1].strip("(),;:")[:1].isupper():
                            k += 2
                        else:
                            break
                    seg = " ".join(toks[:k]).rstrip(",;:(")
                    break
        if seg:
            return short(seg[:1].upper() + seg[1:], 60)
    return None

# Anciennes valeurs de pôle présentes dans les sources → libellé canonique (liste fermée).
LEGACY_POLE: dict = {}       # instance institution : aucun ancien libellé de pôle (ceux de l'institution d'origine ne s'appliquent pas)
# V4 (DECISIONS_V4 §B3) : anciens libellés de pôle SANS ambiguïté (jamais le nom d'une vraie unité) — cités tels quels
# dans un texte « Pourquoi ce pôle » (unité ou affiliation reprise d'une fiche), ils deviennent « ancien libellé « … » ».
RX_ANCIEN_LIBELLE = re.compile(r"(?!)")    # aucun ancien libellé : ne rencontre jamais rien

# Mentions fiables dans un champ « unité / affiliation » mais ambiguës dans un texte libre (chapeau de média).
# Mentions GÉNÉRIQUES de la Faculté de médecine (règle faculté de médecine – hôpital) — texte normalisé.
FBM_GENERIQUE = _units.faculty_names()

FREE_TEXT_AMBIGU = _units.ambiguous_in_free_text()

def find_poles(text):
    """Mentions de pôles dans `text`, dans l'ordre de POSITION : [{pos, poles, force, paren, seg, txt}].
    Chevauchement → la mention la plus longue gagne (« centre universitaire de médecine générale »
    = centre universitaire de santé, pas « médecine » = FBM). `paren` : mention entre parenthèses (simple descripteur) ;
    `seg` : n° de segment de liste (séparateurs ; / , + hors parenthèses) → 1er rattachement = seg 0."""
    t = nrm_p(text)
    if not t:
        return []
    cands = []
    for rx, pls, force in _POLE_RX:
        for m in rx.finditer(t):
            cands.append((m.start(), -(m.end() - m.start()), m.end(), pls, force))
    cands.sort(key=lambda c: (c[0], c[1]))
    depth, seg, prof = 0, 0, []
    for ch in t:                                     # profondeur de parenthèse + segment par position
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in ";/,+" and depth == 0:
            seg += 1
        prof.append((depth, seg))
    out, last_end = [], -1
    for st, _neg, en, pls, force in cands:
        if st < last_end:
            continue
        last_end = en
        d, s = prof[st]
        out.append({"pos": st, "poles": pls, "force": force, "paren": d > 0, "seg": s, "txt": t[st:en]})
    return out

def norm_pole(v):
    """Valeur de pôle quelconque (source, surcharge, futur item) → libellé canonique ou None."""
    if not v or not isinstance(v, str):
        return None
    if v in POLE_ORDER:
        return v if v != P_NI else None
    if v in LEGACY_POLE:
        return LEGACY_POLE[v]
    hits = [h for h in find_poles(v) if h["force"] == 2]
    return hits[0]["poles"][0] if hits else None

def pole_from_inst(inst):
    """Étape (7) : institution / périmètre de la fiche → pôle (seulement les institutions-pôles)."""
    s = nrm(inst)
    if P_HOP and (s.startswith("hopital universitaire") or _units.names_rx(_units.HOSPITAL_NAMES).search(s)):
        return P_HOP
    if "partenaire externe" in s:
        return P_EXT
    return None

def short(s, n=70):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n].rstrip(" ,;:·-") + "…"

def short_entier(s, n=70, n_max=90):
    """V10i : citation ENTIÈRE si elle tient en `n_max` caractères, sinon coupée à `n` comme avant."""
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    return t if len(t) <= n_max else short(s, n)

# =====================================================================================
# §3 THÈMES — 7 clés
# =====================================================================================
# Termes écrits lisiblement (publiés dans meta.themes) ; comparés en version normalisée (sans
# accents/majuscules), reconnus en DÉBUT de mot (« écolog » couvre écologie, écologique, ecology).
# Les termes courts (≤ 4 lettres : « PPI », « STS », « VIH ») doivent être des mots entiers : sans ce
# garde-fou, « archive » contenait « hiv », « besoins » contenait « soins », « scientists » « sts »…
# « médiation », « éprouvette » et « culture scientifique » sont SORTIS de STS (retour de l'Unité SCP : la
# médiation relève d'un service propre de l'institution d'origine).
# Thèmes : libellés ici (textes du site), mots-clés dans defaults/themes.toml (vocab.py).
THEMES = [
    ("formes", "Formes et enjeux de la recherche participative", []),     # termes : FORMES_CORE + FORMES_METHODE
    ("sante", "Santé communautaire, partenariat patient & PPI", _vocab.terms("themes", "themes", "sante")),
    ("enviro", "Biodiversité, environnement & territoire", _vocab.terms("themes", "themes", "enviro")),
    ("democratie", "Démocratie, délibération & participation locale", _vocab.terms("themes", "themes", "democratie")),
    ("humanites", "Humanités, mémoire & patrimoine", _vocab.terms("themes", "themes", "humanites")),
    ("sts", "Science-société & STS", _vocab.terms("themes", "themes", "sts")),
    ("autres", "Autres domaines (non classés)", []),
]
# « formes » (c) — terme CŒUR de recherche participative. Projets, structures, publications et médias :
# cherché dans le NOM/TITRE seulement (un « recherche-action » dans le DOMAINE d'un projet de terrain
# décrit sa démarche, pas son sujet) ; personnes et formations : domaine compris. Le pluriel est reconnu
# (« Boutiques des Sciences », « Recherches collaboratives », « living labs ») : voir _term_rx.
FORMES_CORE = _vocab.terms("themes", "forms", "core")
# « formes » (c) — vocabulaire méthodologique / épistémologique / d'enjeux (dans le nom/titre, et le domaine
# des fiches recensées), retenu seulement si la ressource porte par ailleurs un signal de participation.
# V2 : « réflexiv », « éthique de la participation » et « ethics of participation » RETIRÉS de cette liste
# publiée : ils contiennent un mot-clé du thème STS (« réflexiv », « éthique », « ethics »), qui l'emporte
# toujours à l'étape (b) ; ils ne pouvaient donc jamais classer une ressource en « formes ».
FORMES_METHODE = _vocab.terms("themes", "forms", "method")
# Pour une PUBLICATION, ces termes SEULS ne suffisent pas (« Participation and Power » sur un programme
# d'emploi en Inde ; une culture d'igname « transdisciplinaire ») : il faut au moins un autre terme.
FORMES_FAIBLES_PUB = set(_vocab.terms("themes", "forms", "weak_for_publications"))
_METHODE_MOT_ENTIER = {nrm(t) for t in _vocab.terms("themes", "forms", "method_whole")}
PARTICIPATION_SIGNAL = _vocab.terms("themes", "participation_signal")
THEME_LABEL = {k: lbl for k, lbl, _ in THEMES}
# V6 : libellés courts des thèmes, dans les textes « via » (départage, mots-clés d'autres thèmes)
THEME_COURT = {"formes": "Formes et enjeux", "sante": "Santé", "enviro": "Environnement", "democratie": "Démocratie",
               "humanites": "Humanités", "sts": "Science-société", "autres": "Autres"}
THEME_DESC = {
    "formes": "Ressources qui portent sur la recherche participative ELLE-MÊME : ses formes (recherche-action, "
              "sciences citoyennes, recherche partenariale, living labs…), ses méthodes, son épistémologie et ses "
              "enjeux. Ce n'est plus le repli : on y entre seulement par un terme cœur dans le titre ou le nom, ou par "
              "un vocabulaire de méthode/épistémologie/enjeux (avec un signal de participation). Un titre qui associe "
              "un terme cœur ET un terme de méthode ou d'enjeux (« Les enjeux d'une culture de sciences citoyennes », "
              "« Challenges … community-based participatory research ») est classé ici avant tout thème de domaine. "
              "Un projet de terrain qui se contente d'employer la recherche-action est classé dans son domaine ou "
              "dans « Autres ».",
    "sante": "Santé communautaire et santé publique, soins, partenariat patient·e, implication des patient·es et du "
             "public (PPI).",
    "enviro": "Écologie au sens large : biodiversité, environnement, climat, territoire, aménagement.",
    "democratie": "Participation citoyenne, délibération, démocratie locale, budgets participatifs, gouvernance.",
    "humanites": "Sciences humaines : histoire orale et histoire publique, mémoire collective, archives, patrimoine, "
                 "musées, langues et récits.",
    "sts": "Relations sciences-société et études sociales des sciences et des techniques (STS) : épistémologie, "
           "éthique, expertise, controverses. Le mot « médiation » a été retiré du libellé et des mots-clés ; les "
           "dispositifs de dialogue science-société (Science et Cité, festivals…) restent dans ce thème.",
    "autres": "Ressources sans mot-clé de domaine décisif (aucun mot-clé, ou seulement un terme environnemental ambigu comme « territoire » ou « urbanisme ») et qui ne portent pas sur la recherche participative elle-même : "
              "classement honnête plutôt que forcé.",
}
# V5 (DECISIONS_V5 §B5.2) : règle COMPLÈTE — toutes les règles réellement appliquées par classify_theme (avant, le
# garde-fou « marqueur environnemental fort », la reconnaissance en mot entier des mots courts, la neutralisation de
# « Terre & Nature » ou d'« Interface sciences-société », le comptage dans l'extrait complet des médias et l'exclusion
# d'« Autres » du thème dominant des personnes n'étaient pas publiés : REVERIF_V4, P23).
# V6 (DECISIONS_V6 §B6.3) : règle publiée par ÉTAPES (meta.themes_regle_etapes = [{cle, titre, resume, texte}]) ; la règle complète
# meta.themes_regle est la concaténation des textes des étapes, et le résumé de chaque étape (`resume`) en est la 1re phrase,
# extraite par le build : le résumé affiché par l'aide et la règle complète ne peuvent plus se contredire (ECARTS_V5, P23 :
# « dans le domaine seulement pour une personne » contre « dans le domaine ou la description », « Attribution manuelle »
# contre « Attribution vérifiée »). Chaque texte commence par une phrase qui se suffit à elle-même.
THEME_REGLE_ETAPES = [
    ("a", "Attribution vérifiée",
     "(a) Une correction motivée, vérifiée à la main, fixe le thème et l'emporte sur toutes les étapes suivantes. La fiche "
     "l'indique (« Attribution vérifiée : » suivi du motif), avec un lien vers la source du motif ou, à défaut, vers la source "
     "de la fiche."),
    ("a2", "Titre consacré à la recherche participative",
     "(a2) Une publication, un média, une structure ou un projet dont le titre (ou le nom) associe un terme cœur de recherche "
     "participative et un terme de méthode ou d'enjeux va dans « Formes et enjeux », avant tout thème de domaine. « power » et "
     "« transdisciplin » seuls ne suffisent pas."),
    ("a3", "Structure ou formation consacrée à la recherche participative",
     "(a3) Une structure ou une formation dont le nom contient un terme cœur de recherche participative, sans nommer de "
     "domaine, va dans « Formes et enjeux ». Exception : une structure portée par le pôle « Partenaires externes » est classée "
     "par son domaine."),
    ("a4", "Thème fixé à la vérification de la fiche",
     "(a4) Un thème de domaine (santé, environnement, démocratie, humanités) fixé lors de la vérification manuelle d'une fiche "
     "est conservé, même si un autre thème compte plus de mots-clés. La fiche le dit (« Thème choisi à la main lors de la "
     "vérification de la fiche », avec sa date quand elle est connue), donne les mots-clés du thème présents dans la "
     "fiche et ceux d'autres thèmes relevés. Un thème « Environnement » ainsi fixé n'est gardé qu'avec un marqueur "
     "environnemental fort, ou si l'environnement l'emporte au décompte des mots-clés grâce à au moins un mot-clé "
     "environnemental précis, c'est-à-dire non ambigu (« paysan », « paysage », « eau »… ; pas « territoire », « urbanisme » "
     "ni « durabilité » seuls) ; sinon il est re-jugé par les étapes suivantes."),
    ("b", "Thèmes de domaine : décompte des mots-clés",
     "(b) Sinon, le thème de domaine (santé, environnement, démocratie, humanités, science-société) qui compte le plus de "
     "mots-clés distincts dans le titre, le domaine, la description, l'affiliation et l'unité porteuse l'emporte ; à égalité, "
     "l'ordre de la liste. Pour une personne, seuls le domaine et la description sont lus (ni l'affiliation ni la faculté : un nom "
     "d'institut classerait tout son personnel). L'intitulé « démarche participative de recherche », affiché à la place de la "
     "formule de détection de la veille (« terme « participatory / participatif » associé à un processus de recherche »), ne "
     "compte pas comme domaine. Pour un média, les mots-clés sont aussi comptés dans l'extrait complet de l'article, plus long que le "
     "résumé affiché : la fiche le signale quand un mot-clé n'apparaît que dans cet extrait. Ne comptent pas : les noms de "
     "facultés et d'institutions (« {examples} »…), « histoire "
     "naturelle » et les musées de sciences naturelles, « mémoire de master » (travail d'étudiant·e) et la mention de la source "
     "d'archives d'un article ({archives}) ou d'une « page archivée » du web, « consultation » au sens "
     "médical (consultations infirmières, soignantes, médicales). Les mots très généraux signalés « titre seulement » (santé, médecine, "
     "COVID, écosystème, énergie, histoire, archives…) ne comptent que dans le titre ou le domaine."),
    ("b2", "Garde-fous de domaine (marqueur environnemental)",
     "(b2) « Environnement » n'est retenu que si la ressource porte au moins un marqueur environnemental fort ou un mot-clé "
     "environnemental précis. Marqueurs forts (liste complète, cherchés en début de mot dans le titre, le domaine et la "
     "description, noms de facultés et d'instituts neutralisés ; {env_strong_whole} en mot entier) : {env_strong}. "
     "Mot-clé environnemental précis : tout mot-clé du thème Environnement (liste ci-dessus) qui n'est pas ambigu. Sans "
     "marqueur fort, le meilleur autre thème de domaine l'emporte s'il y en a un ; s'il n'y en a aucun, « Environnement » "
     "reste retenu par un mot-clé environnemental précis (eau, lac, abeilles, sismologie, espèces invasives…), mais jamais par "
     "les seuls termes ambigus (liste complète : {env_ambiguous}) : la ressource passe alors à l'étape (c), et la fiche le "
     "signale ; quand un marqueur fort qui n'est pas un mot-clé du lexique (« énergétique ») retient « Environnement », la "
     "fiche le signale aussi. « vulnérab » seul ne l'emporte pas sur un terme environnemental précis."),
    ("c", "Formes et enjeux de la recherche participative",
     "(c) Sinon, « Formes et enjeux » seulement si la ressource porte sur la recherche participative elle-même : terme cœur "
     "dans le titre ou le nom (dans le domaine ou la description pour une personne, dans l'intitulé ou le domaine pour une "
     "formation), ou vocabulaire de méthode, d'épistémologie ou d'enjeux accompagné d'un signal de participation. Pour une "
     "publication, « power » ou « transdisciplin » seuls ne suffisent pas."),
    ("d", "Autres domaines",
     "(d) Sinon, « Autres domaines (non classés) »."),
    ("e", "Personnes sans mot-clé propre",
     "(e) Une personne sans mot-clé propre prend le thème le plus fréquent parmi ses ressources liées, sans compter celles "
     "classées « Autres ». À égalité, un thème de domaine passe avant « Formes et enjeux », puis vient le thème dont ces "
     "ressources totalisent le plus de mots-clés décisifs, puis l'ordre de la liste. La fiche donne le décompte, le nombre de "
     "ressources « Autres » non comptées et, en cas d'égalité, les thèmes ex æquo et la règle de départage appliquée."),
    ("f", "Reconnaissance des mots-clés",
     "(f) Les mots-clés sont reconnus sans accents ni majuscules, en début de mot, au singulier comme au pluriel. Les mots de 4 "
     "lettres ou moins (« lac », « sol », « eau », « PPI », « STS »…) et quelques termes de méthode (« guide », « cadre », "
     "« power », « enjeux »…) ne comptent qu'en mot entier. La liste peut être corrigée par des surcharges motivées (ajouts, "
     "retraits, « titre seulement »), indiquées sous chaque thème."),
]
THEME_REGLE_MODELE = " ".join(t for _c, _ti, t in THEME_REGLE_ETAPES)
THEME_REGLE_ETAPES = [(c, ti, _regle(t)) for c, ti, t in THEME_REGLE_ETAPES]       # noms des unités de l'institution
THEME_REGLE = " ".join(t for _c, _ti, t in THEME_REGLE_ETAPES)

def _term_rx(term, whole=False):
    """Motif d'un mot-clé sur le texte normalisé : reconnu en DÉBUT de mot ; mots courts (≤ 4 lettres) ou
    `whole` → mot entier. V2 : le PLURIEL est toléré sur chaque mot (« s » ou « x » final facultatif) —
    « boutique des sciences » reconnaît « Boutiques des Sciences », « recherche collaborative » les
    « Recherches collaboratives », « living lab » les « living labs » (csp-306, corp-pub-403 tombaient
    en « Autres » faute de ce pluriel)."""
    toks = nrm(term).split()
    end = r"(?![a-z0-9])" if (whole or len(" ".join(toks)) <= 4) else ""
    body = " ".join(re.escape(w) + ("" if w[-1] in "sx" else "[sx]?") for w in toks)
    return re.compile(r"(?<![a-z0-9])" + body + end)

THEME_RX = {k: [(t, _term_rx(t)) for t in terms] for k, _l, terms in THEMES}
FORMES_CORE_RX = [(t, _term_rx(t)) for t in FORMES_CORE]
FORMES_METHODE_RX = [(t, _term_rx(t, nrm(t) in _METHODE_MOT_ENTIER)) for t in FORMES_METHODE]
PARTICIPATION_RX = [_term_rx(t) for t in PARTICIPATION_SIGNAL]
DOMAIN_THEMES = ["sante", "enviro", "democratie", "humanites", "sts"]
# marqueurs environnementaux FORTS (sans les ambigus geograph/transition/territoire/durabilité
# qui peuvent relever de la santé/du social) → pour le garde-fou « enviro ». V2 : + wildfire, landscape,
# forest(s), waste (des publications écologiques en anglais étaient déclassées, ex. corp-pub-460) ;
# « leman » retiré (adjectif géographique : « Léman » seul ≠ environnement) ; « environ » remplacé par
# environnement/environment (« environ 30 personnes » passait pour un marqueur environnemental).
STRONG_ENV = [nrm(t) for t in _vocab.terms("themes", "env", "strong")]
# Mots-clés « enviro » AMBIGUS (lieu, aménagement, transition…) : ne comptent pas comme terme FORT quand
# il s'agit de départager « vulnérab » (santé) d'un sujet environnemental.
ENV_AMBIGUS = {nrm(t) for t in _vocab.terms("themes", "env", "ambiguous")}
# V7 (re-vérification V6, P23) : les marqueurs forts étaient cherchés comme SOUS-CHAÎNES du texte brut — « flore » dans
# « Florence » (csp-255), « environnement » dans « Faculté des géosciences et de l'environnement » (fns_abs_218726) :
# « Environnement » était retenu sur les seuls termes ambigus. Désormais : début de mot, sur le texte où les noms de
# facultés et d'institutions sont neutralisés, et mot entier pour les termes courts (« flore », « faune », « habitat »…).
_STRONG_MOT_ENTIER = {nrm(t) for t in _vocab.terms("themes", "env", "strong_whole")}
STRONG_ENV_RX = [(t, re.compile(r"(?<![a-z0-9])" + t + (r"s?(?![a-z0-9])" if t in _STRONG_MOT_ENTIER else ""))) for t in STRONG_ENV]

# Mots très généraux (« santé », « médecine », « COVID », « écosystème ») : comptés seulement dans le
# TITRE/NOM (ou le domaine curé), jamais dans une description où ils apparaissent incidemment
# (« Haute école de travail social et de la santé », « un écosystème d'acteurs »…).
# (V3 : « énergie », « histoire », « archiv » ajoutés au lexique pour vider « Autres » de ressources évidentes —
#  bâtiments et énergie, histoire de la contestation — mais, cités en passant dans une DESCRIPTION, ils
#  déplaçaient des chercheur·es STS (vers « environnement ») : ils ne comptent donc que dans le titre/domaine.)
TITLE_ONLY = {nrm(t) for t in _vocab.terms("themes", "title_only")}

def terms_in(blob, rxs, tblob=None):
    return [t for t, rx in rxs if rx.search(tblob if (tblob is not None and nrm(t) in TITLE_ONLY) else blob)]

# V4 (DECISIONS_V4 §B6) : les NOMS de facultés et d'institutions ne sont pas des mots-clés de thème. « politique » de
# « Faculté des sciences sociales et politiques » classait csp-067 (IA générative dans l'administration) et csp-316
# (LIVES Social Innovation) en Démocratie ; « environnement » de « Faculté des géosciences et de l'environnement »,
# « géographie » et « durabilité » de l'IGD… classaient de même. Neutralisés dans tous les champs lus (unité porteuse,
# affiliation, description) — texte normalisé (sans accents, ponctuation → espace). Les services cliniques (« service de
# psychiatrie ») restent lus : leur nom dit le domaine de TOUT ce qu'ils font.
RX_NOMS_INSTITUTION = _units.institution_names_rx()     # noms des unités, instituts et hôpitaux (units.py)
RX_NEUTRES = [re.compile(x) for x in _vocab.terms("themes", "neutral")]

# V4 (§B6) : surcharges du LEXIQUE (section « lexique » de retours_scp_overrides.json) — retraits puis ajouts, avec
# `titre_seulement` (le terme ne compte que dans le titre / nom, ou le domaine vérifié). Appliquées au lancement du
# build ; publiées dans meta.themes[].terms (liste effective) et meta.themes[].lexique_surcharges (motifs).
LEXIQUE_APPLIQUE = {}
FORMATION_EXTRA = []          # (rempli plus bas : termes de formation hors FORMES_CORE)

def recalculer_lexique():
    """Regex dérivées des listes de termes (après une surcharge du lexique)."""
    global THEME_RX, FORMES_CORE_RX, FORMES_METHODE_RX, FORMATION_SCP_RX
    THEME_RX = {k: [(t, _term_rx(t)) for t in terms] for k, _l, terms in THEMES}
    FORMES_CORE_RX = [(t, _term_rx(t)) for t in FORMES_CORE]
    FORMES_METHODE_RX = [(t, _term_rx(t, nrm(t) in _METHODE_MOT_ENTIER)) for t in FORMES_METHODE]
    FORMATION_SCP_RX = [(t, _term_rx(t)) for t in list(dict.fromkeys(FORMES_CORE + FORMATION_EXTRA))]

def motif_publie(m):
    """V5 (DECISIONS_V5 §B5.2) : motif publié tel quel (lexique) — sans code d'équipe (« — D4 2026-09-24 ») ni capitales
    d'emphase ; les URL restent (liens cliquables dans l'aide)."""
    return re.sub(r"\s{2,}", " ", sans_emphase(sans_codes(str(m or "")))).strip()

def appliquer_lexique(lx):
    """→ notes (retraits sans effet…). Entrées déjà validées (erreurs_entrees_overrides)."""
    notes = []
    if not isinstance(lx, dict):
        return notes
    listes = {k: terms for k, _l, terms in THEMES}
    for it in lx.get("retraits") or []:
        k, t = it["theme"], it["terme"].strip()
        effet = False
        for lst in ([FORMES_CORE, FORMES_METHODE] if k == "formes" else [listes[k]]):
            for x in [x for x in lst if nrm(x) == nrm(t)]:
                lst.remove(x)
                effet = True
        if effet:
            LEXIQUE_APPLIQUE.setdefault(k, []).append({"sens": "retrait", "terme": t, "motif": motif_publie(it["motif"])})
        else:
            notes.append(f"retrait sans effet : « {t} » n'est pas un mot-clé du thème {k}")
    for it in lx.get("ajouts") or []:
        k, t = it["theme"], it["terme"].strip()
        lst = ((FORMES_METHODE if it.get("liste") == "methode" else FORMES_CORE) if k == "formes" else listes[k])
        if not any(nrm(x) == nrm(t) for x in lst):
            lst.append(t)
        if it.get("titre_seulement") is True:
            TITLE_ONLY.add(nrm(t))
        elif it.get("titre_seulement") is False:
            TITLE_ONLY.discard(nrm(t))
        LEXIQUE_APPLIQUE.setdefault(k, []).append({"sens": "ajout", "terme": t,
                                                   **({"titre_seulement": True} if it.get("titre_seulement") else {}),
                                                   "motif": motif_publie(it["motif"])})
    recalculer_lexique()
    return notes

def domain_theme(blob, tblob=""):
    """(b) thème de DOMAINE au score de mots-clés (le plus de termes distincts ; égalité → ordre).
    V2 : « Léman » SEUL ne fait pas un sujet environnemental (« réseau d'ateliers lémaniques ») ;
    « vulnérab » SEUL (vulnérabilité sociale ou aux risques naturels) ne l'emporte pas sur un terme
    environnemental précis (thèse sur les glissements de terrain en montagne, corp-pub-334)."""
    scores = {k: terms_in(blob, THEME_RX[k], tblob) for k in DOMAIN_THEMES}
    env = scores["enviro"]
    if scores["sante"] and all(nrm(t) == "vulnerab" for t in scores["sante"]) \
            and any(nrm(t) not in ENV_AMBIGUS for t in env):
        scores["sante"] = []
    best, bestterms = None, []
    for k in DOMAIN_THEMES:
        if len(scores[k]) > len(bestterms):
            best, bestterms = k, scores[k]
    return best, bestterms, scores

# =====================================================================================
# §1 MÉDIAS — règle de classement (vrai média / article savant / retiré)
# =====================================================================================
# Médias : defaults/media.toml (vocab.py) ; les sites de presse de l'institution (instance.toml [[press]]) comptent aussi.
MEDIA_OUTLETS = {h: sub for sub in _vocab.table("media", "outlets") for h in _vocab.terms("media", "outlets", sub)}
for _p in _units.rt.INST.data.get("press", []) or []:
    MEDIA_OUTLETS.setdefault(str(_p.get("host") or "").removeprefix("www."), "presse")
MEDIA_OUTLETS.pop("", None)
# Titres de presse et diffuseurs reconnus par leur NOM (éditeur d'un lien Google News, « dans 24 Heures »…) → sous-type.
PRESS_TITLES = {t: sub for sub in _vocab.table("media", "titles") for t in _vocab.terms("media", "titles", sub)}
BROADCASTERS = tuple(_vocab.terms("media", "broadcasters"))
PRESS_ARCHIVES = tuple(_vocab.terms("media", "press_archives"))
SOCIAL_HOSTS = tuple(_vocab.terms("media", "social_hosts"))
SCHOLARLY_HOSTS = tuple(_vocab.terms("media", "scholarly_hosts"))
INSTITUTIONAL_HOSTS = _units.institutional_hosts()
# Page de profil institutionnelle d'une personne : sur un site des organisations des listes (institution, hôpitaux)
RX_HOTES_PROFILS = re.compile(r"https?://(?:[a-z0-9-]+\.)*(?:" + "|".join(sorted({re.escape(o.host.removeprefix("www."))
                              for o in _units.rt.INST.organisations if o.host})) + r")/", re.I)
VIDEO_HOSTS = tuple(_vocab.terms("media", "video_hosts"))
# Éditeur institutionnel reconnu dans la source ou les auteur·es (« Récolte — La Grange (institution d'origine) »,
# auteur « La Grange ») : un contenu publié par un service de l'institution d'origine ou une institution n'est pas un
# passage média, même hébergé sur une plateforme générique (SoundCloud…).
RX_EDITEUR_INSTIT = _units.publishers_rx()
RX_PROMO_PATH = re.compile(r"/(" + _vocab.alt("media", "promotion_paths") + r")(/|$|[-_])")

def _press_title(s):
    """Nom (source, éditeur) → sous-type s'il COMMENCE par un titre de presse / diffuseur connu
    (« Le Temps », « RTS – Forum »…), sinon None. Le titre le plus long l'emporte (« le matin dimanche »)."""
    t = nrm(s)
    for titre in sorted(PRESS_TITLES, key=lambda x: (-len(x), x)):
        if t == titre or t.startswith(titre + " "):
            return PRESS_TITLES[titre]
    return None

def classify_media(m):
    """→ (classe, sous-type, catégorie d'exclusion, motif). classe ∈ média | publication | exclu.
    Règle générale, appliquée aussi aux items récoltés chaque nuit ; les cas ambigus sont
    tranchés par id dans retours_scp_overrides.json (section « medias »).
    V2 (ordre revu) : article savant → publication ; puis ce qui n'est JAMAIS un passage média, quel que
    soit l'hébergeur (magazines/journaux de l'institution d'origine, agendas et pages de promotion, blogs, réseaux
    sociaux) ; puis les diffuseurs connus ; enfin un hôte inconnu n'est retenu qu'avec un SIGNAL POSITIF
    de média — sinon il est écarté (« medias_non_identifies ») au lieu de devenir « presse » par défaut."""
    url = (as_str(m.get("url")) or "").strip()
    pu = urllib.parse.urlparse(url.lower())
    host = pu.netloc[4:] if pu.netloc.startswith("www.") else pu.netloc
    path = pu.path
    et = (as_str(m.get("etype")) or "").lower()
    title = as_str(m.get("title")) or ""
    source = as_str(m.get("source")) or ""
    tl = nrm(title + " " + source)
    on = lambda *hs: any(host == h or host.endswith("." + h) for h in hs)
    if on(*SCHOLARLY_HOSTS) or m.get("doi"):
        return "publication", "article", None, "article savant (revue, dépôt e-periodica…) : reclassé en publication"
    # Publications de l'institution d'origine elle-même : Uniscope (journal du campus) et Allez savoir! (« le magazine de
    # l'université d'origine ») relèvent de la communication institutionnelle, même archivés sur Scriptorium.
    if et == "event" or RX_PROMO_PATH.search(path):
        return "exclu", None, "medias_institutionnels", "annonce d'événement / agenda (promotion d'activité)"
    if "/blog" in path or et == "blog":
        return "exclu", None, "medias_institutionnels", "billet de blog (blog de projet, d'institut ou de réseau), pas un média"
    if et == "social" or on(*SOCIAL_HOSTS):
        return "exclu", None, "medias_institutionnels", "post de réseau social"
    if on(*PRESS_ARCHIVES):           # archives numérisées de la presse
        return "média", "presse", None, f"article de presse (archives numérisées de la presse, {host})"
    if on(*BROADCASTERS):
        sub = "télévision" if "/tv/" in path or "/video/" in path else "radio"
        return "média", sub, None, f"passage média ({host})"
    for dom, sub in MEDIA_OUTLETS.items():
        if on(dom):
            return "média", sub, None, f"passage média ({dom})"
    if on(*VIDEO_HOSTS):
        if re.search(r"\b(rts|srf|arte|france tv|la tele|canal 9)\b", tl):
            return "média", "vidéo", None, "vidéo éditoriale d'un média"
        return "exclu", None, "medias_institutionnels", "captation de conférence ou vidéo institutionnelle (pas un passage média)"
    if on("news.google.com"):
        # Lien d'agrégateur : l'extrait Google News se termine par le nom de l'ÉDITEUR (« … Le Temps »).
        snip = re.sub(r"\s+", " ", as_str(m.get("snippet")) or "").strip()
        t0 = re.sub(r"\s+", " ", title).strip()
        editeur = snip[len(t0):].strip(" -–—|") if t0 and snip.startswith(t0) else ""
        if not editeur and " - " in t0:
            editeur = t0.rsplit(" - ", 1)[1]
        sub = _press_title(editeur) if editeur else None
        if sub:
            return "média", sub, None, f"article de « {editeur} » (lien Google News, éditeur en fin d'extrait)"
        if editeur:
            return "exclu", None, "medias_institutionnels", (f"lien Google News vers une page de « {short(editeur, 60)} » : "
                                                             "communication d'organisation, pas un passage média")
        return "exclu", None, "medias_non_identifies", "lien Google News sans éditeur identifiable"
    if on(*INSTITUTIONAL_HOSTS):
        return "exclu", None, "medias_institutionnels", "page institutionnelle / actualité d'organisation (pas un passage média)"
    # V3 (DECISIONS_V3 §A3.11) : un titre de presse / diffuseur reconnu dans la SOURCE, ou nommé en fin
    # d'EXTRAIT (« … - Le Temps »), est un signal positif qui passe AVANT le rejet générique etype=news :
    # un article du Temps sur un hôte inconnu n'est pas une « actualité d'organisation ».
    sub, nom_presse = _press_title(source), source
    if not sub:
        snip = re.sub(r"\s+", " ", as_str(m.get("snippet")) or "").strip()
        queue = re.split(r"\s+[-–—|]\s+", snip)[-1].strip(" .") if re.search(r"\s[-–—|]\s", snip) else ""
        if queue and nrm(queue) in PRESS_TITLES:          # nom EXACT d'un titre connu (pas un début de phrase)
            sub, nom_presse = PRESS_TITLES[nrm(queue)], queue
    if sub:                                  # signal positif : la source nomme un titre de presse / diffuseur connu
        return "média", sub, None, f"passage média ({nom_presse})"
    if et == "news":
        return "exclu", None, "medias_institutionnels", "page institutionnelle / actualité d'organisation (pas un passage média)"
    editeurs = nrm(source + " " + " ".join(as_names(m.get("authors"))))
    if RX_EDITEUR_INSTIT.search(editeurs):
        return "exclu", None, "medias_institutionnels", ("contenu publié par une institution (source ou auteur : "
                                                         f"service de l'{INST}, hôpital, ville…) : pas un passage média")
    return "exclu", None, "medias_non_identifies", (f"hôte « {host or '?'} » inconnu et aucun indice de passage média "
                                                    "(titre de presse, diffuseur) : écarté plutôt que classé « presse »")

# Formations : on ne garde que celles DÉDIÉES à la recherche participative / SCP (terme dans
# l'intitulé ou le domaine) — règle appliquée aussi aux futures formations récoltées.
# V2 : le partenariat patient·e / PPI compte (l'« Atelier PPI LabPat », exemple du contrat, était retiré).
FORMATION_EXTRA.extend(_vocab.terms("themes", "training_dedicated"))     # defaults/themes.toml
# (V4 : recalculée par recalculer_lexique() si une surcharge du lexique modifie les termes cœur)
FORMATION_SCP_RX = [(t, _term_rx(t)) for t in list(dict.fromkeys(FORMES_CORE + FORMATION_EXTRA))]

# Sous-types des formations et des publications : mots de defaults/subtypes.toml (vocab.py), texte normalisé.
def _mots(*path, debut=False):
    return re.compile(r"\b(" + _vocab.alt("subtypes", *path) + r")" + ("" if debut else r"\b"))
RX_FORM_CONTINUE, RX_FORM_ETE = _mots("training", "continuing"), _mots("training", "summer_school")
RX_FORM_ATELIER, RX_FORM_COURS = _mots("training", "workshop", debut=True), _mots("training", "course")
RX_PUB = {k: _mots("publication", k) for k in ("code", "dataset", "thesis", "memoire", "memoire_not", "report", "creation",
                                                 "preprint", "resource")}

def formation_subtype(e):
    s = nrm(e.get("name"))
    if RX_FORM_CONTINUE.search(s):
        return "formation continue"
    if RX_FORM_ETE.search(s):
        return "école d'été"
    if RX_FORM_ATELIER.search(s):
        return "atelier"
    if RX_FORM_COURS.search(s):
        return "cours / module"
    # V6 (§B6.6) : crédits ECTS dans la description ou le domaine → cours crédité intégré à un cursus (csp-284 : « 3 ECTS »)
    if re.search(r"\b\d+(?:[.,]\d+)? ?(?:credits? )?ects\b|\bcredits? ects\b", nrm(" ".join(str(e.get(f) or "") for f in ("description", "domain")))):
        return "cours / module"
    return "formation"

def publication_subtype(e, kind=None):
    """Sous-type lisible d'une publication (corpus : champ `kind` ; fiches curées : intitulé)."""
    k = (kind or "").lower()
    if k == "dataset":
        return "jeu de données"
    if k == "report":
        return "rapport"
    if k == "preprint":
        return "préprint"
    s = nrm(e.get("name"))
    u = (as_str(e.get("url")) or "").lower()
    if RX_PUB["code"].search(s) or "github.com" in u:
        return "code"
    if RX_PUB["dataset"].search(s) or "zenodo.org" in u:
        return "jeu de données"
    if RX_PUB["thesis"].search(s):
        return "thèse"
    if RX_PUB["memoire"].search(s) and not RX_PUB["memoire_not"].search(s):
        return "mémoire"
    if RX_PUB["report"].search(s):
        return "rapport"
    if RX_PUB["creation"].search(s):
        return "création"
    if RX_PUB["preprint"].search(s) or "preprints" in u \
            or re.search(r"10\.(21203/rs\.|1101/|2196/preprints\.|20944/preprints|31219/osf|31235/osf|48550/arxiv)",
                         (u + " " + (as_str(e.get("doi")) or "")).lower()):
        return "préprint"                          # DOI de serveur de préprints (Research Square, bioRxiv…)
    if k == "production" or RX_PUB["resource"].search(s) \
            or "youtube.com" in u:
        return "ressource"
    return "article"

# =====================================================================================
# §5 STATUT DES PROJETS
# =====================================================================================
DATE_STATUT = "2026-09-23"      # date des vérifications C1/C2 (repli seulement si SCP_DATE_STATUT est illisible)

def ref_date():
    """Date de référence du statut (un projet dont la fin est antérieure est terminé) = JOUR DU BUILD.
    Une date figée faisait vieillir les statuts : un projet vérifié « en cours » jusqu'au 30.09.2026
    le restait indéfiniment. Le build reste déterministe à sources ET jour identiques ;
    SCP_DATE_STATUT=AAAA-MM-JJ fige la date (tests, reconstruction d'un état passé)."""
    v = os.environ.get("SCP_DATE_STATUT")
    if not v:
        return datetime.date.today()
    try:
        return datetime.date.fromisoformat(v)
    except ValueError:
        return datetime.date.fromisoformat(DATE_STATUT)

def iso_date(v):
    """AAAA-MM-JJ → date, sinon None (champs facultatifs `debut`/`fin` de statuts_projets.json)."""
    try:
        return datetime.date.fromisoformat(str(v)) if v else None
    except ValueError:
        return None

# Mots du statut d'un projet : defaults/status.toml (vocab.py), en français, anglais et allemand.
_ENTRE = "-|–|—|" + _vocab.alt("status", "status", "range_words")
RX_DRANGE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./]((?:19|20)\d{2})\s*(?:" + _ENTRE + r")\s*"
                       r"(\d{1,2})[./](\d{1,2})[./]((?:19|20)\d{2})(?!\d)")
RX_RANGE = re.compile(r"(?<![\d/])((?:19|20)\d{2})\s*(?:" + _ENTRE + r")\s*((?:19|20)\d{2})(?![\d/])")
RX_TERMINE = re.compile(r"\b(" + _vocab.alt("status", "status", "ended") + r")\b", re.I)
RX_ENCOURS = re.compile(r"(" + _vocab.alt("status", "status", "ongoing") + r")", re.I)
# Négation juste AVANT une mention (« n'est pas terminé », « not completed », « nicht mehr ») : la mention ne compte pas
# dans son sens littéral.
RX_NEG_AVANT = re.compile(r"(?:" + _vocab.alt("status", "status", "negation") + r")\s*$", re.I)
# Plage d'années d'une PHASE (« pilote 2019-2023 ») : ce n'est pas la période du projet entier.
RX_PHASE_AVANT = re.compile(r"(?:" + _vocab.alt("status", "status", "phase") + r")\s*[(:]?\s*$", re.I)
# Mention qui dit explicitement que le projet CONTINUE (au-delà d'une période ou d'une phase datée) : non niée, elle prime
# sur les plages de dates (« Phase pilote 01.01.2019–31.12.2023 ; toujours en cours »).
RX_TOUJOURS = re.compile(r"(" + _vocab.alt("status", "status", "still") + r")", re.I)
# Statuts publiés (champ `statut` des projets) → meta.statuts (libellé et définition lus par le front).
META_STATUTS = [
    {"valeur": "en cours", "libelle": "En cours",
     "description": "Projet actif à la date de mise à jour (période en cours, ou source récente qui l'atteste)."},
    {"valeur": "à venir", "libelle": "À venir",
     "description": "Projet dont le début attesté (subside signé, dates annoncées) est postérieur à la date de mise à jour ; "
                    "il passe « en cours » à la mise à jour quotidienne des données du jour de son début."},
    {"valeur": "terminé", "libelle": "Terminé",
     "description": "Projet dont la fin attestée est antérieure à la date de mise à jour."},
    {"valeur": None, "libelle": "Non déterminé",
     "description": "Aucune source ne permet de dater le projet ou de dire s'il est actif ; la fiche dit pourquoi."},
]

def _mention(rx, s):
    """→ (1re mention NON NIÉE de `rx` dans `s`, 1re mention niée) — chacune un match ou None."""
    neg = None
    for m in rx.finditer(s):
        if RX_NEG_AVANT.search(s[max(0, m.start() - 30):m.start()]):
            neg = neg or m
            continue
        return m, neg
    return None, neg

def statut_textuel(e, today):
    """Règles textuelles (repli quand aucun statut vérifié) → (statut, periode, source).
    Ordre V2 : (1) plage de dates complètes ; (2) mention explicite NON NIÉE « en cours » (« est en cours »,
    « toujours en cours », ou « n'est pas terminé ») — AVANT les plages d'années, ambiguës (période étudiée,
    phase pilote, archives…) ; (3) plage d'années (hors phase pilote) ; (4) mention « terminé » non niée ;
    (5) date de début d'une fiche brute FNS/CORDIS.
    V3 : (0) « toujours en cours » (non nié) prime sur toute plage de dates ; une plage de DATES de « phase
    pilote » est ignorée comme la plage d'années ; un début attesté postérieur à la date de mise à jour →
    statut « à venir » (plus null)."""
    Y = today.year
    fields = [("description", e.get("description")), ("domaine", e.get("domain")), ("nom", e.get("name")),
              ("motif de recensement", e.get("evidence"))]
    for fname, val in fields[:3]:                  # 0) « toujours en cours » explicite (non nié) : le projet continue
        m, _neg = _mention(RX_TOUJOURS, str(val or ""))
        if m:
            return "en cours", None, f"Mention « {m.group(1)} » dans la fiche ({fname})."
    for fname, val in fields:                     # 1) plage de DATES complètes (« 1.11.2024-31.10.2026 »)
        s = str(val or "")
        m = next((x for x in RX_DRANGE.finditer(s)       # (plage d'une phase pilote : pas la période du projet)
                  if not RX_PHASE_AVANT.search(s[max(0, x.start() - 25):x.start()])), None)
        if m:
            try:
                d2 = datetime.date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
            except ValueError:
                d2 = None
            a, b = int(m.group(3)), int(m.group(6))
            if d2 and 1990 <= a <= b <= 2040:
                per = f"{a}–{b}" if a != b else f"{a}"
                if d2 < today:
                    return "terminé", per, f"Dates « {m.group(0).strip()} » indiquées dans la fiche ({fname}) : fin antérieure au {today.isoformat()}."
                start = None
                try:
                    start = datetime.date(a, int(m.group(2)), int(m.group(1)))
                except ValueError:
                    pass
                if start and start > today:
                    return "à venir", per, (f"À venir : début le {start.strftime('%d.%m.%Y')} (dates « {m.group(0).strip()} » "
                                            f"indiquées dans la fiche, {fname}).")
                return "en cours", per, f"Dates « {m.group(0).strip()} » indiquées dans la fiche ({fname}) : fin postérieure au {today.isoformat()}."
    rng = None                                    # plage(s) d'années explicite(s) (projet, subside…)
    for fname, val in fields:
        s = str(val or "")
        # « pilote 2019-2023 » = une PHASE, pas la période du projet (csp-248 : lancé en 2019, poursuivi ensuite).
        rg = [(int(m.group(1)), int(m.group(2))) for m in RX_RANGE.finditer(s)
              if not RX_PHASE_AVANT.search(s[max(0, m.start() - 20):m.start()])]
        # « 1965-1975 » = période ÉTUDIÉE, pas celle du projet ; plusieurs phases (« 2021-2025 » puis
        # « 2026-2030 ») → on prend l'enveloppe : 1er début, DERNIÈRE fin.
        rg = [(a, b) for a, b in rg if 1990 <= a <= b <= 2040 and b - a <= 15]
        if rg:
            rng = (min(x for x, _ in rg), max(y for _, y in rg), fname)
            break
    for fname, val in fields[:3]:                  # 2) mention explicite « en cours » (non niée)
        s = str(val or "")
        m, _neg = _mention(RX_ENCOURS, s)
        mt, negt = _mention(RX_TERMINE, s)
        per = f"{rng[0]}–{rng[1]}" if rng and rng[1] >= Y else None
        if m:
            return "en cours", per, f"Mention « {m.group(1).strip('() ')} » dans la fiche ({fname})."
        if negt and not mt:
            deb = s[max(0, negt.start() - 30):negt.end()]
            neg = RX_NEG_AVANT.search(s[max(0, negt.start() - 30):negt.start()])
            phrase = (deb[neg.start():] if neg else negt.group(1)).strip()
            return "en cours", per, f"Mention « {phrase} » dans la fiche ({fname}) : le projet n'est pas terminé."
    if rng:                                        # 3) plage d'années
        a, b, fname = rng
        per = f"{a}–{b}"
        if b < Y:
            return "terminé", per, f"Période « {per} » indiquée dans la fiche ({fname}) : fin antérieure à {Y}."
        if a > Y:
            return "à venir", per, f"À venir : début en {a} (période « {per} » indiquée dans la fiche, {fname})."
        if b > Y:
            return "en cours", per, f"Période « {per} » indiquée dans la fiche ({fname}) : fin postérieure à {Y}."
        return None, per, (f"Période « {per} » indiquée dans la fiche ({fname}) : fin prévue en {Y}, "
                           "statut non tranché à l'année près.")
    for fname, val in fields[:3]:                  # 4) mention explicite « terminé » (non niée)
        m, _neg = _mention(RX_TERMINE, str(val or ""))
        if m:
            return "terminé", None, f"Mention « {m.group(1)} » dans la fiche ({fname})."
    d, url = str(e.get("date") or ""), (as_str(e.get("url")) or "")
    src = str(e.get("source_corpus") or "")
    # 5) fiche BRUTE d'un subside FNS / projet CORDIS : son champ `date` = date de début du subside
    #    (sur une fiche curée, `date` peut être une date de publication ou de récolte → pas utilisé).
    raw = str(e.get("id", "")).startswith(("fns_", "eu_")) or src in ("FNS", "CORDIS")
    if raw and re.match(r"\d{4}-\d{2}-\d{2}$", d):
        try:
            start = datetime.date.fromisoformat(d)
        except ValueError:
            start = None
        if start and start > today:
            org = "UE (CORDIS)" if "cordis" in url or src == "CORDIS" else "FNS"
            return "à venir", None, f"À venir : début le {start.strftime('%d.%m.%Y')} (date de début du subside {org})."
        if start and (today - start).days <= 365:
            org = "UE (CORDIS)" if "cordis" in url or src == "CORDIS" else "FNS"
            return "en cours", None, (f"Subside {org} débuté le {start.isoformat()} (moins d'un an avant la date de "
                                      "référence ; un subside dure au moins un an).")
    return None, None, "Aucune période ni mention de statut exploitable dans la fiche : statut non déterminé."

# =====================================================================================
# Divers
# =====================================================================================
CONF_SEUILS = {"haute": 0.85, "moyenne": 0.72}
# V4 (DECISIONS_V4 §B5) : une fiche repérée par SIGNAL AUTOMATIQUE (termes du glossaire dans le résumé d'un subside
# FNS / CORDIS) et jamais vérifiée à la main est au plus « faible » : 4 étaient « haute » (0,88) et 6 « moyenne »,
# contrairement à la définition publiée. `fiches.verifie` (ou `fiches.confidence`) lève ce plafond.
CONF_AUTO_MAX = 0.6
def tier(c):
    c = c or 0
    return "haute" if c >= 0.85 else ("moyenne" if c >= 0.72 else "faible")

META_FIABILITE = {
    "seuils": CONF_SEUILS,
    "usage": ("Le niveau de fiabilité dit à quel point la présence de la ressource dans la cartographie est étayée "
              "(et donc son classement). Il sert à trier et à filtrer : choisir « Faible » isole les ressources les "
              "plus incertaines, pour les examiner ou les discuter. Il ne juge pas la qualité scientifique des "
              "travaux. Il a quatre origines : (1) la vérification à la main des fiches (projets, structures, "
              "formations…), dont le motif est affiché sous « Pourquoi ce niveau » ; (2) le verdict du tri de "
              "pertinence pour les publications et les médias (retenue → haute, limite ou pas encore triée → "
              "moyenne ; retenue par la veille sur ses seuls mots-clés, sans motif participatif documenté → faible) ; (3) le nombre de ressources liées pour les personnes (5 et plus → haute, 2 à 4 → moyenne, "
              "0 ou 1 → faible) ; (4) le signal automatique (termes du glossaire de la recherche participative "
              "dans le résumé d'un subside FNS ou d'un projet européen), toujours classé « faible » tant que la "
              "fiche n'a pas été vérifiée à la main."),
    "haute": ("≥ 0,85 — fiche vérifiée à la main dont la source primaire atteste la dimension participative et le "
              "rattachement ; publication/média retenu au tri de pertinence ; personne reliée à 5 ressources ou plus."),
    "moyenne": ("≥ 0,72 et < 0,85 — lien plausible mais indirect ou partiellement documenté : fiche vérifiée avec réserves, "
                "publication/média jugé limite ou pas encore trié ; personne reliée à 2 à 4 ressources."),
    "faible": ("< 0,72 — lien ténu ou peu documenté : participation limitée ou indirecte, défaut de périmètre, "
               "signal automatique non vérifié à la main, ou publication sélectionnée par la veille sur ses seuls "
               "mots-clés sans motif participatif documenté ; personne reliée à 0 ou 1 ressource : à examiner avant "
               "toute utilisation."),
}
TIER_TEXT = {"haute": "la source atteste la dimension participative et le rattachement",
             "moyenne": "la dimension participative est attestée mais partielle, indirecte ou datée",
             "faible": "les indices de participation sont ténus ou peu documentés"}
# V2 : sans présumer de la date d'ajout (un item récolté hier n'est pas « antérieur au critère v2 »).
EVIDENCE_DEFAUT = "Motif de sélection non documenté."


def meta_instance() -> dict:
    """v11 : ce que l'interface affiche de l'institution (instance.toml) : noms et sous-titre par langue, qui tient la
    cartographie, contact, langues proposées, unités (libellés, libellés courts, descriptions par langue) ; le logo est
    copié dans web/data/ (publié par publier.py) et désigné par son adresse relative."""
    from instance import runtime as rt          # (l'instance est déjà choisie : DATA en dépend)
    m = rt.INST.meta
    out = {k: m[k] for k in ("id", "short_name", "name", "tagline", "operator", "site_url", "home_url", "contact_email",
                             "languages", "default_language") if m.get(k) not in (None, "", {}, [])}
    out["vars"] = {k: v for k, v in RULE_VARS.items() if k not in ("inst", "home")}   # textes des règles (rule.*)
    out["units"] = [{k: u[k] for k in ("id", "label", "short", "description", "academic_home", "kind", "help") if u.get(k)}
                    for u in rt.INST.data.get("units", [])]
    for f in (WEB / "data").glob("logo.*"):      # logo d'un build précédent (autre extension) : retiré
        f.unlink()
    if m.get("logo"):
        src = rt.INST.folder / m["logo"]
        if src.is_file():
            dst = WEB / "data" / ("logo" + src.suffix.lower())
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
            out["logo"] = f"data/{dst.name}?v={hashlib.sha256(dst.read_bytes()).hexdigest()[:10]}"
    return out


def code_texte(e: dict, champ: str, *parts, langue: str = "fr") -> None:
    """Code de traduction d'un texte de la fiche écrit ici en français (v11, interface trilingue) : `parts` =
    (code, paramètres) mis bout à bout ; l'interface recompose le texte dans la langue choisie (clés ct.<champ>.<code>
    de scp/i18n/<langue>.json). `langue` : langue du texte publié (« en » pour les preuves de rattachement écrites par
    connection.py) ; dans cette langue-là, le texte publié est affiché tel quel. Sans `parts` : le code est retiré
    (texte écrit par une personne, affiché tel quel)."""
    c = e.setdefault("i18n", {})
    if parts:
        p_ = [{"code": k, "p": {a: b for a, b in (p or {}).items() if b is not None}} for k, p in parts]
        c[champ] = p_ if langue == "fr" else {"lang": langue, "parts": p_}
    else:
        c.pop(champ, None)


# Formulations de « Pourquoi ce pôle » (attribute / attribute_card dans main) → code de traduction ; « val » = texte cité
# tel quel (jamais traduit). Une formulation absente d'ici reste affichée en français dans les autres langues.
POLE_BASIS_CODES = [(re.compile(rx), code) for rx, code in (
    (r"Aucun indice de rattachement exploitable \(ni unité, ni affiliation, ni personne recensée\) : rattachement \S+ non identifié", "noClue"),
    (r"Aucun·e auteur·e reconnu·e \(fiches personnes, liste des chercheur·es\) ni unité citée : rattachement \S+ non identifié", "noAuthor"),
    (r"1er rattachement de l'affiliation : « (?P<val>.+) »", "firstAffiliation"),
    (r"Unité porteuse indiquée dans la fiche : « (?P<val>.+) »", "unitLead"),
    (r"Unité de rattachement indiquée dans la fiche : « (?P<val>.+) »", "unitAttach"),
    (r"Affiliation \(mention « (?P<mention>.+?) »\) : « (?P<val>.+) »", "affiliationMention"),
    (r"Description : « …(?P<val>.+) »", "description"),
    (r"Institution de la fiche : « (?P<val>.+) »", "institution"),
    (r"Institution de la ressource : « (?P<val>.+) »", "institution"),
    (r"Unité citée dans le titre ou le chapeau : « (?P<val>.+) »", "unitInTitle"),
    (r"Consacré·e à la ressource recensée « (?P<val>.+) » : pôles? de sa fiche", "devotedTo"),
)]
# Formulations de la source du statut d'un projet (statut_textuel) → code de traduction ; « field » = champ de la fiche
# (description, name…), traduit par l'interface ; dates et textes cités tels quels.
STATUT_SOURCE_CODES = [(re.compile(rx), code) for rx, code in (
    (r"Aucune période ni mention de statut exploitable dans la fiche : statut non déterminé\.", "none"),
    (r"Mention « (?P<val>.+?) » dans la fiche \((?P<field>\w+)\)\.", "mention"),
    (r"Mention « (?P<val>.+?) » dans la fiche \((?P<field>\w+)\) : le projet n'est pas terminé\.", "mentionNotEnded"),
    (r"Dates « (?P<val>.+?) » indiquées dans la fiche \((?P<field>\w+)\) : fin antérieure au (?P<date>[\d-]+)\.", "datesEnded"),
    (r"Dates « (?P<val>.+?) » indiquées dans la fiche \((?P<field>\w+)\) : fin postérieure au (?P<date>[\d-]+)\.", "datesOngoing"),
    (r"Période « (?P<val>.+?) » indiquée dans la fiche \((?P<field>\w+)\) : fin antérieure à (?P<y>\d{4})\.", "periodEnded"),
    (r"Période « (?P<val>.+?) » indiquée dans la fiche \((?P<field>\w+)\) : fin postérieure à (?P<y>\d{4})\.", "periodOngoing"),
    (r"Période « (?P<val>.+?) » indiquée dans la fiche \((?P<field>\w+)\) : fin prévue en (?P<y>\d{4}), statut non tranché à l'année près\.", "periodUndecided"),
    (r"À venir : début en (?P<y>\d{4}) \(période « (?P<val>.+?) » indiquée dans la fiche, (?P<field>\w+)\)\.", "upcomingPeriod"),
    (r"À venir : début le (?P<date>[\d.]+) \(date de début du subside FNS\)\.", "upcomingSnsf"),
    (r"À venir : début le (?P<date>[\d.]+) \(date de début du subside UE \(CORDIS\)\)\.", "upcomingCordis"),
    (r"Subside FNS débuté le (?P<date>[\d-]+) \(moins d'un an avant la date de référence ; un subside dure au moins un an\)\.", "startedSnsf"),
    (r"Subside UE \(CORDIS\) débuté le (?P<date>[\d-]+) \(moins d'un an avant la date de référence ; un subside dure au moins un an\)\.", "startedCordis"),
)]


def code_par_table(e: dict, champ: str, table, texte: str, avant=()) -> None:
    """Code d'un texte reconnu par une table (regex complète → code, groupes nommés → paramètres), précédé de `avant`.
    Une ligne de table peut avoir une 3e colonne : la langue du texte (défaut : français)."""
    for rx, code, *lg in table:
        m = rx.fullmatch(texte or "")
        if m:
            return code_texte(e, champ, *avant, (code, m.groupdict()), langue=lg[0] if lg else "fr")
    code_texte(e, champ)


# Motifs de retrait écrits par les règles (motif_court, sans point final) → code de traduction (meta.retraits_codes, et
# « motif_code » de exclusions.json). Les motifs écrits par une personne restent tels quels.
RETRAIT_CODES = [(re.compile(rx), code) for rx, code in (
    (r"Post de réseau social", "socialPost"),
    (r"Captation de conférence ou vidéo institutionnelle \(pas un passage média\)", "recording"),
    (r"Annonce d'événement / agenda \(promotion d'activité\)", "event"),
    (r"Billet de blog \(blog de projet, d'institut ou de réseau\), pas un média", "blog"),
    (r"Lien Google News sans éditeur identifiable", "gnewsNoPublisher"),
    (r"Écartée au tri de pertinence \(rien de participatif établi ; motif du tri non documenté\)", "triNoMotif"),
    (r"Écartée au tri de pertinence : (?P<motif>.+)", "tri"),
    (r"Doublon de (?P<id>\S+), fiche elle-même retirée ensuite", "dupRemoved"),
)]


def code_retrait(motif: str) -> dict | None:
    for rx, code in RETRAIT_CODES:
        m = rx.fullmatch(motif or "")
        if m:
            return {"code": code, "p": m.groupdict()}
    return None


# « Pourquoi recensé ? » écrit automatiquement (motif du tri de pertinence recomposé, preuve de rattachement de
# connection.py, en anglais) → code de traduction. Les motifs écrits à la vérification restent tels quels.
EVIDENCE_CODES = [(re.compile(rx), code, *lg) for rx, code, *lg in (
    (r"Motif de sélection non documenté\.", "none"),
    (r"[Tt]erme c(?:œ|oe)ur : (?P<term>.+?)\.?", "coreTerm"),
    (r"Retenue parce que son titre emploie « (?P<term>.+?) », terme du vocabulaire de la recherche participative \(source : (?P<source>.+)\)\.", "termTitle"),
    (r"Retenue parce que son texte intégral emploie « (?P<term>.+?) », terme du vocabulaire de la recherche participative \(source : (?P<source>.+)\)\.", "termFullText"),
    (r"Retenue parce que son texte emploie « (?P<term>.+?) », terme du vocabulaire de la recherche participative \(source : (?P<source>.+)\)\.", "termText"),
    (r"Retenue parce que son titre associe le terme « participatory / participatif » à un processus de recherche \(source : (?P<source>.+)\)\.", "queryTitle"),
    (r"Retenue parce que son texte intégral associe le terme « participatory / participatif » à un processus de recherche \(source : (?P<source>.+)\)\.", "queryFullText"),
    (r"Retenue parce que son texte associe le terme « participatory / participatif » à un processus de recherche \(source : (?P<source>.+)\)\.", "queryText"),
    (r"Page on (?P<host>\S+), a site of the list \(« (?P<name>.+?) », (?P<file>.+?), sheet « (?P<sheet>.+?) », row (?P<row>\d+)\)", "listedSite", "en"),
    (r"SNSF grant record: (?P<org>.+?) is the research institution or a participant's affiliation", "snsf", "en"),
    (r"CORDIS project record: (?P<org>.+?) is a participant", "cordis", "en"),
    (r"ClinicalTrials\.gov record: (?P<org>.+?) is lead sponsor or collaborator", "trials", "en"),
    (r"names « (?P<name>.+) », a card of the map", "namesCard", "en"),
    (r"names (?P<org>.+)", "names", "en"),
    # fiches personnes (people.py)
    (r"On the researcher list of (?P<inst>.+?) \((?P<where>.+)\)", "personList", "en"),
    (r"Tied to (?P<org>.+?) on (?P<n>\d+) resources of the map", "personTied", "en"),
    (r"Published at the review of (?P<date>[\d.]+), tied to (?P<org>.+?) on (?P<n>\d+) resources? of the map", "personReview", "en"),
    (r"Published at the review of (?P<date>[\d.]+)", "personReviewed", "en"),
    # structures (structures.py)
    (r"Partner of (?P<n>\d+) resources of the map in their funders' records \((?P<sources>.+)\)", "partnerOf", "en"),
    (r"Site of the list, confirmed at the review of (?P<date>[\d.]+)", "listedConfirmed", "en"),
)]
# V5 (DECISIONS_V5 §B5.2) : préfixe des pôles et thèmes attribués à la main (avant : « Attribution manuelle : » suivi du
# motif complet, URL comprises).
ATTR_VERIF = "Attribution vérifiée : "
UNITES_TRONQUEES: dict = {}    # unités coupées dans une source (instance d'origine) : aucune pour l'institution
BASIS_MAX = 300           # « Pourquoi ce pôle » et motif d'un thème : ≤ 300 caractères, phrases entières
EVIDENCE_MAX = 800        # « Pourquoi recensé ? » : ≤ 800 caractères, phrases entières (V10 : 500 coupait l'argument de 13 fiches)

# Libellés FR des catégories de retrait (meta.exclusions_libelles) et regroupement « retirés par cette
# version » / « écartés auparavant par le tri » (meta.exclusions_groupes) : plus de clés techniques à l'écran.
EXCL_LIBELLES = {
    "medias_institutionnels": "Pages institutionnelles, agendas et promotions d'activité (pas des passages médias)",
    "medias_non_identifies": "Liens sans éditeur ni diffuseur identifiable (pas reconnus comme passages médias)",
    "medias_non_verifiables": "Liens dont le titre de presse d'origine n'est pas vérifiable",
    # V5 (DECISIONS_V5 §B5.9) : libellé aligné sur la définition élargie des Formations (la participation citoyenne comme
    # objet d'étude y entre : csp-008, csp-046).
    # V6 (ECARTS_V5, P07) : libellé moins catégorique que « sans rapport avec… », aligné sur la définition publiée des Formations
    # (« les cours dont ce n'est pas le sujet ne sont pas retenus ») : plusieurs motifs affichés dessous citent une recherche-action
    # ou un partenariat de terrain comme exercice parmi d'autres (formulation de D7, qui a réécrit les 8 motifs sur la définition).
    "formations_hors_scp": "Cours et formations dont ni la recherche participative ni la participation citoyenne ne sont le sujet",
    "doublons": "Doublons (la fiche retirée renvoie vers la fiche gardée)",
    "notices_derivees": "Correctifs et fichiers annexes d'une publication déjà recensée",
    "personnes_sans_lien": "Personnes sans aucune ressource liée dans la cartographie",
    "sans_preuve": "Fiches sans source vérifiable (ni lien web, ni ressource liée)",
    "noms_mal_formes": "Fiches personnes au nom mal formé dans la source",
    "exclusions_manuelles": "Retraits décidés à la main (motif documenté)",
    "sans_titre": "Notices sans titre ni nom exploitable, ou sans type (source incomplète)",
    # V4 (DECISIONS_V4 §B10) : ressource sans lien établi avec l'institution d'origine (budget participatif de la Ville de X,
    # publication sans auteur·e institution d'origine…), retirée par une surcharge motivée (D1).
    "hors_perimetre": f"Ressources sans lien établi avec l'{INST}{' ou ses hôpitaux universitaires' if P_HOP else ''} "
                      "(hors du périmètre de la cartographie)",
    "ecartes_tri_pertinence": "Publications et médias écartés par le tri de pertinence (rien de participatif établi)",
}
# V3 (DECISIONS_V3 §A3.12) : les personnes sans lien n'étaient déjà pas publiées (fiches IRIS isolées) → rangées
# avec les « écartés auparavant », pour que « retirés par cette version » corresponde aux cartes retirées du site.
EXCL_AVANT = ("ecartes_tri_pertinence", "personnes_sans_lien")

# Périmètre (champ `institution`) : valeurs normalisées publiées dans meta.perimetres (ordre d'affichage).
_HOPITAUX_NOMMES = ", ".join(o.name for o in _units.HOSPITAL_ORGS)
_ET_HOPITAUX = " et de ses hôpitaux universitaires" if P_HOP else ""
PERIMETRES = [
    (INST, f"Ressource de l'{INST} (faculté, institut, centre ou service de l'institution)."),
    (INST + "+partenaire", f"Ressource de l'{INST} menée avec au moins un partenaire hors {INST} (autre haute école, "
                           "association, ville…)."),
    ("Hôpital universitaire", f"Ressource d'un hôpital universitaire de l'{INST}"
                              + (f" ({_HOPITAUX_NOMMES})." if _HOPITAUX_NOMMES else ".")),
    ("Hôpital universitaire+partenaire", f"Ressource d'un hôpital universitaire menée avec au moins un partenaire hors {INST}."),
    ("Partenaire externe", f"Ressource portée par une organisation hors de l'{INST}{_ET_HOPITAUX}, sans pôle "
                           f"de l'{INST} parmi ses partenaires (à distinguer du sous-type « organisation partenaire » et du "
                           "pôle « Partenaires externes »)."),
]
PERIM_VALEURS = {v for v, _d in PERIMETRES}
# Noms de l'institution (hors hôpitaux) et de ses hôpitaux universitaires, sur texte normalisé (units.py)
RX_NOMS_INSTITUTION_PROPRE = _units.names_rx(_units.INSTITUTION_NAMES + [t for lbl, u in _units.CENTRES.items()
                                                                         for t in u.get("terms") or []])
RX_NOMS_HOPITAUX = _units.names_rx(_units.HOSPITAL_NAMES + [t for u in _units.UNITS if u["id"] in _units.HOSPITAL_IDS
                                                           for t in u.get("terms") or [] if _units._acronym(t)])

def norm_inst(s):
    """Libellé d'institution quelconque (« institution, hôpital », « un hôpital universitaire »…) → périmètre normalisé."""
    s = as_str(s) or ""
    if s in PERIM_VALEURS:
        return s
    sl = nrm(s)
    plus = "+partenaire" if ("partenaire" in sl and "externe" not in sl) else ""
    if "partenaire externe" in sl:
        return "Partenaire externe"
    propre = bool(RX_NOMS_INSTITUTION_PROPRE.search(sl))
    hopital = bool(RX_NOMS_HOPITAUX.search(sl)) or "hopital universitaire" in sl
    if hopital and not propre:
        return "Hôpital universitaire" + plus
    return INST + plus

# Jargon d'équipe dans les textes AFFICHÉS repris des sources (motifs du tri, « pourquoi recensé ») :
# « roster », « fiche curée », verdicts « GARDER / LIMITE » → termes lisibles (DECISIONS_V2 §A2.11).
_JARGON = [(re.compile(r"\broster\b", re.I), "liste des chercheur·es"),
           (re.compile(r"\bfiches? curées?\b", re.I), "fiche vérifiée à la main"),
           (re.compile(r"«\s*GARDER\s*»|\bGARDER\b"), "« retenue »"),
           (re.compile(r"«\s*LIMITE\s*»|\bLIMITE\b"), "« limite »")]
def sans_jargon(s):
    for rx, rep in _JARGON:
        s = rx.sub(rep, s)
    return s

# =====================================================================================
# V5 (DECISIONS_V5 §B5.2, §B5.3, §B5.10) : TEXTES AFFICHÉS — « Pourquoi ce pôle », motif d'un thème, « Pourquoi
# recensé ? », ligne « Collecte ». Réécriture d'AFFICHAGE seulement (les sources et les surcharges ne changent pas) :
# aucune URL brute (la 1re URL passe dans un champ *_url), aucun code d'équipe (« TL 2026-09-23 », « D4 », « DECISIONS_V3
# §A3.7 »), aucun mot en capitales d'emphase (« ANCIEN »), aucun jargon de tri (« critère A/B », « contre-lecture »,
# « repêchage », « audit acteurs externes »…), longueur bornée en phrases entières.
# =====================================================================================
RX_URL = re.compile(r"(?:https?://|www\.)[^\s<>«»\"]+", re.I)

def _url_propre(u):
    u = u.rstrip(".,;:»")
    while u.endswith(")") and u.count(")") > u.count("("):
        u = u[:-1].rstrip(".,;:»")
    return u

def urls_de(s):
    return [_url_propre(m.group(0)) for m in RX_URL.finditer(s or "")]

# Codes d'équipe et de pilotage (noms de fichiers de décision, sigles des membres, horodatage) — jamais affichés.
_CODES_EQUIPE = [
    (re.compile(r"\s*\((?:Carte|Fiche)s? que (?:D\d|TL|B\d?|F\d?)\b[^()]*\)"), ""),
    (re.compile(r"\s*\([^()]*\b(?:fusion|constat[ée]e?)\b[^()]*\bD\d\s*\+\s*D\d[^()]*\)", re.I), ""),
    (re.compile(r"\s*[—–-]+\s*(?:TL|D[1-9]|B\d?|F\d?|V[2-5])\s+\d{4}-\d{2}-\d{2}\b\.?"), ""),
    (re.compile(r"\s*\((?:TL|D[1-9]|B\d?|F\d?)\s+\d{4}-\d{2}-\d{2}\)"), ""),
    (re.compile(r",\s*(?:TL|D[1-9])\s+\d{4}-\d{2}-\d{2}(?=\))"), ""),
    (re.compile(r"\s*\(\s*(?:DECISIONS_V\d|CONTRAT_V\d|NOTES_EQUIPE(?:_V\d)?(?:\.md)?)\s*(?:§\s*[A-Z]?\d+(?:\.\d+)*)?\s*\)"), ""),
    (re.compile(r"\s*[;,]?\s*\b(?:DECISIONS_V\d|CONTRAT_V\d|NOTES_EQUIPE(?:_V\d)?(?:\.md)?)\s*(?:§\s*[A-Z]?\d+(?:\.\d+)*)?"), ""),
    (re.compile(r"\s*\(audit V\d\)"), ""),
    (re.compile(r",?\s*note de (?:TL|[A-F]\d?) du \d{1,2}\.\d{2}(?:\.\d{2,4})?"), ""),        # V6 : « note de B du 24.09 »
    # code de passe de récolte ou de tri (« (tri-publications-2026-08-07) », « (lance-2026-08-08) »)
    (re.compile(r"\s*\((?:tri|lance|rep[êe]chage|quotidien|cloture|clôture)[-\w]*?-?\d{4}-\d{2}-\d{2}\)"), ""),
    (re.compile(r"\s*\((?:passe\s*)?/?lance\s+\d{4}-\d{2}-\d{2}\)"), ""),              # « (passe /lance 2026-09-24) »
    (re.compile(r"\(audit de validation\)"), "(vérification à la main)"),
    (re.compile(r",?\s*voir (?:D\d|TL)\b"), ""),
    (re.compile(r"\s+(?:par|de|selon) (?:D[1-9]|TL)\b(?![\w-])"), ""),
    (re.compile(r"^\s*(?:D[1-9]|TL|B\d?)\s*[—–:-]\s*"), ""),
    (re.compile(r"\s*\((?:§\s*)?[ABDF]\d(?:\.\d+)?\)"), ""),                    # « (B6) », « (§A3) »
    # clause qui décrit la mécanique du build (« ; sans surcharge, la neutralisation … le ferait passer en « Autres » »)
    (re.compile(r"\s*[;,—–]\s*sans (?:cette |la |une )?surcharge\b[^.;]*"), ""),
]
def sans_codes(s):
    for rx, rep in _CODES_EQUIPE:
        s = rx.sub(rep, s)
    return re.sub(r"\(\s*[;,]?\s*\)", "", s)

# Mots français écrits en CAPITALES pour insister (« ANCIEN », « EXTERNE », « VÉRIFIÉ ») → minuscules. Les sigles et noms de
# projet (IUFRS, TOXIC, INTERNORM, FORCES…) ne sont pas dans cette liste et restent tels quels.
EMPHASE = {"ANCIEN", "ANCIENNE", "ANCIENS", "ANCIENNES", "ACTUEL", "ACTUELLE", "ACTUELS", "EXTERNE", "EXTERNES", "ANALYSE",
           "HISTORIQUE", "MOMENT", "TRAVAUX", "RECENSÉ", "RECENSÉS", "RECENSÉE", "RECENSÉES", "FORMES", "DESCRIPTION",
           "GÉNÉRALISTES", "PRÉPARATOIRE", "INTERDISCIPLINAIRE", "FIGURE", "SEUL", "SEULE", "SEULS", "AUCUN", "AUCUNE",
           "TOUJOURS", "JAMAIS", "VÉRIFIÉ", "VÉRIFIÉE", "VÉRIFIÉS", "VIDE", "RÉSEAU", "BAILLEUR", "PAS", "PLUS", "AUSSI",
           "MÊME", "ELLE-MÊME", "LUI-MÊME", "AVANT", "APRÈS", "PARTENAIRE", "PARTENAIRES", "PORTEUR", "PORTEUSE", "OBJET",
           "SUJET", "PERSONNE", "UNIQUEMENT", "EXPLICITEMENT", "NON", "OU", "ET", "TOUS", "TOUTES", "DEUX", "TROIS",
           "RETIRÉ", "RETIRÉE", "GARDÉ", "GARDÉE", "MÉDIATION", "DOMAINE", "ORGANISATION", "PROJET", "BAILLEURS",
           # V6 (ECARTS_V5, P21) : « Périmètre CONFIRMÉ via HAL » (corp-pub-217, 224, 314, 315), « servant à TESTER » (514)
           "CONFIRMÉ", "CONFIRMÉE", "CONFIRMÉS", "CONFIRMÉES", "TESTER", "INFIRMÉ", "INFIRMÉE"}
def sans_emphase(s):
    return re.sub(r"(?<![\w-])[A-ZÀÂÉÈÊËÎÏÔÛÙÇ][A-ZÀÂÉÈÊËÎÏÔÛÙÇ-]{1,}(?![\w-])",
                  lambda m: m.group(0).lower() if m.group(0) in EMPHASE else m.group(0), s)

def sans_url(s):
    """Retire les URL d'un texte affiché, avec leur amorce (« source : », « voir ») et leur parenthèse, puis la
    ponctuation orpheline. Les URL elles-mêmes sont récupérées à part (urls_de)."""
    s = s or ""
    prev = None
    while prev != s:                                  # parenthèse qui contient une URL → retirée entière
        prev = s
        s = re.sub(r"\s*\((?:[^()]|\([^()]*\))*?(?:https?://|www\.)(?:[^()]|\([^()]*\))*\)", "", s)
    s = re.sub(r"\s*(?:[—–]\s*)?(?:\b(?:sources?|voir|cf\.?|via|lien|page|consult[ée]e?s?(?: le [\d.]+)?(?: sur)?|sur)\s*:?\s*)?"
               r"(?:https?://|www\.)[^\s<>«»\"]+", "", s, flags=re.I)
    s = re.sub(r"\s*(?:[;,]\s*)?\bconsult[ée]e?s? le \d{1,2}[./]\d{1,2}[./]\d{4}\b", "", s)   # date de consultation orpheline
    s = re.sub(r"\s*(?:[;,]\s*)?\bconsult[ée]e?s? le \d{4}-\d{2}-\d{2}\b", "", s)
    s = re.sub(r"\(\s*[;,:]?\s*\)", "", s)
    s = re.sub(r"\s+(?:et|ou|and)(?=\s*[;,.)]|\s*$)", "", s)   # « confirmé — URL et URL ; » → « confirmé ; »
    s = re.sub(r"\s+([,.)])", r"\1", s)                # (typographie française : espace gardée avant « ; » et « : »)
    s = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", s)
    s = re.sub(r"\s*[,;:]\s*([.)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"(?:\s*[,;:—–-])+\s*$", "", s.strip())
    return s.strip()

# Découpage en phrases : une fin de phrase n'est ni une initiale (« A. Exemple », « J.-P. »), ni une abréviation.
_ABREV = {"m", "mm", "mme", "dr", "pr", "prof", "p", "pp", "cf", "ex", "etc", "vol", "no", "n", "art", "al", "ed", "éd",
          "st", "ste", "fig", "chap", "resp", "env", "min", "max", "approx", "réf", "ref", "coord", "dir", "inc", "ltd",
          "co", "vs", "sept", "oct", "nov", "déc", "janv", "févr", "avr", "juil", "int", "j", "rev", "soc", "sci", "res",
          "polit", "stud", "eur", "am", "intl", "univ", "dept", "dép", "hist", "med", "méd"}
def phrases(s):
    out, deb = [], 0
    for m in re.finditer(r"[.!?…](?:\s*[»)\]])?\s+(?=[«\"(A-ZÀ-ÖØ-Ý0-9])", s):
        avant = s[deb:m.start()]
        if avant.count("(") > avant.count(")") or avant.count("«") > avant.count("»"):
            continue                                  # (point à l'intérieur d'une parenthèse ou d'une citation)
        mot = re.search(r"([\wÀ-ÿ.-]+)$", avant)
        w = (mot.group(1) if mot else "").lower().rstrip(".")
        if s[m.start()] == "." and mot and (len(w) <= 1 or (re.fullmatch(r"(?:[a-zà-ÿ]\.-?)+[a-zà-ÿ]?", w + ".")
                                                            and len(w) <= 4) or w.split(".")[-1] in _ABREV):
            continue
        out.append(s[deb:m.end()].strip())
        deb = m.end()
    if s[deb:].strip():
        out.append(s[deb:].strip())
    return out

def borne_phrases(s, maxlen, une_seule=False, souple=False):
    """Phrases ENTIÈRES tant que la longueur reste ≤ maxlen (une seule si `une_seule`). Si la 1re phrase dépasse
    déjà maxlen : coupe à la dernière articulation (« ; », « — », « : », « , ») avant maxlen, suivie de « … ».
    V10i : avec `souple` (attribution vérifiée), une 1re phrase qui serait coupée en plein propos par « … » et qui dépasse de
    moins de moitié la limite est gardée ENTIÈRE (les coupes propres à un « ; » ou un « — » sont inchangées)."""
    s = (s or "").strip()
    if len(s) <= maxlen and (not une_seule or len(phrases(s)) <= 1):
        return s
    ps = phrases(s)
    out = ""
    for p in ps:
        cand = (out + " " + p).strip()
        if len(cand) > maxlen:
            # V9 (validation V8, P21) : une 1re phrase courte suivie d'une phrase longue perdait la 2e EN ENTIER — celle qui
            # porte souvent la raison participative (csp-014 L'éprouvette : 125 caractères restaient sur 665). La phrase
            # suivante est alors gardée, coupée proprement dans la place restante.
            reste = maxlen - len(out) - 1
            if out and not une_seule and len(out) < maxlen * 0.6 and reste >= 120:
                out = (out + " " + borne_phrases(p, reste)).strip()
            break
        out = cand
        if une_seule:
            break
    if out:
        return out
    tete = ps[0] if ps else s
    lim = maxlen - 1
    def equilibre(t):
        return t.count("«") <= t.count("»") and t.count("(") <= t.count(")")
    # 1) coupe à une articulation qui clôt une proposition complète (« ; », « — ») hors citation / parenthèse → point final
    for sep in (" ; ", " — "):
        pos = [m.start() for m in re.finditer(re.escape(sep), tete[:lim]) if equilibre(tete[:m.start()])]
        if pos and pos[-1] >= maxlen * 0.4:
            t = tete[:pos[-1]].rstrip(" ,;:—–-")
            return t + ("" if t.endswith((".", "!", "?", "…", "»", ")")) else ".")
    # 2) sinon, dernière virgule, deux-points ou espace → « … » (texte tronqué, signalé)
    coupe = max(tete.rfind(sep, 0, lim) for sep in (", ", " : ", " – "))
    if coupe < maxlen * 0.4:
        coupe = tete.rfind(" ", 0, lim)
    t = tete[:max(coupe, 1)].rstrip(" ,;:—–-(«")
    if t.count("«") > t.count("»"):
        t = re.sub(r"\s*«[^»]*$", "", t).rstrip(" ,;:—–-(")
    if t.count("(") > t.count(")"):
        t = re.sub(r"\s*\([^)]*$", "", t).rstrip(" ,;:—–-")
    if souple and len(tete) <= int(maxlen * 1.5):    # V10i : plutôt qu'un texte coupé en plein propos, la 1re phrase ENTIÈRE
        return tete
    return t + "…"

def _propositions(ph):
    """V10d : découpe une phrase aux « ; » de premier niveau (hors parenthèses et guillemets)."""
    out, cur, prof = [], "", 0
    for ch in ph:
        if ch in "(«":
            prof += 1
        elif ch in ")»":
            prof = max(0, prof - 1)
        if ch == ";" and prof == 0:
            out.append(cur.strip()); cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return [x for x in out if x]

def texte_affiche(s, maxlen, une_seule=False, jargon=False, souple=False):
    """→ (texte affiché, 1re URL ou None) : sans code d'équipe, sans URL, sans capitales d'emphase (et, pour « Pourquoi
    recensé ? », sans jargon de tri), borné en phrases entières."""
    s = str(s or "")
    url = next(iter(urls_de(s)), None)
    s = sans_url(sans_codes(s))
    if jargon:
        s = sans_jargon_tri(s)
    s = sans_emphase(s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if s and s[0].islower() and re.match(r"[a-zà-ÿ]+(?:[\s,;:']|$)", s):   # (pas « notreHistoire.ch », « data.snf.ch »)
        s = s[0].upper() + s[1:]
    return borne_phrases(s, maxlen, une_seule, souple), url

# Jargon du TRI de pertinence et des passes de récolte (« Pourquoi recensé ? ») → français clair. Critères de la
# cartographie : (A) des non-scientifiques prennent part à la recherche (coproduction) ; (B) la participation citoyenne
# (dispositif participatif, délibératif…) est l'objet de l'étude.
_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
def _mois(m):
    return f"{_MOIS[int(m.group(2)) - 1]} {m.group(1)}" if 1 <= int(m.group(2)) <= 12 else m.group(1)
_CRIT_A = "critère de coproduction (des non-scientifiques prennent part à la recherche)"
_CRIT_B = "critère de la participation comme objet d'étude"
_JARGON_TRI = [
    # V8 (critique V6) : noms d'outils internes de vérification (« vérifiée (WebFetch) », « WebSearch + … »)
    (r"\s*\((?:WebFetch|WebSearch)\)", ""),
    (r"\((?:WebFetch|WebSearch)\s*:\s*", "("),
    (r"^(?:WebSearch|WebFetch)\s*\+\s*", "Recherche web et "),
    (r"\b(?:WebSearch|WebFetch)\b", "recherche web"),
    (r"^\s*Pourquoi recens[ée]e? ?:\s*", ""),
    (r"\bcrit[èe]res \(?A\)? et \(?B\)?", "deux critères de la cartographie (coproduction avec des non-scientifiques et participation comme objet d'étude)"),
    (r"\bau (?:sens|titre) du (?:crit[èe]re|volet) \(?A\)?(?![\w])", "au titre du " + _CRIT_A),
    (r"\bau (?:sens|titre) du (?:crit[èe]re|volet) \(?B\)?(?![\w])", "au titre du " + _CRIT_B),
    (r"\(crit[èe]re \(?A\)?\)", "(" + _CRIT_A + ")"),
    (r"\(crit[èe]re \(?B\)?\)", "(" + _CRIT_B + ")"),
    (r"\b(?:crit[èe]re|volet) \(?A\)?(?![\w])", _CRIT_A),
    (r"\b(?:crit[èe]re|volet) \(?B\)?(?![\w])", _CRIT_B),
    (r"\bCrit[èe]re \(?A\)?(?![\w])", _CRIT_A[0].upper() + _CRIT_A[1:]),
    (r"\bn'entame pas B\b", "n'entame pas le " + _CRIT_B),
    (r"\bcrit[èe]re de r[ée]tention\b", "critère de sélection"),
    (r"\ble crit[èe]re(?! (?:de |d'|\(?[AB]\)?\b|«))", "le critère de sélection"),
    (r"\bles crit[èe]res (?=excluent|admettent|visent)", "les critères de sélection "),
    (r"\bContre-lecture adversariale\b", "Relecture critique"),
    (r"\bcontre-lecture adversariale\b", "relecture critique"),
    (r"\bContre-lecture\b", "Relecture critique"), (r"\bcontre-lecture\b", "relecture critique"),
    (r"\bcontre-v[ée]rification\b", "relecture critique"),
    (r"\bR[ée]siste à la relecture critique\b", "Résiste à la relecture critique"),
    (r"\bD[ée]grad[ée]e? de « retenue »\.?", "Classement abaissé de « retenue » à « limite » à la relecture."),
    (r"\bConfirm[ée]e? en « limite »\.?", "Classement « limite » confirmé à la relecture."),
    (r"\bRep[êe]ch[ée]e? du triage de juin\s*:", "Réintégrée après une seconde lecture (tri de juin 2026) :"),
    (r"\s*\(rep[êe]chage-\d{4}-\d{2}-\d{2}\)", ""),
    (r"\bContre le rep[êe]chage en « retenue »", "Contre un classement en « retenue »"),
    (r"\ble rep[êe]chage tient\b", "la réintégration tient"),
    (r"\brep[êe]chage\b", "réintégration"), (r"\brep[êe]ch[ée](e?s?)\b", r"réintégré\1"),
    (r"\btriage\b", "tri"),
    (r"\b(?:sur|pour) le tier\b", "sur le niveau de fiabilité"), (r"\ble tier\b", "le niveau de fiabilité"),
    (r"\bR[ée]tention fond[ée]e sur\b", "Maintien fondé sur"),
    (r"\bla r[ée]tention\b", "le maintien dans la cartographie"), (r"\br[ée]tention\b", "maintien dans la cartographie"),
    (r"\bretenu en soi par la grille\b", "retenu en soi par la grille de sélection de la cartographie"),
    (r"\bla grille\b(?! de)", "la grille de sélection"),
    (r"\bitem le plus r[ée]sistant du lot\b", "ressource la plus solide de la série examinée"),
    (r"\bCas le plus solide du lot\b", "Cas le plus solide de la série examinée"),
    (r"\bdans le lot\b", "dans les données récoltées"), (r"\bau lot\b", "aux données récoltées"),
    (r"\bdu lot\b", "de la série examinée"),
    (r"\bl'item\b", "la ressource"), (r"\bL'item\b", "La ressource"), (r"\bitems?\b", "ressource"),
    (r"\ble champ abstract\b", "le résumé"), (r"\bLe champ abstract\b", "Le résumé"), (r"\ble snippet\b", "l'extrait"),
    (r"\bActeur externe nomm[ée] comme partenaire dans (\d+) entit[ée]\(s\) SCP ; extrait et recens[ée] comme entit[ée] propre",
     r"Organisation partenaire nommée dans \1 ressource(s) de la cartographie ; recensée comme fiche propre"),
    (r"\(audit acteurs externes,? (\d{4})-(\d{2})-\d{2}\)", lambda m: f"(relevé des organisations partenaires, {_mois(m)})"),
    (r"\(audit (?:glossaire|multi-agents|de validation)?\s*,?\s*(\d{4})-(\d{2})-\d{2}\)", lambda m: f"(vérification de {_mois(m)})"),
    (r"\baudit (?:glossaire|multi-agents|de validation)?\s*,?\s*(\d{4})-(\d{2})-\d{2}\b", lambda m: f"vérification de {_mois(m)}"),
    (r"\baudit acteurs externes,? (\d{4})-(\d{2})-\d{2}\b", lambda m: f"relevé des organisations partenaires, {_mois(m)}"),
    (r"\baudit acteurs externes\b", "relevé des organisations partenaires"),
    (r"\blot du (\d{4})-(\d{2})-\d{2}\b", lambda m: f"série examinée en {_mois(m)}"),
    (r"\bVérifié en ligne \(vérification de ([a-zéû]+ \d{4})\)", r"Vérifié en ligne en \1"),
    (r"\bavancée par le premier lecteur\b", "avancée lors d'une première lecture"),
    (r"\bpar le premier lecteur\b", "lors d'une première lecture"),
    (r"\bentit[ée]\(s\) SCP\b", "ressource(s) de la cartographie"),
    (r"\bglossaire SCP\b", "lexique SCP"),
    (r"\s*\((?:API \+ )?HTTP 200\)", ""), (r"\brenvoie HTTP 404\b", "est introuvable (erreur 404)"),
    (r"\bHTTP 200\b", "consultable"),
    (r"\b[Ss]napshot Wayback (\d{4})-(\d{2})-(\d{2})\b", "copie archivée du \\3.\\2.\\1 (Wayback Machine)"),
    (r"\bSnapshot Wayback (\d{4}) accessible\b", "Copie archivée de \\1 (Wayback Machine) consultable"),
    (r"\bSnapshot Wayback\b", "Copie archivée (Wayback Machine)"), (r"\bsnapshot Wayback\b", "copie archivée (Wayback Machine)"),
    (r"\bpage live\b", "page actuelle"),
    (r"^terme c[œo]eur\s*:\s*", "Terme caractéristique de la recherche participative relevé dans la ressource : "),
    # V6 (DECISIONS_V6 §B6.4, ECARTS_V5 P21) : plus de nom de champ ni de vocabulaire de curation interne dans les motifs affichés
    (r"\s*[—–-]?\s*\bevidence_url\b", ""),                                          # csp-302 à 308 : nom de champ
    (r"^[Rr]evue (\d{4})-(\d{2})-(\d{2})\s*:\s*",
     lambda m: f"Vérification du {int(m.group(3))} {_MOIS[int(m.group(2)) - 1]} {m.group(1)} : " if 1 <= int(m.group(2)) <= 12 else ""),
    (r"^Confirm[ée]e?,? motif réécrit\.\s*", ""),                                         # corp-pub-542
    (r"^Résiste à la relecture critique\s*:\s*", ""),                                      # corp-pub-504
    (r"^Relecture critique confirmée\s*:\s*(?:la réintégration tient\.\s*|ici\s+)?", ""),  # corp-pub-519, 520
    (r"^Relecture critique\s*:\s*aucune réfutation ne tient\.\s*", ""),                     # corp-pub-521
    (r"^La relecture critique renforce la ressource au lieu de l'affaiblir\.\s*", ""),       # corp-pub-517
    (r"\bmais la relecture critique la ramène à un cas frontière\b", "mais c'est un cas frontière"),   # corp-pub-493
    (r"(^|(?<=[.!?]\s))Relecture critique\s*:\s*(\w)", lambda m: m.group(1) + m.group(2).upper()),   # csp-912986809
    (r"\bla relecture critique\b", "l'examen"), (r"\bLa relecture critique\b", "L'examen"),
    (r"\bClassement « limite » confirmé à la relecture\.\s*", ""),                        # corp-pub-531
    (r"\bClassement abaissé de « retenue » à « limite » à la relecture\.\s*", ""),
    (r"\bMais « retenue » est trop généreux\s*:\s*", "Mais la participation reste limitée : "),   # corp-pub-514
    (r"\bL'entrée a été captée sur\b", "La ressource a été retenue sur les termes"),        # corp-pub-366
    (r"\bRecensée? sur les mentions\b", "Repérée par les termes"),                          # corp-pub-220
    (r"\bFaute d'information suffisante pour confirmer le « retenue » comme pour dépublier, on rétrograde en « limite » et "
     r"l'entrée reste en ligne\.", "Faute d'information suffisante pour la confirmer comme pour la retirer, elle reste recensée "
     "avec une fiabilité moyenne."),
    (r"\bdépublier\b", "la retirer"),
    (r"\bd'où une rétrogradation plutôt qu'un retrait\b", "d'où une fiabilité moyenne plutôt qu'un retrait"),   # corp-pub-220
]
_JARGON_TRI = [(re.compile(p), r) for p, r in _JARGON_TRI]
# Phrase qui cite des fichiers internes (« cs_allsources_bruts », « cartographie_donnees », « ….json ») : retirée.
RX_FICHIER_INTERNE = re.compile(r"\b(?:cs_[a-z_]+|cartographie_donnees|[\w-]+\.json)\b")
def sans_jargon_tri(s):
    s = sans_jargon(s)
    for rx, rep in _JARGON_TRI:
        s = rx.sub(rep, s)
    # « Repérée par la veille (IRIS (plein-texte) — passe profonde glossaire 2026-06-23) : » → libellé de collecte lisible
    s = re.sub(r"^(Repérée? par la veille(?: médias)? \()(.+?)(\) : )",
               lambda m: m.group(1) + (libelle_collecte(m.group(2)) or "veille automatique") + m.group(3), s)
    ps = phrases(s)
    if len(ps) > 1 and any(RX_FICHIER_INTERNE.search(p) for p in ps):
        s = " ".join(p for p in ps if not RX_FICHIER_INTERNE.search(p))
    return s

# Ligne « Collecte » (champ `source` des cartes du corpus et de la veille) : source lisible, sans code de passe.
_COLLECTE = [
    (r"(?i)^none\b", ""),
    (r"\s*\((?:lance|quotidien|rep[êe]chage|repechage|toutes-sources|cloture|clôture|sweep)[^()]*\)", ""),
    (r"\s*[—–-]+\s*passe profonde[^()]*$", ""), (r"\bquotidien-auto\b", ""),
    (r"\bAudit glossaire \(workflow\)", "recherche par les termes du lexique"),
    (r"\bplein-texte profond\b|\(plein-texte\)|\bplein-texte\b", ", recherche en plein texte"),
    (r"\bméthodes\b", "(méthodes)"),
    (r"\s*\((?:\d{4}-\d{2}-\d{2})\)", ""),
    (r"\s*\(auteurs?\)", ", recherche par auteur·e"), (r"\s*\(concept\)", ", recherche par concept"),
    (r"\s*\(phrase\)", ", recherche par expression"), (r"\s*\(citation(?: n2)?\)", ", recherche par citations"),
    (r"\s*\(référence(?: n2)?\)", ", recherche par références"), (r"\s*\(sujet participatif\)", ", recherche par sujet"),
    (r"^découverte registres\b", "registres de projets"), (r"^découverte exhaustivité\b", "recherche complémentaire"),
    (r"^découverte web \(vague finale\)", "recherche sur le web"),
    (r"\bOpenAIRE/publication\b", "OpenAIRE"),
]
_COLLECTE = [(re.compile(p), r) for p, r in _COLLECTE]
def libelle_collecte(s):
    s = str(s or "").strip()
    for rx, rep in _COLLECTE:
        s = rx.sub(rep, s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*,", ",", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;—–-")
    return s

POLE_SOURCE_PAR_ID = {}      # V7 : pôle écrit dans la source, avant attribution

def liste_changements(allents, facets, n_retraits):
    """« Ce qui a changé » (meta.changements) : l'historique d'une version précédente de la carte. Une nouvelle installation
    n'en a pas ; l'interface l'indique (rubrique vide)."""
    return []

# V6 (ECARTS_V5_EXTRAS n° 2 et 3) : la veille range parfois dans ses « phrases » une FORMULE de requête interne
# (« construction « participator*/participatif » + processus de recherche ») : affichée en clair, comme le fait le front.
RX_FORMULE_REQUETE = re.compile(r"construction\s*«\s*participator\*\s*/\s*participatif\s*»\s*\+\s*processus de recherche", re.I)
FORMULE_LISIBLE = "terme « participatory / participatif » associé à un processus de recherche"

def phrase_lisible(ph):
    return RX_FORMULE_REQUETE.sub(FORMULE_LISIBLE, str(ph or ""))

def motif_veille(titre, termes, collecte, media=False, plein_texte=False, est_vocab=None, vocab_titre=None, projets=None):
    """V6 (ECARTS_V5_EXTRAS n° 3) : « Pourquoi recensé ? » d'une notice de la veille, en clair — OÙ figurent les termes
    (titre, sinon texte ou chapeau) et d'où vient la notice ; avant : « terme(s) du lexique SCP détecté(s) — « … » ».
    V7 (parcours auteur V6) : seuls les termes du VOCABULAIRE de la recherche participative (`est_vocab`) sont présentés
    comme tels ; les autres mots-clés de la notice (« Humans », « Delphi Technique », « Vieillissement », « sustainability »)
    sont cités comme mots-clés d'indexation, sans en faire du vocabulaire participatif (56 fiches l'affirmaient à tort)."""
    src = f" ({collecte})" if collecte and collecte != "veille automatique" else ""
    if est_vocab is not None:
        brut = [t for t in termes if t]
        # V9 (validation V8) : un NOM DE PROJET recensé (« Opération Fourmis », « Capt'Air ») est cité comme tel, pas comme
        # « vocabulaire de la recherche participative »
        proj = [t for t in brut if projets and nrm(t) in projets]
        # V10 (validation V9) : « citizen science / participatory (concept OpenAlex) » est un classement AUTOMATIQUE d'OpenAlex,
        # pas un mot du titre ni du texte
        concepts = [re.sub(r"\s*\(concept OpenAlex\)\s*$", "", t) for t in brut if re.search(r"\(concept OpenAlex\)", t)]
        brut = [t for t in brut if not re.search(r"\(concept OpenAlex\)", t)]
        voc = [t for t in brut if t not in proj and (RX_FORMULE_REQUETE.search(t) or est_vocab(t))]
        autres = [phrase_lisible(t) for t in brut if t not in voc and t not in proj]
        cite0 = lambda L: ", ".join(f"« {t} »" for t in L)
        if not voc and vocab_titre:            # le vocabulaire est dans le TITRE (« Community engagement in… », corp-pub-278)
            voc = list(vocab_titre)
        if proj and not voc:
            ou_p = "son titre" if any(_term_rx(t).search(nrm(titre)) for t in proj) else ("son chapeau" if media else "son texte")
            return (f"Retenu{'' if media else 'e'} par la veille{' médias' if media else ''}{src} : {ou_p} nomme {cite0(proj)}, "
                    f"projet{'s' if len(proj) > 1 else ''} de recherche participative recensé{'s' if len(proj) > 1 else ''} "
                    "dans la cartographie" + (f" ; autres mots-clés de la notice : {cite0(autres)}." if autres else "."))
        if not voc and concepts:
            return (f"Classement automatique seulement : OpenAlex range cette publication sous le concept "
                    f"{cite0(concepts)} ; aucun terme de la recherche participative n'apparaît dans son titre ni dans les "
                    f"mots-clés de sa notice{src.replace(' (', ' (veille : ', 1) if src else ''}.")
        if not voc:
            # (l'aide l'annonce : « à défaut, les termes du lexique ; sinon « Motif de sélection non documenté » »)
            # V10d (audit V10, P21) : dire ce qui a fait la sélection — la veille automatique, sur ces mots-clés — et, pour
            # la décision médicale partagée, pourquoi elle reste à confirmer (le lecteur ne savait pas « ce qui a fait sa
            # catégorisation »)
            dmp = any(re.search(r"(?i)decision[- ]aid|shared decision|décision (?:médicale )?partagée|aide à la décision", t) for t in autres)
            return (f"Motif de sélection non documenté : la veille automatique{src} l'a retenue sur les mots-clés de sa notice "
                    f"({cite0(autres)}), qui ne relèvent pas du vocabulaire de la recherche participative"
                    + (" : la décision médicale partagée entre patient·es et soignant·es est voisine de la participation des "
                       "patient·es sans être, en soi, de la recherche participative" if dmp else "")
                    + " ; sa place dans la cartographie reste à confirmer.")
        base = motif_veille(titre, voc, collecte, media=media, plein_texte=plein_texte)
        if proj:
            base = base[:-1] + (f" ; {'il' if media else 'elle'} nomme aussi {cite0(proj)}, projet{'s' if len(proj) > 1 else ''} de recherche "
                                f"participative recensé{'s' if len(proj) > 1 else ''} dans la cartographie.")
        return base[:-1] + (f" ; autres mots-clés de la notice : {cite0(autres)}." if autres else ".")
    tt = [phrase_lisible(t) for t in termes if t]
    tn = nrm(titre)
    au_titre = [t for t, brut in zip(tt, termes) if not RX_FORMULE_REQUETE.search(brut) and _term_rx(brut).search(tn)]
    reste = [t for t in tt if t not in au_titre]
    cite = lambda L: ", ".join(f"« {t} »" if not t.startswith("terme «") else t for t in L)
    ou_reste = ("son chapeau" if media else "son texte intégral" if plein_texte else "son texte")
    if au_titre:
        corps = f"son titre emploie {cite(au_titre)}" + (f", et {ou_reste} {cite(reste)}" if reste else "")
    else:
        corps = f"{ou_reste} emploie {cite(reste)}"
    src = f" ({collecte})" if collecte and collecte != "veille automatique" else ""
    return (f"Retenu{'' if media else 'e'} par la veille{' médias' if media else ''}{src} : {corps}, vocabulaire "
            "de la recherche participative.")

def host_of(url):
    h = urllib.parse.urlparse(url or "").netloc.lower()
    return h[4:] if h.startswith("www.") else h

# Source VIDE : panne, ou instance neuve ? Une source qui a déjà été publiée pleine et qui revient vide est une
# panne : le build s'arrête. Une source qui n'a jamais été publiée pleine est celle d'une instance qui démarre
# (autre institution, premier passage) : elle est tolérée, sans réglage à poser ni à retirer. La mémoire de ce qui
# a été publié est backups/derniere-publication/, que publier.py met à jour après chaque publication réussie.
REFERENCE_SOURCES = DATA / "backups" / "derniere-publication"

def deja_publiee_pleine(name, key):
    """La source `name` a-t-elle déjà été publiée avec au moins une entrée dans sa liste `key` ?"""
    try:
        d = json.loads((REFERENCE_SOURCES / name).read_text("utf-8"))
        return isinstance(d, dict) and isinstance(d.get(key), list) and bool(d[key])
    except Exception:                         # noqa: BLE001 — pas de publication antérieure connue
        return False

def _source_items(name, key):
    """Liste d'items d'une SOURCE récoltée REQUISE (corpus, veille médias). V3 (DECISIONS_V3 §A3.2) : absente,
    illisible, sans liste « key » ou VIDE → ALERTE + arrêt (code 1, rien n'est écrit). Avant, la source
    manquante donnait [] et le seuil global de 70 % de publier.py laissait partir une page sans aucun média
    (22 cartes sur 991). Item non-dict → ignoré + ALERTE. (Liste vide tolérée tant que la source n'a jamais été
    publiée pleine : instance neuve.)"""
    p = DATA / name
    try:
        d = json.loads(p.read_text("utf-8"))
    except Exception as exc:                  # noqa: BLE001
        etat = "absente" if isinstance(exc, FileNotFoundError) else f"illisible ({exc.__class__.__name__})"
        alerte(f"source requise {name} {etat} → build arrêté, page en ligne conservée")
        raise AnnexeInvalide(f"source requise {name} {etat}")
    items = d.get(key) if isinstance(d, dict) else None
    if isinstance(items, list) and not items and not deja_publiee_pleine(name, key):
        print(f"   (instance neuve : {name} vide — toléré, cette source n'a encore jamais été publiée)")
        return []
    if not isinstance(items, list) or not items:
        etat = f"« {key} » vide" if isinstance(items, list) else f"« {key} » absent ou de type {type(items).__name__}"
        alerte(f"source requise {name} : {etat} → build arrêté, page en ligne conservée")
        raise AnnexeInvalide(f"source requise {name} : {etat}")
    bad = [i for i, x in enumerate(items) if not isinstance(x, dict)]
    if bad:
        alerte(f"source {name} : {len(bad)} item(s) mal formé(s) ignoré(s) (positions {bad[:10]})")
    return [x for x in items if isinstance(x, dict)]

def main():
    today = ref_date()
    YEAR_MAX = today.year + 1                 # borne des années plausibles = année du build + 1 (plus de 2027 figé)
    try:                                      # source principale : absente / illisible → arrêt, page en ligne conservée
        data = json.loads((DATA / "cartographie_donnees.json").read_text("utf-8"))
    except Exception as exc:                  # noqa: BLE001
        etat = "absente" if isinstance(exc, FileNotFoundError) else f"illisible ({exc.__class__.__name__})"
        alerte(f"source requise cartographie_donnees.json {etat} → build arrêté, page en ligne conservée")
        raise AnnexeInvalide(f"source requise cartographie_donnees.json {etat}")
    ents = data.get("entities") if isinstance(data, dict) else None
    if isinstance(ents, list) and not ents and not deja_publiee_pleine("cartographie_donnees.json", "entities"):
        print("   (instance neuve : aucune fiche vérifiée dans cartographie_donnees.json — toléré, rien n'a encore été publié)")
    elif not isinstance(ents, list) or not ents:
        alerte("source requise cartographie_donnees.json : « entities » absent, vide ou mal typé → build arrêté")
        raise AnnexeInvalide("source requise cartographie_donnees.json : « entities » absent, vide ou mal typé")
    bad = [i for i, e in enumerate(ents) if not isinstance(e, dict) or not e.get("id")]
    if bad:
        alerte(f"source cartographie_donnees.json : {len(bad)} fiche(s) sans identifiant ou mal formée(s) ignorée(s)")
    # Normalisation défensive des fiches : textes → texte, URL en liste → 1re URL, id → texte.
    ents = [norm_item(dict(e, id=str(e["id"])), ("name", "type", "faculty", "affiliation", "description", "url",
                                                  "institution", "source_run", "via", "oa_id", "orcid", "date"))
            for e in ents if isinstance(e, dict) and e.get("id")]
    for e in ents:                            # domaine / motif : liste de textes ou texte (jamais un nombre, un dict…)
        for f in ("domain", "evidence"):
            v = e.get(f)
            if isinstance(v, list):
                v = [x for x in v if isinstance(x, str) and x]
                e[f] = v if f == "domain" else " ; ".join(v)
            elif v is not None and not isinstance(v, str):
                e[f] = as_str(v)
        # V3 (DECISIONS_V3 §A3.3) : champs-LISTES calculés par le build ou relus comme listes, normalisés sans
        # exception. `xlinks` est recalculé plus bas (liens « En lien ») : une valeur source n'en est une que si
        # c'est une liste d'objets {id, via} ; `xlinks: {…}` faisait tomber le build (TypeError).
        xl0 = e.get("xlinks")
        if xl0 is not None:
            xl0 = [{"id": x["id"], "via": x["via"] if isinstance(x.get("via"), str) and x.get("via") else "lien"}
                   for x in (xl0 if isinstance(xl0, list) else [])
                   if isinstance(x, dict) and isinstance(x.get("id"), str) and x.get("id")]
            if xl0:
                e["xlinks"] = xl0
            else:
                e.pop("xlinks", None)
        if "autres_sources" in e:
            e["autres_sources"] = [u for u in (e["autres_sources"] if isinstance(e["autres_sources"], list)
                                               else [e["autres_sources"]]) if isinstance(u, str) and u.startswith("http")]
    # Items récoltés : auteurs en chaîne → liste, URL en liste → 1re URL, année → entier (jamais d'exception).
    # (les blocs `corpus` / `media` publiés restent les items SOURCE tels quels ; les copies normalisées
    # ne servent qu'à construire les cartes)
    corpus_src = _source_items("cs_corpus_publications.json", "publications")
    corpus = [norm_item(p, ("title", "url", "doi", "source", "kind", "scp_tier", "scp_motif", "tier_motif"),
                        ("authors",), ("phrases",)) for p in corpus_src]
    try:
        # vocabulaire du domaine, commun à toutes les institutions (defaults/lexicon.json)
        lexicon = json.loads((HERE.parent / "defaults" / "lexicon.json").read_text("utf-8"))
        lexicon = lexicon if isinstance(lexicon, dict) else {}
    except Exception:                         # noqa: BLE001
        alerte("defaults/lexicon.json absent ou illisible → motifs « Pourquoi recensé ? » des médias moins précis")
        lexicon = {}
    media_src = _source_items("cs_media_evenements.json", "items")
    media = [norm_item(m, ("title", "url", "doi", "source", "etype", "snippet", "scp_tier", "scp_motif", "tier_motif"),
                       ("authors",), ("institutions",)) for m in media_src]
    # Fichiers annexes : absents → build dégradé + ALERTE ; présents mais invalides → arrêt (AnnexeInvalide).
    OV = load_json("retours_scp_overrides.json", {}, valider_overrides)
    # V3 : chaque entrée a été validée à la lecture (valider_overrides) — une entrée invalide arrête le build.
    # V4 (§B6) : surcharges du lexique des thèmes (retraits, ajouts, « titre seulement »), avant tout classement.
    for n in appliquer_lexique(OV.get("lexique") or {}):
        print(f"   (lexique : {n})")
    def ov_section(nom):
        return dict(OV.get(nom) or {})
    OV_EXCL, OV_TYPES, OV_POLES = ov_section("exclusions"), ov_section("types"), ov_section("poles")
    OV_THEMES, OV_MEDIAS, OV_NOMS = ov_section("themes"), ov_section("medias"), ov_section("noms")
    OV_AFF = ov_section("affiliations")      # {id: {affiliation, source, motif}} : affiliation vérifiée à la main
    OV_FICHES = ov_section("fiches")         # V3 : {id: {description?, affiliation?, faculty?, url?, year?, date?, motif}}
    # Variantes d'orthographe d'une même personne (« Lilith » OpenAlex vs « Lilit » Unisciences) → nom canonique
    ALIAS = {pkey(k): v.get("nom_canonique") for k, v in ov_section("alias_personnes").items()}
    def alias(nm):
        return ALIAS.get(pkey(nm), nm)
    fiches_appliquees = set()
    FICHE_DIRECTS = FICHE_CHAMPS_TEXTE + ("year", "date", "evidence")
    def appliquer_fiche(e, finale=False):
        """Section « fiches » : remplace (ou retire, si null) les champs corrigés à la main. Appliquée DÈS la
        lecture (les règles de pôle, de thème, de statut et l'anachronisme lisent les valeurs corrigées) puis
        à nouveau en fin de build (l'enrichissement des personnes réécrit description et lien).
        V4 (§B10) : `people` n'est appliqué qu'à la lecture (les noms passent ensuite par les alias et la
        reconnaissance des personnes, comme ceux de la source) ; `subtype`, `confidence`, `verifie` et
        `fiabilite_motif` sont lus au moment du calcul du sous-type et de la fiabilité."""
        ov = OV_FICHES.get(e.get("id"))
        if not ov:
            return
        for f in FICHE_DIRECTS:
            if f in ov:
                if ov[f] is None:
                    if f == "evidence" and finale:
                        e[f] = EVIDENCE_DEFAUT    # (« Pourquoi recensé ? » jamais vide, même retiré à la main)
                    else:
                        e.pop(f, None)
                else:
                    e[f] = ov[f].strip() if isinstance(ov[f], str) else ov[f]
        if "evidence" in ov:
            e.pop("_ev_tier", None)           # (le motif n'est plus celui du tri de pertinence)
        if "url" in ov:
            e.pop("url_original", None)       # (adresse d'origine de l'ancien lien archivé : plus valable)
        if "people" in ov and not finale:
            e["people"] = [alias(p.strip()) for p in (ov["people"] or [])]
        fiches_appliquees.add(e.get("id"))
    STATUTS = load_json("statuts_projets.json", {"projets": {}}, valider_statuts)["projets"]
    # Statuts vérifiés (entrées déjà validées à la lecture) : casse et espaces normalisés.
    for k in sorted(STATUTS):
        v = STATUTS[k]
        s0 = v.get("statut")
        v["statut"] = STATUTS_CONNUS.get(s0.strip().lower()) if isinstance(s0, str) else None
    # V3 (DECISIONS_V3 §A3.13) : pôle des publications d'après l'affiliation institution d'origine DÉCLARÉE par leurs auteur·es
    # (annexe produite par enrich_poles_publications.py). Absente → ALERTE informative, build normal ;
    # présente mais invalide → arrêt (règle des annexes).
    POLES_PUB = load_json("poles_publications.json", {"publications": {}}, valider_poles_publications,
                          absente="publications sans auteur·e reconnu·e laissées au repli « non identifié » "
                                  "(information, pas une panne)")["publications"]
    # Liste des chercheur·es de l'institution (instance.toml, [people] file ; people.py) : nom et organisation des listes
    # (son nom sert d'unité de rattachement pour le pôle). Sans liste : [] (les personnes viennent des ressources).
    from instance import runtime as rt
    roster: list = [{"name": r["name"], "aff": next((o.name for o in rt.INST.organisations if o.id == r.get("organisation")), ""),
                     **({"orcid": r["orcid"]} if r.get("orcid") else {})} for r in rt.INST.people]
    for e in ents:                            # corrections de champs (section « fiches ») : avant toute règle
        appliquer_fiche(e)
        # V4 (§B7) : texte de la fiche SOURCE (après corrections), lu par la règle du sous-type des projets — avant que
        # le build n'y ajoute des champs calculés (pole_basis, motifs de surcharges…).
        e["_src_json"] = json.dumps({k: v for k, v in e.items() if not str(k).startswith("_")}, ensure_ascii=False)

    # Toute carte retirée — y compris en cascade — a une ligne ici, avec son motif (→ meta.exclusions,
    # meta.redirections pour les doublons, meta.retraits pour le reste, et exclusions.json).
    exclusions = []          # {id, titre, type_orig, categorie, motif, garder?}
    fusions = []             # (id retiré, id gardé, report) : ce qu'il faut reporter sur la fiche gardée
    excl_people = {}         # pkey → ids des cartes retirées qui citaient cette personne (retraits en cascade)
    def exclure(x, cat, motif, name=None, torig=None, garder=None, report=None, cascade=True, voir=None):
        if isinstance(x, dict) and cascade:
            for p in as_list(x.get("people")) + as_names(x.get("authors")) + as_names((report or {}).get("authors")):
                excl_people.setdefault(pkey(p), []).append(x.get("id"))
        lien = as_str(x.get("url")) if isinstance(x, dict) else None
        exclusions.append({"id": x.get("id") if isinstance(x, dict) else x,
                           "titre": short(name or (x.get("name") or x.get("title") if isinstance(x, dict) else ""), 110),
                           "type_orig": torig or (x.get("type") if isinstance(x, dict) else None),
                           "categorie": cat, "motif": motif, **({"garder": garder} if garder else {}),
                           **({"url": lien} if isinstance(lien, str) and lien.startswith("http") else {}),
                           # V5 : nom COMPLET (alias de recherche de la fiche gardée) et renvoi « voir la fiche … » (§B5.11)
                           "_nom": str(name or (x.get("name") or x.get("title") if isinstance(x, dict) else "") or ""),
                           **({"voir": voir.strip()} if isinstance(voir, str) and voir.strip() else {})})
        if garder and report:
            fusions.append((exclusions[-1]["id"], garder, report))

    # Tri de PERTINENCE (triage agents 2026-06-23) : on retire les ressources jugées
    # ECARTER (bruit : offres d'emploi, annonces, présentations, clinique, taxonomie,
    # théorie politique, matches de concept incidents). Seuil B = garder GARDER+LIMITE.
    # Les items non triés (futur moissonnage) n'ont pas de scp_tier → conservés.
    n_ecartes = sum(1 for p in corpus if p.get("scp_tier") == "ECARTER") + \
        sum(1 for m in media if m.get("scp_tier") == "ECARTER")
    # V4 (DECISIONS_V4 §B9) : les écartés du tri figurent AUSSI dans la liste publique des retraits (exclusions.json)
    # et dans meta.retraits, avec leur motif — une carte jugée ECARTER par D3 disparaissait sinon sans trace. Même id
    # que leur carte (corp-<id>, med-<empreinte de l'adresse>). Pas de retrait en cascade des personnes.
    ecartes_tri = []
    for p in corpus:
        if p.get("scp_tier") == "ECARTER" and p.get("id"):
            ecartes_tri.append(({"id": f"corp-{p['id']}", "name": clean_title(p.get("title")) or p["id"],
                                 "url": p.get("url")}, "publication", p.get("tier_motif") or p.get("scp_motif")))
    for m in media:
        if m.get("scp_tier") == "ECARTER":
            mk = (m.get("url") or m.get("title") or "").strip().lower()
            if mk:
                ecartes_tri.append(({"id": "med-" + hashlib.md5(mk.encode("utf-8")).hexdigest()[:10],
                                     "name": clean_title(m.get("title")) or mk, "url": m.get("url")}, "média",
                                    m.get("tier_motif") or m.get("scp_motif")))
    corpus_src = [p for p, q in zip(corpus_src, corpus) if q.get("scp_tier") != "ECARTER"]
    corpus = [p for p in corpus if p.get("scp_tier") != "ECARTER"]
    media_src = [m for m, q in zip(media_src, media) if q.get("scp_tier") != "ECARTER"]
    media = [m for m in media if m.get("scp_tier") != "ECARTER"]

    # Dédup par numéro de subside FNS : un même subside apparaît parfois 2 fois
    # (entité 'financement' curatée csp-* ET 'projet' brute fns_abs_*) avec des titres
    # FR/EN divergents → la dédup par nom/URL échouait. On groupe par n° de grant SNF
    # (où qu'il soit dans la fiche) et on garde la version curatée (id csp-*).
    # Même logique pour un projet européen (n° de projet CORDIS) : ENERGISE était à la fois une fiche
    # curée (csp-272) et une fiche CORDIS brute (eu_g727642).
    def _snf(e):
        m = re.search(r"data\.snf\.ch/grants/grant/(\d+)", json.dumps(e, ensure_ascii=False))
        return m.group(1) if m else None
    def _cordis(e):
        m = re.search(r"cordis\.europa\.eu/project/id/(\d+)", json.dumps(e, ensure_ascii=False))
        return m.group(1) if m else None
    # V3 (DECISIONS_V3 §A3.8) : SEULES des fiches de même nature (projet/financement ↔ projet/financement) sont
    # fusionnées ; une publication (ou une structure) qui CITE le subside reste une carte, reliée au projet par
    # le lien « même subside FNS » (avant : fusionnée dans le projet et redirigée).
    NATURE_PROJET = ("projet", "financement")
    def nature_travail(e):
        ovt = OV_TYPES.get(e.get("id")) or {}
        t = ovt.get("type") if isinstance(ovt.get("type"), str) and ovt.get("type") else e.get("type")
        return t if isinstance(t, str) else ""
    grants = {}
    for e in ents:
        if nature_travail(e) not in NATURE_PROJET:
            continue
        g = _snf(e)
        if g:
            grants.setdefault("fns:" + g, []).append(e)
        c = _cordis(e)
        if c:
            grants.setdefault("ue:" + c, []).append(e)
    drop = {}
    for g, grp in grants.items():
        if len(grp) > 1:
            keep = next((x for x in grp if str(x.get("id", "")).startswith("csp-")), grp[0])
            for x in grp:
                if x.get("id") != keep.get("id") and x.get("id") not in drop:
                    drop[x.get("id")] = (x, keep.get("id"), g)
    def report_of(x):
        """Ce qu'une fiche retirée comme doublon apporte à la fiche gardée (personnes, année, lien, subsides)."""
        return {"people": as_list(x.get("people")), "year": x.get("year"), "url": x.get("url"),
                "grants": sorted({g for g in (_snf(x),) if g})}
    if drop:
        ents = [e for e in ents if e.get("id") not in drop]
        for x, kid, g in drop.values():
            exclure(x, "doublons", f"règle : même {'subside FNS' if g.startswith('fns') else 'projet européen (CORDIS)'} "
                    f"n° {g.split(':')[1]} que {kid} (on garde la fiche vérifiée à la main)", garder=kid,
                    report=report_of(x))

    # Normalisation confidence : certaines entités curées la stockent en TEXTE
    # ("très haute"/"haute"/"moyenne") au lieu d'un float → confTier/filtre/tri front
    # les classaient toutes "faible". On homogénéise en float pour tout le monde.
    CONF_WORD = {"très haute": 0.95, "tres haute": 0.95, "haute": 0.88,
                 "moyenne": 0.75, "faible": 0.55}
    # Affiliations tronquées (cap source ~34 car., coupées mi-mot) : on RESTAURE la forme
    # complète quand elle existe ailleurs (même préfixe de 34) ou via une table institution d'origine connue.
    # V8 (validation V7) : la forme restaurée est le NOM DE L'UNITÉ (coupé au 1er « , », « ; » ou tiret après les 34
    # caractères), la plus courte trouvée — avant, la 1re chaîne complète l'emportait, et 8 personnes de l'IGD recevaient
    # l'affiliation détaillée d'un PROJET (« …groupe de recherche études urbaines (Muriel Delabarre, Benoît Dugua) ;
    # partenariat Service d'urbanisme… », csp-074)
    full_affs = {}
    for e in ents:
        for _f in ("faculty", "affiliation"):
            v = e.get(_f)
            if isinstance(v, str) and len(v.strip()) > 34:
                v = v.strip()
                m = re.search(r"[,;]|\s[—–-]\s|\s/\s", v[34:])
                unite = v[:34 + m.start()].strip() if m else v
                if v[:34] not in full_affs or len(unite) < len(full_affs[v[:34]]):
                    full_affs[v[:34]] = unite
    CANON_AFF: dict = {}       # affiliations tronquées connues (instance d'origine) : aucune pour l'institution
    def canon_aff(v):
        if not isinstance(v, str):
            return v
        v = v.strip()
        if len(v) == 34:                       # longueur = cap source → probable troncature
            return CANON_AFF.get(v) or full_affs.get(v) or v
        return v
    for e in ents:
        # Traçabilité : catégorie, thème et pôle TELS QUE DANS LA SOURCE (avant toute règle).
        e["type_orig"] = e.get("type")
        e["_src_theme"], e["_src_pole"] = e.get("theme"), e.get("pole")
        e["_conf_word"] = e.get("confidence") if isinstance(e.get("confidence"), str) else None
        c = e.get("confidence")
        if isinstance(c, str):
            try:                                   # « 0.72 » (nombre en texte) → 0.72, pas le défaut 0.6
                e["confidence"] = float(c.strip().replace(",", "."))
            except ValueError:
                e["confidence"] = CONF_WORD.get(c.strip().lower(), 0.6)
        # people parfois en CHAÎNE (« ['Nom'] ») → vraie liste (liens fiables)
        e["people"] = [alias(p) for p in as_list(e.get("people"))]
        # domain parfois en TABLEAU (clusters du lexique) → aplati en chaîne propre,
        # sans le libellé de cluster interne « Termes noyaux ». Vide → repli affiliation
        # (géré par le `||` du front), donc on n'invente rien.
        if isinstance(e.get("domain"), list):
            e["domain"] = " · ".join(x for x in e["domain"] if x and nrm(x) != "termes noyaux")
        # faculty/affiliation : restauration des tronquées puis retrait du connecteur pendant.
        for _f in ("faculty", "affiliation"):
            v = e.get(_f)
            if isinstance(v, str):
                v = canon_aff(v)
                while True:
                    v2 = re.sub(r"\s+(?:de|du|des|et|aux?|les?|la|en|d|l)$", "", v, flags=re.I).strip()
                    if v2 == v:
                        break
                    v = v2
                e[_f] = v
        # année dérivée de la date exacte si absente (cohérence tri/affichage)
        if e.get("date") and not e.get("year"):
            m = re.match(r"(\d{4})", str(e["date"]))
            if m:
                e["year"] = int(m.group(1))
        # noms de personnes : retire le rôle accolé + « Nom, Prénom » → « Prénom Nom »
        if e.get("type") in ("chercheur·e", "personne"):
            e["_raw_name"] = alias(re.split(r"\s+[—–]\s+", (e.get("name") or "").strip())[0])
            e["name"] = alias(person_name(e.get("name")))
        # URL de fiche Unisciences MORTE (PerNum vide → formulaire de recherche générique)
        # → on la retire : pas de lien « Source ↗ » cassé.

    # --- §1 EXCLUSIONS et RECLASSEMENTS des fiches curées (surcharges tracées + règle formations) ---
    kept = []
    for e in ents:
        ov = OV_EXCL.get(e.get("id"))
        if ov:
            g = ov.get("garder") if isinstance(ov.get("garder"), str) else None
            cat_ov = ov.get("categorie") if isinstance(ov.get("categorie"), str) and ov.get("categorie") else "exclusions_manuelles"
            # (surcharge manuelle : on reporte personnes / année / subsides, PAS l'URL — la fiche peut avoir
            #  été retirée justement pour un lien faux, ex. eu_101148424 qui pointe vers un autre projet CORDIS)
            exclure(e, cat_ov, str(ov.get("motif") or ""), garder=g,
                    report=dict(report_of(e), url=None) if g else None, voir=ov.get("voir"))
            continue
        ovt = OV_TYPES.get(e.get("id"))
        if ovt and isinstance(ovt.get("type"), str) and ovt.get("type"):
            e["type"] = ovt["type"]                 # type « de travail » (ex. production → projet)
            e["_type_motif"] = ovt.get("motif")
        # V3 (DECISIONS_V3 §A3.1) : fiche sans nom ou sans type (fiche « lance » incomplète…) → jamais publiée.
        manque = [f for f in ("name", "type") if not (isinstance(e.get(f), str) and re.search(r"\w", e[f]))]
        if manque:
            exclure(e, "sans_titre", f"fiche source sans {' ni '.join('nom' if f == 'name' else 'type' for f in manque)} "
                    "exploitable : non publiée", name=e.get("name") or e.get("id"))
            alerte(f"fiche {e.get('id')} de cartographie_donnees.json sans "
                   f"{' ni '.join('nom' if f == 'name' else 'type' for f in manque)} exploitable "
                   f"(source_run {e.get('source_run') or '?'}, lien {e.get('url') or '—'}) → écartée des cartes (sans_titre)")
            continue
        # Une formation décidée par une personne (fichier de revue : source_run « lance-… ») ou publiée avec une preuve
        # par le cron, sur le texte entier de sa page (`connection`), n'est pas rejugée ici sur son seul intitulé.
        decidee = str(e.get("source_run") or "").startswith("lance-") or isinstance(e.get("connection"), dict)
        if e.get("type") == "formation" and not decidee:
            blob = nrm(" ".join(str(e.get(f) or "") for f in ("name", "domain")))
            if not terms_in(blob, FORMATION_SCP_RX):
                exclure(e, "formations_hors_scp", "règle : aucun terme de recherche participative, de sciences "
                        "citoyennes ni de participation citoyenne dans l'intitulé ou le domaine de la formation")
                continue
        kept.append(e)
    ents = kept

    # --- 1 ressource = 1 carte : fusion du CORPUS + des MÉDIAS dans les cartes ---
    # Chaque publication / média devient une carte (type publication|média) avec un
    # THÈME classé (même heuristique que les entités), dédupliquée vs les entités
    # curées, et marquée src=corpus|media → reste HORS du graphe (pilotage = cartographie
    # curée). Cartes « fines » : titre, année, auteurs, lien.
    def _ndoi(x): return (as_str(x) or "").lower().replace("https://doi.org/", "").strip()
    # subside FNS → fiche recensée qui le porte (la fiche vérifiée à la main d'abord)
    ent_grant_id = {}
    for e in sorted(ents, key=lambda x: 0 if str(x.get("id")).startswith("csp-") else 1):
        if e.get("type") not in NATURE_PROJET:   # V3 : la fiche du subside, pas une publication qui le cite
            continue
        g = _snf(e)
        if g:
            ent_grant_id.setdefault(g, e.get("id"))

    # --- personnes RECENSÉES : une carte pub/média ne montre/relie QUE des auteurs
    #     qui correspondent à une personne déjà dans la cartographie curée (pkey). ---
    # Roster recensé = personnes des entités ACTEURS (chercheur·e/personne/projet/unité/
    # réseau/dispositif…). On EXCLUT les listes d'auteurs des publications/productions
    # curées (elles contiennent des co-auteur·es externes non recensé·es).
    BIB = {"publication", "production"}
    recensed = {}        # pkey -> nom d'affichage canonique (« Prénom Nom »)
    recensed_inst = {}   # pkey -> institution (périmètre) de la personne
    raw_names = {}       # pkey -> forme brute (« Nom, Prénom » quand connue : sert au nom de famille)
    shown = {}           # pkey -> nom affiché d'une personne AYANT une fiche (fiche personne)
    for e in ents:
        if e.get("type") not in BIB:
            for p in (e.get("people") or []):
                k = pkey(p)
                if k and "," in p:
                    raw_names.setdefault(k, p)
        if e.get("type") in ("chercheur·e", "personne"):
            k = pkey(e.get("name"))
            if k:                                 # nom vide → ne pas polluer l'index avec une clé ""
                shown.setdefault(k, e.get("name"))
                if "," in (e.get("_raw_name") or "") or k not in raw_names:
                    raw_names[k] = e.get("_raw_name") or e.get("name")
    for r in roster:
        k = pkey(r.get("name"))
        if k and ("," in (r.get("name") or "") or k not in raw_names):
            raw_names[k] = r.get("name")
    # Index (nom de famille, initiale du prénom) → pkeys : reconnaît « Durand, M.A. » = Marie-Anne
    # Durand, « Claire S. Exemple » = Claire Exemple (prénom compatible, candidat UNIQUE).
    fam_idx = {}
    for k, raw in raw_names.items():
        first, fam = split_name(raw)
        fn, fa = nrm(first), nrm(fam)
        if fn and fa:
            fam_idx.setdefault((fa, fn[0]), {})[k] = fn
            # nom composé (« Barjolle Musard », « Schaad Noble ») : aussi indexé sous sa 1re partie, mais
            # seulement pour un prénom identique (« Dominique Barjolle » = Dominique Barjolle Musard).
            if " " in fa and fa.split()[0] not in PARTICLES:
                fam_idx.setdefault((fa.split()[0], fn[0]), {}).setdefault(k, "=" + fn)
    # V2 — alias de noms appliqués PARTOUT (projets compris, pas seulement aux publications) : un nom
    # composé incomplet (« Dominique Barjolle ») d'une liste de personnes est remplacé par le nom complet
    # de la personne connue (fiche ou liste des chercheur·es : « Dominique Barjolle Musard »), si le
    # candidat est UNIQUE et le prénom IDENTIQUE. Sinon ses projets et ses publications ne se reliaient pas.
    connus = set(shown) | {pkey(r.get("name")) for r in roster}   # personnes AYANT une fiche ou dans la liste IRIS
    def canon_person(nm):
        k = pkey(nm)
        if not k or k in connus:             # (une forme « Barjolle, Dominique » d'une liste n'est pas « connue »)
            return nm
        first, fam = split_name(nm)
        fn, fa = nrm(first), nrm(fam)
        if not (fn and fa):
            return nm
        cands = [kk for kk, kfn in fam_idx.get((fa, fn[0]), {}).items() if kfn.startswith("=") and kfn[1:] == fn]
        if len(cands) != 1:
            return nm
        return shown.get(cands[0]) or flip_name(raw_names[cands[0]])
    n_canon = 0
    for e in ents:
        if e.get("type") not in BIB and e.get("type") not in ("chercheur·e", "personne"):
            new = list(dict.fromkeys(canon_person(p) for p in (e.get("people") or [])))
            n_canon += sum(1 for a, b in zip(e.get("people") or [], new) if a != b)
            e["people"] = new
    for e in ents:                                # personnes RECENSÉES (noms déjà canoniques)
        if e.get("type") not in BIB:
            for p in (e.get("people") or []):
                k = pkey(p)
                if k and k not in recensed:
                    recensed[k] = flip_name(re.sub(r"\s*\(.*$", "", p).strip())
                    recensed_inst[k] = e.get("institution")
        if e.get("type") in ("chercheur·e", "personne"):
            k = pkey(e.get("name"))
            if k:
                if k not in recensed:
                    recensed[k] = e.get("name")   # déjà flippé plus haut
                recensed_inst[k] = e.get("institution")
    def match_person(author):
        """Auteur·e (chaîne libre) → pkey d'une personne connue (recensée, fiche personne ou liste des
        chercheur·es), ou None. V2 : une personne nommée seulement sur une carte ACTEUR (projet, dispositif…)
        est reconnue (`k in recensed`) — la V1 ne regardait que `raw_names` et avait coupé ~90 liens
        publication ↔ projet (ex. Anne Freitag)."""
        author = alias(author)
        k = pkey(author)
        if k in raw_names or k in recensed:
            return k
        first, fam = split_name(author)
        fn, fa = nrm(first), nrm(fam)
        if not (fn and fa):
            return None
        initials_only = all(len(t) <= 2 for t in fn.split())
        cands = [kk for kk, kfn in fam_idx.get((fa, fn[0]), {}).items()
                 if (kfn.startswith("=") and kfn[1:].split()[0] == fn.split()[0])
                 or (not kfn.startswith("=") and (initials_only or kfn.split()[0] == fn.split()[0]))]
        return cands[0] if len(cands) == 1 else None
    def recensed_people(authors):
        """Auteur·es reconnu·es comme personnes recensées → noms affichés. V2 : plus de coupe à 6 (une
        personne recensée co-autrice ne doit jamais disparaître des liens de la carte)."""
        out = []
        for a in (authors or []):
            k = match_person(a)
            if k in recensed and recensed[k] not in out:
                out.append(recensed[k])
        return out
    def card_inst(people, fallback):
        # institution (périmètre) d'une carte = celle de sa 1re personne recensée.
        for nm in (people or []):
            ii = recensed_inst.get(pkey(nm))
            if ii:
                return ii
        return fallback
    CONF = {"GARDER": 0.85, "LIMITE": 0.72}

    # Même règle pour les publications/productions CURÉES : ne garder que les
    # personnes recensées (on retire les co-auteur·es externes des listes d'auteurs).
    # Pour les cartes-personnes : on retire le doublon « self » (chip redondant).
    for e in ents:
        if e.get("type") in BIB:
            e["_authors"] = list(e.get("people") or [])
            e["people"] = recensed_people(e.get("people"))
        elif e.get("type") in ("chercheur·e", "personne"):
            # On GARDE le « self » (nom propre) : la fiche personne est ainsi enregistrée
            # dans l'index byPerson → toute carte qui la recense pointe vers elle ET
            # réciproquement (lien bidirectionnel). Le chip redondant est masqué au front.
            e["people"] = [e.get("name")]

    # Lexique SCP (termes cœur + haut signal) → motif factuel des médias sans motif documenté.
    # (V3 : listes du lexique mal typées — cluster non-objet, terme non textuel — ignorées sans exception)
    lex_terms = [t for t in as_names(lexicon.get("high_signal_terms"))]
    for cl in (lexicon.get("clusters") if isinstance(lexicon.get("clusters"), list) else []):
        if isinstance(cl, dict) and cl.get("core"):
            lex_terms += [t for lang in ("fr", "en", "de") for t in as_names(cl.get(lang))]
    lex_rx = [(t, _term_rx(t)) for t in dict.fromkeys(lex_terms) if len(nrm(t)) >= 4]
    # V4 (DECISIONS_V4 §B4) : 2e passe tolérante au SINGULIER — les termes du lexique sont souvent écrits au pluriel
    # (« sciences citoyennes ») et `_term_rx` ne tolère que le pluriel : « science citoyenne » (med-1d7a93675d,
    # med-ec234b975b) n'était pas reconnue. Utilisée seulement quand la 1re passe ne trouve rien (motifs existants inchangés).
    def _term_rx_sg(t):
        return _term_rx(" ".join(w[:-1] if len(w) > 3 and w[-1] in "sx" else w for w in nrm(t).split()))
    lex_rx_sg = [(t, _term_rx_sg(t)) for t, _rx in lex_rx]
    # V7 (parcours auteur V6) : VOCABULAIRE de la recherche participative, pour les motifs de la veille — familles
    # participatives du lexique (noyau, co-construction, acteurs, dispositifs, délibération, coproduction en santé / PPI /
    # décision partagée, épistémologie de la recherche participative), termes à haut signal, termes cœur et de méthode ;
    # pour les familles thématiques mixtes (urbain, humanités, biodiversité), seulement les termes qui disent la participation.
    # Les familles purement thématiques (inégalités, médiation, durabilité) n'en font pas partie.
    _voc = list(as_names(lexicon.get("high_signal_terms")))
    # marqueurs de participation (defaults/themes.toml) ; familles du lexique : « use » = all | participation | none
    _MARQ = re.compile(_vocab.alt("themes", "participation_markers"))
    for cl in (lexicon.get("clusters") if isinstance(lexicon.get("clusters"), list) else []):
        if not isinstance(cl, dict):
            continue
        tous = [t for lang in ("fr", "en", "de") for t in as_names(cl.get(lang))]
        if cl.get("use") == "all":
            _voc += tous
        elif cl.get("use") == "participation":
            # « personalized health », « research ethics » ne disent pas la participation : seuls les termes qui la disent
            _voc += [t for t in tous if _MARQ.search(nrm(t) + " ")]
    _voc += as_names(lexicon.get("extra_terms"))
    # la décision clinique partagée n'est pas de la recherche participative (defaults/lexicon.json « not_participation »)
    _non = [nrm(x) for x in as_names(lexicon.get("not_participation"))]
    _voc = [t for t in _voc if not any(x in nrm(t) for x in _non)]
    _voc_rx = [_term_rx(t) for t in dict.fromkeys(_voc) if len(nrm(t)) >= 3]
    HEAD_STOP_VEILLE = set(_vocab.terms("organisations", "head_stop_monitoring"))
    _voc_pairs = [(t, _term_rx(t)) for t in dict.fromkeys(_voc) if len(nrm(t)) >= 6]
    def vocab_dans(txt):
        b = nrm(txt)
        # V10b : + termes cœur et signaux de participation (« A Participatory Approach… », corp-pub-105)
        out = [t for t, rx in _voc_pairs + list(FORMES_CORE_RX) if rx.search(b)]
        if not out:                            # signal seul (« particip… ») : le MOT tel qu'écrit dans le titre
            for st in PARTICIPATION_SIGNAL:
                m = re.search(r"(?i)(?<![\wÀ-ÿ])(" + re.escape(st) + r"[\wÀ-ÿ'’-]*)", txt or "")
                if m:
                    out.append(m.group(1))
        return list(dict.fromkeys(out))[:3]
    # V9 (validation V8) : NOMS de projets et structures recensés (« Opération Fourmis », « Capt'Air ») — cités comme projets,
    # jamais comme « vocabulaire de la recherche participative » ; une tête qui contient elle-même un mot de participation
    # (« Participatory action research… ») reste du vocabulaire
    NOMS_PROJETS = set()
    for x in ents:
        if x.get("type") == "projet":          # V10 : « Fondation Leenaards » (financeur) n'est pas un projet
            h_ = nrm(re.split(r"\s+[—–-]\s+|\s*\(|\s*:\s", x.get("name") or "")[0].strip())
            if len(h_) >= 6 and h_ not in HEAD_STOP_VEILLE and not _MARQ.search(h_ + " ") and \
                    not any(rx.search(h_) for _t, rx in FORMES_CORE_RX):
                NOMS_PROJETS.add(h_)
    def termes_lexique(txt, n=4):
        blob = nrm(txt)
        return ([t for t, rx in lex_rx if rx.search(blob)] or [t for t, rx in lex_rx_sg if rx.search(blob)])[:n]
    def src_label(s):
        return clean_dom(re.sub(r"\s*\((?:lance|quotidien|repêchage|toutes-sources|cloture)[^)]*\)", "", s or "",
                                flags=re.I), 80) or "veille automatique"
    def est_vocab_rp(t):
        b = nrm(t)
        return bool(b) and b not in NOMS_PROJETS and (any(rx.search(b) for rx in _voc_rx) or any(rx.search(b) for _t, rx in FORMES_CORE_RX)
                            or any(rx.search(b) for _t, rx in FORMES_METHODE_RX) or any(rx.search(b) for rx in PARTICIPATION_RX))

    # --- DÉDOUBLONNAGE des publications (V2, DECISIONS_V2 §A2.5) -----------------------------------
    # On ne fusionne que des ressources de MÊME NATURE réellement identiques : (1) même DOI (champ doi ou
    # DOI lisible dans l'URL) ; (2) même titre normalisé ; (3) titre quasi identique (ratio ≥ 0,9) ; (4) le
    # titre de l'une est le DÉBUT du titre de l'autre (sous-titre ou mention ajoutés), même année si connue.
    # Jamais : deux DOI distincts, deux natures différentes (jeu de données / code / préprint ≠ article),
    # ni le seul préfixe de 60 caractères (supprimé : deux articles d'une même série commencent pareil).
    # Un correctif / fichier annexe (DOI propre) n'est pas un doublon : c'est une NOTICE DÉRIVÉE, retirée
    # avec un motif qui nomme la publication. Une publication qui CITE un subside n'est pas le projet :
    # elle reste, avec un lien « même subside FNS ». Préférence : fiche vérifiée à la main > article
    # lui-même (pas son correctif) > verdict « retenue » > présence d'un DOI > ordre source.
    RX_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)
    def doi_of(*vals):
        for v in vals:
            m = RX_DOI.search(as_str(v) or "")
            if m:
                return m.group(1).lower().rstrip(".,;)")
        return None
    NATURES_DISTINCTES = {"jeu de données", "code", "préprint"}
    def nature(sub):
        return sub if sub in NATURES_DISTINCTES else "texte"
    _DERIVE = _vocab.alt("subtypes", "publication", "derived")
    RX_DERIVE = re.compile(r"^(" + _DERIVE + r")\s+")
    def title_key(t):
        t = nrm(clean_title(t))
        t = re.sub(r"^(" + _DERIVE + r"|cn\d+|" + _vocab.alt("subtypes", "publication", "thesis") + "|"
                   + _vocab.alt("subtypes", "publication", "memoire") + "|" + _vocab.alt("subtypes", "publication", "dataset")
                   + r")\s+", "", t)
        return re.sub(r"\s+preprint$", "", t)       # « … Scoping Review (Preprint) »
    # V3 (DECISIONS_V3 §A3.8) : un PRÉPRINT ou un RÉSUMÉ DE CONGRÈS (« CN37 … ») et l'article publié, au titre
    # quasi identique et aux mêmes auteur·es, sont le MÊME travail (malgré deux DOI) : on garde l'article et on
    # redirige l'autre (6 paires en V2, dont corp-pub-187 / corp-pub-234 sans aucun lien entre elles).
    RX_CONGRES = re.compile(r"^\s*CN\d+\b", re.I)
    def familles(auteurs):
        """Noms de famille normalisés (dernier mot) d'une liste d'auteur·es, dans l'ordre."""
        out = []
        for a in as_names(auteurs):
            fam = nrm(split_name(re.sub(r"\s*\(.*$", "", a))[1]).split()
            if fam and fam[-1] not in out:
                out.append(fam[-1])
        return out
    def memes_auteurs(f1, f2):
        """Mêmes auteur·es : même 1er auteur·e, ou au moins deux noms communs (un seul si une liste n'en a qu'un)."""
        if not f1 or not f2:
            return False
        communs = set(f1) & set(f2)
        return f1[0] == f2[0] or len(communs) >= 2 or (min(len(f1), len(f2)) == 1 and bool(communs))
    pubs = []                # publications retenues : {key, id, doi, nat, year, ver, fam}
    by_doi = {}              # DOI → id retenu
    def retenir(title, pid, doi, nat, year, auteurs=None):
        pubs.append({"key": title_key(title), "id": pid, "doi": doi, "nat": nat, "year": year,
                     "ver": nat == "préprint" or bool(RX_CONGRES.match(clean_title(title))), "fam": familles(auteurs)})
        if doi:
            by_doi.setdefault(doi, pid)
    for e in ents:
        if e.get("type") in BIB:
            retenir(e.get("name"), e.get("id"), doi_of(e.get("doi"), e.get("url")), nature(publication_subtype(e)),
                    as_year(e.get("year")), e.get("_authors") or e.get("people"))
    RX_PART_NO = re.compile(r"\b(" + _vocab.alt("subtypes", "publication", "part") + r")\s+(\d+|[ivx]+)\b")
    def pub_dup(title, doi, nat, year, strict=True, auteurs=None):
        """→ (id retenu dont c'est le doublon, raison) ou (None, None). strict=False (notice dérivée) :
        ni DOI ni nature ne sont comparés, seul le titre (préfixe de correctif retiré) compte.
        V3 : natures ou DOI distincts → seulement si l'une est un préprint / résumé de congrès et l'autre un
        texte publié, au titre quasi identique ET aux mêmes auteur·es (`auteurs` fourni)."""
        if strict and doi and doi in by_doi and any(q["id"] == by_doi[doi] and q["nat"] == nat for q in pubs):
            return by_doi[doi], "même DOI"
        tk = title_key(title)
        if len(tk) < 25:
            return None, None
        pn = set(RX_PART_NO.findall(tk))
        ver = nat == "préprint" or bool(RX_CONGRES.match(clean_title(title)))
        fam = familles(auteurs) if auteurs is not None else []
        for q in pubs:
            version = False
            if strict and (q["nat"] != nat or (doi and q["doi"] and doi != q["doi"])):
                # nature différente ou DOI distincts : deux ressources… sauf version préprint / résumé de congrès
                # du même travail que l'article (l'une est une version, l'autre un texte publié)
                if not (fam and ver != q["ver"] and ("texte" in (nat, q["nat"]))
                        and {nat, q["nat"]} <= {"texte", "préprint"} and memes_auteurs(fam, q["fam"])):
                    continue
                version = True
            k2 = q["key"]
            p2 = set(RX_PART_NO.findall(k2))
            if pn and p2 and pn != p2:
                continue                           # « Part 1 » ≠ « Part 2 » : deux documents distincts
            quoi = ("autre version (préprint ou résumé de congrès) du même travail, mêmes auteur·es : "
                    if version else "")
            if k2 == tk:
                return q["id"], quoi + "même titre"
            court, long_ = sorted((tk, k2), key=len)
            if len(court) >= 50 and long_.startswith(court + " ") and \
                    (version or not year or not q["year"] or year == q["year"]):
                return q["id"], quoi + "même titre, complété d'un sous-titre ou d'une mention"
            if abs(len(k2) - len(tk)) > 0.25 * max(len(k2), len(tk)):
                continue
            sm = difflib.SequenceMatcher(None, tk, k2, autojunk=False)
            # bornes supérieures bon marché d'abord (sinon ~30 s de comparaisons inutiles)
            if sm.real_quick_ratio() >= 0.9 and sm.quick_ratio() >= 0.9 and sm.ratio() >= 0.9:
                return q["id"], quoi + "titre quasi identique"
        return None, None
    def derive_de(title, year):
        """Correctif / fichier annexe d'une publication déjà retenue → id de cette publication, sinon None."""
        if not RX_DERIVE.match(nrm(clean_title(title))):
            return None
        return pub_dup(title, None, None, year, strict=False)[0]
    def report_pub(x):
        return {"authors": list(x.get("authors") or []), "year": x.get("year"), "url": x.get("url"),
                "grants": re.findall(r"data\.snf\.ch/grants/grant/(\d+)", json.dumps(x, ensure_ascii=False))}

    cards = []
    # ordre de préférence : l'article lui-même (pas son erratum / fichier annexe / résumé de congrès ; V3 : ni
    # son préprint), puis verdict GARDER, puis présence d'un DOI, puis ordre source.
    def _est_preprint(p):
        return nature(publication_subtype({"name": clean_title(p.get("title")), "url": p.get("url"), "doi": p.get("doi")},
                                          p.get("kind"))) == "préprint"
    corpus_sorted = sorted(enumerate(corpus), key=lambda ip: (1 if re.match(r"(?i)(correction|erratum|corrigendum|additional file|cn\d+)",
                                                                              ip[1].get("title") or "") else 0,
                                                                1 if _est_preprint(ip[1]) else 0,
                                                                0 if ip[1].get("scp_tier") == "GARDER" else 1,
                                                                0 if ip[1].get("doi") else 1,
                                                                ip[0]))
    kept_idx = set()
    def exclure_carte(pid, titre, item, torig):
        """V4 (DECISIONS_V4 §B9/B10) : retrait MANUEL d'une carte du corpus ou de la veille médias (section « exclusions »
        des surcharges, ex. catégorie « hors_perimetre ») — avant, la section ne s'appliquait qu'aux fiches de
        cartographie_donnees.json. → True si la carte est retirée."""
        ov = OV_EXCL.get(pid)
        if not ov:
            return False
        g = ov.get("garder") if isinstance(ov.get("garder"), str) else None
        cat_ov = ov.get("categorie") if isinstance(ov.get("categorie"), str) and ov.get("categorie") else "exclusions_manuelles"
        exclure({"id": pid, "name": titre or pid, "url": item.get("url"), "authors": item.get("authors")}, cat_ov,
                str(ov.get("motif") or ""), torig=torig, garder=g, report=dict(report_pub(item), url=None) if g else None,
                voir=ov.get("voir"))
        return True
    for i, p in corpus_sorted:                     # 1re passe : sélection (ordre de préférence)
        pid = f"corp-{p.get('id') or i}"
        titre = clean_title(p.get("title"))
        if exclure_carte(pid, titre, p, "publication"):
            continue
        if not re.search(r"\w", titre):          # V3 (§A3.1) : titre vide récolté → écarté, ALERTE nommant l'item
            exclure({"id": pid, "name": pid, "url": p.get("url")}, "sans_titre", "notice récoltée sans titre exploitable : non publiée",
                    torig="publication")
            alerte(f"publication {pid} sans titre exploitable (source {p.get('source') or '?'}, "
                   f"{p.get('url') or p.get('doi') or 'sans lien'}) → écartée des cartes (sans_titre)")
            continue
        # la notice EST la fiche d'un subside FNS déjà recensé (son URL est la page du subside) → doublon
        g = re.search(r"data\.snf\.ch/grants/grant/(\d+)", p.get("url") or "")
        if g and g.group(1) in ent_grant_id:
            kid = ent_grant_id[g.group(1)]
            exclure({"id": pid, "name": titre, "url": p.get("url")}, "doublons", f"règle : notice du subside FNS n° {g.group(1)}, déjà "
                    f"recensé comme fiche {kid}", torig="publication", garder=kid, report=report_pub(p))
            continue
        doi = doi_of(p.get("doi"), p.get("url"))
        nat = nature(publication_subtype({"name": titre, "url": p.get("url"), "doi": p.get("doi")}, p.get("kind")))
        par = derive_de(p.get("title"), p.get("year"))
        if par:
            exclure({"id": pid, "name": titre, "url": p.get("url")}, "notices_derivees", f"correctif ou fichier annexe de la publication "
                    f"{par}, recensée à part", torig="publication")
            continue
        d, why = pub_dup(p.get("title"), doi, nat, p.get("year"), auteurs=p.get("authors") or [])
        if d:
            exclure({"id": pid, "name": titre, "url": p.get("url")}, "doublons", f"règle : doublon de publication ({why} que {d})",
                    torig="publication", garder=d, report=report_pub(p))
            continue
        retenir(p.get("title"), pid, doi, nat, p.get("year"), p.get("authors"))
        kept_idx.add(i)
    for i, p in enumerate(corpus):                 # 2e passe : construction, dans l'ordre source (stable)
        if i not in kept_idx:
            continue
        dom = clean_dom(", ".join(phrase_lisible(x) for x in (p.get("phrases") or [])[:4]))   # pas de repli sur le nom de source (jargon)
        yr = p.get("year")
        if not yr:   # année récupérée du titre (années plausibles seulement)
            cand = [int(y) for y in re.findall(r"20\d\d", p.get("title") or "") if 2000 <= int(y) <= YEAR_MAX]
            yr = max(cand) if cand else None
        c = {"id": f"corp-{p.get('id') or i}", "type": "publication", "type_orig": "publication", "src": "corpus",
             "name": clean_title(p.get("title")), "year": yr, "doi": p.get("doi"),
             # auteur·es, et celles et ceux dont l'affiliation est une organisation des listes (people.py)
             "people": recensed_people(as_names(p.get("authors")) + [a.get("name") for a in p.get("authorships") or []
                                                                    if isinstance(a, dict) and a.get("name")]),
             "url": p.get("url"),
             "domain": dom, "institution": INST, "source": p.get("source"),
             "confidence": CONF.get(p.get("scp_tier"), 0.72)}
        c["_authors"] = list(p.get("authors") or [])
        c["_tier"], c["_tier_motif"] = p.get("scp_tier"), p.get("tier_motif")
        c["_phrases"] = list(p.get("phrases") or [])
        # subside FNS CITÉ par la publication (autre champ que son URL) → lien « même subside FNS »
        c["_grants"] = sorted(set(re.findall(r"data\.snf\.ch/grants/grant/(\d+)", json.dumps(p, ensure_ascii=False))))
        c["subtype"] = publication_subtype(c, p.get("kind"))
        # « Pourquoi recensé ? » : motif du critère v2 si documenté, sinon motif FACTUEL composé
        # (termes du lexique détectés + source), sinon mention explicite « non documenté ».
        # V4 (DECISIONS_V4 §B4) : repli scp_motif → tier_motif (motif du tri de pertinence : corp-pub-397 le donnait
        # seulement dans « Fiabilité ») → phrases → termes du lexique SCP dans le TITRE → « non documenté ».
        mtc = re.match(r"^\s*terme c(?:œ|oe)ur\s*:\s*(.+?)\s*\.?\s*$", str(p.get("scp_motif") or ""), re.I)
        if mtc:
            # V6 (DECISIONS_V6 §B6.4, ECARTS_V5 P21) : motif laconique « Terme cœur : X » → phrase qui dit OÙ le terme figure
            # (titre, sinon texte intégral : ces notices viennent d'une recherche en plein texte) et d'où vient la notice.
            t_ = mtc.group(1).strip()
            ou = ("son titre emploie" if _term_rx(t_).search(nrm(c["name"])) else
                  "son texte intégral emploie" if re.search(r"plein.?texte", str(p.get("source") or ""), re.I) else
                  "son texte emploie")
            if RX_FORMULE_REQUETE.search(t_):     # (formule de requête : dite en clair, ECARTS_V5_EXTRAS n° 2)
                ou = ou.replace(" emploie", "")
                c["evidence"] = (f"Retenue parce que {ou} associe le terme « participatory / participatif » à un processus "
                                 f"de recherche (source : {libelle_collecte(p.get('source')) or 'veille automatique'}).")
            else:
                c["evidence"] = (f"Retenue parce que {ou} « {t_} », terme du vocabulaire de la recherche participative "
                                 f"(source : {libelle_collecte(p.get('source')) or 'veille automatique'}).")
        elif p.get("scp_motif"):
            c["evidence"] = p["scp_motif"]
        elif p.get("tier_motif"):
            c["evidence"], c["_ev_tier"] = p["tier_motif"], True
        elif p.get("phrases"):
            c["evidence"] = motif_veille(c["name"], (p.get("phrases") or [])[:4], libelle_collecte(src_label(p.get("source")))
                                         or "veille automatique",
                                         plein_texte=bool(re.search(r"plein.?texte", str(p.get("source") or ""), re.I)),
                                         est_vocab=est_vocab_rp, vocab_titre=vocab_dans(c["name"]), projets=NOMS_PROJETS)
        else:
            tt = termes_lexique(c["name"])
            if tt:
                c["evidence"] = motif_veille(c["name"], tt, libelle_collecte(src_label(p.get("source"))) or "veille automatique",
                                             est_vocab=est_vocab_rp, projets=NOMS_PROJETS)
        c["institution"] = norm_inst(card_inst(c["people"], INST))
        appliquer_fiche(c)                       # V3 : corrections de champs (section « fiches »)
        cards.append(c)

    # MÉDIAS : classement (vrai média / article savant → publication / retiré) puis carte. Tous les
    # dédoublonnages se font dans l'ORDRE DE PERTINENCE (retenus avant « limite ») : c'est la carte la
    # plus fiable qui reste quand deux items partagent une adresse ; et chaque retrait a sa ligne.
    seen_mid = set()
    media_q = {}             # (classe, titre cité « … ») → id retenu (même sujet diffusé en audio ET en vidéo)
    media_urls = {}          # (classe, adresse/DOI) → id retenu
    media_titles = {}        # titre normalisé d'une carte média → id retenu
    reclass = {"medias_vers_publication": 0}
    media_rank = sorted(enumerate(media), key=lambda im: (0 if im[1].get("scp_tier") == "GARDER" else 1, im[0]))
    media_ids = {}
    for i, m in enumerate(media):
        mk = (m.get("url") or m.get("title") or str(i)).strip().lower()
        mid = "med-" + hashlib.md5(mk.encode("utf-8")).hexdigest()[:10]   # id STABLE (pas positionnel)
        while mid in seen_mid:
            mid += "x"
        seen_mid.add(mid)
        media_ids[i] = mid
    media_keep = {}
    for i, m in media_rank:
        mid = media_ids[i]
        titre = clean_title(m.get("title"))
        if exclure_carte(mid, titre, m, "média"):
            continue
        classe, sub, cat, motif = classify_media(m)
        ovm = OV_MEDIAS.get(mid)
        if ovm:
            classe = ovm.get("classe", classe)
            sub = ovm.get("subtype") if isinstance(ovm.get("subtype"), str) else (sub if classe != "exclu" else None)
            cat = ovm.get("categorie") if isinstance(ovm.get("categorie"), str) else \
                (cat or ("medias_institutionnels" if classe == "exclu" else None))
            motif = "surcharge : " + str(ovm.get("motif") or "")
        if classe == "exclu":
            # V5 (DECISIONS_V5 §B5.11) : `medias.<id>.voir` = carte du projet dont ce média retiré documente une activité
            exclure({"id": mid, "name": titre, "url": m.get("url")}, cat or "medias_institutionnels", motif, torig="média",
                    voir=(ovm or {}).get("voir"))
            continue
        if not re.search(r"\w", titre):          # V3 (§A3.1) : titre vide récolté → écarté, ALERTE nommant l'item
            exclure({"id": mid, "name": mid, "url": m.get("url")}, "sans_titre", "item de veille sans titre exploitable : non publié",
                    torig="média")
            alerte(f"média {mid} sans titre exploitable (source {m.get('source') or '?'}, {m.get('url') or 'sans lien'}) "
                   "→ écarté des cartes (sans_titre)")
            continue
        q = re.search(r"«\s*([^»]{25,})\s*»", m.get("title") or "")
        qk = (classe, nrm(q.group(1))) if q else None
        if qk and qk in media_q:
            exclure({"id": mid, "name": titre, "url": m.get("url")}, "doublons", f"règle : même sujet que {media_q[qk]} (titre cité "
                    "identique, autre support)", torig="média", garder=media_q[qk], report=report_pub(m))
            continue
        mu = _ndoi(m.get("doi") or m.get("url"))
        if mu and (classe, mu) in media_urls:
            exclure({"id": mid, "name": titre, "url": m.get("url")}, "doublons", f"règle : même adresse que {media_urls[(classe, mu)]} "
                    "(la version la mieux jugée au tri de pertinence est gardée)", torig="média",
                    garder=media_urls[(classe, mu)], report=report_pub(m))
            continue
        if classe == "publication":
            # article savant repéré par la veille médias : dédoublonné avec le CORPUS (même nature) sur le
            # titre bibliographique cité « … » (Opération Fourmis : corp-pub-370 = med-fb28876c17).
            bib = q.group(1) if q else (m.get("title") or "")
            doi = doi_of(m.get("doi"), m.get("url"))
            d, why = pub_dup(bib, doi, "texte", m.get("year"))
            if d:
                exclure({"id": mid, "name": titre, "url": m.get("url")}, "doublons", f"règle : même publication que {d} ({why}), repérée "
                        "aussi par la veille médias", torig="média", garder=d, report=report_pub(m))
                continue
            retenir(bib, mid, doi, "texte", m.get("year"))
        else:
            tn = nrm(m.get("title"))
            if tn and tn in media_titles:
                exclure({"id": mid, "name": titre, "url": m.get("url")}, "doublons", f"règle : même titre que {media_titles[tn]}",
                        torig="média", garder=media_titles[tn], report=report_pub(m))
                continue
            if tn:
                media_titles[tn] = mid
        if qk:
            media_q[qk] = mid
        if mu:
            media_urls[(classe, mu)] = mid
        media_keep[i] = (classe, sub, motif)
    for i, m in enumerate(media):
        if i not in media_keep:
            continue
        classe, sub, motif = media_keep[i]
        mid = media_ids[i]
        insts = m.get("institutions") or []
        # V7 (parcours auteur V6) : 1re phrase du chapeau SANS couper aux abréviations « (p. 14) », « n° », « pp. » — 12 médias
        # n'affichaient que « Couverture historique… » ou « Article de Terre & Nature… »
        _sn = re.sub(r"\b(pp?|n[o°]|vol|éd|ed|env|ca|cf|resp|dir)\. (?=\d|[a-zà-ÿ])", "\\1.\u00a0", m.get("snippet") or "")
        dom = clean_dom(_sn.split(". ")[0].replace("\u00a0", " ") or (m.get("source") or ""))
        yr = m.get("year")
        if not yr:   # année manquante → regex URL+titre, mais SEULEMENT années plausibles
            cand = [int(y) for y in re.findall(r"20\d\d", (m.get("url") or "") + " " + (m.get("title") or ""))
                    if 2000 <= int(y) <= YEAR_MAX]
            yr = max(cand) if cand else None
        # URL vérifiée à la main (surcharge « medias ».url) : remplace un lien de redirection (Google News)
        # par l'article du titre de presse lui-même (med-cf8724dba0 → letemps.ch).
        ovu = (OV_MEDIAS.get(mid) or {}).get("url")
        c = {"id": mid, "type": "média" if classe == "média" else "publication", "type_orig": "média",
             "subtype": sub, "src": "media",
             "name": clean_title(m.get("title")), "year": yr,
             "people": recensed_people(m.get("authors")),
             "url": ovu if isinstance(ovu, str) and ovu.startswith("http") else m.get("url"),
             "domain": dom, "institution": (insts[0] if insts else ""),
             "etype": m.get("etype"), "source": m.get("source"),
             "confidence": CONF.get(m.get("scp_tier"), 0.72)}
        c["_authors"] = list(m.get("authors") or [])
        c["_snippet"] = m.get("snippet") or ""
        c["_tier"], c["_tier_motif"] = m.get("scp_tier"), m.get("tier_motif")
        c["_classement"] = motif
        c["_grants"] = sorted(set(re.findall(r"data\.snf\.ch/grants/grant/(\d+)", json.dumps(m, ensure_ascii=False))))
        if classe == "publication":
            reclass["medias_vers_publication"] += 1
        if m.get("scp_motif"):
            c["evidence"] = m["scp_motif"]
        elif m.get("tier_motif"):              # V4 (§B4) : motif du tri de pertinence en repli
            c["evidence"], c["_ev_tier"] = m["tier_motif"], True
        else:
            tt = termes_lexique((m.get("title") or "") + " " + (m.get("snippet") or ""))
            if tt:
                c["evidence"] = motif_veille(m.get("title") or "", tt, libelle_collecte(src_label(m.get("source")))
                                             or "veille automatique", media=True, est_vocab=est_vocab_rp, projets=NOMS_PROJETS)
        c["institution"] = norm_inst(card_inst(c["people"], c["institution"] or INST))
        appliquer_fiche(c)                       # V3 : corrections de champs (section « fiches »)
        cards.append(c)

    # REPORT sur la fiche gardée de ce qu'apportait chaque doublon retiré : personnes (et auteur·es
    # reconnu·es), année, lien, subsides → rien n'est perdu à la fusion (ex. Sophie Swaton, co-autrice de
    # la thèse Serlavós retirée comme doublon ; l'année 2019 de la version veille médias d'Opération Fourmis).
    card_by_id = {x["id"]: x for x in ents + cards}
    garde_de = {x["id"]: x.get("garder") for x in exclusions if x.get("garder")}
    def cible(i):
        seen = set()
        while i in garde_de and i not in seen and i not in card_by_id:
            seen.add(i)
            i = garde_de[i]
        return i
    for drop_id, keep_id, rep in fusions:
        k = card_by_id.get(cible(keep_id))
        if k is None or k.get("type") in ("chercheur·e", "personne"):
            continue
        if k.get("type") in BIB or k.get("src"):
            auteurs = list(k.get("_authors") or []) + [a for a in rep.get("authors") or [] if a not in (k.get("_authors") or [])]
            auteurs += [a for a in rep.get("people") or [] if a not in auteurs]
            k["_authors"] = auteurs
            k["people"] = list(dict.fromkeys(list(k.get("people") or []) + recensed_people(auteurs)))
        else:                                  # dédoublonné par CLÉ de personne (« Von Plessen » = « von Plessen »)
            deja = {pkey(p) for p in (k.get("people") or [])}
            ajout = []
            for p in rep.get("people") or []:
                p = canon_person(alias(p))
                if pkey(p) and pkey(p) not in deja:
                    deja.add(pkey(p))
                    ajout.append(p)
            k["people"] = list(k.get("people") or []) + ajout
        if not as_year(k.get("year")) and as_year(rep.get("year")):
            k["year"] = as_year(rep.get("year"))
        if not k.get("url") and rep.get("url"):
            k["url"] = rep.get("url")
        elif rep.get("url") and rep.get("url") != k.get("url") and isinstance(rep.get("url"), str):
            # lien propre de la fiche retirée (ex. e-periodica d'Opération Fourmis) : gardé comme source secondaire
            k["autres_sources"] = list(dict.fromkeys(list(k.get("autres_sources") or []) + [rep["url"]]))
        if rep.get("grants"):
            k["_grants"] = sorted(set(list(k.get("_grants") or []) + list(rep["grants"])))

    # Dédup d'identité : retirer le doublon 'personne' d'un 'chercheur·e' + noms malformés. Le
    # rattachement de la fiche curée retirée est GARDÉ (champ interne) pour l'attribution du pôle ; deux
    # fiches 'personne' du même nom (fiche « lance » + fiche « loose ») → une seule (la plus renseignée).
    cherch = {pkey(e.get("name")): e for e in ents if e.get("type") == "chercheur·e"}
    absorbees = set()
    first_p = {}
    kept = []
    for e in ents:
        if e.get("type") == "personne":
            k = pkey(e.get("name"))
            if len(e.get("name") or "") > 55:
                exclure(e, "noms_mal_formes", "nom de personne mal formé dans la source (texte de rôle ou "
                        "d'affiliation à la place du nom)")
                continue
            if k in cherch:
                c = cherch[k]
                absorbees.add(k)             # la fiche IRIS reprend l'identité d'une personne choisie à la main
                if e.get("faculty") or e.get("affiliation"):
                    c["_cur"] = {"faculty": e.get("faculty"), "affiliation": e.get("affiliation"), "id": e.get("id")}
                if e.get("url"):             # V3 : lien de la fiche fusionnée gardé en réserve (profil Unisciences…)
                    c.setdefault("_urls_fusion", []).append(e["url"])
                exclure(e, "doublons", f"règle : même personne que la fiche {c.get('id')} (rattachement de la "
                        "fiche vérifiée à la main repris pour le pôle)", garder=c.get("id"))
                continue
            if k in first_p:
                a = first_p[k]
                rich = lambda x: (bool(x.get("faculty") or x.get("affiliation")), str(x.get("id")).startswith("csp-"))
                keep, drop_ = (e, a) if rich(e) > rich(a) else (a, e)
                for f in ("url", "oa_id", "orcid", "evidence", "domain", "description"):
                    if not keep.get(f) and drop_.get(f):
                        keep[f] = drop_[f]
                # V3 (DECISIONS_V3 §A3.8) : le lien de la fiche retirée (profil Unisciences d'une personne)
                # est gardé en réserve : la fiche gardée n'avait qu'une notice IRIS, écartée comme « source »
                # d'une personne → la carte publiée n'avait plus aucun lien.
                if drop_.get("url") and drop_.get("url") != keep.get("url"):
                    keep.setdefault("_urls_fusion", []).extend([drop_["url"]] + list(drop_.get("_urls_fusion") or []))
                exclure(drop_, "doublons", f"règle : même personne que {keep.get('id')} (fiches fusionnées)",
                        garder=keep.get("id"))
                if keep is e:
                    kept[kept.index(a)] = e
                    first_p[k] = e
                continue
            first_p[k] = e
        kept.append(e)
    ents = kept
    # personnes CURÉES d'origine (roster choisi à la main) → toujours gardées.
    # V2 : y compris celles fusionnées dans leur fiche IRIS (sinon Augustin Fragnière, Ioannis Papadopoulos,
    # Pirmin Bundi disparaissaient : fiche choisie à la main fusionnée, puis fiche IRIS « sans lien » retirée).
    curated_persons = {pkey(e.get("name")) for e in ents if e.get("type") == "personne"} | absorbees
    # UN SEUL type « Personnes » : on fusionne chercheur·e → personne.
    for e in ents:
        if e.get("type") == "chercheur·e":
            e["type"] = "personne"
    # On GARDE une fiche personne si elle est CURÉE (roster) OU CONNECTÉE (son nom apparaît
    # sur ≥1 AUTRE carte : projet, publication, média, unité…). Une personne IRIS isolée,
    # sans lien et hors roster, n'apporte rien → retirée.
    linked = set()
    for x in ents + cards:
        if x.get("type") != "personne":
            for p in (x.get("people") or []):
                linked.add(pkey(p))
    sans_lien = [e for e in ents if e.get("type") == "personne"
                 and pkey(e.get("name")) not in curated_persons and pkey(e.get("name")) not in linked]
    for e in sans_lien:              # retrait EN CASCADE : tracé, avec la carte retirée qui la citait
        causes = sorted(set(excl_people.get(pkey(e.get("name")), [])))
        exclure(e, "personnes_sans_lien", "personne sans aucune ressource liée dans la cartographie"
                + (f" : sa seule ressource liée a été retirée ({', '.join(causes[:3])})" if causes else ""))
    ids_sans_lien = {e.get("id") for e in sans_lien}
    ents = [e for e in ents if e.get("id") not in ids_sans_lien]

    allents = ents + cards   # cartes affichées = entités curées + ressources pub/média

    # Passe finale : garde-fou années (borne = année du build + 1 : une récolte de l'an prochain reste datée).
    for e in allents:
        y = e.get("year")
        if isinstance(y, str):                       # year hétérogène (str numérique / '' / None)
            y = int(y.strip()) if y.strip().isdigit() else None
            e["year"] = y
        if isinstance(y, int) and not (1900 <= y <= YEAR_MAX):
            e["year"] = None   # année aberrante neutralisée

    # --- LIENS SUPPLÉMENTAIRES (au-delà des personnes recensées communes) ---
    # Calculés AVANT l'enrichissement personnes pour que le décompte « En lien » et le
    # « pourquoi recensé » soient identiques côté front. Signaux : subside FNS · acronyme
    # de projet distinctif · unité de rattachement.
    COMMON = set(_vocab.terms("organisations", "acronym_common_words"))
    xl = {}
    def addlink(a, b, via):
        if a == b:
            return
        xl.setdefault(a, {}).setdefault(b, via)
        xl.setdefault(b, {}).setdefault(a, via)
    # 1) MÊME SUBSIDE FNS (publication ↔ financement ↔ projet partageant le n° de grant)
    #    V2 : + subsides CITÉS par une publication (`_grants`, autre champ que son URL) ou reportés
    #    d'un doublon fusionné — une publication qui cite le subside d'un projet est reliée au projet.
    by_grant = {}
    for e in allents:
        m = re.search(r"data\.snf\.ch/grants/grant/(\d+)", json.dumps({k: v for k, v in e.items() if not k.startswith("_")},
                                                                      ensure_ascii=False))
        for g in dict.fromkeys(([m.group(1)] if m else []) + list(e.get("_grants") or [])):
            by_grant.setdefault(g, []).append(e["id"])
    for ids in by_grant.values():
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                addlink(ids[i], ids[j], "même subside FNS")
    by_id_src = {x["id"]: x for x in allents}
    # 2) ACRONYME DE PROJET (token de tête distinctif) cité verbatim dans une autre carte
    for e in allents:
        if e.get("type") != "projet":
            continue
        head = re.split(r"\s+[—–]\s+", (e.get("name") or "").strip())[0].strip()
        acro = head.split()[0] if head else ""
        # VRAI acronyme : ≥2 majuscules (INTERNORM, PartiCIVIS, RECODE, ACTIVATE, SP-EU…),
        # pas un mot courant à initiale capitale (« X », « Recherche-action », « Santé »).
        if len(acro) >= 4 and sum(c.isupper() for c in acro) >= 2 and acro.lower() not in COMMON:
            pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(acro) + r"(?![A-Za-z0-9])")
            hits = [o["id"] for o in allents if o["id"] != e["id"]
                    and pat.search(" ".join(str(o.get(f, "")) for f in ("name", "title", "description")))]
            if len(hits) <= 8:   # un acronyme de projet ne matche qu'une poignée de cartes
                pe_ = {pkey(x) for x in (e.get("people") or [])}
                for oid in hits:
                    o_ = by_id_src.get(oid) or {}
                    # V9 (validation V8) : une PUBLICATION ou un MÉDIA qui ne partage aucune personne avec le projet n'est pas
                    # relié sur le seul acronyme (« COMETE » : article de chirurgie du hôpital universitaire ≠ projet de l'IGD sur les communs)
                    if (o_.get("src") in ("corpus", "media") or o_.get("type") in ("publication", "production", "média")) \
                            and not (pe_ & {pkey(x) for x in (o_.get("people") or [])}):
                        continue
                    addlink(e["id"], oid, f"projet {acro}")
    # 3) UNITÉ DE RATTACHEMENT (nom d'unité distinctif présent dans l'affiliation)
    for u in allents:
        if u.get("type") != "unité":
            continue
        key = re.sub(r"^(le|la|les|l|the)\s+", "", nrm(u.get("name") or ""))
        if len(key) < 6:
            continue
        for o in allents:
            if o["id"] == u["id"] or o.get("type") == "unité":
                continue
            if key in nrm(" ".join(str(o.get(f, "")) for f in ("affiliation", "faculty", "description"))):
                addlink(u["id"], o["id"], f"unité : {u.get('name')}")
    # 4) PARTENAIRE DE : X[, Y, …] (en description) → lien vers chaque carte nommée. On
    #    indexe le NOYAU du nom (avant « ( » / tiret), on borne la capture à la phrase, on
    #    découpe la LISTE de partenaires, et on relie CHAQUE item (sans s'arrêter au 1er).
    core_idx = {}
    for x in allents:
        core = nrm(re.split(r"\s*[—–(]", x.get("name") or "")[0])
        if len(core) >= 4:
            core_idx.setdefault(core, x["id"])
    GEN = tuple(_vocab.terms("organisations", "generic_heads"))
    # V6 (DECISIONS_V6 §B6.5, ECARTS_V5 P11) : faux lien csp-371 ↔ csp-165 — « un partenaire de terrain : association, ONG,
    # institution culturelle, musée, … » était lu comme une liste de partenaires, et l'item générique « musée » reliait tout
    # nom de carte COMMENÇANT par « musée » (Musée cantonal de zoologie). Désormais : « partenaire de » suivi d'un nom (pas de
    # « partenaire de terrain / de recherche / d'un… »), et un nom de carte n'est relié par préfixe que si l'item est lui-même
    # distinctif (≥ 2 mots et ≥ 10 caractères, pas un nom commun d'organisation).
    ITEMS_GENERIQUES = set(_vocab.terms("organisations", "generic_items"))
    for x in allents:
        m = re.search(r"(?:" + _vocab.alt("organisations", "partner_of") + r")(.+)", x.get("description") or "", re.I | re.S)
        if not m:
            continue
        # liste de partenaires : on découpe sur ; , ET sur les vraies frontières de phrase
        # (« . » suivi d'une espace), mais PAS sur les points internes (notreHistoire.ch).
        for it in re.split(r"[;,]|\.\s+", m.group(1)):
            it = nrm(it)
            if len(it) < 4:
                continue
            generic = any(it.startswith(g) for g in GEN) or it in ITEMS_GENERIQUES   # générique → égalité exacte
            distinctif = len(it) >= 10 and len(it.split()) >= 2
            for core, tid in core_idx.items():
                if tid == x["id"]:
                    continue
                if it == core or (not generic and (it.startswith(core) or (distinctif and core.startswith(it)))):
                    addlink(x["id"], tid, "partenaire")
                    break
    # 5) ORGANISATION PARTENAIRE nommée dans la fiche du bailleur (FNS, CORDIS) des ressources dont elle est partenaire
    #    (structures.py : champ `partner_of`)
    for x in allents:
        for rid in (x.get("partner_of") or []) if isinstance(x.get("partner_of"), list) else []:
            if rid in by_id_src and rid != x["id"]:
                addlink(x["id"], rid, "partenaire")
    for e in allents:
        if xl.get(e["id"]):
            e["xlinks"] = [{"id": k, "via": v} for k, v in list(xl[e["id"]].items())[:40]]

    # V6 (DECISIONS_V6 §B6.5, ECARTS_V5 P15) : une fiche qui NOMME une personne recensée (ayant sa fiche personne) la relie
    # (rubrique « Personnes », et donc « En lien » des deux côtés). Avant : 32 mentions « auteur·e(s) institution d'origine : … » d'une personne
    # recensée (annexe des affiliations déclarées, sur 27 publications), « dirigé par Guy Elcheroth », « requérante institution d'origine
    # Caroline Chautems »… ne reliaient rien, et 3 personnes restaient « faibles » faute de ce lien (Glassey, Cohidon,
    # Elcheroth). Sources lues : auteur·es institution d'origine déclaré·es dans la publication (annexe), requérant·e d'un subside, et le nom
    # COMPLET (« Prénom Nom ») cité dans la faculté, l'affiliation, la description ou le motif de la fiche.
    fiches_pers = {pkey(e.get("name")): e.get("name") for e in allents if e.get("type") == "personne" and pkey(e.get("name"))}
    rx_noms = [(k, re.compile(r"(?<![a-z0-9])" + re.escape(nrm(nm)) + r"(?![a-z0-9])")) for k, nm in sorted(fiches_pers.items())
               if len(nrm(nm).split()) >= 2 and len(nrm(nm)) >= 8]
    n_nommees = 0
    for x in allents:
        if x.get("type") == "personne":
            continue
        cles = {pkey(p) for p in (x.get("people") or [])}
        ajout = []
        cands = list((POLES_PUB.get(x["id"]) or {}).get("auteurs_unil") or [])
        cands += [m.group(1).strip() for m in re.finditer(r"(?i:requ[ée]rant(?:·e|e|\(e\))?s?)\s*:?\s*([A-ZÀ-Ý][^;,()\n]{2,60})",
                                                           " ; ".join(str(x.get(f) or "") for f in ("affiliation", "description")))]
        for nm in cands:
            k = match_person(nm)
            if k in fiches_pers and k not in cles:
                cles.add(k)
                ajout.append(fiches_pers[k])
        blob = nrm(" ; ".join(str(x.get(f) or "") for f in ("faculty", "affiliation", "description", "evidence")))
        for k, rx in rx_noms:
            if k not in cles and rx.search(blob):
                cles.add(k)
                ajout.append(fiches_pers[k])
        if ajout:
            x["people"] = list(x.get("people") or []) + ajout
            n_nommees += len(ajout)
    print(f"   personnes recensées nommées par une fiche et reliées (V6) : {n_nommees}")

    # --- Enrichissement des fiches PERSONNES (un seul type « Personnes ») ---
    # Cartes NON-personne DISTINCTES recensant chaque personne (= ce que compte le front).
    plinks = {}
    for x in allents:
        if x.get("type") == "personne":
            continue
        for kk in {pkey(p) for p in (x.get("people") or [])}:
            plinks.setdefault(kk, set()).add(x["id"])
    OA_MARK = re.compile(r"\b(and|Research|Studies|Management|Policy|Development|Dynamics|Ecology|"
                         r"Methods|Sciences?|Physiology|Mechanics|Behavior|Disorders|Education|"
                         r"Systems|Analysis|Technology|Health|Disparities|Modeling|Engineering)\b")
    for e in allents:
        if e.get("type") != "personne":
            continue
        k = pkey(e.get("name"))
        # n = EXACTEMENT le compte du front : cartes liées DISTINCTES (people) + xlinks.
        linked = set(plinks.get(k, set()))
        for l in (e.get("xlinks") or []):
            linked.add(l["id"])
        n = len(linked)
        e["_nlinks"] = n
        od, oev = e.get("description") or "", e.get("evidence") or ""
        # « récoltée » = boilerplate de RÉCOLTE présent (OpenAlex/IRIS) ou description vide.
        # (oa_id seul n'est qu'un identifiant d'appariement, PAS une preuve de récolte.)
        harvested = False                  # (fiches personnes d'une récolte automatique : leur preuve est gardée)
        # SOURCE = meilleur profil académique RÉEL : Unisciences (PerNum) > OpenAlex (oa_id)
        # > ORCID ; sinon RIEN (jamais une recherche Google). Les liens secondaires (OpenAlex/
        # ORCID) restent affichés à part dans le tiroir (oaProfile).
        # (V3 : y compris le lien d'une fiche fusionnée dans celle-ci, si la fiche gardée n'a pas de profil)
        # Instance institution : la page de profil institutionnelle donnée par la fiche (le site de l'institution, hôpitaux universitaires) est gardée.
        prof = next((u for u in [e.get("url")] + list(e.get("_urls_fusion") or [])
                     if RX_HOTES_PROFILS.match(str(u or ""))), None)
        if prof:
            e["url"] = prof
        elif e.get("oa_id"):
            e["url"] = _units.rt.endpoint("openalex", "page") + str(e["oa_id"])
        elif e.get("orcid"):
            e["url"] = f"https://orcid.org/{e['orcid']}"
        else:
            e["url"] = None
        # DESCRIPTION : retire le boilerplate de récolte (OpenAlex + IRIS), garde la tête curée.
        d = re.sub(r"\s*Profil détecté via les concepts OpenAlex.*$", "", od, flags=re.S).strip()
        if d.strip().startswith("sources :"):
            d = ""
        e["description"] = d
        # DOMAINE : neutralise les vidages BRUTS de concepts OpenAlex/MeSH anglais (sans accents,
        # ≥2 marqueurs anglais) → l'affichage retombe sur l'affiliation.
        dom = e.get("domain") or ""
        if dom and not any(ch in dom for ch in "àâäéèêëïîôöùûüç") and len(OA_MARK.findall(dom)) >= 2:
            e["domain"] = ""   # dump anglais brut de concepts OpenAlex/MeSH (heuristique suffisante)
        # « POURQUOI RECENSÉ ? » : remplace le junk de récolte (récoltée/vide) ; garde une
        # evidence RÉELLE (personne curée à la main ou vérifiée par « lance »).
        if harvested or not oev.strip():
            if n:
                s = "s" if n > 1 else ""
                e["evidence"] = (f"Personne active dans la recherche participative à l'{INST}, reliée à "
                                 f"{n} ressource{s} recensée{s} de la cartographie (voir « En lien »).")
                e["_ev_generique"] = n              # V6 (§B6.4) : réécrit plus bas si la personne est extérieure à l'institution
            else:
                e["evidence"] = (f"Acteur·rice de la recherche participative à l'{INST} (liste des chercheur·es établie "
                                 "à la main pour la cartographie).")
        # FIABILITÉ = INTÉGRATION SCP (pour TOUTES les personnes, curées comprises). La PREUVE
        # (URL/profil ou ≥1 lien) conditionne la PRÉSENCE de la carte (filtre plus bas) ; la
        # fiabilité, elle, mesure le NOMBRE de cartes SCP liées → discriminante, pas « tout haute ».
        if n >= 5:
            e["confidence"] = 0.85          # connecteur fort, bien intégré
        elif n >= 2:
            e["confidence"] = 0.75          # quelques liens
        else:
            e["confidence"] = 0.6           # faiblement intégré (une preuve existe, sinon retirée)

    # Domaine = vidage BRUT de concepts OpenAlex/MeSH anglais → neutralisé sur TOUTES les
    # cartes (pas que les personnes : des pub/média portaient aussi le dump anglais).
    for e in allents:
        dom = e.get("domain") or ""
        if dom and not any(ch in dom for ch in "àâäéèêëïîôöùûüç") and len(OA_MARK.findall(dom)) >= 2:
            e["domain"] = ""; dom = ""
        # parenthèse ouverte non fermée (tronquée) : on ferme un statut connu, sinon on retire.
        if dom and dom.count("(") > dom.count(")"):
            if re.search(r"\((en cours|achevé|achève|terminé|en pause)$", dom):
                e["domain"] = dom + ")"
            else:
                e["domain"] = re.sub(r"\s*\([^)]*$", "", dom).strip()

    # Aucune source Google n'est acceptable (recherche fabriquée) → on la retire partout. V2 : SAUF un lien
    # d'article Google News (news.google.com/…/articles/…), qui redirige vers l'article du titre de presse
    # (med-cf8724dba0 → Le Temps) : sans lui, la carte perdait sa seule source et était retirée.
    for e in allents:
        u = e.get("url") or ""
        if "google." in u and not re.match(r"https?://news\.google\.com/(rss/)?articles/", u):
            e["url"] = None

    # --- PREUVE OBLIGATOIRE : chaque carte doit avoir une URL (source externe vérifiable)
    #     OU au moins un lien (carte liée : personne partagée ou xlink). Une carte sans
    #     AUCUNE preuve (cul-de-sac non vérifiable, ex. Alexandra Tilman) est RETIRÉE.
    people_index = {}
    for x in allents:
        for p in (x.get("people") or []):
            people_index.setdefault(pkey(p), set()).add(x["id"])
    def has_proof(x):
        if x.get("url") or x.get("xlinks"):
            return True
        return any(len(people_index.get(pkey(p), ())) >= 2 for p in (x.get("people") or []))
    _removed = [x for x in allents if not has_proof(x)]
    for x in _removed:                                # retrait tracé (plus de carte perdue sans motif)
        exclure(x, "sans_preuve", "aucune source vérifiable : ni lien web, ni ressource liée dans la cartographie",
                torig=x.get("type_orig") or x.get("type"))
    allents = [x for x in allents if has_proof(x)]
    ents = [x for x in ents if has_proof(x)]
    cards = [x for x in cards if has_proof(x)]
    print(f"   preuve obligatoire : {len(_removed)} retirée(s) : "
          + " | ".join(f"{x.get('type')}:{(x.get('name') or '')[:32]}" for x in _removed))

    # =================================================================================
    # §2 PÔLES : porteur d'abord (1re occurrence), partenaires, pole_basis
    # =================================================================================
    def strong_hits(text, allow_paren=True):
        return [h for h in find_poles(text) if h["force"] == 2 and (allow_paren or not h["paren"])]
    def weak_hits(text):
        return [h for h in find_poles(text) if h["force"] == 1]
    FACULTES = set(_units.FACULTIES)
    def partners_from(texts, porteur):
        """Pôles PARTENAIRES : mentions précises (force 2) hors parenthèses, autres que le porteur ; V2 : une
        FACULTÉ citée entre parenthèses (« institution d'origine (FGSE / SSP) ») compte aussi — c'était l'unique trace de la
        SSP sur csp-237. V5 (DECISIONS_V5 §B5.1, règle FBM) : la FBM citée avec le hôpital universitaire ou centre universitaire de santé est TOUJOURS
        partenaire, quels que soient l'ordre des mots, le champ ou la parenthèse (« centre universitaire de santé (DSTE, FBM) », « Service
        des maladies infectieuses (Faculté de biologie et de médecine, université-hôpital) ») — avant, elle ne l'était que citée
        en tête du champ « faculté » (7 cartes sur 31)."""
        out = []
        for t in texts:
            for h in strong_hits(t):
                # V9 (validation V8, P03/P18/P20) : toute unité PRÉCISE citée entre parenthèses compte aussi (« institution d'origine (fonds
                # Interface) », « (en lien avec hôpital universitaire/centre universitaire de santé) ») — avant, seulement une faculté ; la règle publiée dit « les
                # autres pôles cités (affiliation, faculté citée entre parenthèses…) sont partenaires »
                if h["paren"] and not set(h["poles"]) & FACULTES and h.get("force", 2) < 2:
                    continue
                for p in h["poles"]:
                    if p != porteur and p not in out:
                        out.append(p)
        return out
    def attribution_verifiee(ov, *champs):
        """(1) Attribution vérifiée à la main (section « poles » des surcharges) : porteur + partenaires motivés.
        V5 (§B5.1) : la règle FBM s'y ajoute — porteur hôpital universitaire ou centre universitaire de santé et FBM citée dans la faculté ou l'affiliation →
        FBM partenaire (csp-160 l'avait déjà par sa surcharge ; les autres non)."""
        p = norm_pole(ov["pole"])
        parts = [q for q in (norm_pole(x) for x in as_list(ov.get("partenaires"))) if q and q != p]
        # (FBM citée par son NOM — « FBM », « Faculté de biologie et de médecine » — : une unité rattachée à la FBM dans la
        #  table des pôles, comme le Ludwig Institute, ne modifie pas une attribution vérifiée)
        if p in (P_CHUV, P_UNISANTE) and P_FBM not in parts and any(
                P_FBM in h["poles"] and h["txt"] in FBM_GENERIQUE for t in champs for h in strong_hits(str(t or ""))):
            parts.append(P_FBM)
        # V10d : `affichage` = résumé AFFICHÉ du motif quand sa 1re phrase ne dit pas tout (partenaires) ; les sources du
        # motif restent le lien « source ↗ »
        if ov.get("affichage"):
            u_ = urls_de(str(ov.get("motif") or ""))
            return p, parts, ATTR_VERIF + str(ov["affichage"]) + (f" (sources : {' ; '.join(u_)})" if u_ else "")
        return p, parts, ATTR_VERIF + str(ov.get("motif") or "")
    RX_PORTE = re.compile(r"(?:" + _vocab.alt("organisations", "carried_by") + r")\s+(.{0,140}?)(?:[.;:]\s|$)", re.I | re.S)
    RX_PART = re.compile(r"(?:" + _vocab.alt("organisations", "partners_intro") + r")\s*(.{0,220}?)(?:\.\s|$)", re.I | re.S)
    # V2 : « Requérant·e : » (forme exacte des fiches FNS, avec majuscule) n'était pas reconnu. Le mot-clé
    # est insensible à la casse ; le nom capturé doit toujours commencer par une majuscule.
    RX_REQ = re.compile(r"(?i:requ[ée]rant(?:·e|e|\(e\))?s?)\s*:?\s*([A-ZÀ-Ý][^;,()\n]{2,60})")
    # Porteur EXTERNE explicite dans la description (« organisé par TA-SWISS », « pilotée par la Cité des
    # sciences ») : l'emporte sur une affiliation qui ne nomme que l'équipe institution d'origine partenaire ou analyste.
    RX_PORTE_EXT = re.compile(r"(?:" + _vocab.alt("organisations", "external_lead") + r")\s+((?:(?![.;:]\s).){1,140})",
                              re.I | re.S)   # jusqu'à la fin de phrase (≤ 140 car.)
    # V4 (DECISIONS_V4 §B2) : dans l'affiliation d'un subside brut FNS / CORDIS, « Institutions détectées : hôpital universitaire, institution d'origine »
    # est une liste AUTOMATIQUE triée par ordre alphabétique (hôpital universitaire avant institution d'origine et centre universitaire de santé), pas un rattachement : elle
    # passait avant la personne requérante (fns_g208388 #humansofpandemics → hôpital universitaire, alors que la requérante
    # est à l'ISS, Faculté SSP). Elle est retirée des champs lus aux étapes (2)-(4) ; la requérante (étape 6) porte ; la
    # liste ne donne plus que des PARTENAIRES, et un porteur de REPLI si aucune personne n'est reconnue.
    RX_INST_DET = re.compile(r"\binstitutions?\s+d[ée]tect[ée]e?s?\s*:\s*([^;\n]*)", re.I)

    def first_seg_of(raw):
        return re.split(r"\s*[;/+,·]\s*|\s+[—–]\s+", raw or "")[0]

    person_pole = {}       # pkey → (pôle, fiche) — personnes AVEC fiche (pôle calculé ci-dessous)
    roster_pole = {}       # pkey → (pôle, unités IRIS) — liste complète des chercheur·es (cs_chercheurs.json)
    roster_units = {}
    for r in roster:
        k = pkey(r.get("name"))
        units = [seg.split(" ; ")[0].strip() for seg in (r.get("aff") or "").split("||")]
        units = [u for u in units if u]
        if not k or not units:
            continue
        roster_units[k] = units
        hits = [h for u in units for h in strong_hits(u)]
        if hits:
            roster_pole.setdefault(k, (hits[0]["poles"][0], units))

    # Provenance de l'affiliation d'une PERSONNE, calculée AVANT l'attribution du pôle (V2) : une
    # affiliation « OpenAlex (non vérifiée) » ne sert plus à choisir le pôle (Daniel Cherix n'est pas au
    # « Musée d'Art et d'Histoire », Jérôme Favrod pas à centre associé). Une affiliation vérifiée à la main
    # (section « affiliations » des surcharges) remplace la valeur source et redevient utilisable.
    OA_NON_VERIFIEE = "OpenAlex (non vérifiée)"
    for e in allents:
        ova = OV_AFF.get(e["id"])
        if e.get("type") != "personne":
            # carte non-personne : l'affiliation vérifiée remplace simplement le texte source contredit par
            # les sources (csp-237 TOXIC, csp-049 notreHistoire.ch…) ; le pôle vient des surcharges « poles ».
            if ova and isinstance(ova.get("affiliation"), str) and ova.get("affiliation").strip():
                e["affiliation"] = ova["affiliation"].strip()
            continue
        if ova and isinstance(ova.get("affiliation"), str) and ova.get("affiliation").strip():
            e["affiliation"] = ova["affiliation"].strip()
            e["_aff_src"] = (ova.get("source") if isinstance(ova.get("source"), str) and ova.get("source") else
                             "vérifiée à la main")
            e["_aff_verifiee"] = True
            continue
        k = pkey(e.get("name"))
        # V10 (validation V9, l.40) : affiliation coupée à 34 caractères en plein mot (« …globalisation et soc ») → unité
        # complète de la liste IRIS des chercheur·es quand elle commence pareil
        aff0 = str(e.get("affiliation") or "")
        # V10d (audit V10) : libellés coupés en plein mot dans la liste source, sans entrée dans la liste IRIS des
        # chercheur·es — complétés par le nom de l'unité tel qu'il figure dans les notices IRIS de la veille
        for f_ in ("affiliation", "faculty"):
            if str(e.get(f_) or "") in UNITES_TRONQUEES:
                e[f_] = UNITES_TRONQUEES[e[f_]]
        aff0 = str(e.get("affiliation") or "")
        # V10d (audit V10) : à toute longueur (« Centre interdisciplinaire d'histoire et scienc », 45 caractères)
        if aff0 and roster_units.get(k):
            u_ = next((u for u in roster_units[k] if u.startswith(aff0) and len(u) > len(aff0) and u[len(aff0)].isalpha()
                       and aff0[-1:].isalpha()), None)
            if u_:
                e["affiliation"] = u_
                if str(e.get("faculty") or "") == aff0:
                    e["faculty"] = u_
        has_aff = bool(e.get("affiliation") or e.get("faculty"))
        if not has_aff and roster_units.get(k):
            e["_aff_src"] = "liste des chercheur·es"
            # V10 : l'unité IRIS est aussi AFFICHÉE (9 personnes montraient « Affiliation — » : van der Meer, Singy…)
            e["affiliation"] = " ; ".join(roster_units[k][:2])
        elif has_aff and str(e["id"]).startswith("csp-"):
            e["_aff_src"] = f"Annuaire {INST} / fiche vérifiée à la main"
        elif has_aff and e.get("oa_id"):
            e["_aff_src"] = OA_NON_VERIFIEE
        elif has_aff:
            e["_aff_src"] = "Fiche source (non vérifiée)"
        else:
            e["_aff_src"] = "Non renseignée"

    # V3 (DECISIONS_V3 §A3.4) : ANACHRONISME — le pôle d'une personne est son rattachement ACTUEL. Celui des
    # Services centraux (USCP, créée récemment ; Centre de compétences en durabilité, inauguré le 30.04.2019)
    # n'est pas reporté, ni comme porteur ni comme partenaire, sur une ressource antérieure à 2019 (article de
    # 2012 sur « Vivre ensemble dans l'incertain », publications 2004–2016 co-signées à Interface sciences-société).
    CREATION_POLE: dict = {}   # pôle créé à une date connue (instance d'origine : Services centraux, 2019) : aucun ici
    def annee_de(e):
        """Année de la ressource (année, date, sinon début de la période vérifiée), ou None."""
        for v in (e.get("year"), e.get("date")):
            y = as_year(v)
            if y:
                return y
        st = STATUTS.get(e.get("id"))
        if isinstance(st, dict):
            m = re.search(r"(?:19|20)\d{2}", f"{st.get('debut') or ''} {st.get('periode') or ''}")
            if m:
                return int(m.group(0))
        return None
    def anachronique(pole, e):
        y = annee_de(e)
        return pole in CREATION_POLE and y is not None and y < CREATION_POLE[pole]
    def note_anachronisme(noms, e):
        if not noms:
            return ""
        return (f" (rattachement actuel de {', '.join(noms[:3])} non reporté : ressource de "
                f"{annee_de(e)}, antérieure à 2019)")
    POLES_PUB_UTILISES = set()
    def pole_annexe(e):
        """(6b) V3 (DECISIONS_V3 §A3.13) : affiliation institution d'origine DÉCLARÉE par les auteur·es dans la publication
        (annexe poles_publications.json), après les personnes reconnues, avant le repli."""
        a = POLES_PUB.get(e.get("id"))
        if not a:
            return None
        p = norm_pole(a["pole"])
        parts = [q for q in (norm_pole(x) for x in a.get("partenaires") or []) if q and q != p]
        # V5 (§B5.2 : « Pourquoi ce pôle » ≤ 300 caractères) : 1re affiliation déclarée (≤ 110 car.), nombre des autres.
        affs = short(a["affiliations"][0], 110)
        autres = len(a["affiliations"]) - 1
        qui = f" — auteur·e(s) {INST} : {', '.join(a['auteurs_unil'][:3])}" if a.get("auteurs_unil") else ""
        POLES_PUB_UTILISES.add(e.get("id"))
        return p, parts, (f"Affiliation {INST} déclarée dans la publication ({a.get('source') or 'notice'}) : « {affs} »"
                          + (f" (et {autres} autre{'s' if autres > 1 else ''})" if autres else "") + qui)

    def unite_citee_pour(e, noms):
        """V6 (§B6.2) : unité institution d'origine / hôpital universitaire / centre universitaire de santé / centre associé que la fiche ELLE-MÊME associe à une personne nommée — nom suivi
        (≤ 3 caractères) d'une parenthèse, d'une virgule ou de « affilié·e (à) » — dans la description, le motif ou
        l'affiliation → (pôle, segment cité) ou None."""
        for champ in ("affiliation", "description", "evidence"):
            txt = str(e.get(champ) or "")
            for nm in dict.fromkeys(n for n in noms if n):
                for m in re.finditer(re.escape(nm) + r"\s{0,2}(?:\(|,|affili[ée]e?s?\s*(?:à|au|aux)?)\s*([^();.\n]{3,100})", txt):
                    seg = m.group(1)
                    hits = [h for h in strong_hits(seg) if h["poles"][0] != P_EXT and h["txt"] not in FREE_TEXT_AMBIGU]
                    if hits:
                        return hits[0]["poles"][0], seg.strip()
        return None

    def attribute(e):
        """V4 : enveloppe de `attribute_regles` — quand la liste automatique « Institutions détectées » d'un subside brut
        n'a pas décidé du porteur, `pole_basis` le dit (elle ne sert alors qu'aux partenaires)."""
        p, parts, basis = attribute_regles(e)
        if e.get("type") != "personne" and not basis.startswith(ATTR_VERIF) \
                and "Institutions détectées" not in basis:
            m = RX_INST_DET.search(str(e.get("affiliation") or ""))
            if m and strong_hits(m.group(1)):     # (une liste réduite à « institution d'origine » ne désigne aucun pôle : rien à dire)
                basis += (f" (la liste automatique « Institutions détectées : {short(m.group(1).strip(), 60)} » du subside "
                          "ne désigne pas le porteur : elle ne sert qu'aux partenaires)")
        return p, parts, basis

    def attribute_regles(e):
        """→ (porteur, [partenaires], basis). Ordre du contrat §2, documenté dans `pole_basis`.
        Pour une personne, le « porteur » est son RATTACHEMENT (libellés adaptés)."""
        eid, typ = e.get("id"), e.get("type")
        fac, aff = str(e.get("faculty") or ""), str(e.get("affiliation") or "")
        desc = str(e.get("description") or "")
        # V4 (§B2) : liste automatique « Institutions détectées : … » retirée de l'affiliation lue pour le porteur.
        det_txt = ""
        mdet = RX_INST_DET.search(aff) if typ != "personne" else None
        if mdet:
            det_txt = mdet.group(1).strip()
            aff = re.sub(r"\s*;\s*;\s*", " ; ", aff[:mdet.start()] + aff[mdet.end():]).strip(" ;,")
        # (1) surcharge explicite par id (V5 : « Attribution vérifiée : <motif> » ; la règle FBM s'y ajoute)
        ov = OV_POLES.get(eid)
        if ov and norm_pole(ov.get("pole")):
            return attribution_verifiee(ov, fac, aff)
        is_person = typ == "personne"
        unite = "Unité de rattachement" if is_person else "Unité porteuse"
        oa_non_verifiee = is_person and e.get("_aff_src") == OA_NON_VERIFIEE
        # Fiches personnes issues d'OpenAlex (via=openalex) : leur « faculté » est la devinette
        # d'OpenAlex (ex. csp-125 « HEC » alors qu'affiliée à l'IGD) ; l'affiliation, elle, a été
        # vérifiée sur le web → on la lit EN PREMIER.
        # (kind, valeur, précision) : kind = faculty (unité porteuse) | affiliation
        fields = [("faculty", fac, ""), ("affiliation", aff, "")]
        if is_person and (e.get("via") == "openalex" or e.get("_aff_verifiee")):
            # (affiliation vérifiée à la main — section « affiliations » des surcharges — : lue EN PREMIER aussi)
            fields = [("affiliation", aff, ""), ("faculty", fac, "")]
        partners_txt = [aff] if (is_person and e.get("via") == "openalex") else [fac, aff]
        if oa_non_verifiee:                    # affiliation OpenAlex non vérifiée : ni porteur ni partenaire
            fields, partners_txt = [], []
        # Personne dont la fiche vérifiée à la main (doublon fusionné dans la fiche IRIS) précisait le
        # rattachement : cette information passe AVANT l'unité IRIS (ex. une personne du centre universitaire de santé, pas de LIVES).
        cur = e.get("_cur") or {}
        if cur.get("faculty") or cur.get("affiliation"):
            fields = [("faculty", cur.get("faculty") or "", " (fiche vérifiée à la main)"),
                      ("affiliation", cur.get("affiliation") or "", " (fiche vérifiée à la main)")] + fields
            partners_txt = [cur.get("faculty") or "", cur.get("affiliation") or ""] + partners_txt
        for m in RX_PART.finditer(desc):
            partners_txt.append(m.group(1))
        if det_txt:
            partners_txt.append(det_txt)       # (liste automatique : partenaires seulement)
        # (1b) porteur EXTERNE explicite dans la description, alors que faculté/affiliation ne nomment
        # que l'équipe institution d'origine (partenaire ou analyste) : « organisé par TA-SWISS », « pilotée par la Cité des
        # sciences » (Interface sciences-société n'y était que l'analyste / le partenaire suisse).
        # V6 (DECISIONS_V6 §B6.1) : exception réellement appliquée — (a) l'organisation externe est reconnue par la liste des
        # organisations externes (« coordonné par l'Université d'Agder », « …de Versailles Saint-Quentin », « …de Salzbourg »,
        # « …de X » : aucune n'était reconnue, csp-113, csp-114, csp-112, csp-117 restaient portés par l'institution d'origine ou le hôpital universitaire) ;
        # (b) la phrase peut aussi figurer dans la faculté ou l'affiliation (« Coordonné par l'une université partenaire … ; hôpital universitaire
        # participant », csp-117) ; (c) l'équipe institution d'origine / hôpital universitaire / centre universitaire de santé / centre associé DÉCLARÉE « participant·e », « partenaire
        # associé·e », « co-pilote » ou « membre » du consortium est partenaire même si l'affiliation nomme aussi
        # l'organisation externe ; (d) si aucune unité n'est identifiable (« institution d'origine participant », csp-112), l'institution d'origine est
        # partenaire sous « rattachement non identifié ».
        if not is_person:
            unil_hits = [h for t in (fac, aff) for h in strong_hits(t) if h["poles"][0] != P_EXT]
            ext_in_aff = any(h["poles"][0] == P_EXT for t in (fac, aff) for h in strong_hits(t)) or \
                any(orgs_externes(t) for t in (fac, aff))
            role_partenaire = bool(RX_ROLE_PARTENAIRE.search(nrm(fac + " ; " + aff)))
            # (dans la description, seule la 1re phrase — celle qui présente la ressource — compte : « des rencontres
            #  organisées par Palliative Vaud » plus loin ne désigne pas le porteur du mandat, csp-362 ; et seulement au
            #  singulier : « organisées par… » décrit des activités, pas la ressource)
            desc1 = (phrases(desc) or [""])[0]
            for src_nom, src_txt in (("Description", desc1), ("Affiliation", aff), ("Unité indiquée", fac)):
                for m in RX_PORTE_EXT.finditer(src_txt):
                    if re.match(r"\w+s\b", m.group(0), re.I) and not re.match(r"(?:led|run)\b", m.group(0), re.I):
                        continue                      # participe au pluriel (« portés par », « organisées par »)
                    grp = m.group(1)
                    tg = nrm(grp)
                    # l'organisation externe doit être CELLE qui suit le verbe (≤ 25 car.), pas une mention
                    # lointaine (« porté par X avec … le Canton de Vaud » : porteuse institution d'origine), et aucune
                    # unité institution d'origine / hôpital universitaire / centre universitaire de santé / centre associé ne doit la précéder (« porté par l'institution d'origine et la HETSL »)
                    ext = [pos for pos, _m in orgs_externes(grp) if pos >= 0]
                    if not ext or min(ext) > 25:
                        continue
                    p0 = min(ext)
                    if RX_MENTION_INTERNE.search(tg[:p0]) or any(
                            h["poles"][0] != P_EXT and 0 <= tg.find(nrm(h["txt"])) < p0 for h in strong_hits(grp)):
                        continue
                    # la faculté ou l'affiliation qui dit elle-même « porté / coordonné par <externe> » désigne le porteur
                    # (csp-117 « Coordonné par l'une université partenaire … ; hôpital universitaire participant » ; csp-302 « consortium porté
                    # par le GREA ») ; dans la description, il faut en plus que l'affiliation ne nomme que l'équipe institution d'origine
                    # ou la dise participante / partenaire associée
                    if src_nom == "Description" and not (role_partenaire or (unil_hits and not ext_in_aff)):
                        continue
                    if not (unil_hits or role_partenaire):
                        continue
                    parts = []
                    for h in unil_hits:
                        for q in h["poles"]:
                            if q not in parts:
                                parts.append(q)
                    parts += [q for q in partners_from(partners_txt, P_EXT) if q not in parts]
                    if not any(q != P_EXT for q in parts):
                        parts.append(P_NI)            # (d) institution d'origine participante, unité non identifiée
                    qui = (f"l'équipe de l'{INST} ou d'un hôpital universitaire y est indiquée comme participante ou partenaire"
                           if role_partenaire else
                           f"l'équipe de l'{INST} ou d'un hôpital universitaire citée est partenaire" if src_nom != "Description" else
                           f"l'affiliation ne nomme que l'équipe {INST} partenaire")
                    # extrait cité : le verbe et l'organisation, jusqu'à la 1re virgule ou relative (« …coordonné par
                    # l'Université d'Agder (Norvège) »), sans parenthèse laissée ouverte ni fermante orpheline
                    ext_txt = re.split(r",\s|\s(?:auquel|à laquelle|dont|qui|avec|et)\s|\s*;", m.group(0))[0].strip()
                    if ext_txt.count(")") > ext_txt.count("("):
                        ext_txt = ext_txt.rstrip(")").strip()
                    if ext_txt.count("(") > ext_txt.count(")"):
                        ext_txt = re.sub(r"\s*\([^)]*$", "", ext_txt)
                    return P_EXT, parts, (f"{src_nom} : « …{short(ext_txt, 100)} » — porteur externe ; {qui}")
        # (2)-(4) mentions PRÉCISES dans faculté puis affiliation (1re occurrence gagne)
        for fi, (fname, val, prec) in enumerate(fields):
            hits = strong_hits(val)
            if not hits:
                continue
            h = hits[0]
            p = h["poles"][0]
            # Faculté = simple « FBM » mais l'affiliation précise hôpital universitaire/centre universitaire de santé (lieu de travail) →
            # l'institution précise l'emporte (FBM = rattachement académique de ces institutions).
            # V3 (règle « FBM parapluie », DECISIONS_V3 §A3.5) : même chose quand l'unité porteuse cite la FBM PUIS
            # le hôpital universitaire ou centre universitaire de santé (« FBM / centre universitaire de santé (DSTE) », csp-160) : l'institution précise porte. Avant, la
            # 1re mention (FBM) gagnait — mais la même fiche avec « FBM » seul donnait centre universitaire de santé.
            # (seulement une mention GÉNÉRIQUE de la faculté — « FBM », « Faculté de biologie et de médecine » — : une
            # unité précise de la FBM, IUFRS ou DEE, porte elle-même.) La FBM, citée comme segment de l'unité porteuse,
            # reste PARTENAIRE (implication), comme le veut la décision pour csp-160.
            polset = {q for x in hits for q in x["poles"]}
            # V5 (DECISIONS_V5 §B5.1) : règle FBM, dans la faculté COMME dans l'affiliation. FBM citée par son nom seul
            # (« FBM », « Faculté de biologie et de médecine » : aucune unité précise de la FBM dans le champ) EN PREMIER,
            # avec le hôpital universitaire ou centre universitaire de santé dans le même champ → l'institution hospitalière porte, la FBM est partenaire.
            # Une unité précise de la FBM citée en premier (IUFRS, DEE…) porte elle-même (FBM porteur, hôpital universitaire/centre universitaire de santé
            # partenaires : csp-168). Avant : seulement dans le champ « faculté » et sans autre pôle cité.
            fbm_generique = all(x["txt"] in FBM_GENERIQUE for x in hits if P_FBM in x["poles"])
            hosp = [x for x in hits if x["poles"][0] in (P_CHUV, P_UNISANTE)]
            if p == P_FBM and fbm_generique and hosp:
                p2 = hosp[0]["poles"][0]
                parts = [P_FBM] + [q for q in partners_from(partners_txt, p2) if q != P_FBM]
                debut = (f"{unite} indiquée dans la fiche{prec}" if fname == "faculty" else f"Affiliation{prec}")
                return p2, parts, (
                    f"{debut} : « {short(val)} » (règle faculté de médecine – hôpital : l'hôpital universitaire porte ; la Faculté de médecine, sa faculté "
                    "de rattachement académique, est partenaire)")
            if polset == {P_FBM} and fbm_generique:
                # champ qui ne cite QUE la FBM (par son nom) ; le hôpital universitaire ou centre universitaire de santé est cité dans un champ suivant
                for k2, aval, prec2 in fields[fi + 1:]:
                    ah = [x for x in strong_hits(aval) if x["poles"][0] in (P_CHUV, P_UNISANTE)]
                    if ah:
                        p2 = ah[0]["poles"][0]
                        parts = [P_FBM] + [q for q in partners_from(partners_txt, p2) if q != P_FBM]
                        return p2, parts, (
                            f"{'Affiliation' if k2 == 'affiliation' else 'Unité'}{prec2} « {short(aval)} » (règle faculté de médecine – hôpital : "
                            "l'hôpital universitaire porte ; la Faculté de médecine indiquée, sa faculté de rattachement académique, "
                            "est partenaire)")
            parts = [q for q in h["poles"][1:]] + [q for q in partners_from(partners_txt, p) if q not in h["poles"]]
            if fname == "faculty":
                basis = f"{unite} indiquée dans la fiche{prec} : « {short_entier(val)} »"
            elif h["seg"] == 0:
                basis = f"1er rattachement de l'affiliation{prec} : « {short(first_seg_of(val))} »"
            else:
                basis = f"Affiliation{prec} (mention « {h['txt']} ») : « {short(val)} »"
            if h["txt"] in ("fsp", "fssp"):          # V4 (§B1) : sigle peu connu, explicité
                basis += f" (« {h['txt'].upper()} » : Faculté des sciences sociales et politiques)"
            if p == P_FBM and not is_person and any(q in (P_CHUV, P_UNISANTE) for q in parts):
                basis += " (règle faculté de médecine – hôpital : institut précis de la faculté cité en premier, la Faculté de médecine porte)"   # V5 (§B5.1)
            if is_person and e.get("_aff_verifiee") and fname == "affiliation" and not prec:
                basis += " (affiliation vérifiée à la main)"
            elif is_person and e.get("via") == "openalex" and fname == "affiliation":
                basis += " (affiliation vérifiée, préférée à la faculté devinée par OpenAlex)"
            return p, parts, basis
        # (5) « porté par / coordonné par / rattaché à X » dans la description
        for m in RX_PORTE.finditer(desc):
            hits = strong_hits(m.group(1))
            if hits:
                p = hits[0]["poles"][0]
                return p, partners_from(partners_txt, p), f"Description : « …{short(m.group(0), 110)} »"
        # (5a) une structure qui EST l'entité-pôle (« Le ColLaboratoire — Unité… », « L'éprouvette »)
        if typ in STRUCT_SUB or typ == "structure":   # (V4 : type « structure » posé par surcharge)
            head = re.split(r"\s+[—–-]\s+|\s*\(", e.get("name") or "")[0]
            hits = strong_hits(head)
            if hits:
                p = hits[0]["poles"][0]
                return p, partners_from(partners_txt, p), f"La structure est elle-même l'entité « {short(head, 60)} »"
        ignoree = " ; affiliation OpenAlex non vérifiée, non utilisée" if oa_non_verifiee else ""
        def pole_source():
            sp = norm_pole(e.get("_src_pole"))
            if sp:
                # fiche personne créée AUTOMATIQUEMENT (create_loose_persons.py) : son pôle source a été déduit
                # d'un texte libre, jamais vérifié → on le dit (Fassa Recrosio était « externe » à cause de
                # « Recherche-action avec Connaissance 3 ») ; les cas établis faux sont corrigés par surcharge.
                auto = str(e.get("source_run") or "").startswith("loose_persons")
                # V4 (DECISIONS_V4 §B3) : un ancien libellé de pôle (« Direction / transversal institution d'origine »…) est cité COMME
                # ancien libellé, avec le libellé actuel : le texte ne doit plus laisser croire à un pôle « Direction ».
                brut = str(e.get("_src_pole"))
                cite = f"« {sp} »"                    # V10 : pôle actuel seulement
                return sp, partners_from(partners_txt, sp), (
                    (f"Pôle déduit automatiquement à la création de la fiche ({cite}) — non vérifié{ignoree}") if auto else
                    (f"Pôle indiqué dans la fiche source ({cite}){ignoree}"))
            return None
        def pole_roster():
            rp = roster_pole.get(pkey(e.get("name")))
            if rp:
                parts = []
                for u in rp[1][1:]:
                    for h in strong_hits(u):
                        if h["poles"][0] != rp[0] and h["poles"][0] not in parts:
                            parts.append(h["poles"][0])
                return rp[0], parts, f"Unité(s) de la liste des chercheur·es : « {short(' ; '.join(rp[1]))} »{ignoree}"
            return None
        # (5b)/(5c) personne : unités IRIS de la liste des chercheur·es, puis pôle de la fiche SOURCE
        # (ancienne valeur, normalisée) ; si l'affiliation vient d'OpenAlex, le pôle source passe d'abord.
        if is_person:
            for f in ((pole_source, pole_roster) if oa_non_verifiee else (pole_roster, pole_source)):
                r = f()
                if r:
                    return r
        else:
            r = pole_source()
            if r:
                return r
        # (5d) mentions GÉNÉRIQUES (« Direction », « Rectorat », « médecine »…)
        for fname, val, _prec in fields:
            hits = weak_hits(val)
            if hits:
                p = hits[0]["poles"][0]
                return p, partners_from(partners_txt, p), f"Mention générique « {hits[0]['txt']} » ({fname} : « {short(val)} »)"
        # (6) personnes recensées : requérant·e d'un subside FNS d'abord, puis personnes de la fiche
        sautes = []
        if not is_person:
            req = [m.group(1).strip() for m in RX_REQ.finditer(aff + " ; " + desc)]
            names = req + list(e.get("people") or [])
            for nm in names:
                k = match_person(nm)
                if k is None:
                    continue
                pp = person_pole.get(k) or roster_pole.get(k)
                if pp and pp[0] != P_NI:
                    if anachronique(pp[0], e):
                        sautes.append(recensed.get(k) or nm)
                        continue
                    how = "fiche personne" if k in person_pole else "liste des chercheur·es"
                    role = "Requérant·e du subside" if nm in req else "Personne recensée"
                    # V6 (DECISIONS_V6 §B6.2) : pas d'attribution par nom propre CONTRE la fiche — si la fiche elle-même donne
                    # l'unité de cette personne pour cette ressource (« Antje Horsch (IUFRS, institution d'origine/hôpital universitaire) », « requérante X,
                    # affiliée IUFRS… »), cette unité prime sur le pôle de sa fiche personne.
                    ud = unite_citee_pour(e, [nm, recensed.get(k) or nm])
                    if ud and ud[0] != pp[0]:
                        p2, seg = ud
                        return p2, partners_from(partners_txt, p2), (
                            f"{role} : {recensed.get(k) or nm}, dont la fiche indique l'unité : « {short(seg, 80)} » "
                            f"(préférée au pôle de sa {how}, {pp[0]})")
                    return pp[0], partners_from(partners_txt, pp[0]), (f"{role} : {recensed.get(k) or nm} (pôle de sa {how})"
                                                                       + note_anachronisme(sautes, e))
            # (6b) publication : affiliation institution d'origine déclarée dans la publication elle-même (annexe)
            r = pole_annexe(e)
            if r:
                return r[0], r[1] + [q for q in partners_from(partners_txt, r[0]) if q not in r[1]], r[2]
            # (6c) V4 (§B2) : aucune personne requérante reconnue → la liste automatique « Institutions détectées » sert
            # de REPLI (1re institution-pôle citée ; la liste est alphabétique, d'où la mention explicite).
            dh = strong_hits(det_txt) if det_txt else []
            if dh:
                p = dh[0]["poles"][0]
                return p, partners_from(partners_txt, p), (
                    f"Institutions détectées automatiquement dans la fiche du subside : « {short(det_txt, 60)} » — aucune "
                    "personne requérante reconnue : 1re institution de cette liste (alphabétique) retenue par défaut"
                    + note_anachronisme(sautes, e))
        # (7) institution
        pi = pole_from_inst(e.get("institution"))
        if pi:
            return pi, partners_from(partners_txt, pi), (f"Institution de la fiche : « {e.get('institution')} »{ignoree}"
                                                         + note_anachronisme(sautes, e))
        # (8) repli
        return P_NI, partners_from(partners_txt, P_NI), ("Aucun indice de rattachement exploitable (ni unité, ni affiliation, "
                                                        f"ni personne recensée) : rattachement {INST} non identifié" + ignoree
                                                        + note_anachronisme(sautes, e))

    def code_pole_basis(e, corps, partenaires):
        """Code de traduction de « Pourquoi ce pôle » (v11) : les formulations produites par attribute() et
        attribute_card() ci-dessus, reconnues ici (une seule table, à tenir à jour avec elles). Attribution vérifiée
        (motif écrit par une personne) ou formulation non reconnue : pas de code, le texte reste en français."""
        if not corps:
            return code_texte(e, "pole_basis")
        for rx, code in POLE_BASIS_CODES:
            m = rx.fullmatch(corps)
            if m:
                parts = [(code, m.groupdict())]
                if partenaires:
                    parts.append(("others" if e["pole_role"] == "rattachement" else "partners", {"poles": list(partenaires)}))
                    if e.get("_ext_cite") and P_EXT in partenaires:
                        parts.append(("extCited", {"org": re.sub(r"^(?:" + re.escape(INST) + r")\s*[-–—/]\s*", "", e["_ext_cite"])}))
                return code_texte(e, "pole_basis", *parts)
        return code_texte(e, "pole_basis")

    def attribute_card(e):
        """Publications/médias du corpus : pôle via les auteur·es reconnu·es (fiche personne ou liste
        complète des chercheur·es, y compris sous forme « Nom, Initiale »), puis (médias) unité citée dans
        le titre/chapeau, puis institution, puis repli."""
        ov = OV_POLES.get(e.get("id"))
        if ov and norm_pole(ov.get("pole")):
            return attribution_verifiee(ov, e.get("faculty"), e.get("affiliation"))
        found = []                                   # [(pôle, nom, provenance)] dans l'ordre des auteur·es
        sautes = []                                  # V3 : rattachements actuels anachroniques (non reportés)
        for a in (e.get("_authors") or []):
            k = match_person(a)
            if k is None:
                continue
            pp, how = (person_pole.get(k), "fiche personne") if k in person_pole else (roster_pole.get(k), "liste des chercheur·es")
            if pp and pp[0] != P_NI:
                if anachronique(pp[0], e):
                    nm_a = recensed.get(k) or flip_name(a)
                    if nm_a not in sautes:
                        sautes.append(nm_a)
                    continue
                found.append((pp[0], recensed.get(k) or flip_name(a), how))
        if found:
            p, nm, how = found[0]
            parts = []
            for q, _n, _h in found[1:]:
                if q != p and q not in parts:
                    parts.append(q)
            # V6 (DECISIONS_V6 §B6.2) : l'affiliation institution d'origine DÉCLARÉE dans la publication elle-même (annexe) désigne une autre
            # unité que la fiche personne de l'auteur·e reconnu·e → la source prime (le pôle de la personne reste partenaire)
            a = POLES_PUB.get(e.get("id"))
            if a and norm_pole(a.get("pole")) not in (None, p):
                r = pole_annexe(e)
                pts = r[1] + [q for q in [p] + parts if q != r[0] and q not in r[1]]
                return r[0], pts, (r[2] + f" (préférée au pôle de la {how} de {nm}, {p})" + note_anachronisme(sautes, e))
            basis = f"Auteur·e reconnu·e : {nm} ({how})"
            if parts:
                basis += " ; co-auteur·es d'autres pôles : " + ", ".join(parts)
            return p, parts, basis + note_anachronisme(sautes, e)
        # (6b) V3 : affiliation institution d'origine déclarée dans la publication (annexe E), avant tout repli
        r = pole_annexe(e)
        if r:
            # V7 (re-vérification V6, P18) : clause publiée « ce pôle reste alors partenaire » — les auteur·es institution d'origine nommé·es
            # (people) qui ont une fiche personne gardent leur pôle en partenaire quand l'affiliation déclarée en désigne un
            # autre (corp-pub-308/310, corp-pub-267), sauf rattachement actuel
            # anachronique (règle des Services centraux avant 2019)
            pts = list(r[1])
            for n in (e.get("people") or []):
                k = match_person(n)
                if k is None or k not in person_pole:
                    continue
                q = person_pole[k][0]
                if q and q != P_NI and q != r[0] and q not in pts and not anachronique(q, e):
                    pts.append(q)
            return r[0], pts, r[2] + note_anachronisme(sautes, e)
        # Publication/média issu·e d'une ressource RECENSÉE : même subside FNS (lien « En lien ») →
        # pôle porteur de cette fiche. (Les liens par acronyme ne suffisent pas : deux projets
        # différents s'appellent COMETE.)
        for l in (e.get("xlinks") or []):
            o = by_id.get(l["id"])
            if o is not None and not o.get("src") and o.get("type") != "personne" and o.get("pole") not in (None, P_NI) \
                    and l["via"] == "même subside FNS":
                return o["pole"], [], (f"Issue de la ressource recensée « {short(o.get('name'), 70)} » (même subside FNS) : "
                                       "pôle de sa fiche" + note_anachronisme(sautes, e))
        if e.get("src") == "media":                  # média : unité institution d'origine citée dans le titre ou le chapeau
            hits = strong_hits((e.get("name") or "") + " ; " + (e.get("_snippet") or ""), allow_paren=True)
            # dans un texte libre, les sigles/mots courts ambigus (« phase », « lives », « droit »…) ne valent rien
            hits = [h for h in hits if h["poles"][0] != P_EXT and h["txt"] not in FREE_TEXT_AMBIGU]
            if hits:
                p = hits[0]["poles"][0]
                parts = []
                for h in hits[1:]:
                    if h["poles"][0] != p and h["poles"][0] not in parts:
                        parts.append(h["poles"][0])
                src_ = (e.get("name") or "") + " ; " + (e.get("_snippet") or "")
                m_ = re.search(r"(?<!\w)" + re.escape(hits[0]["txt"]) + r"(?!\w)", src_, re.I)
                txt_ = m_.group(0) if m_ else hits[0]["txt"]
                return p, parts, f"Unité citée dans le titre ou le chapeau : « {txt_} »" + note_anachronisme(sautes, e)
        # nom d'un projet/d'une structure recensé·e cité dans le titre (ou le chapeau d'un média)
        tb = nrm((e.get("name") or "") + (" " + e.get("_snippet", "") if e.get("src") == "media" else ""))
        for head, oid in heads:
            if re.search(r"(?<![a-z0-9])" + re.escape(head) + r"(?![a-z0-9])", tb):
                o = by_id[oid]
                # V6 (§B6.1) : ressource portée par une organisation externe → ses pôles institution d'origine / hôpital universitaire / centre universitaire de santé / centre associé
                # partenaires suivent (corp-pub-058, sur le Swiss MS Registry coordonné par l'une université partenaire : hôpital universitaire)
                # V10d (audit V10) : quel que soit le porteur, les partenaires institution d'origine / hôpital universitaire / centre universitaire de santé / centre associé de la fiche suivent
                # (le média sur Opération Fourmis ne gardait que la FBM) ; une organisation externe reste sur la fiche du projet
                pts = [q for q in o.get("poles", [])[1:] if q not in (P_EXT, P_NI)]
                return o["pole"], pts, (f"Consacré·e à la ressource recensée « {short(o.get('name'), 70)} » : pôle"
                                        f"{'s' if pts else ''} de sa fiche" + note_anachronisme(sautes, e))
        pi = pole_from_inst(e.get("institution"))
        if pi:
            return pi, [], f"Institution de la ressource : « {e.get('institution')} »" + note_anachronisme(sautes, e)
        return P_NI, [], ("Aucun·e auteur·e reconnu·e (fiches personnes, liste des chercheur·es) ni unité citée : "
                          f"rattachement {INST} non identifié" + note_anachronisme(sautes, e))

    # V7 (re-vérification V6, P18/P20) : partenaire EXTERNE nommé dans la description hors de la forme exacte « partenaires : »
    # — « Partenaires HESAV, IfaM Berne » (csp-323), « partenaires IRET et association NADA » (csp-155), « mené avec la
    # Croix-Rouge vaudoise » (csp-178), « Collaboration avec les Archives de la Ville de X » (csp-030), « chez le
    # partenaire Pyxis » (csp-007), « co-porte avec le réseau PartneREC et le programme +3P des hôpital » (csp-047), « avec
    # l'Université de La Havane » (csp-232) : ces fiches restaient hors du pôle alors que le test de l'auteur (chercher le nom,
    # puis filtrer par pôle) les faisait « disparaître ». Une amorce de partenariat (partenaire(s), collaboration, partenariat,
    # coopération, avec, chez, co-porté, co-requérant, soutien, financé par, mandat) suivie, dans la même phrase, d'une
    # organisation externe nommée suffit. Ne comptent pas : « partenaires de terrain » (générique) ni une collectivité citée
    # comme lieu (« habitant·es du canton de Vaud », « de la ville de X »).
    RX_PART_DESC = re.compile(r"(?:" + _vocab.alt("organisations", "partners_mention") + r")((?:(?![.;]\s).){0,160})",
                              re.I | re.S)
    RX_COLLECTIVITE = re.compile(r"^(?:" + _vocab.alt("organisations", "public_body") + r")")
    # (une collectivité ne compte que nommée comme INSTITUTION, avec sa capitale : « la Ville de X », « le Canton de
    #  Vaud » ; « les habitant·es du canton de Vaud » est un lieu)
    RX_COLLECTIVITE_NOM = re.compile(r"(?<![\wÀ-ÿ])(?:" + _vocab.alt("organisations", "public_body_named") + r")")
    # (un mot générique seul — « association », « ONG », « fondation » — ne nomme une organisation que s'il est accolé à son
    #  nom propre : « association NADA », « l'Association pour la Sauvegarde du Léman », « SAJIDA Foundation » ; « un partenaire
    #  de terrain : association, ONG, institution culturelle » n'en nomme aucune)
    MOTS_ORG_GENERIQUES = dict(_vocab.table("organisations", "org_words"))
    def nomme_org(grp, men):
        mot = MOTS_ORG_GENERIQUES[men]
        return bool(re.search(r"(?<![\wÀ-ÿ])(?i:" + mot + r")\s+(?:(?:de|du|des|d['’]|pour|la|le|les|l['’])\s*){0,3}[A-ZÀ-Ý0-9]", grp)
                    or re.search(r"[A-ZÀ-Ý][\wÀ-ÿ'’.-]*\s+(?i:" + mot + r")(?![\wÀ-ÿ])", grp))
    def partenaire_desc(desc):
        for m in RX_PART_DESC.finditer(desc or ""):
            grp = m.group(1)
            for _pos, men in orgs_externes(grp):
                if men.startswith("partenaire"):
                    continue
                if RX_COLLECTIVITE.match(men) and not RX_COLLECTIVITE_NOM.search(grp):
                    continue
                if men in MOTS_ORG_GENERIQUES and not nomme_org(grp, men):
                    continue
                return grp
        return None

    def mention_externe(e):
        """V6 (§B6.1) : 1re organisation EXTERNE nommée dans la faculté, l'affiliation (parenthèses comprises) ou un motif
        « partenaires : … / en collaboration avec … » de la description → segment cité tel qu'écrit, ou None."""
        textes = [str(e.get("faculty") or ""), str(e.get("affiliation") or "")] + \
            [m.group(1) for m in RX_PART.finditer(str(e.get("description") or ""))]
        for t in textes:
            ext = orgs_externes(t)
            if ext:
                return segment_cite(t, ext[0][1]) or short(t, 60)
        grp = partenaire_desc(str(e.get("description") or ""))     # V7
        if grp:
            return cite_mention(grp) or segment_cite(grp, couper=True) or short(grp.strip(), 60)
        return None

    def set_pole(e, p, parts, basis):
        # V6 (DECISIONS_V6 §B6.1) : une ressource qui NOMME une organisation externe (faculté, affiliation, « partenaires : »)
        # compte aussi pour le pôle « Partenaires externes » (partenaire), quel que soit son porteur — attributions vérifiées
        # à la main comprises (csp-328 Selects : « … en collaboration avec l'institution d'origine et EPFL-Idiap »). Pas pour une personne
        # (son pôle est son rattachement).
        if e.get("type") != "personne" and p != P_EXT:
            cite = mention_externe(e)
            if cite:
                parts = list(parts) + ([] if P_EXT in parts else [P_EXT])
                e["_ext_cite"] = cite
        if e.get("type") != "personne" and P_EXT in parts and not e.get("_ext_cite") and basis.startswith(ATTR_VERIF):
            c_ = cite_mention(basis[len(ATTR_VERIF):])      # V8 (validation V7) : organisation nommée dans le motif
            if c_:
                e["_ext_cite"] = c_
        e["pole"] = p
        e["poles"] = [p] + [q for q in sorted(dict.fromkeys(parts), key=lambda q: POLE_ORDER.get(q, 99)) if q != p]
        # V2 : pour une PERSONNE, « porteur » n'a pas de sens → rôle « rattachement » (lu par le front).
        e["pole_role"] = "rattachement" if e.get("type") == "personne" else "porteur"
        suffixe = ""
        if len(e["poles"]) > 1:
            suffixe = (" — autres rattachements : " if e["pole_role"] == "rattachement" else " — partenaires : ") \
                + ", ".join(e["poles"][1:])
            if e.get("_ext_cite") and P_EXT in e["poles"][1:]:
                # V10f (critique V10) : « institution d'origine-Université Laval » (cotutelle) → l'organisation externe est l'Université Laval
                cite_ = re.sub(r"^(?:" + re.escape(INST) + r")\s*[-–—/]\s*", "", e["_ext_cite"])
                suffixe += f" (organisation externe citée : « {cite_} »)"
        # V5 (DECISIONS_V5 §B5.2) : texte AFFICHÉ — une attribution vérifiée donne son motif en UNE phrase (« Attribution
        # vérifiée : … ») ; aucune URL brute (la 1re URL → pole_source_url, lien « source ↗ »), aucun code d'équipe ni mot
        # en capitales d'emphase ; ≤ 300 caractères partenaires compris, en phrases entières.
        manuel = basis.startswith(ATTR_VERIF)
        corps = basis[len(ATTR_VERIF):] if manuel else basis
        place = max(BASIS_MAX - len(suffixe) - (len(ATTR_VERIF) if manuel else 0), 90)
        if "ancien libellé" not in corps:     # V4 (§B3) : ancien libellé de pôle cité dans une unité / affiliation
            # V8 : « « Faculté GSE / FGSE » » cité tel quel devient « Faculté GSE / FGSE » (ancien nom de pôle), sans
            # guillemets imbriqués (« ancien libellé « … » » sur 10 fiches personnes)
            # V10 : cité sous son nom ACTUEL (l'ancien nom, invisible sur la fiche, déroutait le lecteur)
            corps = RX_ANCIEN_LIBELLE.sub(lambda m: LEGACY_POLE.get(m.group(0)) or P_NI, corps)
        corps_complet = corps
        corps, url = texte_affiche(corps, place, une_seule=manuel, souple=manuel)
        # V10d (audit V10, P16) : une attribution vérifiée n'affichait que la 1re phrase de son motif — les PARTENAIRES
        # qu'elle ajoute (Services centraux de Confluence et de Pyxis, ColLaboratoire de Lémanscope…) restaient sans
        # justification visible. Pour chaque partenaire que la phrase affichée ne justifie pas, la 1re phrase du motif
        # qui le nomme est ajoutée (organisation externe : déjà citée dans le suffixe).
        if manuel and corps and len(e["poles"]) > 1:
            ajout = []
            # (ColLaboratoire, Services centraux, SCMS : nommés EXPLICITEMENT — un nom de programme rattaché par le build,
            # « Vivre ensemble dans l'incertain », « Mission Santé et Société », ne dit rien au lecteur)
            EXPLICITE = {lbl: _units.names_rx(u.get("terms") or []) for lbl, u in _units.CENTRES.items()}
            def _justifie(txt, q):
                if q in EXPLICITE:
                    return EXPLICITE[q].search(nrm(txt))
                return q in {p_ for h in find_poles(txt) for p_ in h["poles"]}
            for q in e["poles"][1:]:
                if q in (P_EXT, P_NI) or _justifie(corps + " " + " ".join(ajout), q):
                    continue
                # phrases du motif, et propositions séparées par « ; » (csp-012 : « … (site du dispositif) ; il était présenté
                # en 2023 comme le programme Confluence … de la Direction »), hors ce qui est déjà affiché
                for ph in [x for ph_ in phrases(sans_emphase(sans_url(sans_codes(corps_complet)))) for x in _propositions(ph_)]:
                    ph = re.sub(r"\s*\((?:sources?|consulté)[^()]*\)?\.?$", "", ph).strip().rstrip(".")
                    if ph and ph[:50] not in corps and _justifie(ph, q) and ph not in ajout and \
                            not re.search(r"par erreur|\bV\d+\b", ph):     # (historique des versions : pas une justification)
                        ajout.append(borne_phrases(ph[0].upper() + ph[1:], 260, True).rstrip("."))
                        break
            if ajout:
                corps = corps.rstrip()
                corps = (corps if corps[-1:] in ".!?…" else corps + ".") + " " + " ".join(x + "." for x in ajout)
        e["pole_basis"] = (ATTR_VERIF if manuel else "") + (corps or "motif non documenté") + suffixe
        code_pole_basis(e, None if manuel else corps, e["poles"][1:])
        if url:
            e["pole_source_url"] = url

    for e in allents:
        POLE_SOURCE_PAR_ID[e["id"]] = e.get("pole")
    for e in allents:                          # personnes D'ABORD (leur pôle sert aux autres fiches)
        if e.get("type") == "personne":
            set_pole(e, *attribute(e))
            person_pole[pkey(e.get("name"))] = (e["pole"], e["id"])
    for e in allents:                          # puis les fiches curées…
        if e.get("type") != "personne" and not e.get("src"):
            set_pole(e, *attribute(e))
    by_id = {e["id"]: e for e in allents}
    # V6 (DECISIONS_V6 §B6.4, ECARTS_V5 P21) : une personne dont le pôle principal est « Partenaires externes » (EPFL, HEMU,
    # HETSL, Pro Senectute…) n'est pas « active dans la recherche participative à l'institution d'origine » : son motif le dit.
    for e in allents:
        if e.get("type") == "personne" and e.get("pole") == P_EXT and e.get("_ev_generique"):
            n = e["_ev_generique"]
            s_ = "s" if n > 1 else ""
            org = segment_cite(str(e.get("affiliation") or e.get("faculty") or "")) or segment_cite(e.get("pole_basis") or "")
            e["evidence"] = (f"Personne extérieure à l'{INST}" + (f" (affiliation : {org})" if org else "") + f", reliée à {n} "
                             f"ressource{s_} recensée{s_} de la cartographie (voir « En lien »).")
    # V10i (audit de données V10g, E5a) : une personne dont le pôle principal est le hôpital universitaire ou centre universitaire de santé n'est pas « active dans la
    # recherche participative à l'institution d'origine » (fausse pour une patiente partenaire d'centre universitaire de santé) : son motif nomme son institution.
    for e in allents:
        if e.get("type") == "personne" and e.get("pole") == P_HOP and e.get("_ev_generique"):
            n = e["_ev_generique"]
            s_ = "s" if n > 1 else ""
            lieu = f"dans un hôpital universitaire de l'{INST}"
            e["evidence"] = (f"Personne active dans la recherche participative {lieu}, reliée à {n} "
                             f"ressource{s_} recensée{s_} de la cartographie (voir « En lien »).")
    # noms distinctifs des projets/structures recensés (tête du nom, avant « — » / « ( » / « : »)
    HEAD_STOP = set(_vocab.terms("organisations", "head_stop"))
    heads = []
    for o in allents:
        if o.get("src") or o.get("type") in ("personne", "publication", "production") or o.get("pole") in (None, P_NI):
            continue
        hd = nrm(re.split(r"\s+[—–-]\s+|\s*\(|\s*:\s|\s*«", o.get("name") or "")[0])
        # nom DISTINCTIF seulement : ≥ 10 caractères, pas un terme générique de la recherche participative
        # (« Participatory action research: … »), ni un sujet (« COVID-19 : que puis-je faire ? »).
        if len(hd) >= 10 and hd not in HEAD_STOP and not hd.startswith(("projet ", "programme ", "recherche action ")) \
                and not any(rx.match(hd) for _t, rx in FORMES_CORE_RX):   # terme générique (pluriel compris)
            heads.append((0 if o.get("type") in ("projet", "financement") else 1, hd, o["id"]))
    # un PROJET cité l'emporte sur une structure (une émission sur « Opération Fourmis » parle du projet,
    # pas de la société savante partenaire) ; puis le nom le plus long (le plus précis)
    heads = [(hd, oid) for _r, hd, oid in sorted(heads, key=lambda h: (h[0], -len(h[1]), h[2]))]
    for e in allents:                          # … et enfin les publications / médias du corpus
        if e.get("src") in ("corpus", "media"):
            set_pole(e, *attribute_card(e))
    # Périmètre (institution) aligné sur le porteur : un porteur institution-pôle (hôpital universitaire, centre universitaire de santé,
    # centre associé) impose l'institution ; un porteur institution d'origine alors que la fiche disait « centre universitaire de santé+partenaire »
    # (ancienne attribution) → « institution d'origine+partenaire » (ex. Capt'Air : SCMS porteur, centre universitaire de santé partenaire).
    INST_POLE = {P_HOP: "Hôpital universitaire"}
    for e in allents:
        inst = e.get("institution") or ""
        base = INST_POLE.get(e["pole"])
        if base:
            e["institution"] = (base + "+partenaire") if "+partenaire" in inst else base
        elif e["pole"] in POLES_UNIL and norm_inst(inst).startswith("Hôpital universitaire"):
            e["institution"] = INST + "+partenaire"
    # V2 : périmètre NORMALISÉ sur toutes les cartes (plus de valeurs brutes « FA2, institution d'origine », « hôpital universitaire / institution d'origine »).
    for e in allents:
        e["institution"] = norm_inst(e.get("institution"))
    # V3 (DECISIONS_V3 §A3.9) : périmètre COHÉRENT avec le porteur — porteur « Partenaires externes » (souvent une
    # correction V2 : Pro Senectute, TA-SWISS, Canton du Valais, HEMU…) → « institution d'origine+partenaire » si un pôle institution d'origine figure
    # parmi les partenaires, sinon « Partenaire externe » (IceWatcher restait « Ressource de l'institution d'origine »).
    for e in allents:
        if e["pole"] == P_EXT:
            e["institution"] = INST + "+partenaire" if any(q in POLES_UNIL or q == P_NI for q in e["poles"][1:]) else "Partenaire externe"

    # =================================================================================
    # §3 THÈMES : domaine (score) > formes (resserré) > autres
    # =================================================================================
    # V2 : la surcharge historique csp-064 → formes (sport & genre, projet de terrain) est RETIRÉE.
    LEGACY_OV: dict = {}           # attributions de thème historiques de l'instance d'origine : aucune ici
    LEGACY_OV_MOTIFS: dict = {}

    def verifiee(e):
        """Fiche RÉELLEMENT vérifiée à la main (fiche csp-* ou passe « lance ») : son thème de domaine est
        conservé. Les ajouts automatiques (loose_persons_*, etc.) ont un thème DÉDUIT sans vérification :
        il est réévalué (mots-clés, puis thème dominant des ressources liées)."""
        return str(e.get("id") or "").startswith("csp-") or str(e.get("source_run") or "").startswith("lance")

    def blob_theme(txt):
        """Texte normalisé lu pour les mots-clés de domaine, après neutralisation des mentions qui ne disent pas le sujet
        (publiées dans meta.themes_regle)."""
        blob = nrm(txt)
        # mention de la SOURCE d'archives d'un article (« Archive de presse numérisée sur … », « archivé sur e-periodica »)
        # ≠ sujet « archives » (humanités)
        blob = re.sub(r"\barchiv\w*(?: \w+){0,4}? (?:" + "|".join(re.escape(nrm(h.split(".")[0])) for h in
                      PRESS_ARCHIVES + SCHOLARLY_HOSTS) + r")\b", " ", blob)
        # mentions qui ne disent pas le sujet (defaults/themes.toml [neutral]) : mémoire de master, page archivée,
        # consultation médicale, histoire naturelle et ses musées
        for rx_ in RX_NEUTRES:
            blob = rx_.sub(" ", blob)
        blob = RX_NOMS_INSTITUTION.sub(" ", blob)               # V4 (§B6) : noms de facultés / institutions
        return blob

    def marqueurs_forts(e):
        """V7 : marqueurs environnementaux FORTS présents (début de mot, noms d'institutions et acronymes neutralisés)."""
        tb = blob_theme(re.sub(r"\b[A-Z]{4,}\b", " ", " ".join(str(e.get(f, "")) for f in ("name", "domain", "description"))))
        return [t for t, rx in STRONG_ENV_RX if rx.search(tb)]

    def classify_theme(e):
        is_person = e.get("type") == "personne"
        is_card = e.get("src") in ("corpus", "media")
        is_pub = is_card or e.get("type_orig") in BIB or e.get("type") in BIB
        # (b) blob « comme aujourd'hui » : domaine, description, affiliation, faculté (+ nom sauf personne).
        # Personnes : SANS affiliation/faculté (un nom d'institut — « géographie et durabilité » — classerait
        # tout l'IGD en environnement, y compris les géographes de la mobilité ou du tourisme).
        fields = ["domain", "description"] + ([] if is_person else ["affiliation", "faculty", "name"])
        blob = blob_theme(" ".join(str(e.get(f) or "") for f in fields) + (" " + e.get("_snippet", "") if is_card else ""))
        tblob = nrm(" ".join(str(e.get(f) or "") for f in (["domain"] if is_person else (["name"] if is_card else ["name", "domain"]))))
        best, bt, scores = domain_theme(blob, tblob)
        # (c) formes : champs RESTREINTS. Terme CŒUR : titre/nom seul pour projets, structures, publications
        # et médias (V2 : un « recherche-action » dans le DOMAINE d'un projet de terrain ne suffit plus —
        # csp-060, eu_g101095020) ; domaine + description pour une personne ; nom + domaine pour une formation.
        # Vocabulaire de MÉTHODE : nom + domaine vérifié (fiches), titre seul (publications/médias récoltés :
        # leur « domaine » n'est que la liste des termes qui ont déclenché la récolte, donc toujours participatif).
        if is_person:
            cfields = mfields = ["domain", "description"]
        elif e.get("type") == "formation":
            cfields = mfields = ["name", "domain"]
        elif is_card:
            cfields = mfields = ["name"]
        else:
            cfields, mfields = ["name"], ["name", "domain"]
        core = terms_in(nrm(" ".join(str(e.get(f) or "") for f in cfields)), FORMES_CORE_RX)
        meth = terms_in(nrm(" ".join(str(e.get(f) or "") for f in mfields)), FORMES_METHODE_RX)
        sig_blob = nrm(" ".join(str(e.get(f) or "") for f in ("name", "domain", "description"))
                       + " " + " ".join(e.get("_phrases") or []) + " " + e.get("_snippet", ""))
        signal = bool(core) or any(rx.search(sig_blob) for rx in PARTICIPATION_RX)
        # (a) surcharges manuelles
        ov = (OV_THEMES.get(e.get("id")) or {}).get("theme") or LEGACY_OV.get(e.get("id"))
        ov = ov if isinstance(ov, str) else None        # valeur non textuelle : ignorée (ALERTE à la lecture)
        if ov in THEME_LABEL:
            tt = terms_in(blob, THEME_RX[ov], tblob) if ov in DOMAIN_THEMES else (core + meth if ov == "formes" else [])
            return ov, tt, "attribution manuelle"
        # (a2) V3 (DECISIONS_V3 §A3.7) : publication, média, structure ou projet dont le TITRE (nom) associe un terme
        # cœur de recherche participative ET un terme de méthode / d'enjeux (« Les enjeux d'une culture de sciences
        # citoyennes », « Challenges … community-based participatory research ») : la ressource porte sur la
        # recherche participative elle-même → « formes » AVANT un thème de domaine (un seul « health » ou
        # « psychiatr » l'emportait). « power » et « transdisciplin » seuls restent insuffisants.
        if is_card or e.get("type") in ("publication", "production", "projet", "financement", "structure", "unité",
                                        "infrastructure", "dispositif", "initiative", "réseau"):
            nm_t = nrm(e.get("name") or "")
            core_t, meth_t = terms_in(nm_t, FORMES_CORE_RX), terms_in(nm_t, FORMES_METHODE_RX)
            if core_t and meth_t and not {nrm(t) for t in core_t + meth_t} <= FORMES_FAIBLES_PUB:
                return "formes", core_t + [t for t in meth_t if t not in core_t], "mots-clés"
        # STRUCTURE ou FORMATION dont le NOM dit qu'elle est consacrée à la recherche participative elle-même
        # (USCP, Interface, Confluence, atelier de recherche-action, réseaux de sciences citoyennes…) et ne
        # nomme aucun domaine : « formes », avant tout mot-clé de domaine glané dans la DESCRIPTION. Sans
        # cela, l'exemple cité en passant décidait du thème (« mémoire » de master → humanités pour Interface
        # étudiant·es, « santé mentale » → santé pour le fonds Interface, « politique » → démocratie pour
        # l'atelier transfacultaire). Un nom qui porte un domaine (Volteface … transition écologique) le garde.
        # (le classement des thèmes précède la conversion en 6 types d'affichage : on teste aussi les types source)
        if e.get("type") in ("structure", "formation", "unité", "infrastructure", "dispositif", "initiative", "réseau"):
            nm_n = nrm(e.get("name") or "")
            core_nom = terms_in(nm_n, FORMES_CORE_RX)
            # (organisation PARTENAIRE externe — coopérative, association — : son domaine reste plus parlant)
            if core_nom and e.get("pole") != "Partenaires externes" and \
                    not any(terms_in(nm_n, THEME_RX[k], nm_n) for k in DOMAIN_THEMES):
                return "formes", core_nom + [t for t in meth if t not in core_nom], "mots-clés"
        # thème de DOMAINE fixé à la vérification (source) : conservé SI la fiche a vraiment été vérifiée ;
        # formes/sts de la source sont RÉ-évalués (leurs définitions ont changé). Garde-fou « enviro » : sans
        # marqueur environnemental FORT ni mot-clé environnemental, un enviro figé en source est re-jugé
        # (V2 : `best is None` ne suffit plus à le figer — csp-036, article méthodologique sur la
        # recherche-action, restait « environnement » sans aucun mot-clé).
        src = e.get("_src_theme")
        if src in ("sante", "enviro", "democratie", "humanites") and not is_card and verifiee(e):
            keep = True
            if src == "enviro":
                # V7 (P23, règle a4) : gardé avec un marqueur fort, ou si l'environnement l'emporte au décompte par un
                # mot-clé qui n'est pas ambigu (étapes b et b2) — csp-068, csp-089 : « urbanis », « aménagement » seuls
                keep = bool(marqueurs_forts(e)) or (best == "enviro" and any(nrm(t) not in ENV_AMBIGUS for t in bt))
            if keep:
                # V6 (DECISIONS_V6 §B6.3) : les mots-clés des AUTRES thèmes de domaine présents dans la fiche sont gardés pour
                # être affichés (« autres mots-clés relevés ») — le thème vérifié l'emporte, mais rien n'est caché.
                e["_theme_concurrents"] = {k2: v for k2, v in scores.items() if k2 != src and v}
                return src, terms_in(blob, THEME_RX[src], tblob), "thème fixé à la vérification"
        if best == "enviro":
            # (acronymes en capitales retirés : le projet « FOREST » sur les sexualités n'est pas une forêt)
            forts = marqueurs_forts(e)
            if forts and all(nrm(t) in ENV_AMBIGUS for t in bt):
                e["_env_fort"] = forts      # V7 : gardé grâce à un marqueur fort absent du lexique → dit sur la fiche
            if not forts:
                # enviro seulement via un terme AMBIGU (transition, territoire, durabilité…) : on retient
                # le meilleur AUTRE thème de domaine s'il existe (scores déjà corrigés : « vulnérab » seul
                # face à un terme environnemental précis ne compte pas).
                alt, at = None, []
                for k in DOMAIN_THEMES:
                    if k != "enviro" and len(scores[k]) > len(at):
                        alt, at = k, scores[k]
                if alt:
                    best, bt = alt, at
                elif all(nrm(t) in ENV_AMBIGUS for t in bt):
                    # V6 (DECISIONS_V6 §B6.3) : cas que la règle publiée ne prévoyait pas — AUCUN autre thème de domaine et
                    # SEULEMENT des termes environnementaux ambigus (territoire, géographie, urbanisme, aménagement, durabilité,
                    # transition, Léman, cartographie participative). Avant, « Environnement » était gardé sur ce seul mot
                    # (« urbanis » dans l'extrait d'un média, med-6e36983132 ; « territoire », corp-pub-315 ; « géograph »,
                    # corp-pub-085). Désormais la ressource suit l'étape (c) (« Formes et enjeux » si elle porte sur la
                    # recherche participative elle-même), sinon « Autres ». Un mot-clé environnemental précis (eau, abeilles,
                    # sismologie, espèces invasives…) garde « Environnement », comme avant.
                    e["_env_ambigu"] = list(bt)
                    best, bt = None, []
        if best:
            return best, bt, "mots-clés"
        ft = core + meth
        # publication : « power » seul ou « transdisciplin » seul ne suffisent pas (hors sujet : emploi en
        # Inde, culture de l'igname…) — il faut au moins un autre terme cœur ou de méthode.
        if is_pub and ft and set(nrm(t) for t in ft) <= FORMES_FAIBLES_PUB:
            ft, core, meth = [], [], []
        if core or (meth and signal):
            return "formes", ft, "mots-clés"
        return "autres", [], "aucun mot-clé de domaine"

    def source_theme_fixe(e):
        """V6 (§B6.3) : « Thème fixé lors de la vérification manuelle de la fiche (passe du …) ; mots-clés présents : … »."""
        m = re.search(r"((?:19|20)\d{2})-(\d{2})-(\d{2})", str(e.get("source_run") or ""))
        # V8 (parcours auteur V7) : formule plus simple, sans « (date de la passe non connue) »
        quand = (f" (le {int(m.group(3))}{'er' if int(m.group(3)) == 1 else ''} {_MOIS[int(m.group(2)) - 1]} {m.group(1)})"
                 if m and 1 <= int(m.group(2)) <= 12 else "")
        tete = f"Thème choisi à la main lors de la vérification de la fiche{quand}, prioritaire sur les mots-clés"
        propres = list(dict.fromkeys(e.get("theme_terms") or []))
        conc = e.get("_theme_concurrents") or {}
        for n_prop, n_conc in ((6, 4), (4, 2), (3, 1), (2, 1), (1, 1)):
            s = tete + (" ; mots-clés présents : " + ", ".join(f"« {t} »" for t in propres[:n_prop])
                        + (" …" if len(propres) > n_prop else "") if propres else " ; aucun mot-clé de ce thème dans la fiche")
            if conc:
                s += " ; autres mots-clés relevés : " + " ; ".join(
                    ", ".join(f"« {t} »" for t in v[:n_conc]) + (" …" if len(v) > n_conc else "") + f" ({THEME_COURT[k2]})"
                    for k2, v in sorted(conc.items(), key=lambda kv: (-len(kv[1]), DOMAIN_THEMES.index(kv[0]))))
            if len(s) <= BASIS_MAX:
                return s
        return borne_phrases(s, BASIS_MAX)

    for e in allents:
        k, tt, basis = classify_theme(e)
        e["theme"], e["theme_label"] = k, THEME_LABEL[k]
        e["theme_terms"] = list(dict.fromkeys(tt))   # V2 : TOUS les mots-clés décisifs (plus de coupe à 8)
        e["theme_basis"] = basis
        if basis == "attribution manuelle":
            # V5 (DECISIONS_V5 §B5.2) : le motif de l'attribution est affiché (« Attribution vérifiée : » + une phrase sans
            # URL ; la 1re URL du motif → theme_source_url). Avant : « via : attribution manuelle » seul, sur 58 fiches.
            mot = (OV_THEMES.get(e["id"]) or {}).get("motif") or LEGACY_OV_MOTIFS.get(e["id"]) or ""
            t, u = texte_affiche(mot, BASIS_MAX - len(ATTR_VERIF), une_seule=True, souple=True)
            e["theme_source"] = ATTR_VERIF + (t or "motif non documenté")
            # V6 (DECISIONS_V6 §B6.3) : motif sans URL (« source : fiche csp-037, domaine … ») → lien vers la source de la fiche
            u = u or (as_str(e.get("url")) if re.match(r"https?://", as_str(e.get("url")) or "") else None)
            if u:
                e["theme_source_url"] = u
        elif basis == "thème fixé à la vérification":
            # V6 (DECISIONS_V6 §B6.3) : le choix fait à la vérification est DIT, avec la passe (date) quand elle est connue, les
            # mots-clés du thème présents dans la fiche et ceux d'autres thèmes (avant : « via : thème fixé à la vérification »
            # seul sur 259 fiches, sans mot-clé pour 23 d'entre elles — ECARTS_V5, P23).
            e["theme_source"] = source_theme_fixe(e)
        elif e.get("_env_fort") and basis == "mots-clés":
            # V7 (P23) : « Environnement » retenu sur des mots-clés ambigus GRÂCE à un marqueur fort qui n'est pas un mot-clé du
            # lexique (corp-pub-391 : « transition » + « énergétique ») — la fiche le dit, sinon la règle (b2) semblait violée
            brut = re.findall(r"[\wÀ-ÿ'’-]+", " ".join(str(e.get(f) or "") for f in ("name", "domain", "description")))
            vus_f = []
            for st in e["_env_fort"]:
                w = next((x for x in brut if nrm(x).startswith(st)), st)
                if w.lower() not in vus_f:
                    vus_f.append(w.lower())
            e["theme_source"] = ("mots-clés présents : " + ", ".join(f"« {t} »" for t in e["theme_terms"][:6])
                                 + " ; marqueur environnemental fort : " + ", ".join(f"« {t} »" for t in vus_f[:3])
                                 + " (règle du marqueur environnemental)")
            code_texte(e, "theme_source", ("envStrong", {"terms": e["theme_terms"][:6], "markers": vus_f[:3]}))
        elif e.get("_env_ambigu"):
            vis = blob_theme(" ".join(str(e.get(f) or "") for f in ("name", "domain", "description")))
            ext_seul = e.get("src") == "media" and not any(_term_rx(t).search(vis) for t in e["_env_ambigu"])
            e["theme_source"] = (("seuls mots-clés de domaine" if len(e["_env_ambigu"]) > 1 else "seul mot-clé de domaine")
                                 + (" (dans l'extrait complet de l'article)" if ext_seul else "") + " : "
                                 + ", ".join(f"« {t} »" for t in e["_env_ambigu"])
                                 + " — terme environnemental ambigu, qui ne suffit pas seul pour « Environnement » (règle du "
                                   "marqueur environnemental)")
            code_texte(e, "theme_source", ("envAmbiguous" + ("Extract" if ext_seul else ""),
                                           {"terms": list(e["_env_ambigu"]), "n": len(e["_env_ambigu"])}))
        elif e.get("src") == "media" and e["theme_terms"]:
            # V5 (§B5.2) : un média est classé sur son extrait COMPLET, plus long que le résumé affiché (domaine) ; « via »
            # ne montre que les mots-clés présents dans le texte visible (titre, domaine, description) et le dit pour les
            # autres (med-77f7dfeed0 affichait « écolog », « climat »… absents de la fiche).
            vis = blob_theme(" ".join(str(e.get(f) or "") for f in ("name", "domain", "description")))
            caches = [t for t in e["theme_terms"] if not _term_rx(t).search(vis)]
            if caches:
                e["theme_terms"] = [t for t in e["theme_terms"] if t not in caches]
                e["theme_source"] = ("mots-clés comptés dans l'extrait complet de l'article, absents du résumé affiché : "
                                     + ", ".join(f"« {t} »" for t in caches))
                code_texte(e, "theme_source", ("hiddenTerms", {"terms": caches}))
    # Personne sans aucun mot-clé propre (fiche IRIS réduite à son unité) : plutôt que « Autres », on
    # prend le thème DOMINANT des ressources recensées qui la citent (ce pour quoi elle est dans la
    # cartographie). L'unité (« géographie et durabilité ») n'est volontairement PAS utilisée.
    for e in allents:
        if e.get("type") != "personne" or e["theme"] != "autres" or e["theme_basis"] == "attribution manuelle":
            continue
        ids = set(plinks.get(pkey(e.get("name")), set())) | {l["id"] for l in (e.get("xlinks") or [])}
        cnt, tcount = {}, {}
        for i in sorted(ids):
            o = by_id.get(i)
            if o is not None and o.get("type") != "personne" and o.get("theme") not in (None, "autres"):
                cnt[o["theme"]] = cnt.get(o["theme"], 0) + 1
        if cnt:
            order = [k for k, _l, _t in THEMES]
            # V4 (DECISIONS_V4 §B6/§D4) : RÈGLE DE DÉPARTAGE publiée (meta.themes_regle). Avant, une égalité revenait au
            # 1er thème de la liste, « Formes » (J. R. van der Meer, microbiologiste, classé « Formes » via un podcast).
            # À égalité : (1) un thème de DOMAINE passe avant « Formes et enjeux » (réservé aux personnes dont les
            # ressources portent surtout sur la recherche participative elle-même) ; (2) puis le thème dont les ressources
            # liées totalisent le plus de mots-clés décisifs ; (3) puis l'ordre de la liste des thèmes.
            nmots = {}                             # mots-clés décisifs des ressources liées, par thème
            for i in sorted(ids):
                o = by_id.get(i)
                if o is not None and o.get("type") != "personne" and o.get("theme") in cnt:
                    nmots[o["theme"]] = nmots.get(o["theme"], 0) + len(o.get("theme_terms") or [])
            classement = sorted(cnt, key=lambda t: (-cnt[t], 1 if t == "formes" else 0, -nmots.get(t, 0), order.index(t)))
            k = classement[0]
            egaux = [t for t in classement[1:] if cnt[t] == cnt[k]]
            n = sum(1 for i in ids if by_id.get(i) is not None and by_id[i].get("type") != "personne")
            for i in sorted(ids):                  # mots-clés qui ont décidé = ceux de ces ressources liées
                o = by_id.get(i)
                if o is not None and o.get("theme") == k:
                    for t in o.get("theme_terms") or []:
                        tcount[t] = tcount.get(t, 0) + 1
            e["theme"], e["theme_label"] = k, THEME_LABEL[k]
            e["theme_terms"] = sorted(tcount, key=lambda t: (-tcount[t], t))   # tous (plus de coupe à 6)
            e["theme_basis"] = "mots-clés"          # valeur du contrat §3 ; le détail va dans theme_source
            depart = ""
            if egaux:                              # ce qui a départagé le thème retenu de son 1er ex æquo
                t2 = egaux[0]
                autres_t = ", ".join(f"« {THEME_COURT[t]} »" for t in egaux)
                if t2 == "formes":
                    raison = "un thème de domaine passe avant « Formes et enjeux »"
                elif nmots.get(k, 0) > nmots.get(t2, 0):
                    raison = f"plus de mots-clés décisifs ({nmots.get(k, 0)} contre {nmots.get(t2, 0)})"
                else:
                    raison = "ordre de la liste des thèmes"
                depart = f" ; à égalité avec {autres_t} ({cnt[k]} chacun), départage : {raison}"
            # V5 (DECISIONS_V5 §B5.2) : les ressources « Autres » ne sont pas comptées — la fiche le dit ; et plus de
            # « mots-clés de ces ressources » suivi de rien quand ces ressources n'ont aucun mot-clé listé (thème attribué à
            # la vérification : Mathez, Cherubini…).
            n_autres = sum(1 for i in ids if by_id.get(i) is not None and by_id[i].get("type") != "personne"
                           and by_id[i].get("theme") == "autres")
            na = f" ; {n_autres} « Autres » non compté{'s' if n_autres > 1 else ''}" if n_autres else ""
            if tcount:
                via = "mots-clés de ces ressources" if cnt[k] > 1 else "mots-clés de cette ressource"
            else:
                # V7 (P23) : « attribution vérifiée » (surcharge motivée) ou « thème fixé à la vérification » : on dit lequel
                bases_k = {by_id[i].get("theme_basis") for i in ids if by_id.get(i) is not None
                           and by_id[i].get("type") != "personne" and by_id[i].get("theme") == k}
                if bases_k == {"attribution manuelle"}:
                    quoi = "attribution vérifiée"
                elif "attribution manuelle" in bases_k:
                    quoi = "thème vérifié à la main"
                else:
                    quoi = "thème fixé à la vérification"
                via = (f"{quoi} de ces ressources (voir leur fiche)" if cnt[k] > 1 else f"{quoi} de cette ressource (voir sa fiche)")
            # V6 (DECISIONS_V6 §B6.3) : l'égalité et son départage viennent AVANT la fin du texte, qui reste sous 300 caractères
            # sans coupe (avant, la coupe à 300 caractères faisait disparaître « à égalité avec … » : Güsewell, Cherubini, et
            # laissait « mots-clés de cette ressource. — mots-clés … » à l'écran).
            e["theme_source"] = borne_phrases(f"aucun mot-clé décisif dans son domaine ni sa description : thème le plus fréquent parmi ses ressources liées "
                                              f"({cnt[k]} sur {n}{na}){depart} ; {via}", BASIS_MAX)

    # =================================================================================
    # §1 TYPES d'affichage + sous-types ; §4 evidence / confidence_reason / personnes ; §5 statut
    # =================================================================================
    reclass["productions_vers_projet"] = sum(1 for e in allents if e.get("type_orig") == "production" and e.get("type") == "projet")
    reclass["formations_vers_projet"] = sum(1 for e in allents if e.get("type_orig") == "formation" and e.get("type") == "projet")
    n_statut_verifie = 0
    # Dates exactes VÉRIFIÉES d'une fiche fusionnée comme doublon (ex. csp-263, fin 31.10.2026) → reprises
    # par la fiche gardée si celle-ci a le MÊME statut vérifié mais pas de dates (csp-180) : sinon la fiche
    # gardée resterait « en cours » après la fin attestée. Jamais en cas de statuts divergents (csp-248 / 058).
    garde_st = {x["id"]: x["garder"] for x in exclusions if x.get("garder")}
    def cible_st(i):
        seen = set()
        while i in garde_st and i not in seen:
            seen.add(i)
            i = garde_st[i]
        return i
    dates_fusion = {}
    for i in sorted(garde_st):
        vd = STATUTS.get(i)
        if isinstance(vd, dict) and (iso_date(vd.get("debut")) or iso_date(vd.get("fin"))):
            dates_fusion.setdefault(cible_st(i), []).append((i, vd))
    # V4 (DECISIONS_V4 §B7) : sous-type d'un PROJET par une règle unique, qui décrit la carte et non plus sa catégorie
    # d'origine (avant : « subside / financement » sur les 30 anciennes « financements » seulement — 24 des 63 projets
    # à fiche FNS/CORDIS l'avaient, 39 non). Règle vérifiée par D2 sur les 200 projets (NOTES_EQUIPE_V4, D2) : seuls
    # comptent un LIEN de fiche de subside — « data.snf.ch/grants/grant/N » → « subside FNS » ; « cordis.europa.eu/
    # project/id/N » ou « GA N » (grant agreement) → « projet européen » — dans la fiche SOURCE (tous ses champs, après
    # corrections « fiches ») ou dans l'URL de son statut VÉRIFIÉ ; jamais un « n° » ou un « FNS » cités en passant
    # (ils désignent parfois un subside voisin : csp-024, csp-180). Sinon pas de sous-type (autre bailleur ou
    # financement non documenté).
    RX_SNF_LIEN = re.compile(r"\bdata\.snf\.ch/grants/grant/\d+", re.I)
    RX_CORDIS_LIEN = re.compile(r"\bcordis\.europa\.eu/project/id/\d+", re.I)
    RX_GA = re.compile(r"\bGA\s*(?:n°\s*)?\d{6,9}\b")
    def sous_type_projet(e):
        u = as_str(e.get("url")) or ""
        src = e.get("_src_json") or ""
        st = STATUTS.get(e["id"]) if isinstance(STATUTS.get(e["id"]), dict) else {}
        st_url = str(st.get("url") or "")
        eid, sc = str(e.get("id") or ""), str(e.get("source_corpus") or "")
        if RX_CORDIS_LIEN.search(u) or eid.startswith("eu_") or sc == "CORDIS":
            return "projet européen"               # (le lien propre de la fiche décide d'abord)
        if RX_SNF_LIEN.search(u) or eid.startswith("fns_") or sc == "FNS":
            return "subside FNS"
        fns = bool(RX_SNF_LIEN.search(src) or RX_SNF_LIEN.search(st_url))
        ue = bool(RX_CORDIS_LIEN.search(src) or RX_CORDIS_LIEN.search(st_url) or RX_GA.search(src))
        if fns != ue:
            return "subside FNS" if fns else "projet européen"
        if fns and ue:                             # (les deux cités : l'URL du statut vérifié tranche)
            return "subside FNS" if RX_SNF_LIEN.search(st_url) else "projet européen" if RX_CORDIS_LIEN.search(st_url) else None
        return None
    # V5 (DECISIONS_V5 §B5.5) : ORGANISATIONS PARTENAIRES reliées à ce qui les cite. Une structure « organisation
    # partenaire » (ou portée par le pôle « Partenaires externes ») est reliée (« En lien », via « partenaire ») à toute carte
    # non-personne qui la NOMME (nom, faculté, affiliation, description : noyau de son nom, ou sigle distinctif ≥ 3 capitales
    # tiré de son nom — jamais un sigle ambigu comme « SSP » ou « FSP », qui désignent aussi la Faculté SSP), et à toute
    # ressource recensée (projet, structure, formation) qu'ELLE nomme comme celle dont elle est partenaire (« partenaire du
    # projet Val d'Hérens 1950/2050 », « dispositif Confluence »). Avant : 13 organisations affichaient « En lien — » alors
    # qu'une carte les citait (REVERIF_V4, P11). Les personnes ne sont pas reliées ainsi (un emploi n'est pas un partenariat ;
    # le nombre de liens d'une personne fixe sa fiabilité).
    # sigles des organisations des listes et des noms exclus ou partenaires (instance.toml), et sigles d'usage général
    SIGLES_AMBIGUS = {n for n in _units.OWN + list(_units._REC.get("excluded_names") or [])
                      + list(_units._REC.get("partner_names") or []) if " " not in n and n.upper() == n} | {
                      "SNF", "SNSF", "FNS", "PPI", "STS", "SCP", "WWF"}
    NOYAUX_GENERIQUES = set(_vocab.terms("organisations", "generic_cores")) | {
                         nrm(n) for n in _units._REC.get("partner_names") or []}
    # mots de lieu en fin de nom d'organisation : defaults/organisations.toml, termes de contexte et partenaires de l'institution
    _lieux = sorted({nrm(x) for x in _vocab.terms("organisations", "place_qualifiers")
                     + list(_units._REC.get("context_terms") or []) + list(_units._REC.get("partner_names") or []) if nrm(x)},
                    key=len, reverse=True)
    RX_LIEU_FINAL = re.compile(r"\s+(?:(?:de|du|d|von)\s+)?(?:" + "|".join(map(re.escape, _lieux)) + r")$")
    def relier_organisations():
        orgas = [e for e in allents if e.get("type") == "structure" and (e.get("subtype") == SUB_ORGA or e.get("pole") == P_EXT)]
        ids_orga = {e["id"] for e in orgas}
        def ajouter(a, b):
            for x, y in ((a, b), (b, a)):
                L = x.setdefault("xlinks", [])
                if y["id"] != x["id"] and all(l["id"] != y["id"] for l in L) and len(L) < 40:
                    L.append({"id": y["id"], "via": "partenaire"})
        # (A) cartes qui NOMMENT l'organisation — V7 (re-vérification V6, P11) : aussi dans « Pourquoi recensé ? » et les autres
        # noms (csp-314 VIVRA : « partenariat Connaissance 3 » ; corp-pub-370/371 : « Bulletin SVSN »)
        # V8 (validation V7) : du « Pourquoi recensé ? », seules les phrases qui disent un PARTENARIAT (« partenariat
        # Connaissance 3 », « sur mandat de la Direction générale de la santé ») — pas « créée par l'institution d'origine, Hepia et
        # l'Association Truite-Léman », qui décrit une autre fondation (csp-331)
        RX_PHR_PART = re.compile(_vocab.alt("organisations", "partnership_phrases"), re.I)
        def _txt(x):
            ev = " ".join(ph for ph in re.split(r"(?<=[.;])\s+", str(x.get("evidence") or "")) if RX_PHR_PART.search(ph))
            return " ".join([str(x.get(f) or "") for f in ("name", "faculty", "affiliation", "description")] + [ev] +
                            [str(v) for v in (x.get("autres_noms") or [])])
        textes = [(x, nrm(_txt(x)), _txt(x)) for x in allents if x.get("type") != "personne"]
        motifs_orga = []
        for o in orgas:
            nom = o.get("name") or ""
            core = re.split(r"\s+[—–-]\s+|\s*\(", nom)[0].strip()
            noyaux = []
            nc = nrm(core)
            if len(nc) >= 6 and nc not in NOYAUX_GENERIQUES:
                noyaux.append(nc)
            nc2 = re.sub(r"^(?:" + _vocab.alt("organisations", "org_prefixes") + r")\s+(?:(?:"
                         + _vocab.alt("organisations", "org_prefix_links") + r")\s+)*", "", nc)
            if nc2 != nc and len(nc2) >= 8 and len(nc2.split()) >= 2 and nc2 not in NOYAUX_GENERIQUES:
                noyaux.append(nc2)
            # V6 (§B6.5) : nom SANS son qualificatif géographique final (« Office du médecin cantonal vaudois » → « office du
            # médecin cantonal », cité par csp-063 ; « Musée cantonal de zoologie de X » → « musée cantonal de zoologie »,
            # cité par csp-143 et csp-912986811 ; « Fondation Eben-Hézer X » → « fondation eben hezer », csp-186)
            for v in list(noyaux):
                v2 = v
                while True:
                    v3 = RX_LIEU_FINAL.sub("", v2)
                    if v3 == v2:
                        break
                    v2 = v3
                if v2 != v and len(v2) >= 12 and len(v2.split()) >= 2 and v2 not in NOYAUX_GENERIQUES and v2 not in noyaux:
                    noyaux.append(v2)
            # V7 : nom d'un seul mot distinctif (« Eawag », cité par csp-338) et autres parties du nom après « — » (« Direction
            # générale de la santé (DGS), État de Vaud », citée par corp-pub-339)
            if " " not in core and len(core) >= 5 and core[:1].isupper() and nc not in NOYAUX_GENERIQUES and nc not in noyaux \
                    and not any(set(h["poles"]) - {P_EXT} for h in find_poles(core)) and nc not in HEAD_STOP:
                noyaux.append(nc)
            for part in re.split(r"\s+[—–]\s+", nom)[1:]:
                pc = nrm(re.split(r"\s*[(,]", part)[0])
                if len(pc) >= 12 and len(pc.split()) >= 2 and pc not in NOYAUX_GENERIQUES and pc not in noyaux \
                        and not re.match(r"(?:partenaire|organisation partenaire|pole|programme|projet|operation)\b", pc):
                    noyaux.append(pc)
            sigles = re.findall(r"\(([A-ZÀ-Ý][A-Za-zÀ-ÿ0-9·\-]*[A-Z0-9])\)", nom)
            if re.fullmatch(r"[A-Z][A-Z0-9\-]{2,}", core):
                sigles.append(core)
            sigles = [g for g in dict.fromkeys(sigles) if sum(c.isupper() for c in g) >= 3 and g not in SIGLES_AMBIGUS
                      and not any(set(h["poles"]) - {P_EXT} for h in find_poles(g))]
            rx_n = [re.compile(r"(?<![a-z0-9])" + re.escape(v) + r"(?![a-z0-9])") for v in noyaux]
            rx_s = [re.compile(r"(?<![A-Za-z0-9])" + re.escape(g) + r"(?![A-Za-z0-9])") for g in sigles]
            motifs_orga.append((o, rx_n, rx_s))
        # V8 (validation V7, P11) : dans un texte, une mention contenue dans la mention PLUS LONGUE d'une autre organisation
        # ne compte pas — « Science et Cité » (noyau de la Fondation Science et Cité, csp-339) dans « Réseau romand Science et
        # Cité » (csp-147) reliait à tort csp-034 à la Fondation
        for x, tn, tb in textes:
            spans = []                                  # (début, fin, orga) sur le texte normalisé
            for o, rx_n, rx_s in motifs_orga:
                if x["id"] == o["id"]:
                    continue
                for r in rx_n:
                    spans += [(m.start(), m.end(), o) for m in r.finditer(tn)]
                if any(r.search(tb) for r in rx_s):
                    spans.append((-1, -1, o))           # sigle (texte brut) : pas de chevauchement mesuré
            for a0, a1, o in spans:
                if a0 >= 0 and any(b0 <= a0 and a1 <= b1 and (b1 - b0) > (a1 - a0) and o2 is not o for b0, b1, o2 in spans if b0 >= 0):
                    continue
                ajouter(o, x)
        # (B) ressources recensées que l'organisation NOMME (nom distinctif d'un projet, d'une structure, d'une formation)
        tetes = []
        for x in allents:
            if x["id"] in ids_orga or x.get("type") not in ("projet", "structure", "formation"):
                continue
            # (V6 §B6.5 : coupé aussi à la 1re phrase — « Le Syndic, la vache et le verre de blanc. 100 ans de Comptoir
            #  Suisse à X », cité par FONSART csp-342 sous son 1er membre)
            h = re.split(r"\s+[—–-]\s+|\s*\(|\s*:\s|\s*«|\.\s+(?=[0-9A-ZÀ-Ý])", x.get("name") or "")[0].strip()
            h = re.sub(r"^(?:Le|La|Les|L')\s*", "", h)
            hn = nrm(h)
            # (« Confluence », nom propre de la boutique des sciences, est admis ici en capitale — il est écarté des titres de
            #  médias, où « confluence » est un mot courant ; « Interface » reste ambigu : fonds, unité ou programme)
            if not hn or (hn in HEAD_STOP and hn != "confluence") or any(rx.match(hn) for _t, rx in FORMES_CORE_RX):
                continue
            # V7 (re-vérification V6, P11) : une tête GÉNÉRIQUE (« Projet FNS Agora », « Programme ») n'identifie aucune
            # ressource — « le projet FNS Agora Telling Death » (HETSL) reliait à tort HETSL à csp-002 « Projet FNS Agora
            # « Autism & Society » »
            if re.fullmatch(r"(?:" + _vocab.alt("organisations", "generic_card_heads") + r")(?: (?:"
                            + _vocab.alt("organisations", "generic_card_qualifiers") + r"))*", hn):
                continue
            if len(hn) >= 10 and len(hn.split()) >= 2:
                tetes.append((re.compile(r"(?<![a-z0-9])" + re.escape(hn) + r"(?![a-z0-9])"), False, x))
            elif " " not in h and len(h) >= 6 and re.search(r"[A-Z]", h[1:] + h[:1]) and re.fullmatch(r"[\wÀ-ÿ'’·-]+", h):
                tetes.append((re.compile(r"(?<![\wÀ-ÿ])" + re.escape(h) + r"(?![\wÀ-ÿ])"), True, x))   # « Confluence »
        # V8 (validation V7, P11) : une organisation dont le NOM cite un projet (« SVSN — Opération Fourmis ») est reliée
        # aux publications et médias dont le titre commence par ce projet (corp-pub-370 et 371, parus dans son Bulletin)
        for o in orgas:
            for part in re.split(r"\s+[—–]\s+", o.get("name") or "")[1:]:
                pn = nrm(re.split(r"\s*[(,]", part)[0])
                if len(pn) >= 10 and len(pn.split()) >= 2 and not re.match(r"(?:partenaire|programme|projet|pole)\b", pn):
                    for x in allents:
                        if x.get("type") in ("publication", "média") and nrm(x.get("name") or "").startswith(pn + " ") :
                            ajouter(o, x)
        for o in orgas:
            nom = o.get("name") or ""
            reste = " ".join([" ".join(re.split(r"\s+[—–-]\s+", nom)[1:])] +
                             [str(o.get(f) or "") for f in ("faculty", "affiliation", "description", "evidence")])
            rn = nrm(reste)
            for rx, brut, x in tetes:
                if rx.search(reste if brut else rn):
                    ajouter(o, x)

    # V9 (validation V8) : une fiche de projet, structure ou formation qui NOMME une autre fiche recensée — par sa tête
    # distinctive (« Toxicorama », cité par la fiche TOXIC csp-076) ou par le nom entre guillemets de son intitulé
    # (« Mon quartier, ma voix », Prilly) — lui est reliée (« En lien », via « cité »). Mêmes garde-fous que (B) : têtes
    # génériques exclues, un mot seul ≥ 6 lettres avec une capitale.
    def relier_citations():
        cibles = []
        for x in allents:
            if not (x.get("type") in ("projet", "structure", "formation") or x.get("type_orig") == "production") \
                    or (x.get("pole") == P_EXT and x.get("subtype") == SUB_ORGA):
                continue
            nom = x.get("name") or ""
            vus = set()
            for q in re.findall(r"«\s*([^»]{6,80}?)\s*»", nom):
                qn = nrm(q)
                if len(qn) >= 12 and len(qn.split()) >= 3 and qn not in vus:
                    vus.add(qn)
                    cibles.append((re.compile(r"(?<![a-z0-9])" + re.escape(qn) + r"(?![a-z0-9])"), False, x))
                elif " " not in q.strip() and len(q.strip()) >= 6 and q.strip()[:1].isupper() and qn not in vus:
                    vus.add(qn)                  # nom d'un seul mot entre guillemets (« Toxicorama »)
                    cibles.append((re.compile(r"(?<![\wÀ-ÿ])" + re.escape(q.strip()) + r"(?![\wÀ-ÿ])"), True, x))
            h = re.split(r"\s+[—–-]\s+|\s*\(|\s*:\s|\s*«|\s+/\s+", nom)[0].strip()
            h = re.sub(r"^(?:Le|La|Les|L')\s*", "", h)
            # (un mot-clé de thème — « COVID-19 » — n'est pas un nom propre de projet)
            if " " not in h and len(h) >= 6 and not any(terms_in(nrm(h), THEME_RX[k], nrm(h)) for k in DOMAIN_THEMES) and re.search(r"[A-Z]", h[1:] + h[:1]) and re.fullmatch(r"[\wÀ-ÿ'’·-]+", h) \
                    and nrm(h) not in HEAD_STOP and nrm(h) not in {"interact", "agora", "sinergia", "horizon"} \
                    and not any(rx.match(nrm(h)) for _t, rx in FORMES_CORE_RX):
                cibles.append((re.compile(r"(?<![\wÀ-ÿ])" + re.escape(h) + r"(?![\wÀ-ÿ])"), True, x))
        textes_c = [(y, " ".join(str(y.get(f) or "") for f in ("description", "evidence"))) for y in allents
                    if y.get("type") in ("projet", "structure", "formation")]
        for rx, brut, x in cibles:
            hits = [y for y, tb in textes_c if x["id"] != y["id"] and rx.search(tb if brut else nrm(tb))]
            if len(hits) > 3:                    # nom trop courant (« COVID-19 », un programme) : ne désigne pas une fiche
                continue
            for y in hits:
                if True:
                    for a_, b_ in ((y, x), (x, y)):
                        L = a_.setdefault("xlinks", [])
                        if all(l["id"] != b_["id"] for l in L) and len(L) < 40:
                            L.append({"id": b_["id"], "via": "cité"})

    # Variantes d'écriture d'un type connu (« Réseau », « reseau », « projets ») → type canonique ; un type
    # réellement inconnu reste tel quel mais déclenche une ALERTE (à ajouter à TYPE_MAP).
    TYPE_VARIANTES = {nrm(k): k for k in TYPE_MAP}
    for e in allents:
        t0 = e.get("type")
        if t0 not in TYPE_MAP:
            v = nrm(t0 if isinstance(t0, str) else "")
            e["type"] = TYPE_VARIANTES.get(v) or TYPE_VARIANTES.get(v[:-1] if v.endswith("s") else v) or t0
    inconnus = sorted({str(e.get("type")) for e in allents if e.get("type") not in TYPE_MAP})
    if inconnus:
        alerte(f"type(s) source inconnu(s), laissé(s) tel(s) quel(s) : {inconnus} (à ajouter à TYPE_MAP)")
    for e in allents:
        work = e.get("type")
        e["type_orig"] = e.get("type_orig") or work
        e["type"] = TYPE_MAP.get(work, work)
        t = e["type"]
        if t == "structure":
            sub = STRUCT_SUB.get(work)
            # V3 (DECISIONS_V3 §A3.9) : « partenaire externe » est réservé aux ORGANISATIONS (réseau, unité, domaine
            # « Partenaire externe », ou infrastructure qui est une organisation — le Musée cantonal de zoologie) ; un
            # dépôt de code, un portail de données ou une plateforme en ligne porté·e par une organisation externe reste
            # une « infrastructure / plateforme » (csp-239, csp-244, csp-250, notreHistoire.ch).
            outil = bool(RX_OUTIL.search(nrm(e.get("name")))) or \
                any(h in (as_str(e.get("url")) or "") for h in ("github.com", "gitlab", "zenodo.org"))
            if RX_EVENEMENT.search(nrm(e.get("name"))) or RX_EVENEMENT_DESC.match(nrm(e.get("description"))[:80]):
                sub = "événement / rencontre"      # V4 (§B7) : conférence, journée, (série de) rencontre(s)…
            elif nrm(e.get("domain")).startswith("partenaire externe") or \
                    (e["pole"] == P_EXT and (work in ("réseau", "unité") or (work == "infrastructure" and not outil))):
                sub = SUB_ORGA                     # V5 (§B5.6) : « organisation partenaire » (ex-« partenaire externe »)
            e["subtype"] = sub
            # V6 (DECISIONS_V6 §B6.6) : une structure dont le NOM donne sa période d'activité (« programmes … (2021-2025) et
            # « … » (2026-2030) », csp-238 Fondation Leenaards) la publie dans `periode` (1re année – dernière année citées) :
            # la fiche affichait « 2021 », l'année seule.
            ans = [(int(a), int(b)) for a, b in RX_RANGE.findall(str(e.get("name") or "")) if int(a) <= int(b)]
            if ans and not e.get("periode"):
                e["periode"] = f"{min(a for a, _b in ans)}–{max(b for _a, b in ans)}"
        elif t == "projet":
            e["subtype"] = sous_type_projet(e)     # V4 (§B7) : subside FNS / projet européen / aucun
        elif t == "publication":
            e["subtype"] = e.get("subtype") or publication_subtype(e)
        elif t == "formation":
            e["subtype"] = formation_subtype(e)
        elif t == "média":
            e["subtype"] = e.get("subtype")
        else:
            e["subtype"] = None
        # V4 (§B7/B10) : sous-type corrigé à la main — `types.subtype` puis `fiches.subtype` (le plus précis gagne).
        ovf = OV_FICHES.get(e["id"]) or {}
        for src_st, st in (("types", (OV_TYPES.get(e["id"]) or {}).get("subtype")), ("fiches", ovf.get("subtype"))):
            st = SOUS_TYPES_ALIAS.get(st, st) if isinstance(st, str) else st     # V5 : ancien libellé converti
            if isinstance(st, str) and st:
                if st in {v for v, _d in SOUS_TYPES.get(t, [])}:
                    e["subtype"] = st
                else:
                    alerte(f"surcharge {src_st}.{e['id']} : sous-type « {st} » non défini pour le type {t} → ignoré")
        # --- « Pourquoi recensé ? » jamais vide (et toujours une chaîne, même si la source donne une liste) ---
        ev = e.get("evidence")
        if isinstance(ev, list):
            ev = " ; ".join(str(x) for x in ev if x)
        ev = str(ev).strip() if ev is not None else ""
        e["evidence"] = sans_jargon(ev) if ev else EVIDENCE_DEFAUT
        # --- pourquoi CE niveau de fiabilité ---
        c = e.get("confidence")
        c = c if isinstance(c, (int, float)) and not isinstance(c, bool) else 0.0   # absente → « faible »
        # V4 (§B5/B10) : niveau fixé à la vérification d'une fiche (`fiches.confidence`) ; `fiches.verifie` lève le
        # statut « signal automatique » ; `fiches.fiabilite_motif` devient le « pourquoi ce niveau » affiché.
        conf_fixee = "confidence" in ovf
        if conf_fixee:
            c = float(ovf["confidence"])
        verifiee_main = ovf.get("verifie") is True
        auto = t not in ("personne",) and not e.get("src") and not verifiee_main and bool(
            str(e.get("source_run") or "").startswith(("fns_", "cordis_eu")) or
            re.search(r"matching glossaire|FNS open data|glossaire\s*×|× abstract", e.get("evidence") or "", re.I))
        if auto and not conf_fixee and c > CONF_AUTO_MAX:
            c = CONF_AUTO_MAX                     # signal automatique non vérifié : jamais au-dessus de « faible »
        e["confidence"] = c
        niv = tier(c)
        if t == "personne":
            n = e.get("_nlinks", 0)
            s = "s" if n > 1 else ""
            e["confidence_reason"] = (f"Fiabilité {niv} : reliée à {n} ressource{s} recensée{s} de la cartographie "
                                      "(5 et plus → haute, 2 à 4 → moyenne, 0 ou 1 → faible).")
            code_texte(e, "confidence_reason", ("person", {"level": niv, "n": n}))
        elif e.get("src") in ("corpus", "media"):
            tr = e.get("_tier")
            nondoc_ = str(e.get("evidence") or "").startswith(("Motif de sélection non documenté", "Classement automatique seulement"))
            if nondoc_ and not conf_fixee:
                # V9 (validation V8) : « haute » exige un motif documenté (MontanAqua, corp-pub-283). V10f (persona V10, P15) :
                # sans motif participatif documenté, la fiabilité est « faible » — le filtre Faible isole ainsi les cas à
                # confirmer (40 publications, surtout de décision médicale partagée), ce que demandait l'auteur
                c = min(c, 0.60)
                e["confidence"] = c
                niv = tier(c)
                # V10g (validation V10f) : « Classement automatique seulement » = concept OpenAlex, pas des mots-clés
                concept_ = str(e.get("evidence") or "").startswith("Classement automatique seulement")
                r = (("sélectionnée sur le seul classement automatique d'OpenAlex (concept), sans terme participatif dans son "
                      "titre ni ses mots-clés" if concept_
                      else "sélectionnée par la veille automatique sur ses seuls mots-clés, sans motif participatif documenté")
                     + " (sa place dans la cartographie reste à confirmer)")
                rc_ = "autoConcept" if concept_ else "autoKeywords"
            elif tr == "GARDER":
                r, rc_ = "retenue au tri de pertinence (la participation y est centrale)", "kept"
            elif tr == "LIMITE":
                r, rc_ = "jugée « limite » au tri de pertinence (lien réel mais partiel ou secondaire)", "borderline"
            else:
                r, rc_ = "pas encore jugée au tri de pertinence (niveau moyen par défaut)", "unjudged"
            # (V4 §B4 : quand le motif du tri est repris dans « Pourquoi recensé ? », il n'est pas répété ici)
            e["confidence_reason"] = f"Fiabilité {niv} : ressource {r}." + (
                " Motif du tri : voir « Pourquoi recensé ? »." if e.get("_tier_motif") and e.get("_ev_tier") else
                f" Motif du tri : {sans_jargon(str(e['_tier_motif']))}" if e.get("_tier_motif") else "")
            code_texte(e, "confidence_reason", (rc_, {"level": niv}),
                       *([("motifSee", {})] if e.get("_tier_motif") and e.get("_ev_tier") else
                         [("motif", {"motif": sans_jargon(str(e["_tier_motif"]))})] if e.get("_tier_motif") else []))
        else:
            if auto:
                e["confidence_reason"] = (f"Fiabilité {niv} ({c:.2f}) : signal automatique (termes du glossaire SCP dans le "
                                          "résumé du subside), sans vérification manuelle — plafonnée à « faible » tant "
                                          "que la fiche n'a pas été vérifiée à la main.")
                code_texte(e, "confidence_reason", ("autoSignal", {"level": niv, "num": round(c, 2)}))
            else:
                h = host_of(e.get("url"))
                e["confidence_reason"] = (f"Fiabilité {niv} ({c:.2f}) fixée à la vérification de la fiche : {TIER_TEXT[niv]}"
                                          + (f" (source : {h})." if h else "."))
                code_texte(e, "confidence_reason", ("verified." + niv, {"num": round(c, 2)}),
                           ("host", {"host": h}) if h else ("end", {}))
        fm = ovf.get("fiabilite_motif")
        if isinstance(fm, str) and fm.strip():       # V4 (§B5) : le « pourquoi » écrit à la vérification de la fiche
            fm = fm.strip()
            e["confidence_reason"] = f"Fiabilité {niv} ({c:.2f}) : {fm[0].upper() + fm[1:]}" + (
                "" if fm.endswith((".", "…", "!", "?")) else ".")
            code_texte(e, "confidence_reason")       # motif écrit par une personne : affiché tel quel
        elif conf_fixee:                             # niveau fixé à la main sans motif : le dire (pas la règle générique)
            h = host_of(e.get("url"))
            e["confidence_reason"] = (f"Fiabilité {niv} ({c:.2f}) fixée à la vérification de la fiche : {TIER_TEXT[niv]}"
                                      + (f" (source : {h})." if h else "."))
            code_texte(e, "confidence_reason", ("verified." + niv, {"num": round(c, 2)}),
                       ("host", {"host": h}) if h else ("end", {}))
        # --- statut des projets ---
        if t == "projet":
            v = STATUTS.get(e["id"])
            v = v if isinstance(v, dict) else None   # entrée mal formée : ALERTE déjà émise à la lecture
            vs = (v or {}).get("statut")
            if vs not in ("en cours", "terminé", "à venir"):
                vs = None                            # (statuts validés et normalisés à la lecture)
            if v:                                    # statut VÉRIFIÉ (même « non déterminé ») : prioritaire
                n_statut_verifie += 1
                per = v.get("periode") if isinstance(v.get("periode"), str) and v.get("periode") else None
                vsrc = v.get("source") if isinstance(v.get("source"), str) else None
                vle = v.get("verifie_le") or "?"
                src = (f"Statut vérifié le {vle} : {vsrc or 'vérification manuelle'}"
                       if vs else f"Vérifié le {vle}, statut non déterminable : {vsrc or '—'}")
                m = re.match(r"^\s*(?:\d{4}\s*[–-]\s*)?(\d{4})\s*$", per or "")   # « AAAA–AAAA » ou « AAAA » (pas « depuis AAAA »)
                debut, fin, verif = iso_date(v.get("debut")), iso_date(v.get("fin")), iso_date(v.get("verifie_le"))
                herite = ""
                if not debut and not fin:
                    for did, vd in dates_fusion.get(e["id"], []):
                        if vd.get("statut") == v.get("statut"):
                            debut, fin = iso_date(vd.get("debut")), iso_date(vd.get("fin"))
                            herite = f" (date vérifiée de la fiche fusionnée {did})"
                            break
                # Dates exactes vérifiées (facultatives) : le statut se recalcule à chaque build →
                # un projet « en cours » bascule seul en « terminé » le lendemain de sa fin, et un
                # projet « à venir » (null) passe « en cours » à sa date de début. V2 : un null vérifié ne
                # devient « en cours » que si le début était POSTÉRIEUR à la vérification (projet alors à
                # venir) — pas un projet suspendu ou d'activité indéterminée dont le début est ancien.
                # V3 : « à venir » est un statut à part entière (DECISIONS_V3 §A3.10), plus « non déterminé ».
                a_venir = vs in (None, "à venir") and debut is not None and (
                    vs == "à venir" or (verif is not None and debut > verif))
                if fin and fin < today and vs != "terminé":
                    vs = "terminé"
                    src += f" ; fin attestée le {fin.strftime('%d.%m.%Y')}{herite} → terminé"
                elif a_venir and debut <= today and (not fin or fin >= today):
                    vs = "en cours"                 # projet « à venir » à la vérification, commencé depuis
                    src = (f"Statut vérifié le {vle} (projet alors à venir) : {vsrc or '—'} ; début attesté le "
                           f"{debut.strftime('%d.%m.%Y')}{herite} → en cours")
                elif vs in (None, "à venir") and debut and debut > today:
                    vs = "à venir"
                    motif_src = re.sub(r"^\s*non d[ée]termin[ée]\s*(\([^)]*\))?\s*:\s*", "", vsrc or "", flags=re.I)
                    src = (f"À venir : début le {debut.strftime('%d.%m.%Y')} (source : {motif_src or '—'}) — "
                           f"vérifié le {vle}")
                elif vs == "en cours" and not fin and m and int(m.group(1)) < today.year:
                    vs = "terminé"                  # vérifié « en cours » mais la période est révolue depuis
                    src += f" ; période close avant {today.year} → terminé"
                e["statut"], e["periode"], e["statut_source"] = vs, per, src
                code_texte(e, "statut_source")      # statut vérifié : motif écrit à la vérification, affiché tel quel
            else:                                    # pas (encore) vérifié : règles textuelles
                st, per, src = statut_textuel(e, today)
                e["statut"], e["periode"], e["statut_source"] = st, per, "Règle automatique — " + src
                code_par_table(e, "statut_source", STATUT_SOURCE_CODES, src, avant=(("auto", {}),))
        # --- personnes : pas de date, nom de famille, provenance de l'affiliation ---
        if t == "personne":
            e.pop("year", None)
            e.pop("date", None)
            ovn = OV_NOMS.get(e["id"])
            k = pkey(e.get("name"))
            if ovn and isinstance(ovn.get("nom"), str) and ovn.get("nom"):
                first, fam = str(ovn.get("prenom") or ""), ovn["nom"]
            else:
                first, fam = split_name(raw_names.get(k) or e.get("_raw_name") or e.get("name"))
            e["sort_name"] = cle_tri_nom(fam, first)
            # provenance calculée avant l'attribution du pôle (_aff_src) ; unités IRIS en repli d'affiliation
            if not (e.get("affiliation") or e.get("faculty")) and roster_units.get(k):
                e["affiliation"] = " ; ".join(roster_units[k])
            e["affiliation_source"] = e.get("_aff_src") or "Non renseignée"

    # V6 (§B6.1) : périmètre d'une ressource portée par une organisation externe dont le seul partenaire est le hôpital universitaire, centre universitaire de santé
    # ou centre associé (csp-117 Swiss MS Registry, coordonné par l'une université partenaire, « hôpital universitaire participant » ; csp-302 Recovery College,
    # consortium porté par le GREA) → « hôpital universitaire+partenaire »… plutôt que « Partenaire externe », qui ferait disparaître le hôpital universitaire du
    # filtre Périmètre. Pas pour une personne, ni pour une fiche « organisation partenaire » (la fiche EST l'organisation
    # externe : Fondation Leenaards reste « Partenaire externe »). (L'institution d'origine partenaire sous « rattachement non identifié »,
    # csp-112, compte comme pôle de l'institution d'origine : « institution d'origine+partenaire », plus haut.)
    for e in allents:
        if e["pole"] == P_EXT and e["institution"] == "Partenaire externe" and e["type"] != "personne" \
                and e.get("subtype") != SUB_ORGA:
            inst_part = next((INST_POLE[q] for q in e["poles"][1:] if q in INST_POLE), None)
            if inst_part:
                e["institution"] = f"{inst_part}+partenaire"
    # V10i (audit de données V10g, réserve E3) : périmètre COHÉRENT avec les pôles partenaires — une fiche (hors personne) dont un
    # pôle partenaire est « Partenaires externes » (organisation nommée dans « Pourquoi ce pôle ») et dont le périmètre est simple
    # (institution d'origine, hôpital universitaire, centre universitaire de santé) est « …+partenaire », comme le dit la définition publiée (« menée avec au moins un partenaire hors X :
    # association, ville, haute école, hôpital… »). « université-hôpital » (1 fiche) n'a pas de variante définie : inchangé.
    for e in allents:
        if e["type"] != "personne" and P_EXT in e["poles"][1:] and e["institution"] in (INST, "Hôpital universitaire"):
            e["institution"] = e["institution"] + "+partenaire"
    # V10j (audit de la couverture des retours, P22) : même cohérence pour un pôle partenaire d'une AUTRE institution que le
    # porteur (hôpital, centre associé ou faculté de l'institution d'origine) — csp-305, « co-porté par l'institution d'origine et centre universitaire de santé », restait « institution d'origine ». Exception :
    # le couple FBM–hôpital (la FBM est la faculté de rattachement académique du hôpital universitaire et d'centre universitaire de santé : règle FBM des pôles, publiée).
    def _famille_pole(q):
        return INST if (q in POLES_UNIL or q == P_NI) else INST_POLE.get(q)
    for e in allents:
        if e["type"] == "personne" or e["institution"] not in (INST, "Hôpital universitaire"):
            continue
        for q in e["poles"][1:]:
            fam_ = _famille_pole(q)
            if fam_ is None or fam_ == e["institution"]:
                continue
            couple = {e["poles"][0], q}
            if P_FBM in couple and couple & {P_CHUV, P_UNISANTE}:
                continue                       # couple FBM–hôpital
            e["institution"] = e["institution"] + "+partenaire"
            break
    # V3 : corrections de champs (section « fiches ») ré-appliquées en fin de build — l'enrichissement des
    # personnes réécrit description et lien (csp-252) ; une valeur null retire le champ.
    for e in allents:
        appliquer_fiche(e, finale=True)
    # V5 (DECISIONS_V5 §B5.3, §B5.10) : textes AFFICHÉS — « Pourquoi recensé ? » sans jargon de tri ni code de passe,
    # ≤ 500 caractères en phrases entières, sans URL brute (1re URL → evidence_url) ; « Pourquoi ce niveau » sans jargon ;
    # ligne « Collecte » (champ `source`) sans code de passe (« (lance-2026-08-08) », « quotidien-auto », « (repêchage-…) »).
    RX_NOTE_WAYBACK = re.compile(r"^(.*?)\s*[—–-]\s*fiche récupérée depuis sa page archivée \(Wayback Machine\)[^;.]*"
                                 r"(?:;\s*récolte \d{4}-\d{2}-\d{2})?\.?\s*$")
    for e in allents:
        ev0 = str(e.get("evidence") or "")
        # V6 (DECISIONS_V6 §B6.4, ECARTS_V5 P21) : une simple note de collecte (« fiche récupérée depuis sa page archivée
        # (Wayback Machine) … ; récolte 2026-06-17 », csp-352 à 363) n'est pas un motif : la 1re phrase de la description
        # vérifiée (ce qu'est le projet) la remplace, et la page archivée est citée comme source.
        mw = RX_NOTE_WAYBACK.match(ev0)
        if mw and e.get("description"):
            d1 = (phrases(str(e["description"])) or [""])[0].strip().rstrip(".")
            if d1:
                d1 = d1[0].lower() + d1[1:] if re.match(r"[A-ZÀ-Ý][a-zà-ÿ]", d1) and not re.match(r"(?:" + re.escape(INST) + r")\b", d1) else d1
                ev0 = f"{mw.group(1).strip() or 'Projet'} : {d1} (fiche établie d'après la page archivée du projet, Wayback Machine)."
        # V10b (validation V10, P21) : la phrase qui dit POURQUOI garder la fiche passe en tête (sinon la borne de longueur
        # la coupait après les réserves : corp-pub-516) ; notes internes de relecture retirées (« ATTENTION DOUBLON »,
        # « Correction factuelle apportée à la fiche proposée »)
        if isinstance(ev0, str) and ev0:
            ev0 = re.sub(r"\s*ATTENTION DOUBLON\b.*?(?:\.(?=\s|$)|$)", "", ev0).strip()
            ps_ = phrases(ev0)
            ps_ = [x for x in ps_ if not re.match(r"\s*(?:ATTENTION DOUBLON|Correction factuelle apportée)", x)]
            pos_ = [x for x in ps_ if re.match(r"\s*(?:Ce qui l'empêche d'être écarté|Ce qui justifie|Reste frontalier parce que|"
                                              r"Contre le rejet pur)", x)]
            ev0 = " ".join(pos_ + [x for x in ps_ if x not in pos_]) if ps_ else ev0
        t, u = texte_affiche(ev0, EVIDENCE_MAX, jargon=True)
        # V6 (§B6.4) : « limite », verdict du tri, se dit « fiabilité moyenne » à l'écran — et la fiabilité AFFICHÉE prime
        # (csp-912986829, fiabilité faible, finissait par « d'où « limite » »)
        if t and "« limite »" in t:
            t = re.sub(r"d'où « limite »", f"d'où une fiabilité {tier(e.get('confidence'))}", t)
        e["evidence"] = t or EVIDENCE_DEFAUT
        code_par_table(e, "evidence", EVIDENCE_CODES, e["evidence"])
        if u:
            e["evidence_url"] = u if re.match(r"https?://", u) else "https://" + u.lstrip("/")   # (TL V5) schéma manquant (csp-081)
        if isinstance(e.get("confidence_reason"), str):
            e["confidence_reason"] = re.sub(r"\s{2,}", " ", sans_emphase(sans_jargon_tri(sans_codes(e["confidence_reason"])))).strip()
        if "source" in e:
            lab = libelle_collecte(e.get("source"))
            if lab:
                e["source"] = lab
            else:
                e.pop("source", None)
    relier_organisations()
    relier_citations()        # V9 : après la conversion des types et les surcharges de fiches
    inutilisees = sorted(set(OV_FICHES) - fiches_appliquees)
    if inutilisees:
        print(f"   (surcharges « fiches » sans carte publiée : {inutilisees[:10]})")
    excl_sans_effet = sorted(set(OV_EXCL) - {x["id"] for x in exclusions})   # V4 : id inconnu (coquille ?)
    if excl_sans_effet:
        print(f"   (surcharges « exclusions » sans carte correspondante : {excl_sans_effet[:10]})")
    # V3 (DECISIONS_V3 §A3.1) : DERNIER garde-fou — aucune carte sans identifiant, type ou nom texte ne part vers
    # publier.py (qui refuserait sinon TOUTE la mise à jour, chaque nuit) : écartée + ALERTE qui la nomme.
    def carte_valide(e):
        return all(isinstance(e.get(k), str) and re.search(r"\w", e[k]) for k in ("id", "type", "name"))
    invalides = [e for e in allents if not carte_valide(e)]
    for e in invalides:
        exclure(e, "sans_titre", "carte sans identifiant, type ou nom exploitable : non publiée",
                name=str(e.get("name") or e.get("id") or "?"), torig=e.get("type_orig"))
        alerte(f"carte {e.get('id')!r} (type {e.get('type')!r}) sans identifiant, type ou nom exploitable "
               f"(lien {e.get('url') or '—'}) → écartée des cartes (sans_titre)")
    if invalides:
        ids_inv = {id(e) for e in invalides}
        allents = [e for e in allents if id(e) not in ids_inv]
        ents = [e for e in ents if id(e) not in ids_inv]
        cards = [e for e in cards if id(e) not in ids_inv]

    def counts(key):
        c = {}
        for e in allents:
            v = e.get(key) or "—"
            c[v] = c.get(v, 0) + 1
        return dict(sorted(c.items(), key=lambda kv: -kv[1]))

    impl = {}
    for e in allents:
        for p in e.get("poles") or []:
            impl[p] = impl.get(p, 0) + 1
    st_counts = {"en cours": 0, "à venir": 0, "terminé": 0, "non déterminé": 0}
    for e in allents:
        if e["type"] == "projet":
            k = e.get("statut") if e.get("statut") in ("en cours", "à venir", "terminé") else "non déterminé"
            st_counts[k] += 1
    ty = counts("type")
    facets = {
        "type": {k: ty[k] for k in TYPE_ORDER if k in ty},
        "institution": counts("institution"),
        "pole": dict(sorted(impl.items(), key=lambda kv: (-kv[1], POLE_ORDER.get(kv[0], 99)))),   # IMPLICATION
        "pole_porteur": counts("pole"),
        # V2 : format V0 {libellé: n} (un front V0 resté en cache navigateur lit encore facets.theme) ;
        # les clés de thème sont dans facets.theme_cles.
        "theme": {THEME_LABEL[k]: sum(1 for e in allents if e.get("theme") == k) for k in THEME_LABEL},
        "theme_cles": {k: sum(1 for e in allents if e.get("theme") == k) for k in THEME_LABEL},
        "statut": st_counts,
    }

    # --- REDIRECTIONS (doublons) et RETRAITS (autres) des cartes retirées : un ancien lien #id= vers une
    #     fiche fusionnée ouvre la fiche gardée ; vers une fiche retirée, le front affiche le motif. ---
    final_ids = {e["id"] for e in allents}
    # V4 (DECISIONS_V4 §B9) : écartés du tri de pertinence ajoutés à la liste des retraits, avec leur motif (jamais
    # sous l'id d'une carte publiée : même adresse qu'un média gardé, par exemple).
    deja = {x["id"] for x in exclusions}
    for x, torig, mot in ecartes_tri:
        if x["id"] in final_ids or x["id"] in deja:
            continue
        deja.add(x["id"])
        # V6 (§B6, §D7.1, ECARTS_V5 P31) : un écarté du tri peut recevoir un motif propre (et un renvoi « voir la fiche … »)
        # par une surcharge `medias.<id>` ou `exclusions.<id>` — avant, ces sections n'étaient lues que pour les cartes
        # encore présentes, et 5 éléments de L'éprouvette gardaient « motif du tri non documenté ».
        ovx = OV_EXCL.get(x["id"]) or OV_MEDIAS.get(x["id"]) or {}
        mot_ov = sans_codes(str(ovx.get("motif") or "")).strip()
        cat_x = ovx.get("categorie") if isinstance(ovx.get("categorie"), str) and ovx.get("categorie") in EXCL_LIBELLES \
            else "ecartes_tri_pertinence"
        # V9 (validation V8) : une surcharge qui change la CATÉGORIE (doublon d'une fiche gardée…) donne son motif tel quel,
        # sans « écartée au tri de pertinence : », et le renvoi vers la fiche gardée (corp-pub-352 → corp-pub-448)
        # V10 (validation V9, P32) : un motif du tri qui dit « Hors périmètre » est rangé dans cette catégorie
        if not ovx and re.match(r"\s*Hors[ -]périmètre", str(mot or ""), re.I):
            exclure(x, "hors_perimetre", str(mot).strip(), torig=torig, cascade=False)
            continue
        if mot_ov and cat_x != "ecartes_tri_pertinence":
            exclure(x, cat_x, mot_ov, torig=torig, cascade=False, voir=ovx.get("voir"),
                    garder=ovx.get("garder") if isinstance(ovx.get("garder"), str) else None)
            continue
        exclure(x, cat_x,
                ("écartée au tri de pertinence : " + mot_ov) if mot_ov else
                ("écartée au tri de pertinence : " + str(mot).strip()) if mot and str(mot).strip() else
                "écartée au tri de pertinence (rien de participatif établi ; motif du tri non documenté)",
                torig=torig, cascade=False, voir=ovx.get("voir"))
    garde = {x["id"]: x["garder"] for x in exclusions if x.get("garder")}
    def resout(i):
        seen = set()
        while i in garde and i not in seen and i not in final_ids:
            seen.add(i)
            i = garde[i]
        return i
    def texte_motif(x):
        """Motif lisible d'un retrait : sans préfixe technique (« règle : », « surcharge : ») ni jargon d'équipe."""
        m = re.sub(r"^\s*(règle|surcharge)\s*:\s*", "", str(x.get("motif") or "")).strip()
        # (V5 : sans code d'équipe ni capitales d'emphase non plus)
        m = re.sub(r"\s{2,}", " ", sans_emphase(sans_codes(sans_jargon(m)))).strip() if m else ""
        m = m or EXCL_LIBELLES.get(x.get("categorie"), "retrait documenté")
        return m[0].upper() + m[1:]
    # V5 (DECISIONS_V5 §B5.11) : renvoi « voir la fiche <nom> » d'un retrait (média institutionnel qui documente une activité
    # d'un projet recensé : `medias.<id>.voir`, ou `exclusions.<id>.voir`) — vers la carte PUBLIÉE (doublon suivi).
    carte_de = {e["id"]: e for e in allents}
    def cible_voir(x):
        v = x.get("voir")
        if not v:
            return None
        t = resout(v)
        if t in final_ids:
            return t
        print(f"   (renvoi « voir » du retrait {x['id']} vers {v} : aucune carte publiée → renvoi ignoré)")
        return None
    def suffixe_voir(t):
        return f" — voir la fiche « {short(carte_de[t].get('name'), 90)} »"
    def motif_court(x):
        m = texte_motif(x)
        # (TL V5) le motif COMPLET, sources comprises, reste dans exclusions.json ; la notice n'affiche que la phrase :
        # parenthèses « (source(s) : … ) » et URL brutes retirées AVANT la coupe (sinon « (sources… » ou URL tronquée).
        m = re.sub(r"\s*\((?:sources?|voir)\s*:[^)]*\)?", "", m)
        # (V6 : parenthèse qui contient une URL plus loin — « (jeu … ; source : URL) » — retirée entière, comme partout ailleurs)
        m = sans_url(m)
        m = re.sub(r"\s*https?://\S+", "", m).strip(" ;,")
        if len(m) > 240:
            m = m[:240].rsplit(" ", 1)[0].rstrip(" ,;:·-") + "…"
        # V4 (§B9) : SANS point final — la notice du site ajoute sa ponctuation (« …recensée à part.. (identifiant
        # corp-pub-260) » sur 140 motifs sur 227).
        return re.sub(r"\s*\.+$", "", m)
    redirections, retraits, retraits_voir, retraits_codes = {}, {}, {}, {}
    for x in exclusions:
        i = x["id"]
        if i in final_ids or i in redirections or i in retraits:
            continue
        if x.get("garder"):
            t = resout(i)
            if t in final_ids:
                redirections[i] = t
                continue
            retraits[i] = f"Doublon de {x['garder']}, fiche elle-même retirée ensuite"
            if code_retrait(retraits[i]):
                retraits_codes[i] = code_retrait(retraits[i])
            continue
        retraits[i] = motif_court(x)
        if code_retrait(retraits[i]):
            retraits_codes[i] = code_retrait(retraits[i])
        tv = cible_voir(x)
        if tv:
            retraits[i] += suffixe_voir(tv)
            retraits_voir[i] = tv
    # V5 (DECISIONS_V5 §B5.4) : ALIAS de recherche — noms des cartes fusionnées dans chaque carte gardée (doublons, dont
    # « Captographies » et « Capt'Air / Captographies » → csp-057) et variantes connues des noms de personnes (section
    # « alias_personnes ») ; publiés dans `autres_noms`, indexés par la recherche du site.
    alias_de = {}
    for x in exclusions:
        if not x.get("garder") or x["id"] in final_ids:
            continue
        t = resout(x["id"])
        if t in final_ids and x.get("_nom"):
            alias_de.setdefault(t, []).append(x["_nom"])
    pers_par_cle = {pkey(e.get("name")): e["id"] for e in allents if e.get("type") == "personne"}
    for variante, v in sorted(ov_section("alias_personnes").items()):
        t = pers_par_cle.get(pkey(v.get("nom_canonique")))
        if t:
            alias_de.setdefault(t, []).append(flip_name(variante))
    for e in allents:
        noms, vus = [], {nrm(e.get("name")), pkey(e.get("name")) if e.get("type") == "personne" else None}
        for a_ in alias_de.get(e["id"], []):
            a_ = re.sub(r"\s+", " ", str(a_)).strip()
            k1, k2 = nrm(a_), (pkey(a_) if e.get("type") == "personne" else None)
            if a_ and k1 not in vus and (k2 is None or k2 not in vus):
                vus.update({k1, k2})
                noms.append(a_)
        if noms:
            e["autres_noms"] = noms[:12]

    # --- graphe : entités CURÉES seulement (les cartes pub/média sont exclues) ---
    nodes, links, seen = [], [], set()
    def node(nid, label, ntype, **kw):
        if nid in seen: return
        seen.add(nid); nodes.append({"id": nid, "label": label, "ntype": ntype, **kw})
    for k, lbl, _ in THEMES:
        node(f"theme:{k}", lbl, "theme")
    # personnes ayant LEUR carte (nœud entité) → les liens 'person' pointent vers elle,
    # pas vers un nœud « person: » parallèle (sinon doublon d'identité dans le graphe).
    person_ent = {pkey(e["name"]): f"ent:{e['id']}" for e in ents if e.get("type") == "personne"}
    for p in sorted(set(e["pole"] for e in ents)):   # trié → graphe déterministe d'un build à l'autre
        node(f"pole:{nrm(p)}", p, "pole")
    for e in ents:
        nid = f"ent:{e['id']}"
        node(nid, e["name"], "entity", etype=e["type"], pole=e["pole"], theme=e["theme"],
             url=e.get("url"), confidence=e.get("confidence"))
        links.append({"source": nid, "target": f"theme:{e['theme']}", "rel": "theme"})
        links.append({"source": nid, "target": f"pole:{nrm(e['pole'])}", "rel": "pole"})
        for p in (e.get("people") or []):
            kp = pkey(p)
            if e.get("type") == "personne" and kp == pkey(e.get("name")):
                continue                                  # pas de self-link
            tid = person_ent.get(kp)
            if tid:                                       # la personne a sa carte → pointer son nœud entité
                links.append({"source": nid, "target": tid, "rel": "person"})
            else:                                         # collaborateur sans carte → nœud person flottant
                pid = f"person:{nrm(p)[:40]}"
                node(pid, p, "person")
                links.append({"source": nid, "target": pid, "rel": "person"})

    # V10 (validation V9) : jargon de vérification web retiré des textes affichés (URL valide, 301, 404, 403, Wayback…) ;
    # renvoi à une fiche non publiée retiré.
    JARGON_WEB = [(r"URL d'origine \(([^)]*)\) redirige 301 vers \(page valide\)\.",
                   r"Le lien d'origine (\1) redirige vers la page actuelle."),
                  (r"\(accès direct 403 anti-?robots?\)", "(accès direct refusé aux robots)"),
                  (r"est introuvable \(erreur 404\)", "est introuvable"),
                  (r"\s*\((?:URL|page) valide\)", ""), (r"\bredirige 301\b", "redirige"),
                  (r"\s*\(erreur 404\)", " (page introuvable)"), (r"renvoie une erreur 404", "est introuvable"),
                  (r"ne répond plus \(404\)", "ne répond plus"),      # V10d (audit V10) : csp-025
                  (r"\s*\(L'ancienne URL de la carte est introuvable\.\)", ""),     # V10f : csp-289 (statut)
                  (r"L'URL fournie", "Le lien d'origine"), (r"(^|[.;!?]\s+)URL d'origine\b", r"\1Le lien d'origine"),
                  (r"\bURL d'origine\b", "le lien d'origine"),
                  (r"la page en ligne bloque les robots, 403", "la page en ligne n'est pas accessible aux robots"),
                  (r"\b403 anti-?robots?\b", "accès refusé aux robots"), (r"\s*\(HTTP \d{3}\)", ""), (r"\(Wayback Machine\)", "(archive du web)"),
                  (r"dernière capture Wayback", "dernière copie archivée"), (r"captures? Wayback", "copies archivées du web"),
                  (r"capture Wayback du", "copie archivée du"), (r"\bWayback\b", "archive du web"),
                  (r"Contre-vérifié sur le résumé", "Vérifié sur le résumé"), (r"Contre « retenue »\s*:", "Réserve :"),
                  (r"\s*;\s*à remonter en « retenue » après lecture", "")]
    JARGON_WEB = [(re.compile(a), b) for a, b in JARGON_WEB]
    ids_pub = {e["id"] for e in allents}
    nom_par_id = {e["id"]: str(e.get("name") or "") for e in allents}
    # V10b (validation V10, P21) : vocabulaire du TRI interne (« limite », « retenue ») traduit en niveaux de fiabilité dans
    # « Pourquoi recensé ? » (l'aide Fiabilité définit ces mots ; « Pourquoi ce niveau » les garde)
    JARGON_TRI_EV = [(r"→\s*«\s*limite\s*»,?\s*et non\s*«\s*retenue\s*»", "→ fiabilité moyenne plutôt que haute"),
                     (r"«\s*limite\s*»,?\s*(?:pas|jamais|et non)\s*«\s*retenue\s*»", "fiabilité moyenne plutôt que haute"),
                     (r"interdisent\s*«\s*retenue\s*»", "empêchent une fiabilité haute"),
                     (r"Contre un classement en\s*«\s*retenue\s*»", "Ce qui empêche une fiabilité haute"),
                     (r"Contre le rejet pur", "Ce qui justifie de la garder"),
                     (r"«\s*limite\s*»\s*confirmée,?\s*à ne pas remonter", "fiabilité moyenne confirmée"),
                     (r"Réserve dirimante", "Réserve principale"),
                     # V10d (audit V10) : corp-pub-491 et 492
                     (r"n'invalident pas la retenue", "ne remettent pas en cause son recensement"),
                     (r"\(jugement sur le titre\)", "(appréciation fondée sur le seul titre)"),
                     (r"Réserve retenue mais non rédhibitoire", "Réserve notée, mais non rédhibitoire"), (r"«\s*retenue\s*»", "« fiabilité haute »"),
                     (r"«\s*limite\s*»", "« fiabilité moyenne »"),
                     # V10f (persona V10) : formulations de tri restantes → une conclusion lisible, alignée ensuite sur
                     # le niveau affiché (RX_NIV_CITE)
                     (r"\s*:\s*«\s*fiabilité moyenne\s*»,\s*pas plus\.", ", d'où une fiabilité moyenne."),
                     (r"Contre\s*«\s*fiabilité haute\s*»\s*:", "Ce qui empêche une fiabilité haute :"),
                     (r"Cas frontière, pas\s*«\s*fiabilité haute\s*»", "Cas frontière, d'où une fiabilité moyenne"),
                     (r"\s*:\s*fiabilité moyenne confirmée", ", d'où une fiabilité moyenne"),
                     (r"^Réintégrée après une seconde lecture \(tri de [a-zéû]+ \d{4}\)\s*:\s*", ""),
                     # V10h (persona V10g) : voix de relecteur (« Confirmé », « Réserve assumée », « Relecture critique »)
                     (r"^Confirmé au titre (d[eu])", r"Retenue au titre \1"),
                     (r"^Confirmé, mais moins fort que", "Retenue, mais moins fortement que"),
                     (r"^Confirmé\s*:\s*(\w)", lambda m: m.group(1).upper()),
                     (r"Réserve assumée qui empêche", "Ce qui empêche"),
                     (r"Réserve assumée\s*:", "Réserve :"),
                     (r"Relecture critique\s*:", "Réserve :"),
                     (r"\(critère de la participation comme objet d'étude\. Enquête", "(critère de la participation comme objet d'étude). Enquête")]
    JARGON_TRI_EV = [(re.compile(a), b) for a, b in JARGON_TRI_EV]
    # V10b (arbitrage P21) : un niveau de fiabilité CITÉ dans « Pourquoi recensé ? » (« d'où la fiabilité moyenne », « → fiabilité
    # moyenne plutôt que haute ») est toujours celui qui est AFFICHÉ (csp-912986808 et 812 disaient « moyenne », fiche « faible »)
    # V10d (audit V10, P20) : « terme « participatory / participatif » associé à un processus de recherche » est la formule de
    # DÉTECTION de la veille, pas un domaine : retirée de la rubrique Domaine (55 publications) ; seule, elle devient
    # « démarche participative de recherche ». Balayage final : le thème, déjà calculé, n'en dépend plus.
    for e in allents:
        # V10f (critique V10) : un Domaine qui ne fait que répéter le titre (med-cf8724dba0 : titre + « Le Temps ») n'en est pas un
        if isinstance(e.get("domain"), str) and len(nrm(e.get("name") or "")) > 20 and nrm(e["domain"]).startswith(nrm(e.get("name") or "")):
            e["domain"] = ""
        dm_ = e.get("domain")
        if isinstance(dm_, str) and FORMULE_LISIBLE in dm_:
            reste_ = [x.strip() for x in dm_.split(",") if x.strip() and FORMULE_LISIBLE not in x]
            e["domain"] = ", ".join(reste_) if reste_ else "démarche participative de recherche"
    RX_NIV_CITE = re.compile(r"(d'où (?:la |une )?|→\s*)(?:fiabilité|confiance) (?:haute|moyenne|faible)(?: plutôt que haute)?", re.I)
    for e in allents:
        if isinstance(e.get("evidence"), str):
            for rx, r_ in JARGON_TRI_EV:
                e["evidence"] = rx.sub(r_, e["evidence"])
            if isinstance(e.get("confidence"), (int, float)):
                niv_ = tier(e["confidence"])
                e["evidence"] = RX_NIV_CITE.sub(
                    lambda m: ("d'où une " if m.group(1).lower() == "d'où " else m.group(1)) + "fiabilité " + niv_, e["evidence"])
        for f in ("evidence", "statut_source", "confidence_reason", "description", "pole_basis", "theme_source"):
            v = e.get(f)
            if isinstance(v, str) and v:
                for rx, r_ in JARGON_WEB:
                    v = rx.sub(r_, v)
                # V10g (validation V10f) : note de tri aussi dans « Pourquoi ce niveau » (corp-pub-175, 397)
                v = re.sub(r"Réintégrée après une seconde lecture \(tri de [a-zéû]+ \d{4}\)\s*:\s*", "", v)
                # V10h (persona V10g) : verdict de tri daté (« Rétrogradée de « retenue » à « limite » le 24.09.2026 : ») = note de relecteur
                v = re.sub(r"(?:Rétrogradée de «\s*retenue\s*» à «\s*limite\s*»|Classée «\s*limite\s*»|Reclassée[^:]{0,60}?)\s+le\s+\d{2}\.\d{2}\.\d{4}\s*:\s*", "", v)
                # V10h : identifiant nu d'un subside FNS dans « Pourquoi ce niveau » → son nom (csp-912986810)
                if f == "confidence_reason":
                    v = re.sub(r"\bfns_[0-9a-f]{12}\b",
                               lambda m: f"« {short(nom_par_id[m.group(0)], 140)} »" if m.group(0) in nom_par_id and m.group(0) != e["id"]
                               else m.group(0), v)
                v = re.sub(r"\s*\(fiche (csp-\d+|[a-z]+_[\w-]+)\)", lambda m: "" if m.group(1) not in ids_pub else m.group(0), v)
                if f == "evidence":
                    # V10d (audit V10) : identifiant nu d'une autre fiche (« Distinct de csp-070 ») → son nom
                    v = re.sub(r"(?<![\w/#=(-])(csp-\d{3,}|corp-pub-\d+)(?![\w-])",
                               lambda m: f"« {short(nom_par_id[m.group(1)], 60)} »" if m.group(1) in nom_par_id and m.group(1) != e["id"]
                               else m.group(0), v)
                e[f] = v

    # Champs internes (préfixe « _ ») : jamais publiés.
    for e in allents:
        for k in [k for k in e if k.startswith("_")]:
            del e[k]

    excl_counts = {}
    for x in exclusions:
        excl_counts[x["categorie"]] = excl_counts.get(x["categorie"], 0) + 1
    # (écartés du tri : compteur = nombre d'items ECARTER des sources, comme avant ; toujours en dernier)
    cats_liste = sorted((set(excl_counts) | {"medias_institutionnels", "formations_hors_scp"}) - {"ecartes_tri_pertinence"})
    theme_meta = []
    for k, lbl, terms in THEMES:
        tt = (FORMES_CORE + FORMES_METHODE) if k == "formes" else terms
        # V4 (§B6) : termes comptés seulement dans le titre / nom (ou le domaine vérifié), et surcharges du lexique
        tso = [t for t in tt if nrm(t) in TITLE_ONLY]
        theme_meta.append({"key": k, "label": lbl, "description": THEME_DESC[k], "terms": tt,
                           **({"terms_coeur": FORMES_CORE, "terms_methode": FORMES_METHODE} if k == "formes" else {}),
                           **({"terms_titre_seulement": tso} if tso else {}),
                           **({"lexique_surcharges": LEXIQUE_APPLIQUE[k]} if LEXIQUE_APPLIQUE.get(k) else {})})
    # V4 (§B7) : meta.types[].subtypes = [{valeur, description}] — les sous-types définis que porte au moins une carte.
    st_utilises = {}
    for e in allents:
        if e.get("subtype"):
            st_utilises.setdefault(e["type"], set()).add(e["subtype"])
    types_meta = [dict(t, subtypes=[{"valeur": v, "description": d} for v, d in SOUS_TYPES.get(t["key"], [])
                                    if v in st_utilises.get(t["key"], set())]) for t in META_TYPES]
    # V5 (DECISIONS_V5 §B5.6) : répartition des anciennes « initiatives » CALCULÉE sur les données (la V4 affirmait à tort
    # « réparties entre dispositifs et événements / rencontres » : aucune n'est devenue dispositif).
    ini = [e for e in allents if e.get("type_orig") == "initiative"]
    if ini:
        plur = {t["key"]: t["plural"] for t in META_TYPES}
        par_type = {}
        for e in ini:
            c = par_type.setdefault(e["type"], {})
            k_ = e.get("subtype") or "sans sous-type"
            c[k_] = c.get(k_, 0) + 1
        morceaux = []
        for t in TYPE_ORDER:
            if t in par_type:
                c = par_type[t]
                det = ", ".join((f"{n_} sans sous-type" if k_ == "sans sous-type" else f"{n_} « {k_} »")
                                for k_, n_ in sorted(c.items(), key=lambda kv: (-kv[1], kv[0] == "sans sous-type", kv[0])))
                morceaux.append(f"{plur[t]} ({sum(c.values())} : {det})")
        phrase_ini = ((f" Les {len(ini)} anciennes « initiatives » sont aujourd'hui réparties ainsi : " if len(ini) > 1 else
                       " L'ancienne « initiative » est aujourd'hui classée ainsi : ") + " ; ".join(morceaux) + ".")
        for t in types_meta:
            if t["key"] == "structure":
                t["description"] = t["description"] + phrase_ini
    # V5 (DECISIONS_V5 §B5.7) : « Ce qui a changé » depuis la version en ligne avant les retours (17.09.2026).
    changements = liste_changements(allents, facets, len([x for x in exclusions if x["id"] not in final_ids]))
    # V5 (DECISIONS_V5 §B5.8) : texte « Médiation et SCMS » (section « textes » des surcharges, fourni par D6).
    ovtx = (OV.get("textes") or {}).get("mediation") if isinstance(OV.get("textes"), dict) else None
    mediation = None
    if isinstance(ovtx, dict) and isinstance(ovtx.get("texte"), str) and ovtx["texte"].strip():
        tx = re.sub(r"\s+", " ", ovtx["texte"]).strip()
        if len(tx) > TEXTE_LONGUEUR_CONSEILLEE:
            print(f"   (textes.mediation : {len(tx)} caractères, plus que les {TEXTE_LONGUEUR_CONSEILLEE} conseillés)")
        mediation = {"texte": tx, "sources": list(dict.fromkeys(urls_de(ovtx.get("motif"))))}
        # V6 (§B6, §D7.1, ECARTS_V5 P31) : INVENTAIRE des activités examinées (nom, décision, raison, lien), publié tel quel
        # (textes sans code d'équipe) ; un renvoi `voir` vers une carte publiée (doublon suivi) reçoit son titre `voir_titre`.
        inv = []
        for it in ovtx.get("inventaire") or []:
            ligne = {k_: re.sub(r"\s{2,}", " ", sans_emphase(sans_codes(str(it[k_])))).strip() for k_ in ("nom", "decision", "raison")}
            ligne["url"] = it.get("url") or None
            v_ = (it.get("voir") or "").strip()
            if v_:
                t_ = resout(v_)
                if t_ in final_ids:
                    ligne["voir"], ligne["voir_titre"] = t_, carte_de[t_].get("name")
                else:
                    print(f"   (inventaire médiation : renvoi « voir » {v_} sans carte publiée → ignoré)")
            inv.append(ligne)
        if inv:
            mediation["inventaire"] = inv
            mediation["n_inventaire"] = len(inv)
    else:
        print("   (textes.mediation absent : meta.mediation non publié)")
    hors_def = sorted({f"{t} · {s}" for t, ss in st_utilises.items() for s in ss
                       if s not in {v for v, _d in SOUS_TYPES.get(t, [])}})
    if hors_def:
        alerte(f"sous-type(s) sans définition publiée : {hors_def} (à ajouter à SOUS_TYPES)")
    # V10f (persona V10) : « MAJ » = dernière nouveauté des sources OU date de la dernière version des corrections
    # (`_meta.date_version` de l'annexe des surcharges), la plus récente des deux — les corrections du 29.09 n'apparaissaient pas
    meta_src_ = dict(data.get("meta") if isinstance(data.get("meta"), dict) else {})
    dv_ = str(((OV.get("_meta") or {}) if isinstance(OV.get("_meta"), dict) else {}).get("date_version") or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dv_) and dv_ > str(meta_src_.get("date") or ""):
        meta_src_["date"] = dv_
    out = {
        "meta": {**meta_src_,
                 "instance": meta_instance(),
                 "n_entites": len(allents), "n_curated": len(ents),
                 "n_corpus": len(corpus_src), "n_media": len(media_src),
                 "themes": theme_meta, "themes_regle": THEME_REGLE,
                 # V6 (§B6.3) : la même règle par étapes ; `resume` = 1re phrase de `texte` (le résumé de l'aide en est tiré)
                 "themes_regle_etapes": [{"cle": c, "titre": ti, "resume": (phrases(tx) or [tx])[0], "texte": tx}
                                         for c, ti, tx in THEME_REGLE_ETAPES],
                 "poles": META_POLES, "poles_regle": POLE_REGLE, "poles_regle_fbm": POLE_REGLE_FBM,
                 "changements": changements,
                 **({"mediation": mediation} if mediation else {}),
                 "types": types_meta, "fiabilite": META_FIABILITE,
                 "exclusions": {"medias_institutionnels": excl_counts.get("medias_institutionnels", 0),
                                "formations_hors_scp": excl_counts.get("formations_hors_scp", 0),
                                **{k: excl_counts[k] for k in cats_liste
                                   if k in excl_counts and k not in ("medias_institutionnels", "formations_hors_scp")},
                                "ecartes_tri_pertinence": sum(1 for x in exclusions if x.get("categorie") == "ecartes_tri_pertinence"
                                                              and x["id"] not in final_ids)},
                 "exclusions_libelles": {k: EXCL_LIBELLES.get(k, k.replace("_", " ").capitalize())
                                         for k in [*cats_liste, "ecartes_tri_pertinence"]},
                 "exclusions_groupes": {"retires_par_cette_version": [k for k in cats_liste if k not in EXCL_AVANT],
                                        "ecartes_auparavant_par_le_tri": list(EXCL_AVANT)},
                 "redirections": dict(sorted(redirections.items())),
                 "retraits": dict(sorted(retraits.items())),
                 "retraits_voir": dict(sorted(retraits_voir.items())),
                 "retraits_codes": dict(sorted(retraits_codes.items())),
                 "perimetres": [{"valeur": v, "description": d} for v, d in PERIMETRES
                                if any(e.get("institution") == v for e in allents)],
                 "reclassements": reclass,
                 "exclusions_groupes_libelles": {
                     "retires_par_cette_version": "Retirés des cartes par cette version (mais conservés dans les sources)",
                     "ecartes_auparavant_par_le_tri": "Écartés par le tri de pertinence ou faute de ressource liée "
                                                      "(fiches pour la plupart jamais publiées)"},
                 "date_statut": today.isoformat(),
                 "statuts": META_STATUTS,
                 "n_statuts_verifies": n_statut_verifie,
                 "n_poles_publications": len(POLES_PUB_UTILISES)},
        "entities": allents,
        "corpus": corpus_src,
        "media": media_src,
        "facets": facets,
    }
    # `graph` (≈288 Ko) et `lexicon` (≈18 Ko) ne sont PAS sérialisés dans le fichier servi :
    # app.js n'en lit aucun (vérifié le 2026-08-07 — il ne consomme que meta/entities/corpus/
    # media/facets ; « En lien » vient des `xlinks` de chaque fiche). C'était 306 Ko, soit 20 %
    # du poids de la page, téléchargés à chaque visite pour rien. Le graphe reste CALCULÉ et
    # écrit à part, non publié, pour une éventuelle vue réseau ; le lexique a déjà son fichier
    # propre (defaults/lexicon.json). Même logique pour la liste détaillée des exclusions (audit).
    (WEB / "data" / "graph.json").write_text(
        json.dumps({"nodes": nodes, "links": links}, ensure_ascii=False, indent=1), "utf-8")
    # V4 (DECISIONS_V4 §B9) : liste LISIBLE des retraits, publiée par publier.py dans ~/scp/data/exclusions.json (lue par
    # l'aide « Ressources retirées ») : une ligne par fiche retirée — id, titre, type d'affichage, catégorie libellée,
    # motif complet en français, fiche gardée (doublon) et, si elle existe, la source d'origine.
    type_lbl = {t["key"]: t["label"] for t in META_TYPES}
    ordre_cat = {k: i for i, k in enumerate(list(out["meta"]["exclusions"]))}
    groupe_de = {k: g for g, ks in out["meta"]["exclusions_groupes"].items() for k in ks}
    liste = []
    for x in exclusions:
        if x["id"] in final_ids:              # (jamais « retirée » une carte publiée sous le même identifiant)
            continue
        t_aff = TYPE_MAP.get(x.get("type_orig") or "", x.get("type_orig") or "")
        mot = str(x.get("motif") or "")
        origine = ("tri de pertinence" if x["categorie"] == "ecartes_tri_pertinence" else
                   "décision manuelle (surcharge motivée)" if (x["id"] in OV_EXCL or mot.startswith("surcharge")) else
                   "règle automatique")
        m = texte_motif(x)
        tv = retraits_voir.get(x["id"])
        if tv:                                # V5 (§B5.11) : renvoi vers la fiche du projet documenté
            m = re.sub(r"\s*\.+$", "", m) + suffixe_voir(tv)
        ligne = {"id": x["id"], "titre": x.get("titre") or x["id"], "type": t_aff or None,
                 "type_libelle": type_lbl.get(t_aff, t_aff or "—"), "type_orig": x.get("type_orig"),
                 "categorie": x["categorie"], "categorie_libelle": EXCL_LIBELLES.get(x["categorie"], x["categorie"]),
                 "groupe": groupe_de.get(x["categorie"], "retires_par_cette_version"),
                 "motif": m if m.endswith((".", "…", ")", "!", "?")) else m + ".", "origine": origine}
        if code_retrait(motif_court(x)) and not x.get("garder"):
            ligne["motif_code"] = code_retrait(motif_court(x))
        if x.get("garder"):
            ligne["garder"] = x["garder"]
            if x["id"] in redirections:
                ligne["redirige_vers"] = redirections[x["id"]]
        if x.get("url"):
            ligne["url"] = x["url"]
        if tv:
            ligne["voir"], ligne["voir_titre"] = tv, carte_de[tv].get("name")
        liste.append(ligne)
    liste.sort(key=lambda l: (ordre_cat.get(l["categorie"], 99), l["id"]))
    (WEB / "data" / "exclusions.json").write_text(
        json.dumps({"date": today.isoformat(),
                    "description": ("Fiches retirées de la cartographie des sciences citoyennes et participatives de "
                                    f"l'{INST} (elles restent dans les sources) : une ligne par fiche, avec la catégorie "
                                    "et le motif du retrait ; un doublon renvoie à la fiche gardée."),
                    "n": len(liste), "compteurs": out["meta"]["exclusions"],
                    "libelles": out["meta"]["exclusions_libelles"], "groupes": out["meta"]["exclusions_groupes"],
                    "groupes_libelles": out["meta"]["exclusions_groupes_libelles"],
                    "reclassements": reclass, "exclusions": liste}, ensure_ascii=False, indent=1), "utf-8")
    (WEB / "data" / "cartographie.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    print(f"→ web/data/cartographie.json : {len(allents)} cartes "
          f"({len(ents)} curées + {len(cards)} pub/média), {len(corpus)} pubs, "
          f"{len(media)} médias, {len(nodes)} nœuds / {len(links)} liens")
    print("  Types:", facets["type"])
    print("  Thèmes:", facets["theme"])
    print("  Pôles (porteur):", facets["pole_porteur"])
    print("  Exclusions:", out["meta"]["exclusions"], "| Reclassements:", reclass)
    print("  Statuts projets:", st_counts, f"(dont {n_statut_verifie} vérifiés)")
    print(f"  Pôles de publications (affiliation déclarée, annexe) : {len(POLES_PUB_UTILISES)} appliqué(s) sur "
          f"{len(POLES_PUB)} entrée(s)")

if __name__ == "__main__":
    try:
        main()
    except AnnexeInvalide as exc:
        # Annexe présente mais illisible / invalide, ou source requise absente / illisible / vide : RIEN n'a été
        # écrit (web/data inchangé) ; code 1 → run_daily_vm.sh alerte et ne publie pas (page en ligne conservée).
        print(f"[build] ARRÊT : {exc} — aucune sortie écrite", file=sys.stderr)
        sys.exit(1)
