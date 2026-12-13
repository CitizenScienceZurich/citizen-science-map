"""Mini-parseur RSS 2.0 / Atom (stdlib xml.etree), insensible aux namespaces.

Retourne une liste d'entrées normalisées :
    {title, link, published, summary, image, author, video_id}
Utilisé par les sources rss / googlenews / youtube.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _find(el, name: str):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _findall(el, name: str):
    return [c for c in el if _local(c.tag) == name]


def _text(el, name: str) -> str:
    c = _find(el, name)
    return (c.text or "").strip() if c is not None and c.text else ""


_IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)


def _extract_image(entry) -> str | None:
    # media:thumbnail / media:content (RSS media namespace, YouTube)
    for name in ("thumbnail", "content"):
        for c in entry:
            if _local(c.tag) == name and c.get("url"):
                return c.get("url")
    # media:group > media:thumbnail (YouTube)
    grp = _find(entry, "group")
    if grp is not None:
        th = _find(grp, "thumbnail")
        if th is not None and th.get("url"):
            return th.get("url")
    # enclosure
    enc = _find(entry, "enclosure")
    if enc is not None and enc.get("url") and "image" in (enc.get("type") or "image"):
        return enc.get("url")
    # <img> dans la description
    desc = _text(entry, "description") or _text(entry, "summary")
    m = _IMG_RE.search(desc)
    return m.group(1) if m else None


def _link(entry) -> str:
    # RSS : <link>texte</link> ; Atom : <link href=.. rel=alternate>
    links = _findall(entry, "link")
    href_alt = None
    for l in links:
        if l.get("href"):
            if (l.get("rel") or "alternate") == "alternate":
                return l.get("href")
            href_alt = href_alt or l.get("href")
        elif l.text and l.text.strip():
            return l.text.strip()
    return href_alt or ""


def _enclosure_url(entry) -> str:
    """URL d'une enclosure audio/vidéo (podcasts : pas de <link>, juste l'enclosure)."""
    enc = _find(entry, "enclosure")
    if enc is not None and enc.get("url"):
        typ = enc.get("type") or ""
        if "audio" in typ or "video" in typ or not typ:
            return enc.get("url")
    return ""


_ROOT_RE = re.compile(r"<\?xml|<rss\b|<feed\b|<rdf:RDF\b", re.I)


def _to_root(xml_text):
    """Parse → Element, tolérant : certains flux ont du JUNK avant le prologue
    (BOM, espaces, et surtout les commentaires Twig « <!-- THEME DEBUG --> » des
    sites Drupal mal configurés — ex. centre-lives.ch) qui rendent l'XML invalide
    aux yeux d'ElementTree. On retente alors en recadrant sur le 1er marqueur de
    racine (<?xml / <rss / <feed / <rdf:RDF)."""
    data = xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        pass
    s = xml_text if isinstance(xml_text, str) else xml_text.decode("utf-8", "replace")
    m = _ROOT_RE.search(s)
    if not m:
        return None
    try:
        return ET.fromstring(s[m.start():].encode("utf-8"))
    except ET.ParseError:
        return None


def parse(xml_text: str) -> list[dict]:
    if not xml_text:
        return []
    root = _to_root(xml_text)
    if root is None:
        return []

    # RSS : rss/channel/item* ; Atom : feed/entry*
    channel = _find(root, "channel")
    container = channel if channel is not None else root
    entries = _findall(container, "item") or _findall(container, "entry")

    out = []
    for e in entries:
        summary = (_text(e, "description") or _text(e, "summary")
                   or _text(e, "encoded"))  # content:encoded
        if not summary:
            grp = _find(e, "group")
            if grp is not None:
                summary = _text(grp, "description")
        author = _text(e, "author") or _text(e, "creator")
        au = _find(e, "author")
        if au is not None and not author:
            author = _text(au, "name")
        out.append({
            "title": _text(e, "title"),
            # repli : podcasts/vidéos sans <link> → URL de l'enclosure audio/vidéo
            "link": _link(e) or _enclosure_url(e),
            "published": (_text(e, "pubDate") or _text(e, "published")
                          or _text(e, "updated") or _text(e, "date")),
            "summary": summary,
            "image": _extract_image(e),
            "author": author,
            "video_id": _text(e, "videoId"),
        })
    return out
