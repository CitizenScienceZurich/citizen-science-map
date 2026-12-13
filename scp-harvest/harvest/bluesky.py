"""Source Bluesky (AppView public, sans compte) :
  1. recherche large, puis filtre local (une organisation nommée ET un terme participatif) ;
  2. fil des comptes de l'institution (instance.toml), terme participatif seulement.
"""

from __future__ import annotations

from harvest import common
from instance import runtime as rt


def queries(organisations: int = 3, names: int = 2, phrases: int = 2) -> list[str]:
    """Organisation name × phrase, for the most important organisations and each language."""
    words = [t for v in rt.lead().values() for t in v[:phrases]]
    return [f'"{n}" {t}' for o in rt.INST.organisations[:organisations] for n in o.names[:names] for t in words]


def _post_item(matcher, p, *, require_inst, default_inst):
    rec = p.get("record", {}) or {}
    text = (rec.get("text") or "").strip()
    if not text:
        return None
    insts = common.detect_institutions(text) or ([default_inst] if default_inst else [])
    kw = matcher.match(text)
    if not kw:
        return None
    if require_inst and not insts:
        return None
    author = p.get("author", {}) or {}
    handle = author.get("handle", "")
    uri = p.get("uri", "")
    rkey = uri.rsplit("/", 1)[-1]
    url = f"{rt.endpoint('bluesky', 'page')}{handle}/post/{rkey}" if handle and rkey else uri
    emb = p.get("embed") or {}
    img = (emb.get("images") or [{}])[0].get("thumb") or (emb.get("external") or {}).get("thumb")
    return common.build_item(
        matcher, type="social", source="Bluesky", source_type="social",
        title=text.split("\n")[0][:120] or "(post Bluesky)", url=url,
        date_raw=rec.get("createdAt"), snippet=text,
        authors=[author.get("displayName") or handle] if (author.get("displayName") or handle) else None,
        image=img, extra_inst=insts, text_for_match=text,
    )


def run(keywords, matcher, sources_cfg=None):
    items, seen = [], set()

    def add(p, require_inst, default_inst):
        uri = p.get("uri", "")
        if not uri or uri in seen:
            return
        seen.add(uri)
        it = _post_item(matcher, p, require_inst=require_inst, default_inst=default_inst)
        if it:
            items.append(it)

    base = rt.endpoint("bluesky")
    for q in queries():
        data = common.http_get_json(f"{base}/app.bsky.feed.searchPosts", params={"q": q, "limit": 25}, throttle=0.8)
        for p in (data or {}).get("posts", []) if isinstance(data, dict) else []:
            add(p, require_inst=True, default_inst=None)

    for account in rt.INST.data.get("channels", {}).get("bluesky", []):
        handle, inst = account["handle"], account.get("organisation")
        data = common.http_get_json(f"{base}/app.bsky.feed.getAuthorFeed", params={"actor": handle, "limit": 100}, throttle=0.8)
        for fp in (data or {}).get("feed", []) if isinstance(data, dict) else []:
            p = fp.get("post") or {}
            if p:
                add(p, require_inst=False, default_inst=inst)

    print(f"  [bluesky] → {len(items)} posts")
    return items
