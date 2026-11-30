"""Playwright + Chromium print-to-PDF engine (fallback).

Chromium does not report where anchors land in its PDF output, so:

* links to headings are rewritten to sentinel URLs before printing; their
  link annotations are found in the PDF and turned into internal links;
* each heading's page is found by searching the extracted page text.

Bookmarks, table-of-contents page numbers and cross-section links therefore
all work, with destinations at the top of the right page. Running headers and
footers need Chromium 131 or later (support for CSS ``@page`` margin boxes).
"""

from __future__ import annotations

import logging
import re
import tempfile
import unicodedata
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from pypdf import PdfReader

from mdbookpdf.diagnostics import MdBookPdfError
from mdbookpdf.engines.base import InternalLink, PdfEngine, RenderResult

log = logging.getLogger("mdbookpdf.engine.playwright")
SENTINEL = "https://mdbookpdf.invalid/anchor/"
_HREF_RE = re.compile(r'href="#([^"]+)"')


def _normalise(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


class PlaywrightEngine(PdfEngine):
    name = "playwright"
    # Chromium has no leader(): show the page number as a right-floated span instead.
    extra_css = (".book-toc a::after { content: none !important; } "
                 ".book-toc .toc-page { display: inline !important; float: right; }")

    def __init__(self, *, offline: bool = False) -> None:
        try:
            from playwright.sync_api import sync_playwright  # noqa: PLC0415
        except ImportError as exc:
            raise MdBookPdfError(
                "Playwright is not installed. Run: pip install 'mdbookpdf[playwright]' && "
                "playwright install chromium") from exc
        self._workdir = Path(tempfile.mkdtemp(prefix="mdbookpdf-pw-"))
        self._offline = offline
        self._counter = 0
        try:
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(args=["--no-sandbox"])
        except Exception as exc:  # noqa: BLE001 - Playwright raises its own error types
            raise MdBookPdfError(f"Could not start Chromium via Playwright ({exc}). "
                                 "Run 'playwright install chromium'.") from exc

    @property
    def version(self) -> str:
        return f"Chromium {self._browser.version}"

    def render(self, html: str, base_url: str, *, anchor_texts: dict[str, str] | None = None,
               label: str = "section") -> RenderResult:
        anchor_texts = anchor_texts or {}
        known = set(anchor_texts)

        def to_sentinel(match: re.Match[str]) -> str:
            target = match.group(1)
            # Same-document footnote links etc. stay native; heading links go via the sentinel.
            if target in known or not target.startswith(("fn", "fnref")):
                return f'href="{SENTINEL}{quote(target, safe="")}"'
            return match.group(0)

        self._counter += 1
        html_path = self._workdir / f"section-{self._counter}.html"
        html_path.write_text(_HREF_RE.sub(to_sentinel, html), encoding="utf-8")
        page = self._browser.new_page()
        try:
            if self._offline:
                page.route(re.compile(r"^https?://(?!mdbookpdf\.invalid)"), lambda route: route.abort())
            page.goto(html_path.as_uri(), wait_until="load")
            page.emulate_media(media="print")
            pdf = page.pdf(prefer_css_page_size=True, print_background=True)
        finally:
            page.close()
        return self._analyse(pdf, anchor_texts)

    def _analyse(self, pdf: bytes, anchor_texts: dict[str, str]) -> RenderResult:
        reader = PdfReader(BytesIO(pdf))
        page_sizes: list[tuple[float, float]] = []
        links: list[InternalLink] = []
        texts: list[str] = []
        for index, page in enumerate(reader.pages):
            box = page.mediabox
            page_sizes.append((float(box.width), float(box.height)))
            texts.append(_normalise(page.extract_text() or ""))
            for annot_ref in page.get("/Annots", []) or []:
                annot: Any = annot_ref.get_object()
                action = annot.get("/A")
                uri = str(action.get_object().get("/URI", "")) if action is not None else ""
                if annot.get("/Subtype") == "/Link" and uri.startswith(SENTINEL):
                    x1, y1, x2, y2 = (float(v) for v in annot["/Rect"])
                    links.append(InternalLink(index, (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                                              unquote(uri[len(SENTINEL):])))
        anchors: dict[str, tuple[int, float, float]] = {}
        cursor = 0
        for anchor, text in anchor_texts.items():
            needle = _normalise(text)
            found = next((i for i in range(cursor, len(texts)) if needle and needle in texts[i]), None)
            page_index = cursor if found is None else found
            cursor = page_index
            height = page_sizes[page_index][1] if page_sizes else 0
            anchors[anchor] = (page_index, 0.0, height)
        return RenderResult(pdf=pdf, page_sizes=page_sizes, anchors=anchors, links=links,
                            strip_uri_prefixes=(SENTINEL,))

    def close(self) -> None:
        try:
            self._browser.close()
            self._playwright.stop()
        except Exception:  # noqa: BLE001
            log.debug("Error closing Playwright", exc_info=True)
