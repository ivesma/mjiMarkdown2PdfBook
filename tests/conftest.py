from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter

from mdbookpdf.config import DiagramOptions
from mdbookpdf.diagnostics import Diagnostics
from mdbookpdf.diagrams import DiagramService
from mdbookpdf.engines.base import InternalLink, PdfEngine, RenderResult
from mdbookpdf.images import ImageProcessor
from mdbookpdf.links import LinkResolver
from mdbookpdf.markdown_renderer import MarkdownRenderer

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "docs"


def write_tree(root: Path, files: dict[str, str | bytes]) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return root


@pytest.fixture
def make_tree(tmp_path: Path):
    def _make(files: dict[str, str | bytes]) -> Path:
        return write_tree(tmp_path / "docs", files)
    return _make


@pytest.fixture
def diagnostics() -> Diagnostics:
    return Diagnostics()


@pytest.fixture
def make_renderer(tmp_path: Path, diagnostics: Diagnostics):
    def _make(source_dir: Path, docs: list[Path], options: DiagramOptions | None = None,
              inject_titles: bool = True) -> MarkdownRenderer:
        resolver = LinkResolver(source_dir, docs, diagnostics)
        images = ImageProcessor(source_dir, tmp_path / "cache", diagnostics)
        diagrams = DiagramService(options or DiagramOptions(), tmp_path / "cache", diagnostics)
        return MarkdownRenderer(source_dir, resolver, images, diagrams, diagnostics, inject_titles=inject_titles)
    return _make


_SIZE_RE = re.compile(r"@page \{ size: ([\d.]+)mm ([\d.]+)mm; \}")
_ARTICLE_RE = re.compile(r'<article class="document[^"]*" id="([^"]+)"')
_ID_RE = re.compile(r'\bid="([^"]+)"')
_HREF_RE = re.compile(r'href="#([^"]+)"')


class FakeEngine(PdfEngine):
    """A PDF engine stand-in for tests, so the pipeline runs without Pango.

    It produces one blank page per <article> (or one page for the cover/TOC),
    at the size the section CSS asks for, and reports anchors and links on the
    page where they appear in the markup.
    """

    name = "fake"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def render(self, html: str, base_url: str, *, anchor_texts=None, label: str = "section") -> RenderResult:
        self.calls.append(html)
        size = _SIZE_RE.search(html)
        width_pt = float(size.group(1)) * 72 / 25.4 if size else 595.0
        height_pt = float(size.group(2)) * 72 / 25.4 if size else 842.0
        body = html.split("<body", 1)[1]
        chunks = re.split(r'(?=<article class="document)', body)
        pages = [c for c in chunks if c.startswith("<article")] or [body]
        writer = PdfWriter()
        anchors: dict[str, tuple[int, float, float]] = {}
        links: list[InternalLink] = []
        for index, chunk in enumerate(pages):
            writer.add_blank_page(width_pt, height_pt)
            for anchor in _ID_RE.findall(chunk):
                anchors.setdefault(anchor, (index, 50.0, height_pt - 50))
            for n, target in enumerate(_HREF_RE.findall(chunk)):
                links.append(InternalLink(index, (50, 700 - n * 12, 200, 710 - n * 12), target))
        buffer = BytesIO()
        writer.write(buffer)
        return RenderResult(pdf=buffer.getvalue(), page_sizes=[(width_pt, height_pt)] * len(pages),
                            anchors=anchors, links=links)


@pytest.fixture
def fake_engine() -> FakeEngine:
    return FakeEngine()


def weasyprint_available() -> bool:
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):
        return False
    return True
