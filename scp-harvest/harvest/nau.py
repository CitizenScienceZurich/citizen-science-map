"""Source Nau.ch — presse alémanique gratuite, via ses sitemaps mensuels (mois courant et précédent ; ~1000 articles chacun).

Pré-filtre sur l'adresse : nom ou lieu de l'institution ET terme participatif. Puis la page (25 au plus) : une organisation
doit être nommée dans le texte. Pour d'autres médias, voir Google News et [[press]].
"""

from __future__ import annotations

import re
from datetime import date

from harvest import common
from instance import runtime as rt
from instance.text import variants

PAGE_CAP = 25      # pages d'articles fetchées max par run (tous mois confondus)


def _topic(slug: str) -> list[str]:
    """Termes participatifs (dans les langues de la source) écrits dans l'adresse d'un article."""
    langs = rt.CATALOGUE["nau"]["languages"]
    return [t for t in rt.INST.vocabulary("core", "strong", languages=langs)
            if any(v.replace(" ", "-") in slug for v in variants(t) if len(v) > 8)]


# Sitemap mensuel : blocs <url> avec métadonnées Google News + image.
_URL_BLOCK = re.compile(r"<url>(.*?)</url>", re.S)
_LOC = re.compile(r"<loc>\s*([^<]+?)\s*</loc>")
_LASTMOD = re.compile(r"<lastmod>\s*([^<]+?)\s*</lastmod>")
_NTITLE = re.compile(r"<news:title>(.*?)</news:title>", re.S)
_NDATE = re.compile(r"<news:publication_date>\s*([^<]+?)\s*</news:publication_date>")
_NKW = re.compile(r"<news:keywords>(.*?)</news:keywords>", re.S)
_IMG = re.compile(r"<image:loc>\s*([^<]+?)\s*</image:loc>")

# Page article : og:title / description / date / corps (balise <article>).
_OGT = re.compile(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', re.I)
_DESC = re.compile(r'<meta[^>]+(?:property=["\']og:description["\']|name=["\']description["\'])'
                   r'[^>]+content=["\']([^"\']+)', re.I)
_PUBT = re.compile(r'<meta[^>]+article:published_time[^>]+content=["\']([^"\']+)', re.I)
_BODY = re.compile(r"<article[^>]*>(.*?)</article>", re.S | re.I)
_HOST = re.compile(r"^https?://[^/]+")


def _default_months() -> list[str]:
    """Mois courant + mois précédent (jointure de mois couverte par le cron)."""
    today = date.today()
    prev = f"{today.year - 1}-12" if today.month == 1 else f"{today.year}-{today.month - 1:02d}"
    return [today.strftime("%Y-%m"), prev]


def _month_candidates(month: str) -> list[dict]:
    """Lit UN sitemap mensuel et retourne les articles dont le slug matche
    institution ET terme IA (avec titre/date/keywords/image du sitemap)."""
    xml = common.http_get(rt.endpoint("nau") + month,
                          throttle=0.3, timeout=20, retries=2)
    if not xml:
        return []
    inst_slug = re.compile("|".join(map(re.escape, rt.place_slugs())) or r"(?!)")
    out = []
    for block in _URL_BLOCK.findall(xml):
        m = _LOC.search(block)
        if not m:
            continue
        url = m.group(1).strip()
        slug = _HOST.sub("", url.lower())
        if not (inst_slug.search(slug) and _topic(slug)):
            continue
        nt, nd, nk, im, lm = (_NTITLE.search(block), _NDATE.search(block),
                              _NKW.search(block), _IMG.search(block), _LASTMOD.search(block))
        out.append({
            "url": url,
            "slug": slug,
            "title": common.clean_html(nt.group(1), 300) if nt else "",
            "date": (nd.group(1) if nd else (lm.group(1) if lm else "")),
            "kw": common.clean_html(nk.group(1), 400) if nk else "",
            "image": im.group(1) if im else None,
        })
    return out


def _page_meta(html: str) -> tuple[str, str, str, str]:
    """Extrait (titre, description, date, corps) d'une page article nau.ch."""
    if not html:
        return "", "", "", ""
    m = _OGT.search(html)
    title = common.clean_html(m.group(1), 300) if m else ""
    title = re.sub(r"\s*\|\s*Nau\.ch\s*$", "", title).strip()
    m = _DESC.search(html)
    desc = common.clean_html(m.group(1), 320) if m else ""
    m = _PUBT.search(html)
    date_raw = m.group(1) if m else ""
    m = _BODY.search(html)
    body = common.clean_html(m.group(1), 4000) if m else ""
    return title, desc, date_raw, body


def _item_from_page(matcher, cand: dict) -> dict | None:
    """Fetche la page retenue et construit l'item news (ou None si le texte ne
    confirme pas l'institution — média : on ne force JAMAIS l'institution)."""
    html = common.http_get(cand["url"], throttle=0.4, timeout=20, retries=2)
    title, desc, page_date, body = _page_meta(html or "")
    title = title or cand.get("title", "")
    if not title:
        return None
    # institution détectée dans le TEXTE (titre, description, corps) — sinon on jette
    insts = common.detect_institutions_content(title, desc, body)
    if not insts:
        return None
    text = f"{title} {desc} {cand.get('kw', '')}"
    kws = matcher.match(text)
    for term in _topic(cand.get("slug", "")):
        if term not in kws:
            kws.append(term)
    return common.build_item(
        matcher, type="news", source="Nau.ch", source_type="news",
        title=title, url=cand["url"],
        date_raw=cand.get("date") or page_date,
        snippet=desc, lang="de", image=cand.get("image"),
        # insts viennent du texte (corps compris) : extra_inst les conserve même
        # quand elles n'apparaissent que dans le corps (hors titre/extrait stockés)
        extra_inst=insts,
        force_keywords=kws, text_for_match=text)


def run(keywords, matcher, sources_cfg=None, months: list[str] | None = None):
    """Cron : mois courant + précédent. Backfill : passer months=["YYYY-MM", …]."""
    months = list(months) if months else _default_months()
    cands, seen = [], set()
    for month in months:
        for c in _month_candidates(month):
            if c["url"] not in seen:
                seen.add(c["url"])
                cands.append(c)
    cands.sort(key=lambda c: c.get("date") or "", reverse=True)   # les plus récents d'abord
    items = []
    for cand in cands[:PAGE_CAP]:
        try:
            it = _item_from_page(matcher, cand)
        except Exception as e:  # noqa: BLE001 — une page cassée ne tue pas la source
            print(f"    [nau] page échec {cand['url'][:80]} : {e!r}")
            continue
        if it:
            items.append(it)
    print(f"  [nau] → {len(items)} articles ({len(cands)} adresses retenues, "
          f"{min(len(cands), PAGE_CAP)} pages lues, mois : {', '.join(months)})")
    return items
