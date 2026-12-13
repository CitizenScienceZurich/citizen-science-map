"""Text normalisation shared by the configuration and, later, by the harvest."""
from __future__ import annotations

import re
import unicodedata

_NON_ALNUM = re.compile(r"[^0-9a-z]+")
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})


def norm(s: object) -> str:
    """Lower case, no accents, styled Unicode letters as plain ones, punctuation as single spaces."""
    if s is None:
        return ""
    t = unicodedata.normalize("NFKD", str(s).casefold())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return _NON_ALNUM.sub(" ", t).strip()


def variants(s: str) -> set[str]:
    """Normalised spellings of a name: « Zürich » is also written « Zurich » and « Zuerich »."""
    composed = unicodedata.normalize("NFC", s)
    return {v for v in (norm(composed), norm(composed.translate(_UMLAUTS))) if v}
