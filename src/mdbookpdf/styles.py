"""Find stylesheets and generate syntax-highlighting CSS.

``--style corporate.css`` is looked up in this order:

1. as given (absolute, or relative to the current directory)
2. relative to the source folder
3. in ``<source>/styles/``
4. among the themes bundled with mdbookpdf (``default``, ``corporate``, ``dark``)

The ``.css`` extension is optional. A theme can choose its Pygments code
colours with a comment such as ``/* mdbookpdf: highlight-style=monokai */``.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

from pygments.formatters import HtmlFormatter
from pygments.styles import get_all_styles

from mdbookpdf.diagnostics import MdBookPdfError

_DIRECTIVE_RE = re.compile(r"mdbookpdf:\s*highlight-style\s*=\s*([\w\-]+)")
DEFAULT_HIGHLIGHT = "friendly"


def builtin_styles_dir() -> Path:
    return Path(str(resources.files("mdbookpdf") / "styles"))


def builtin_themes() -> list[str]:
    return sorted(p.stem for p in builtin_styles_dir().glob("*.css") if p.stem != "base")


def resolve_style(name: str, source_dir: Path) -> Path:
    raw = Path(name)
    names = [raw] if raw.suffix.lower() == ".css" else [raw.with_suffix(".css"), raw]
    candidates: list[Path] = []
    for n in names:
        candidates += [n, source_dir / n, source_dir / "styles" / n, builtin_styles_dir() / n.name]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise MdBookPdfError(
        f"Stylesheet {name!r} not found. Looked in the current folder, {source_dir}, "
        f"{source_dir / 'styles'} and the built-in themes ({', '.join(builtin_themes())}).")


def resolve_styles(names: list[str], source_dir: Path) -> list[Path]:
    """Return ``base.css`` followed by the requested themes; ``default.css`` if none are requested."""
    paths = [builtin_styles_dir() / "base.css"]
    for name in (names or ["default"]):
        path = resolve_style(name, source_dir)
        if path not in paths:
            paths.append(path)
    return paths


def highlight_style_from(paths: list[Path], explicit: str | None = None) -> str:
    available = set(get_all_styles())
    if explicit:
        if explicit not in available:
            raise MdBookPdfError(f"Unknown highlight style {explicit!r}. Try one of: "
                                 f"{', '.join(sorted(available))}")
        return explicit
    chosen = DEFAULT_HIGHLIGHT
    for path in paths:
        match = _DIRECTIVE_RE.search(path.read_text(encoding="utf-8", errors="replace"))
        if match and match.group(1) in available:
            chosen = match.group(1)
    return chosen


def pygments_css(style: str) -> str:
    return HtmlFormatter(style=style).get_style_defs(".highlight")
