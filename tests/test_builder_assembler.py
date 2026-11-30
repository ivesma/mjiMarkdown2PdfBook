"""End-to-end pipeline tests with a fake engine: discovery, rendering, grouping, merging,
links, bookmarks, page labels and metadata, without native PDF libraries."""

from io import BytesIO

from pypdf import PdfReader, PdfWriter

from mdbookpdf.assembler import Assembler, Metadata, OutlineEntry, Section
from mdbookpdf.builder import BookBuilder
from mdbookpdf.config import BookConfig
from mdbookpdf.engines.base import InternalLink, RenderResult

MM_TO_PT = 72 / 25.4


def build(tmp_path, docs, fake_engine, **cfg):
    config = BookConfig(source_dir=docs, output=tmp_path / "out.pdf", cache_dir=tmp_path / "cache",
                        title="Test Book", author="Tester", subject="Subj", keywords=["k1", "k2"], **cfg)
    builder = BookBuilder(config, engine=fake_engine)
    result = builder.build()
    return result, PdfReader(str(result.output)), builder


def outline_titles(reader, items=None, depth=0):
    out = []
    for item in reader.outline if items is None else items:
        if isinstance(item, list):
            out.extend(outline_titles(reader, item, depth + 1))
        else:
            out.append(("  " * depth) + item.title)
    return out


def test_full_pipeline_mixed_sizes_bookmarks_labels(tmp_path, make_tree, fake_engine):
    docs = make_tree({
        "index.md": "# Welcome\nSee [big](arch/big.md#details).\n",
        "arch/index.md": "# Architecture\n## Overview\n",
        "arch/big.md": "---\npage-size: A3\norientation: landscape\n---\n# Big Picture\n## Details\n",
        "arch/small.md": "# Small\n",
        "zz-appendix.md": "---\npage-size: Letter\n---\n# Appendix\n",
    })
    result, reader, _ = build(tmp_path, docs, fake_engine)

    # cover + toc + 5 docs, one page each in the fake engine
    assert result.pages == 7 and len(reader.pages) == 7
    assert result.sections == 4  # A4 | A3L | A4 | Letter
    sizes = [(round(float(p.mediabox.width) / MM_TO_PT), round(float(p.mediabox.height) / MM_TO_PT))
             for p in reader.pages]
    assert sizes == [(210, 297), (210, 297), (210, 297), (210, 297), (420, 297), (210, 297), (216, 279)]

    titles = outline_titles(reader)
    assert titles == ["Contents", "Welcome", "Architecture", "  Overview", "  Big Picture", "    Details",
                      "  Small", "Appendix"]

    assert reader.page_labels == ["Cover", "i", "1", "2", "3", "4", "5"]
    meta = reader.metadata
    assert meta.title == "Test Book" and meta.author == "Tester" and meta.subject == "Subj"
    assert meta["/Keywords"] == "k1, k2"
    assert reader.trailer["/Root"]["/PageMode"] == "/UseOutlines"
    assert reader.trailer["/Root"]["/Lang"] == "en"


def test_cross_section_links_point_to_right_page(tmp_path, make_tree, fake_engine):
    docs = make_tree({
        "a.md": "# A\n[to b](b.md#second)\n",
        "b.md": "---\norientation: landscape\n---\n# B\n## Second\n",
    })
    _, reader, _ = build(tmp_path, docs, fake_engine, cover=False)
    # page 0: toc, page 1: a, page 2: b (landscape)
    def link_targets(page_index):
        targets = []
        for annot in reader.pages[page_index].get("/Annots", []):
            annot = annot.get_object()
            if annot.get("/Subtype") == "/Link" and "/Dest" in annot:
                targets.append(reader.get_page_number(annot["/Dest"][0].get_object()))
        return targets
    assert link_targets(1) == [2]  # a -> b (other section)
    assert sorted(link_targets(0)) == [1, 2, 2]  # TOC: A, B, Second


def test_toc_page_numbers_and_depth(tmp_path, make_tree, fake_engine):
    docs = make_tree({"a.md": "# A\n## A2\n### A3\n", "b.md": "# B\n"})
    build(tmp_path, docs, fake_engine, toc_depth=2)
    toc_html = fake_engine.calls[-1]
    assert 'data-page="1"><span class="toc-text">A</span>' in toc_html
    assert ">A2<" in toc_html and ">A3<" not in toc_html
    assert 'data-page="2"><span class="toc-text">B</span>' in toc_html
    assert "counter-reset: page 1" in toc_html


def test_page_counter_continues_across_sections(tmp_path, make_tree, fake_engine):
    docs = make_tree({"a.md": "# A", "b.md": "---\npage-size: A3\n---\n# B", "c.md": "# C"})
    build(tmp_path, docs, fake_engine, cover=False, toc=False)
    starts = [call.split("counter-reset: page ")[1].split(";")[0] for call in fake_engine.calls]
    assert starts == ["1", "2", "3"]


def test_excluded_and_toc_false_documents(tmp_path, make_tree, fake_engine):
    docs = make_tree({"a.md": "# A", "b.md": "---\ndraft: true\n---\n# B", "c.md": "---\ntoc: false\n---\n# C"})
    result, reader, _ = build(tmp_path, docs, fake_engine, cover=False)
    assert result.documents == 2
    assert outline_titles(reader) == ["Contents", "A"]


def test_manifest_titles_and_group_nodes(tmp_path, make_tree, fake_engine):
    docs = make_tree({
        "toc.yml": "- name: Intro Chapter\n  href: intro.md\n- name: Part II\n  items:\n    - href: x.md\n",
        "intro.md": "# Introduction\n", "x.md": "# X\n",
    })
    _, reader, _ = build(tmp_path, docs, fake_engine, cover=False, toc=False)
    assert outline_titles(reader) == ["Intro Chapter", "Part II", "  X"]


def test_flat_outline(tmp_path, make_tree, fake_engine):
    docs = make_tree({"g/index.md": "# G", "g/a.md": "# A"})
    _, reader, _ = build(tmp_path, docs, fake_engine, cover=False, toc=False, outline="flat")
    assert outline_titles(reader) == ["G", "A"]


def test_non_utf8_file_warns_but_builds(tmp_path, make_tree, fake_engine):
    docs = make_tree({"a.md": b"# Caf\xe9\n"})
    result, _, builder = build(tmp_path, docs, fake_engine)
    assert any(p.code == "encoding" for p in builder.diagnostics.problems)
    assert result.output.is_file()


def test_keep_html_writes_sections(tmp_path, make_tree, fake_engine):
    docs = make_tree({"a.md": "# A"})
    build(tmp_path, docs, fake_engine, keep_html=tmp_path / "html")
    assert {p.name for p in (tmp_path / "html").iterdir()} == {"cover.html", "toc.html", "section-001.html"}


def test_sample_docs_build_with_fake_engine(tmp_path, fake_engine, monkeypatch):
    from conftest import SAMPLES
    from mdbookpdf import diagrams
    from mdbookpdf.cli import build_config

    monkeypatch.setattr(diagrams, "_which", lambda parts: None)  # no renderers in unit tests
    config = build_config(SAMPLES, None, {"output": tmp_path / "s.pdf", "cache_dir": tmp_path / "c"})
    builder = BookBuilder(config, engine=fake_engine)
    result = builder.build()
    codes = {p.code for p in builder.diagnostics.problems}
    assert codes <= {"mermaid-unavailable", "plantuml-unavailable"}, builder.diagnostics.problems
    reader = PdfReader(str(result.output))
    widths = {round(float(p.mediabox.width)) for p in reader.pages}
    assert len(widths) == 3  # A4, A3 landscape, Letter
    assert reader.metadata.title == "Platform Engineering Guide"


# -- assembler in isolation ------------------------------------------------------------

def blank_pdf(n, w=595, h=842):
    writer = PdfWriter()
    for _ in range(n):
        writer.add_blank_page(w, h)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_assembler_warns_on_broken_anchor_and_strips_sentinels(tmp_path, diagnostics):
    sentinel_pdf_writer = PdfWriter()
    sentinel_pdf_writer.add_blank_page(595, 842)
    from pypdf.annotations import Link
    sentinel_pdf_writer.add_annotation(0, Link(rect=(10, 10, 50, 50), url="https://mdbookpdf.invalid/anchor/x"))
    sentinel_pdf_writer.add_annotation(0, Link(rect=(60, 10, 90, 50), url="https://example.com"))
    buf = BytesIO()
    sentinel_pdf_writer.write(buf)
    sections = [
        Section("s1", RenderResult(buf.getvalue(), [(595, 842)], {"x": (0, 0, 800)},
                                   [InternalLink(0, (10, 10, 50, 50), "x"), InternalLink(0, (1, 1, 2, 2), "nope")],
                                   strip_uri_prefixes=("https://mdbookpdf.invalid/",))),
        Section("s2", RenderResult(blank_pdf(2), [(595, 842)] * 2, {"y": (1, 0, 700)}, [])),
    ]
    out = tmp_path / "a.pdf"
    pages = Assembler(diagnostics).assemble(sections, [OutlineEntry("Y", 1, "y"), OutlineEntry("Z", 1, "zz")],
                                            Metadata(title="T"), out)
    assert pages == 3
    reader = PdfReader(str(out))
    annots = [a.get_object() for a in reader.pages[0]["/Annots"]]
    uris = [a["/A"]["/URI"] for a in annots if "/A" in a]
    assert uris == ["https://example.com"]
    assert sum(1 for a in annots if "/Dest" in a) == 1
    assert {p.code for p in diagnostics.problems} == {"broken-anchor", "bookmark"}
    assert reader.outline[0].title == "Y" and reader.get_destination_page_number(reader.outline[0]) == 2
