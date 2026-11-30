"""End-to-end tests with the real WeasyPrint engine.

Skipped automatically when WeasyPrint's native libraries (Pango) are not
installed. They run in Docker and in the Linux CI job.
"""

from __future__ import annotations

import os
import shutil

import pytest
from pypdf import PdfReader

from conftest import SAMPLES, weasyprint_available
from mdbookpdf.builder import BookBuilder
from mdbookpdf.cli import build_config

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not weasyprint_available(), reason="WeasyPrint native libraries not available"),
]

MM_TO_PT = 72 / 25.4


@pytest.fixture(scope="module")
def sample_book(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("book")
    overrides = {"output": out_dir / "sample.pdf", "cache_dir": out_dir / "cache", "keep_html": out_dir / "html"}
    if os.environ.get("MDBOOKPDF_TEST_NO_DIAGRAMS"):
        overrides["enabled"] = False
    builder = BookBuilder(build_config(SAMPLES, None, overrides))
    result = builder.build()
    return result, PdfReader(str(result.output)), builder


def test_sample_book_structure(sample_book):
    result, reader, builder = sample_book
    assert result.pages == len(reader.pages) > 8
    allowed = {"mermaid-unavailable", "plantuml-unavailable"}
    assert {p.code for p in builder.diagnostics.problems} <= allowed, builder.diagnostics.problems


def test_mixed_page_sizes(sample_book):
    _, reader, _ = sample_book
    sizes = {(round(float(p.mediabox.width) / MM_TO_PT), round(float(p.mediabox.height) / MM_TO_PT))
             for p in reader.pages}
    assert {(210, 297), (420, 297), (216, 279)} <= sizes


def test_bookmarks_and_metadata(sample_book):
    _, reader, _ = sample_book
    titles = []

    def walk(items):
        for item in items:
            if isinstance(item, list):
                walk(item)
            else:
                titles.append(item.title)
    walk(reader.outline)
    for expected in ("Contents", "Welcome", "Installation", "System Landscape", "Glossary", "日本語のドキュメント",
                     "دليل باللغة العربية", "Wiki Features"):
        assert expected in titles
    meta = reader.metadata
    assert meta.title == "Platform Engineering Guide"
    assert meta.author == "Martin Ives"
    assert "mermaid" in meta["/Keywords"]
    assert meta.subject.startswith("Platform engineering")


def test_text_is_searchable_unicode(sample_book):
    _, reader, _ = sample_book
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    for sample in ("Platform Engineering Guide", "größeren", "murciélago", "欢迎阅读平台工程指南",
                   "プラットフォーム", "플랫폼", "Installation"):
        assert sample in text, sample


def test_fonts_are_embedded(sample_book):
    _, reader, _ = sample_book
    checked = 0
    for page in reader.pages:
        fonts = page.get("/Resources", {}).get("/Font", {})
        for ref in fonts.values():
            font = ref.get_object()
            descendants = font.get("/DescendantFonts")
            descriptor = (descendants[0].get_object() if descendants else font).get("/FontDescriptor")
            if descriptor is None:
                continue
            descriptor = descriptor.get_object()
            assert any(k in descriptor for k in ("/FontFile", "/FontFile2", "/FontFile3")), font.get("/BaseFont")
            checked += 1
    assert checked > 0


def test_links_internal_and_external(sample_book):
    _, reader, _ = sample_book
    internal = external = 0
    for page in reader.pages:
        for annot in page.get("/Annots", []) or []:
            annot = annot.get_object()
            if annot.get("/Subtype") != "/Link":
                continue
            if "/Dest" in annot:
                internal += 1
            elif "/A" in annot and "/URI" in annot["/A"]:
                external += 1
    assert internal > 20  # TOC entries + cross-document links
    assert external >= 2


def test_page_labels(sample_book):
    _, reader, _ = sample_book
    labels = reader.page_labels
    assert labels[0] == "Cover" and labels[1] == "i" and labels[labels.index("i") + 1] in ("ii", "1")
    assert "1" in labels


@pytest.mark.skipif(not shutil.which("mmdc"), reason="Mermaid CLI not installed")
def test_mermaid_diagrams_rendered(sample_book):
    result, _, builder = sample_book
    assert result.diagrams_rendered >= 3
    assert not any(p.code.startswith("mermaid") for p in builder.diagnostics.problems)
