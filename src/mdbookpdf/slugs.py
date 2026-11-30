"""Anchor slugs and display titles."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote

_STRIP_RE = re.compile(r"[^\w\- ]", re.UNICODE)
_NUMERIC_PREFIX_RE = re.compile(r"^\d+(?:[.\-_ ]+\d+)*[.\-_ ]+(?=\S)")


def slugify(text: str) -> str:
    """GitHub/Azure DevOps style heading slug that keeps non-Latin letters.

    ``"Héllo, World!"`` becomes ``"héllo-world"`` and ``"日本語 ガイド"`` becomes ``"日本語-ガイド"``.
    """
    text = unicodedata.normalize("NFC", text).strip().lower()
    text = _STRIP_RE.sub("", text)
    text = re.sub(r"\s", "-", text)
    return text


class SlugRegistry:
    """Hands out unique slugs: ``intro``, ``intro-1``, ``intro-2``..."""

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def unique(self, base: str, fallback: str = "section") -> str:
        base = base or fallback
        if base not in self._counts:
            self._counts[base] = 0
            return base
        while True:
            self._counts[base] += 1
            candidate = f"{base}-{self._counts[base]}"
            if candidate not in self._counts:
                self._counts[candidate] = 0
                return candidate

    def reserve(self, slug: str) -> None:
        self._counts.setdefault(slug, 0)


def title_from_filename(stem: str) -> str:
    """Turn a file or folder name into a readable title.

    It handles Azure DevOps wiki names (``Getting-Started``, ``%2D`` for a
    literal hyphen) and numeric ordering prefixes (``01-intro``, ``2_setup``).
    """
    name = stem
    name = _NUMERIC_PREFIX_RE.sub("", name) or name
    literal_hyphen = "\x00"
    name = name.replace("%2D", literal_hyphen).replace("%2d", literal_hyphen)
    name = unquote(name)
    name = re.sub(r"[-_]+", " ", name).strip()
    name = name.replace(literal_hyphen, "-")
    if name and name == name.lower():
        name = name[0].upper() + name[1:]
    return name or stem


def natural_key(text: str) -> list[object]:
    """Sort key where ``2-setup`` comes before ``10-deploy``."""
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", text)]
