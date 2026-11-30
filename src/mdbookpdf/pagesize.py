"""Page size and orientation handling.

Every page geometry is reduced to explicit millimetre dimensions so it can be
emitted as ``@page { size: <w>mm <h>mm }``. That works the same way in
WeasyPrint and Chromium, and it lets us group consecutive documents that
share a geometry into a single render pass.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from mdbookpdf.diagnostics import MdBookPdfError

# Portrait dimensions in millimetres (width, height).
PAGE_SIZES_MM: dict[str, tuple[float, float]] = {
    "A0": (841, 1189),
    "A1": (594, 841),
    "A2": (420, 594),
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
    "A6": (105, 148),
    "B3": (353, 500),
    "B4": (250, 353),
    "B5": (176, 250),
    "LETTER": (215.9, 279.4),
    "LEGAL": (215.9, 355.6),
    "TABLOID": (279.4, 431.8),
    "LEDGER": (279.4, 431.8),
    "EXECUTIVE": (184.15, 266.7),
}

_UNIT_TO_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72, "px": 25.4 / 96}
_CUSTOM_RE = re.compile(
    r"^\s*(?P<w>\d+(?:\.\d+)?)\s*(?P<wu>mm|cm|in|pt|px)\s*(?:x|\s)\s*"
    r"(?P<h>\d+(?:\.\d+)?)\s*(?P<hu>mm|cm|in|pt|px)\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PageGeometry:
    """A concrete page size. ``width_mm``/``height_mm`` already reflect orientation."""

    name: str
    width_mm: float
    height_mm: float

    @property
    def orientation(self) -> str:
        return "landscape" if self.width_mm > self.height_mm else "portrait"

    @property
    def key(self) -> tuple[float, float]:
        return (round(self.width_mm, 2), round(self.height_mm, 2))

    @property
    def css_size(self) -> str:
        return f"{_fmt(self.width_mm)}mm {_fmt(self.height_mm)}mm"

    def describe(self) -> str:
        return f"{self.name} {self.orientation}"


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def parse_page_geometry(size: str | None = None, orientation: str | None = None,
                        default: PageGeometry | None = None) -> PageGeometry:
    """Build a :class:`PageGeometry` from a size name or custom size and an orientation.

    ``size`` may be a name (``A4``, ``letter``), a name with an orientation
    (``A3 landscape``), or explicit dimensions (``210mm 297mm``, ``8.5in x 11in``).
    Any part left out is taken from ``default``, or A4 portrait if there is none.
    """
    base = default or PageGeometry("A4", *PAGE_SIZES_MM["A4"])
    name, width, height = base.name, base.width_mm, base.height_mm
    explicit_orientation: str | None = None

    if size is not None and str(size).strip():
        text = str(size).strip()
        for word in ("landscape", "portrait"):
            if re.search(rf"\b{word}\b", text, re.IGNORECASE):
                explicit_orientation = word
                text = re.sub(rf"\b{word}\b", "", text, flags=re.IGNORECASE).strip()
        if text:
            custom = _CUSTOM_RE.match(text)
            if custom:
                width = float(custom["w"]) * _UNIT_TO_MM[custom["wu"].lower()]
                height = float(custom["h"]) * _UNIT_TO_MM[custom["hu"].lower()]
                name = "custom"
            else:
                key = text.upper().replace(" ", "")
                if key not in PAGE_SIZES_MM:
                    known = ", ".join(sorted(PAGE_SIZES_MM))
                    raise MdBookPdfError(
                        f"Unknown page size {size!r}. Use one of {known} or explicit "
                        "dimensions such as '210mm 297mm'.")
                name = key if key.startswith(("A", "B")) else key.capitalize()
                width, height = PAGE_SIZES_MM[key]
                # A named size starts portrait unless an orientation is given.
                if explicit_orientation is None and orientation is None:
                    explicit_orientation = "portrait"

    if orientation is not None and str(orientation).strip():
        value = str(orientation).strip().lower()
        if value not in ("portrait", "landscape"):
            raise MdBookPdfError(f"Unknown orientation {orientation!r}; use portrait or landscape.")
        explicit_orientation = value

    if explicit_orientation == "landscape" and width < height or explicit_orientation == "portrait" and width > height:
        width, height = height, width
    return PageGeometry(name, width, height)
