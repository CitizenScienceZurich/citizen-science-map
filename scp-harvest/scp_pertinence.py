#!/usr/bin/env python3
"""Critère de pertinence SCP — version 2 (audit 2026-08-08).

POURQUOI une v2
---------------
Le critère v1 (`harvest_allsources_cs.scp_evidence`) décidait ainsi :
    ≥1 terme « strong »  → retenu
    ≥2 termes « medium » → retenu
    source « garantie »  → retenu SANS AUCUNE vérification locale
avec `strong` et `medium` recopiés tels quels du GLOSSAIRE (491 + 559 termes).
Mesuré sur la moisson du 2026-08-08 (3384 items bruts) :

  * **372 des 491 termes « strong » ne matchent jamais rien** : ce sont des titres de
    sections du glossaire (« Asymétrie entre chercheurs et citoyens », « "Community
    board" aux US (notamment NYC) ») — du poids mort qui donne l'illusion d'un
    lexique riche ;
  * la décision repose en fait sur une poignée de termes, dont plusieurs **ne
    discriminent rien** : `shared decision-making` porte à lui seul 75 items (décision
    médicale partagée = soin, pas recherche participative), `collaborative research` 23
    (« multicentre research collaboration »), `co-design` 22, `action research` 18,
    `living lab` 26, `community health` 12, `political participation` 13 (European
    Social Survey), `collective memory` / `mémoire collective` 12 (colloques
    d'histoire), `Communautés locales` 4 (gouvernance de la biodiversité) ;
  * le tier `medium2` accepte **deux termes THÉMATIQUES** : le glossaire verse dans
    « medium » les domaines (« Aging », « sustainability », « handicap », « migrants »,
    « health inequalities », « Trust », « Alpes vaudoises »…). Deux mots d'un même
    article d'épidémiologie suffisaient donc à le déclarer participatif ;
  * `QUERY_GUARANTEED` accepte en aveugle tout item d'une source « garantie » — c'est
    ce qui a laissé passer 188 subsides FNS/CORDIS dont le terme fort venait de
    l'indexation disciplinaire (écartés à la main le 2026-08-07, motif documenté) ;
  * le matching porte sur le texte passé à `build_item`, qui inclut selon la lane les
    **affiliations** (« Department of Community Health » = terme fort !) et, pour la
    lane `sites`, le **slug d'URL** (« …/co/recherche/… » a matché `co-recherche` sur
    15 pages sans rapport). La lane `openaire`, elle, **réinjecte la phrase requêtée
    comme mot-clé matché** (`it["keywords"] = [kw]`) : 197 de ses 214 items étaient
    « strong » par construction ;
  * enfin `exclusion_terms` (45) et `institution_terms` (86) existent dans le lexique
    mais **ne sont utilisés nulle part** dans la décision.

CE QUE FAIT LA v2
-----------------
Elle juge sur le **titre + le vrai résumé**, jamais sur les affiliations, les slugs
d'URL ni la requête, et sépare trois rôles que le glossaire confondait :

  `CORE`     — phrases auto-suffisantes : leur présence établit à elle seule soit la
               coproduction par des citoyen·nes/patient·es, soit le dispositif
               participatif comme objet d'étude.
  `CONTEXT`  — vocabulaire participatif AMBIGU (co-design, living lab, recherche-action,
               santé communautaire, participation politique…) : ne décide jamais seul ;
               il faut deux termes distincts, ou un terme + un ACTEUR + un PROCESSUS.
  `EXCLUDE`  — motifs qui *expliquent* le terme participatif autrement (recrutement de
               participant·es, essai randomisé, taux/biais de participation, co-design
               produit commercial, collaboration inter-labos, vulgarisation seule…).

Les termes THÉMATIQUES du glossaire (domaines : santé, biodiversité, handicap…) ne
comptent plus comme preuve — ils servent au classement par thème, pas à la décision.

Verdicts : `fort` (intégrable) · `limite` (file de jugement) · `sans_resume`
(à enrichir puis rejuger — n'est plus accepté en aveugle) · `ecarte`.

Utilisation :
    from scp_pertinence import juger
    v = juger(title, abstract, lane="openaire", institutions=["org-id"])
    v.verdict, v.score, v.core, v.context, v.exclusions
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from instance import runtime as rt

# --------------------------------------------------------------------------- #
# Normalisation
# --------------------------------------------------------------------------- #

_NONALNUM = re.compile(r"[^a-z0-9]+")
_WS = re.compile(r"\s+")
# Ponctuation de FIN DE PROPOSITION. Sans elle, la normalisation colle les mots de
# part et d'autre d'une virgule et fabrique des phrases qui n'existent pas :
# « isolates in the community, laboratory-confirmed » devenait « community
# laboratory » (terme cœur), et « Médication des patients » + « laboratoire »
# d'une phrase voisine devenait « laboratoire des patients ». Trois faux positifs
# sur 76 venaient de là. Les traits d'union et les apostrophes NE sont PAS des
# frontières : « co-design » et « citizens' jury » doivent continuer de matcher.
_COUPURE = re.compile(r"[.,;:!?()\[\]{}«»\"/\\|\n\r\t]+")
_BRK = " brkbrk "


def norm(s: str | None) -> str:
    """Minuscule, sans accents, ponctuation → espace. « co-design » → « co design ».
    Les fins de proposition deviennent une borne infranchissable pour une phrase."""
    if not s:
        return ""
    # NFKD (et non NFD) : les lettres « stylées » des réseaux sociaux (𝗖𝗶𝘁𝗶𝘇𝗲𝗻 𝗦𝗰𝗶𝗲𝗻𝗰𝗲), ligatures et pleine chasse
    # redeviennent des lettres ordinaires ; les accents sont retirés comme avant.
    s = "".join(c for c in unicodedata.normalize("NFKD", s)
                if unicodedata.category(c) != "Mn").lower()
    s = _COUPURE.sub(_BRK, s)
    return _WS.sub(" ", _NONALNUM.sub(" ", s)).strip()


class Phrases:
    """Matcher de phrases : une seule regex alternée, frontières de mots, pluriel
    optionnel. Retourne les libellés canoniques trouvés (uniques)."""

    def __init__(self, phrases: list[str]):
        self.canon: dict[str, str] = {}
        for p in phrases:
            n = norm(p)
            if n and n not in self.canon:
                self.canon[n] = p
        keys = sorted(self.canon, key=len, reverse=True)
        self.re = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(k) for k in keys)
                             + r")s?(?![a-z0-9])") if keys else None

    def hits(self, blob: str) -> list[str]:
        if not self.re or not blob:
            return []
        out, seen = [], set()
        for m in self.re.finditer(blob):
            lbl = self.canon[m.group(1)]
            if lbl not in seen:
                seen.add(lbl)
                out.append(lbl)
        return out


# --------------------------------------------------------------------------- #
# Vocabulaire : defaults/keywords.tsv, plus les termes de l'institution (keywords.xlsx de son dossier). Les trois
# langues servent au jugement ; seules celles de l'institution servent aux requêtes (instance/runtime.py).
#   core     phrases auto-suffisantes ; core-soft : étiquettes génériques, à corroborer (voir `juger`)
#   context  vocabulaire ambigu : ne décide jamais seul ; actor, process : corroborent
# --------------------------------------------------------------------------- #

PARTICIP_LBL = "construction « participator*/participatif » + processus de recherche"
CORE_SOFT = set(rt.INST.vocabulary("core-soft")) | {PARTICIP_LBL}
CORE_TERMS = rt.INST.vocabulary("core", "core-soft")
CONTEXT_TERMS = rt.INST.vocabulary("context")
ACTOR_TERMS = rt.INST.vocabulary("actor")
PROCESS_TERMS = rt.INST.vocabulary("process")

# --------------------------------------------------------------------------- #
# EXCLUSIONS — ce qui EXPLIQUE le terme participatif autrement
# --------------------------------------------------------------------------- #
# Motifs regex appliqués au texte normalisé. Ils n'annulent JAMAIS un terme CORE
# (un vrai « citizen science » reste un vrai citizen science même dans un essai
# clinique) ; ils neutralisent les décisions prises sur du CONTEXT seul, et
# déclassent en `limite` un CORE isolé qui cohabite avec un motif d'exclusion.

# --------------------------------------------------------------------------- #
# CORE_PATTERNS — la coproduction DÉCRITE plutôt que NOMMÉE
# --------------------------------------------------------------------------- #
# Beaucoup d'articles authentiquement participatifs n'emploient aucune étiquette :
# ils écrivent « we consulted people who use cannabis to plan the trial », « les
# habitant·es ont été associé·es à la conception du projet ». Aucun lexique de
# phrases ne les attrape ; ces motifs, si.

# Briques, motifs de coproduction décrite et motifs d'exclusion : defaults/relevance.toml (vocab.py).
import vocab as _vocab
_BRIQUES = {k: "(" + _vocab.alt("relevance", "blocks", k) + ")" for k in ("act", "involve", "stage", "invite", "collect")}
_ACT, _INVOLVE, _STAGE = _BRIQUES["act"], _BRIQUES["involve"], _BRIQUES["stage"]


def _motif(p: str) -> str:
    for k, v in _BRIQUES.items():
        p = p.replace("{" + k + "}", v)
    return p


# Le registre de l'INVITATION. Les ateliers et balades de science participative ne
# décrivent pas leur dispositif au passé — ils s'adressent au public à l'impératif :
# « Viens mesurer la qualité de l'air », « Mesurez les lieux que vous fréquentez »,
# « fabriquez votre capteur », « des architectes proposent aux citoyen·ne·s de
# procéder à… ». Aucune tournure passive à matcher, aucun terme du lexique : six
# entrées du jeu d'essai tombaient dans la poubelle.
_INVITE, _COLLECTE = _BRIQUES["invite"], _BRIQUES["collect"]

CORE_PATTERNS = [(_motif(r["pattern"]), r["label"]) for r in _vocab.records("relevance", "core_patterns")]
CORE_PATTERNS_RE = [(re.compile(p), lbl) for p, lbl in CORE_PATTERNS]

EXCLUDE_PATTERNS = [(_motif(r["pattern"]), r["label"]) for r in _vocab.records("relevance", "exclude_patterns")]
EXCLUDE_RE = [(re.compile(p), lbl) for p, lbl in EXCLUDE_PATTERNS]

# Sources dont la requête est elle-même limitée aux organisations de l'institution (`scoped` dans defaults/sources.toml),
# et données déjà au corpus (rejugement). C'est ce que la source AFFIRME : pour une PUBLICATION, scp_perimetre vérifie.
PERIMETER_GUARANTEED_LANES = rt.scoped() | {"corpus", "media"}

# Famille « participator* » : aucune liste de phrases ne peut énumérer
# « participatory data », « participatory multi-criteria evaluation »,
# « évaluation participative des risques »… La construction est productive : on la
# capte par un motif, à condition qu'un terme de PROCESSUS de recherche accompagne
# (sinon « budget participatif de la commune » dans un article d'économie suffirait).
# Rendu comme un terme de cœur MOU : il ouvre le dossier, il ne le publie pas seul.
PARTICIP_RE = re.compile(r"\b(" + _vocab.alt("relevance", "participatory_forms") + r")\b")
_CORE = Phrases(CORE_TERMS)
_CONTEXT = Phrases(CONTEXT_TERMS)
_ACTOR = Phrases(ACTOR_TERMS)
_PROCESS = Phrases(PROCESS_TERMS)


@dataclass
class Verdict:
    verdict: str                       # fort | limite | sans_resume | ecarte
    score: float                       # 0..1, pour classer la file de jugement
    core: list[str] = field(default_factory=list)
    context: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    actor: bool = False
    process: bool = False
    perimeter: bool = False
    motif: str = ""

    def as_dict(self) -> dict:
        return {"verdict": self.verdict, "score": round(self.score, 3), "core": self.core[:6],
                "context": self.context[:6], "exclusions": self.exclusions[:4],
                "acteur": self.actor, "processus": self.process,
                "perimetre": self.perimeter, "motif": self.motif}


MIN_ABSTRACT = 120          # en dessous, on ne considère pas avoir lu le fond


def juger(title: str, abstract: str | None = None, *, lane: str = "",
          institutions=None, affiliation: str = "", mots_cles=None) -> Verdict:
    """Juge un item sur son TITRE + son VRAI RÉSUMÉ.

    `affiliation` n'est utilisée QUE pour le périmètre, jamais comme preuve
    participative (c'est ce mélange qui faisait de « Département de santé
    communautaire » un terme fort). Idem pour l'URL, qui n'est pas passée ici du tout.

    `mots_cles` = les termes que le récolteur a matchés sur le texte COMPLET de la
    page (champ `keywords` des items), y compris les MOTS-CLÉS D'AUTEUR quand la
    source en publie (`dc.subject` d'IRIS). Ils ne concluent jamais `fort` — une
    phrase peut venir d'un menu ou d'un pied de page — mais un terme CŒUR qu'un·e
    auteur·e a lui-même posé sur sa notice est une déclaration, pas une inférence :
    il porte le verdict à `limite` même quand le résumé n'en dit rien. Quatre
    entrées jugées pertinentes à la lecture (mots-clés « Participatory Action
    Research », « citizen science », « Co-production ») étaient écartées faute de
    cette règle, leur résumé ne reprenant pas le terme.
    """
    title = title or ""
    abstract = abstract or ""
    blob = norm(f"{title} {abstract}")
    tblob = norm(title)

    core = _CORE.hits(blob)
    if PARTICIP_RE.search(blob) and PARTICIP_LBL not in core:
        core.append(PARTICIP_LBL)          # corroboration exigée : cf. CORE_SOFT
    # La coproduction DÉCRITE et non nommée (« we consulted people who use cannabis
    # to plan the trial ») : sans ces motifs, ces articles-là — parmi les meilleurs
    # du corpus — ne matchent aucun terme du glossaire. Mais un motif reste une
    # inférence sur une tournure de phrase : il alimente la file de jugement, il ne
    # vaut pas un terme nommé. (Mesuré : le compter comme `fort` ajoute autant de
    # faux positifs que de vrais.)
    decrit = [lbl for rx, lbl in CORE_PATTERNS_RE if rx.search(blob)]
    ctx = _CONTEXT.hits(blob)
    exc = [lbl for rx, lbl in EXCLUDE_RE if rx.search(blob)]
    actor = bool(_ACTOR.hits(blob))
    process = bool(_PROCESS.hits(blob))

    # Une organisation est nommée, la lane l'a identifiée, ou la requête y est limitée. Un lieu seul (« la région… ») ne
    # suffit pas : le verdict reste alors `limite`.
    perimeter = (lane in PERIMETER_GUARANTEED_LANES or bool(institutions)
                 or bool(rt.ids_in(" ; ".join((title, abstract, affiliation)))))

    core_title = bool(_CORE.hits(tblob))
    thin = len(abstract.strip()) < MIN_ABSTRACT

    # --- score (sert au classement de la file, pas à la décision) -----------
    score = min(1.0, 0.55 * min(len(core), 2) + 0.18 * min(len(decrit), 2)
                + 0.12 * min(len(ctx), 4)
                + (0.1 if actor else 0) + (0.05 if process else 0)) - 0.12 * len(exc)
    score = max(0.0, min(1.0, score))
    if core_title:
        score = min(1.0, score + 0.1)

    # --- décision ------------------------------------------------------------
    # Terme cœur déclaré par les auteur·es dans les mots-clés de la notice.
    cle_core = [k for k in (mots_cles or []) if norm(k) in _CORE.canon] if mots_cles else []

    core_dur = [c for c in core if c not in CORE_SOFT]
    if core and not core_dur:
        # Uniquement des étiquettes génériques (« approche participative »,
        # « recherche-action », construction « participator* »). Elles n'ouvrent la
        # voie à `fort` que si TOUT le reste est là : des acteurs non-scientifiques,
        # un processus de recherche ET un second signal participatif. Sinon la file
        # de jugement. Mesuré : sans cette exigence, la précision de `fort` tombe de
        # 83 % à 72 % — c'est le seul verdict intégré sans relecture humaine.
        if not (actor and process and ctx):
            return Verdict("limite", score, core, ctx, exc, actor, process, perimeter,
                           f"étiquette participative générique non corroborée : {core[0]}")

    if core:
        if exc and len(core) == 1 and not core_title:
            return Verdict("limite", score, core, ctx, exc, actor, process, perimeter,
                           f"terme cœur unique hors titre, concurrencé par : {exc[0]}")
        if not perimeter:
            return Verdict("limite", score, core, ctx, exc, actor, process, perimeter,
                           "terme cœur présent, mais aucune organisation de l'institution n'est nommée")
        return Verdict("fort", score, core, ctx, exc, actor, process, perimeter,
                       f"terme cœur : {core[0]}")

    if thin:
        # Sans résumé, on ne tranche PAS : on met de côté pour enrichissement.
        # (Le critère v1 acceptait ces items en aveugle via QUERY_GUARANTEED.)
        if core_title:
            return Verdict("fort" if perimeter else "limite", score, core, ctx, exc,
                           actor, process, perimeter, "terme cœur dans le titre, résumé absent")
        cle_core = [k for k in (mots_cles or []) if norm(k) in _CORE.canon]
        if cle_core:
            return Verdict("limite", min(1.0, score + 0.25), cle_core, ctx, exc,
                           actor, process, perimeter,
                           f"terme cœur trouvé dans le texte complet par le récolteur "
                           f"({cle_core[0]}), résumé non conservé → à vérifier")
        if ctx:
            return Verdict("sans_resume", score, core, ctx, exc, actor, process, perimeter,
                           "vocabulaire participatif ambigu, résumé absent → à enrichir")
        return Verdict("ecarte", score, core, ctx, exc, actor, process, perimeter,
                       "aucun terme cœur, résumé absent")

    # Sans terme cœur : le vocabulaire ambigu doit être CORROBORÉ. Un motif
    # d'exclusion ne tue pas la piste, il la DÉCLASSE : un article peut décrire un
    # dispositif participatif ET recruter des participant·es. Il ne tranche que
    # lorsque rien d'autre ne soutient l'hypothèse participative.
    if decrit:
        return Verdict("limite", score, decrit, ctx, exc, actor, process, perimeter,
                       f"coproduction décrite sans être nommée : {decrit[0]}")
    if cle_core:
        return Verdict("limite", min(1.0, score + 0.2), cle_core, ctx, exc, actor,
                       process, perimeter,
                       f"terme cœur posé par les auteur·es en mot-clé de la notice "
                       f"({cle_core[0]}), absent du résumé → à vérifier")
    corrobore = (len(ctx) >= 2) or (len(ctx) >= 1 and actor and process)
    if corrobore and not exc:
        return Verdict("limite", score, core, ctx, exc, actor, process, perimeter,
                       f"{len(ctx)} terme(s) participatif(s) ambigu(s) corroboré(s) "
                       f"{'(acteur+processus)' if actor and process else ''}")
    if corrobore and exc:
        # Un motif d'exclusion ne l'emporte que si la piste participative tient à un
        # seul mot sans acteur ni processus. Sinon on n'écarte pas en silence : les
        # aides à la décision menées AVEC des patient·es partenaires cohabitent
        # légitimement avec « essai randomisé » et « décision médicale partagée ».
        if len(ctx) >= 2 or (actor and process):
            return Verdict("limite", score, core, ctx, exc, actor, process, perimeter,
                           f"corroboré malgré « {exc[0]} » — à trancher à la lecture")
        return Verdict("ecarte", score, core, ctx, exc, actor, process, perimeter,
                       f"pas de terme cœur ; motif d'exclusion : {exc[0]}")

    return Verdict("ecarte", score, core, ctx, exc, actor, process, perimeter,
                   "aucun terme cœur ; vocabulaire ambigu insuffisant")
