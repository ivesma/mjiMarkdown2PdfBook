"""WeasyPrint engine (preferred).

Each section goes through WeasyPrint's ``Document`` API, which exposes the
exact position of every anchor and link on every page. Internal link
annotations are taken out before writing and recreated by the assembler
after merging, so links that cross sections (including from the table of
contents) work too.
"""

from __future__ import annotations

import logging
from typing import Any

from mdbookpdf.diagnostics import MdBookPdfError
from mdbookpdf.engines.base import InternalLink, PdfEngine, RenderResult

log = logging.getLogger("mdbookpdf.engine.weasyprint")
PX_TO_PT = 0.75  # WeasyPrint lays out in CSS px (1/96 in); PDF uses points (1/72 in).


def load_weasyprint() -> Any:
    """Import WeasyPrint, turning a missing native library into a clear error."""
    try:
        import weasyprint  # noqa: PLC0415
    except (ImportError, OSError) as exc:
        raise MdBookPdfError(
            "WeasyPrint could not be loaded. It needs the Pango text library: on Linux install "
            "'libpango-1.0-0 libpangoft2-1.0-0', on macOS 'brew install pango', on Windows install the "
            "GTK runtime or MSYS2 'mingw-w64-ucrt-x86_64-pango' and set WEASYPRINT_DLL_DIRECTORIES. "
            f"Alternatively use --engine playwright. ({str(exc).strip().splitlines()[-1]})") from exc
    return weasyprint


class _QuietWeasyFilter(logging.Filter):
    """Turn WeasyPrint's CSS-support chatter down to DEBUG; keep real failures."""

    NOISY = ("Ignored `", "Invalid or unsupported", "Unsupported", "Expected a media type", "unknown at-rule")

    def filter(self, record: logging.LogRecord) -> bool:
        message = str(record.msg)
        if any(message.startswith(prefix) for prefix in self.NOISY):
            record.levelno, record.levelname = logging.DEBUG, "DEBUG"
            return logging.getLogger("mdbookpdf").isEnabledFor(logging.DEBUG)
        return True


class WeasyPrintEngine(PdfEngine):
    name = "weasyprint"

    def __init__(self, *, offline: bool = False, timeout: int = 15) -> None:
        self._wp = load_weasyprint()
        from weasyprint.text.fonts import FontConfiguration  # noqa: PLC0415

        self._font_config = FontConfiguration()
        self._image_cache: dict = {}
        self._fetcher = self._make_fetcher(offline, timeout)
        weasy_logger = logging.getLogger("weasyprint")
        if not any(isinstance(f, _QuietWeasyFilter) for f in weasy_logger.filters):
            weasy_logger.addFilter(_QuietWeasyFilter())

    @property
    def version(self) -> str:
        return getattr(self._wp, "__version__", "unknown")

    def _make_fetcher(self, offline: bool, timeout: int) -> Any:
        try:
            from weasyprint.urls import URLFetcher  # noqa: PLC0415 - WeasyPrint >= 68
        except ImportError:
            from weasyprint import default_url_fetcher  # noqa: PLC0415

            def fetch(url: str) -> Any:
                if offline and url.startswith(("http:", "https:")):
                    raise ValueError(f"offline mode: not fetching {url}")
                return default_url_fetcher(url, timeout=timeout)
            return fetch

        class _Fetcher(URLFetcher):
            def fetch(self, url: str, headers: Any = None) -> Any:  # type: ignore[override]
                if offline and url.startswith(("http:", "https:")):
                    raise ValueError(f"offline mode: not fetching {url}")
                return super().fetch(url, headers)

        return _Fetcher(timeout=timeout)

    def render(self, html: str, base_url: str, *, anchor_texts: dict[str, str] | None = None,
               label: str = "section") -> RenderResult:
        log.debug("Rendering %s with WeasyPrint", label)
        document = self._wp.HTML(string=html, base_url=base_url, url_fetcher=self._fetcher).render(
            font_config=self._font_config, presentational_hints=True, cache=self._image_cache)
        page_sizes: list[tuple[float, float]] = []
        anchors: dict[str, tuple[int, float, float]] = {}
        links: list[InternalLink] = []
        for index, page in enumerate(document.pages):
            height = page.height * PX_TO_PT
            page_sizes.append((page.width * PX_TO_PT, height))
            for name, position in page.anchors.items():
                anchors.setdefault(name, (index, position[0] * PX_TO_PT, height - position[1] * PX_TO_PT))
            external = []
            for link in page.links:
                link_type, target, rect = link[0], link[1], link[2]
                if link_type == "internal":
                    x1, y1, x2, y2 = (float(v) for v in rect[:4])
                    links.append(InternalLink(index, (x1 * PX_TO_PT, height - y2 * PX_TO_PT,
                                                      x2 * PX_TO_PT, height - y1 * PX_TO_PT), target))
                else:
                    external.append(link)
            page.links[:] = external
        pdf = document.write_pdf()
        return RenderResult(pdf=pdf, page_sizes=page_sizes, anchors=anchors, links=links)
