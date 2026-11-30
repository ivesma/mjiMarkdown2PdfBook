"""YAML front matter parsing and per-document settings."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from mdbookpdf.diagnostics import Diagnostics, MdBookPdfError
from mdbookpdf.pagesize import PageGeometry, parse_page_geometry

_FRONT_MATTER_RE = re.compile(r"\A(?:﻿)?---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def split_front_matter(text: str) -> tuple[dict[str, Any], str, str | None]:
    """Split ``text`` into (metadata, body, error).

    If the YAML is invalid, the metadata is empty, ``error`` describes the
    problem and the front matter block is still removed from the body.
    """
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text.lstrip("﻿"), None
    body = text[match.end():]
    try:
        data = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        return {}, body, f"invalid YAML front matter: {exc}"
    if not isinstance(data, dict):
        return {}, body, "front matter is not a mapping and was ignored"
    return data, body, None


def _norm_key(key: str) -> str:
    return re.sub(r"[\s_]+", "-", re.sub(r"(?<=[a-z])(?=[A-Z])", "-", str(key))).lower()


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on", "y")


@dataclass
class DocumentSettings:
    """Per-document options taken from front matter."""

    title: str | None = None
    geometry: PageGeometry | None = None
    page_break: bool = True
    exclude: bool = False
    in_toc: bool = True
    lang: str | None = None
    direction: str | None = None
    css_class: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def settings_from_metadata(meta: dict[str, Any], default_geometry: PageGeometry,
                           diagnostics: Diagnostics, source: str) -> DocumentSettings:
    norm = {_norm_key(k): v for k, v in meta.items()}
    settings = DocumentSettings(extra=norm)
    if norm.get("title") is not None:
        settings.title = str(norm["title"])

    size = norm.get("page-size", norm.get("size"))
    orientation = norm.get("orientation")
    if orientation is None and "landscape" in norm:
        orientation = "landscape" if _as_bool(norm["landscape"], False) else "portrait"
    if size is not None or orientation is not None:
        try:
            settings.geometry = parse_page_geometry(
                None if size is None else str(size),
                None if orientation is None else str(orientation),
                default=default_geometry)
        except MdBookPdfError as exc:
            diagnostics.warn("page-size", f"{exc} Using {default_geometry.describe()}.", source)

    settings.page_break = _as_bool(norm.get("page-break", norm.get("page-break-before")), True)
    settings.exclude = _as_bool(norm.get("exclude"), False) or _as_bool(norm.get("draft"), False)
    settings.in_toc = _as_bool(norm.get("toc"), True)
    if norm.get("lang"):
        settings.lang = str(norm["lang"])
    direction = norm.get("dir", norm.get("direction"))
    if direction:
        direction = str(direction).lower()
        if direction in ("rtl", "ltr", "auto"):
            settings.direction = direction
        else:
            diagnostics.warn("front-matter", f"ignoring unknown dir {direction!r}", source)
    css_class = norm.get("class", norm.get("css-class"))
    if css_class:
        settings.css_class = " ".join(css_class) if isinstance(css_class, list) else str(css_class)
    return settings
