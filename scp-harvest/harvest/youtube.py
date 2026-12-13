"""Source YouTube — vidéos des chaînes de l'institution (instance.toml), sans clé d'API : onglet des vidéos, ou flux Atom
si la page ne se lit pas. Une vidéo est gardée si son titre ou sa description contient un terme participatif.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from harvest import common, feedparse
from instance import runtime as rt

FEED = rt.endpoint("youtube") + "/feeds/videos.xml?channel_id={cid}"
VIDEOS_PAGE = rt.endpoint("youtube") + "/channel/{cid}/videos?hl=en&gl=US"
WATCH = rt.endpoint("youtube") + "/watch?v={vid}"
BROWSE = rt.endpoint("youtube") + "/youtubei/v1/browse?key={key}"
HDRS = {"Accept-Language": "en-US,en;q=0.9",
        "Cookie": "CONSENT=YES+1"}
MAX_PAGES = 25   # 1 page + 24 continuations (~750 vidéos)

_REL = re.compile(r"(\d+)\s*(year|month|week|day|hour|minute|second|"
                  r"an|ann|mois|semaine|jour|heure|minute|seconde)", re.I)
_UNIT_DAYS = {"year": 365, "an": 365, "ann": 365, "month": 30, "mois": 30,
              "week": 7, "semaine": 7, "day": 1, "jour": 1}


def _balanced(s: str, start: int) -> str | None:
    """Extrait l'objet JSON {...} équilibré à partir de `start` (conscient des chaînes)."""
    depth = 0
    instr = esc = False
    for k in range(start, len(s)):
        ch = s[k]
        if esc:
            esc = False
            continue
        if ch == "\\":
            esc = True
            continue
        if ch == '"':
            instr = not instr
            continue
        if instr:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:k + 1]
    return None


def _find_json(html: str, marker: str) -> dict | None:
    i = html.find(marker)
    if i < 0:
        return None
    i = html.find("{", i)
    if i < 0:
        return None
    blob = _balanced(html, i)
    try:
        return json.loads(blob) if blob else None
    except Exception:  # noqa: BLE001
        return None


def _txt(node) -> str:
    if isinstance(node, dict):
        if "simpleText" in node:
            return node["simpleText"]
        return "".join(r.get("text", "") for r in node.get("runs", []) or [])
    return ""


def _rel_to_date(rel: str) -> str:
    m = _REL.search(rel or "")
    if not m:
        return ""
    n = int(m.group(1))
    unit = m.group(2).lower()[:6]
    days = next((d for k, d in _UNIT_DAYS.items() if unit.startswith(k)), 0)
    if days == 0:   # heures/minutes → aujourd'hui
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return (datetime.now(timezone.utc) - timedelta(days=days * n)).strftime("%Y-%m-%d")


def _lockup_title(meta) -> str:
    if isinstance(meta, dict):
        t = meta.get("title")
        if isinstance(t, dict) and isinstance(t.get("content"), str):
            return t["content"]
        for v in meta.values():
            r = _lockup_title(v)
            if r:
                return r
    elif isinstance(meta, list):
        for v in meta:
            r = _lockup_title(v)
            if r:
                return r
    return ""


def _all_strings(n, acc):
    if isinstance(n, dict):
        for v in n.values():
            _all_strings(v, acc)
    elif isinstance(n, list):
        for v in n:
            _all_strings(v, acc)
    elif isinstance(n, str):
        acc.append(n)


def _collect_videos(node, out: dict):
    """Trouve récursivement les vidéos, ancien format (videoRenderer) ET nouveau
    (lockupViewModel : contentId + titre dans metadata)."""
    if isinstance(node, dict):
        # ancien : videoRenderer
        if node.get("videoId") and ("title" in node):
            vid = node["videoId"]
            title = _txt(node.get("title"))
            if title and vid not in out:
                out[vid] = (title, _txt(node.get("publishedTimeText")),
                            _txt(node.get("descriptionSnippet")))
        # nouveau : lockupViewModel
        cid = node.get("contentId")
        if (isinstance(cid, str) and len(cid) == 11 and "metadata" in node
                and str(node.get("contentType", "")).upper().endswith("VIDEO")
                and cid not in out):
            title = _lockup_title(node.get("metadata"))
            if title:
                strs: list = []
                _all_strings(node.get("metadata"), strs)
                rel = next((s for s in strs if _REL.search(s)), "")
                out[cid] = (title, rel, "")
        for v in node.values():
            _collect_videos(v, out)
    elif isinstance(node, list):
        for v in node:
            _collect_videos(v, out)


def _find_token(node) -> str | None:
    if isinstance(node, dict):
        cc = node.get("continuationCommand")
        if isinstance(cc, dict) and cc.get("token"):
            return cc["token"]
        for v in node.values():
            t = _find_token(v)
            if t:
                return t
    elif isinstance(node, list):
        for v in node:
            t = _find_token(v)
            if t:
                return t
    return None


def _scrape(cid: str, max_pages: int = MAX_PAGES) -> dict:
    """{videoId: (title, rel_date, desc)} via /videos + pagination youtubei."""
    html = common.http_get(VIDEOS_PAGE.format(cid=cid), throttle=0.5, headers=HDRS)
    if not html:
        return {}
    data = _find_json(html, "ytInitialData")
    if not data:
        return {}
    vids: dict = {}
    _collect_videos(data, vids)
    key_m = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html)
    ver_m = re.search(r'"clientVersion":"([\d.]+)"', html)
    token = _find_token(data)
    pages = 1
    while token and key_m and ver_m and pages < max_pages:
        payload = {"context": {"client": {"clientName": "WEB",
                   "clientVersion": ver_m.group(1), "hl": "en", "gl": "US"}},
                   "continuation": token}
        resp = common.http_post_json(BROWSE.format(key=key_m.group(1)), payload,
                                     headers=HDRS, throttle=0.4)
        if not isinstance(resp, dict):
            break
        before = len(vids)
        _collect_videos(resp, vids)
        token = _find_token(resp)
        pages += 1
        if len(vids) == before:
            break
    return vids


def run(keywords, matcher, sources_cfg=None):
    channels = rt.INST.data.get("channels", {}).get("youtube", [])
    items = []
    for ch in channels:
        cid = ch.get("channel_id")
        name = ch.get("name", "YouTube")
        inst = ch.get("organisation")
        if not cid:
            continue
        seen_url = set()
        kept = 0

        # 1) scrape profond
        scraped = {}
        try:
            scraped = _scrape(cid)
        except Exception as e:  # noqa: BLE001
            print(f"    [youtube] {name}: scrape échec {e!r}")
        for vid, (title, rel, desc) in scraped.items():
            text = f"{title} {desc}"
            kw = matcher.match(text)
            if not kw:
                continue
            # chaîne SANS organisation déclarée → même gate que les flux
            # RSS médias : institution du périmètre détectée dans le texte, sinon out
            if not inst and not common.detect_institutions_content(text):
                continue
            url = WATCH.format(vid=vid)
            if url in seen_url:
                continue
            seen_url.add(url)
            it = common.build_item(
                matcher, type="video", source=f"YouTube : {name}", source_type="video",
                title=title, url=url, date_raw=_rel_to_date(rel), snippet=desc,
                extra_inst=[inst] if inst else None, text_for_match=text)
            if it:
                items.append(it)
                kept += 1

        # 2) repli RSS — UNIQUEMENT si le scrape n'a RIEN remonté (vrai échec).
        #    Sinon on évite une requête feeds/ par chaîne : après le scrape profond
        #    (jusqu'à 25 pages youtubei/chaîne), YouTube soft-bloque l'IP et renvoie
        #    404 sur l'endpoint feeds. Le scrape est primaire et plus riche : les
        #    15 entrées du flux RSS en sont déjà un sous-ensemble (seule la date
        #    exacte différait, approximée par le scrape — perte négligeable).
        if not scraped:
            xml = common.http_get(FEED.format(cid=cid), throttle=0.5)
            for e in feedparse.parse(xml or ""):
                text = f"{e['title']} {common.clean_html(e['summary'])}"
                kw = matcher.match(text)
                if not kw:
                    continue
                if not inst and not common.detect_institutions_content(text):
                    continue
                url = e["link"] or (WATCH.format(vid=e["video_id"]) if e["video_id"] else None)
                if not url or url in seen_url:
                    continue
                seen_url.add(url)
                it = common.build_item(
                    matcher, type="video", source=f"YouTube : {name}", source_type="video",
                    title=e["title"], url=url, date_raw=e["published"], snippet=e["summary"],
                    image=e["image"], extra_inst=[inst] if inst else None, text_for_match=text)
                if it:
                    items.append(it)
                    kept += 1

        print(f"    [youtube] {name}: {kept} vidéos ({len(scraped)} scrapées)")
    print(f"  [youtube] → {len(items)} vidéos")
    return items
