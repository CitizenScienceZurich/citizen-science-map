"""Preprints indexed by Europe PMC (medRxiv, bioRxiv, Research Square…), by declared affiliation."""
from __future__ import annotations

from harvest.europepmc import _collect


def run(keywords, matcher, sources_cfg=None, page_size=100, max_pages=6):
    items = _collect(matcher, "preprints", "SRC:PPR", "preprint", "Europe PMC (préprint)", page_size, max_pages)
    print(f"  [preprints] → {len(items)} préprints")
    return items
