"""Book configuration from ``book.json``/``book.yml`` plus command-line overrides."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from mdbookpdf.diagnostics import MdBookPdfError
from mdbookpdf.pagesize import PageGeometry, parse_page_geometry

CONFIG_FILENAMES = ("book.json", "book.yml", "book.yaml")


@dataclass
class DiagramOptions:
    enabled: bool = True
    # Mermaid
    mermaid_command: str | None = None  # e.g. "mmdc" or "npx -y @mermaid-js/mermaid-cli"
    mermaid_format: str = "png"  # png is safest: Mermaid SVG uses <foreignObject> labels
    mermaid_theme: str = "default"
    mermaid_scale: int = 2
    mermaid_background: str = "white"
    mermaid_config: str | None = None
    puppeteer_config: str | None = None
    # PlantUML
    plantuml_mode: str = "auto"  # auto | command | jar | docker | server
    plantuml_command: str | None = None
    plantuml_jar: str | None = None
    plantuml_docker_image: str = "plantuml/plantuml:latest"
    plantuml_server: str | None = None
    plantuml_format: str = "svg"
    timeout: int = 120


@dataclass
class BookConfig:
    source_dir: Path = Path(".")
    output: Path | None = None
    title: str | None = None
    subtitle: str | None = None
    author: str | None = None
    subject: str | None = None
    keywords: list[str] = field(default_factory=list)
    language: str = "en"
    version: str | None = None
    date: str | None = None
    styles: list[str] = field(default_factory=list)
    highlight_style: str | None = None
    page_size: str = "A4"
    orientation: str = "portrait"
    cover: bool = True
    cover_image: str | None = None
    toc: bool = True
    toc_title: str = "Contents"
    toc_depth: int = 3
    bookmark_depth: int = 6
    outline: str = "nested"  # nested | flat
    order: str = "auto"  # auto | alpha | manifest
    manifest: str | None = None
    chapters: list[Any] | None = None
    inject_titles: bool = True
    exclude: list[str] = field(default_factory=list)
    engine: str = "auto"  # auto | weasyprint | playwright
    cache_dir: Path | None = None
    use_cache: bool = True
    offline: bool = False
    max_image_pixels: int = 3000
    strict: bool = False
    keep_html: Path | None = None
    template_dir: str | None = None
    diagrams: DiagramOptions = field(default_factory=DiagramOptions)

    @property
    def default_geometry(self) -> PageGeometry:
        return parse_page_geometry(self.page_size, self.orientation)

    @property
    def resolved_title(self) -> str:
        return self.title or self.source_dir.resolve().name.replace("-", " ").replace("_", " ").title()

    @property
    def resolved_date(self) -> str:
        return self.date or date.today().isoformat()

    @property
    def resolved_output(self) -> Path:
        if self.output:
            return Path(self.output)
        return Path.cwd() / f"{self.source_dir.resolve().name or 'book'}.pdf"

    @property
    def resolved_cache_dir(self) -> Path:
        if self.cache_dir:
            return Path(self.cache_dir)
        env = os.environ.get("MDBOOKPDF_CACHE_DIR")
        return Path(env) if env else Path.cwd() / ".mdbookpdf-cache"


_ALIASES = {
    "page-size": "page_size",
    "pagesize": "page_size",
    "toc-depth": "toc_depth",
    "toc-title": "toc_title",
    "bookmark-depth": "bookmark_depth",
    "style": "styles",
    "stylesheet": "styles",
    "stylesheets": "styles",
    "highlight-style": "highlight_style",
    "cover-image": "cover_image",
    "inject-titles": "inject_titles",
    "max-image-pixels": "max_image_pixels",
    "template-dir": "template_dir",
    "templates": "template_dir",
    "lang": "language",
    "toc": "toc",
    "sections": "chapters",
    "nav": "chapters",
}


def find_config_file(source_dir: Path) -> Path | None:
    for name in CONFIG_FILENAMES:
        candidate = source_dir / name
        if candidate.is_file():
            return candidate
    return None


def load_config_file(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
    except (OSError, json.JSONDecodeError, yaml.YAMLError) as exc:
        raise MdBookPdfError(f"Cannot read config file {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise MdBookPdfError(f"Config file {path} must contain a mapping at the top level.")
    return data


def apply_config_mapping(config: BookConfig, data: dict[str, Any], base_dir: Path | None = None) -> BookConfig:
    """Apply a ``book.json``/``book.yml`` mapping onto ``config``. Unknown keys are ignored.

    Relative paths (output, cache, cover image) are resolved against ``base_dir``.
    """
    known = {f.name for f in fields(BookConfig)}
    diagram_fields = {f.name for f in fields(DiagramOptions)}
    for raw_key, value in data.items():
        key = _ALIASES.get(str(raw_key).lower(), str(raw_key).replace("-", "_").lower())
        if key in ("mermaid", "plantuml", "diagrams") and isinstance(value, dict):
            for sub_key, sub_value in value.items():
                name = str(sub_key).replace("-", "_").lower()
                if key != "diagrams" and not name.startswith(key):
                    name = f"{key}_{name}"
                if name in diagram_fields:
                    setattr(config.diagrams, name, sub_value)
            continue
        if key == "toc" and isinstance(value, (list, dict)):
            config.chapters = value if isinstance(value, list) else value.get("items")
            continue
        if key not in known or key in ("source_dir", "diagrams"):
            continue
        if key == "keywords" and isinstance(value, str):
            value = [k.strip() for k in value.split(",") if k.strip()]
        if key == "styles" and isinstance(value, str):
            value = [value]
        if key in ("output", "cache_dir", "keep_html") and value is not None:
            value = Path(value)
            if base_dir is not None and not value.is_absolute():
                value = base_dir / value
        if key in ("cover_image", "template_dir") and value and base_dir is not None and not Path(value).is_absolute():
            value = str(base_dir / value)
        setattr(config, key, value)
    return config
