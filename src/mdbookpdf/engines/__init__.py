"""PDF rendering engines."""

from __future__ import annotations

import logging

from mdbookpdf.diagnostics import MdBookPdfError
from mdbookpdf.engines.base import InternalLink, PdfEngine, RenderResult

log = logging.getLogger("mdbookpdf.engine")

__all__ = ["InternalLink", "PdfEngine", "RenderResult", "create_engine"]


def create_engine(name: str = "auto", *, offline: bool = False) -> PdfEngine:
    """Create the requested engine. ``auto`` tries WeasyPrint, then Playwright."""
    name = (name or "auto").lower()
    if name in ("weasyprint", "weasy"):
        from mdbookpdf.engines.weasyprint_engine import WeasyPrintEngine
        return WeasyPrintEngine(offline=offline)
    if name in ("playwright", "chromium", "chrome"):
        from mdbookpdf.engines.playwright_engine import PlaywrightEngine
        return PlaywrightEngine(offline=offline)
    if name != "auto":
        raise MdBookPdfError(f"Unknown engine {name!r}; use auto, weasyprint or playwright.")
    try:
        from mdbookpdf.engines.weasyprint_engine import WeasyPrintEngine
        return WeasyPrintEngine(offline=offline)
    except MdBookPdfError as weasy_error:
        log.warning("WeasyPrint unavailable, trying Playwright: %s", weasy_error)
        try:
            from mdbookpdf.engines.playwright_engine import PlaywrightEngine
            return PlaywrightEngine(offline=offline)
        except MdBookPdfError as pw_error:
            raise MdBookPdfError(f"No PDF engine available.\n- {weasy_error}\n- {pw_error}") from pw_error
