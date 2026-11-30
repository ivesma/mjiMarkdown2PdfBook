from pathlib import Path

from mdbookpdf.config import DiagramOptions
from mdbookpdf.diagrams import DiagramImage, DiagramService
from mdbookpdf.frontmatter import DocumentSettings
from mdbookpdf.markdown_renderer import first_strong_direction, preprocess


def render(make_tree, make_renderer, text, name="page.md", extra=None, **kw):
    files = {name: text, **(extra or {})}
    root = make_tree(files)
    docs = [root / f for f in files if f.endswith(".md")]
    renderer = make_renderer(root, docs, **kw)
    return renderer.render(root / name, text, DocumentSettings(), "Fallback Title")


# -- preprocessing -------------------------------------------------------------

def test_ado_mermaid_container_becomes_fence():
    out = preprocess("::: mermaid\ngraph TD; A-->B\n:::\n", Path("x.md"))
    assert out.splitlines() == ["```mermaid", "graph TD; A-->B", "```"]


def test_preprocess_leaves_code_fences_alone():
    text = "```\n::: mermaid\n[[_TOC_]]\n```\n"
    assert preprocess(text, Path("x.md")) == text


def test_ado_image_size_syntax():
    out = preprocess("![logo](img/logo.png =300x200) and ![b](b.png =120x)", Path("x.md"))
    assert "![logo](img/logo.png){width=300 height=200}" in out and "![b](b.png){width=120}" in out


def test_dialect_syntax_inside_inline_code_is_untouched():
    text = "Use `![x](a.png =300x)` or `[!INCLUDE [x](f.md)]` and ![y](b.png =10x)\n"
    out = preprocess(text, Path("x.md"), read_include=lambda p, d: "INCLUDED")
    assert "`![x](a.png =300x)`" in out and "`[!INCLUDE [x](f.md)]`" in out
    assert "![y](b.png){width=10}" in out and "INCLUDED" not in out


def test_ms_learn_image_and_moniker():
    text = '::: moniker range="azure-devops"\n:::image type="content" source="a.png" alt-text="Alt":::\n::: moniker-end\n'
    assert preprocess(text, Path("x.md")).strip() == "![Alt](a.png)"


# -- GFM features -----------------------------------------------------------------

def test_headings_get_prefixed_unique_ids(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "# Title\n## Setup\n## Setup\n### Ünïcode 日本\n")
    assert [h.anchor for h in doc.headings] == ["doc-page--title", "doc-page--setup", "doc-page--setup-1",
                                                "doc-page--ünïcode-日本"]
    assert 'id="doc-page--setup-1"' in doc.html
    assert doc.title == "Title"


def test_custom_heading_id_via_attrs(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "{#custom}\n## Heading\n")
    assert doc.headings[-1].anchor == "doc-page--custom"


def test_title_injected_when_no_h1(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "Some text\n\n## Part\n")
    assert doc.html.startswith('<h1 id="doc-page--fallback-title" class="injected-title">Fallback Title</h1>')
    assert doc.headings[0].level == 1


def test_no_injection_when_disabled(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "## Part\n", inject_titles=False)
    assert "injected-title" not in doc.html and doc.title == "Fallback Title"


def test_tables_strikethrough_and_autolinks(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "| a | b |\n|:-|-:|\n| 1 | 2 |\n\n~~old~~ https://example.com README.md\n")
    assert "<table>" in doc.html and 'style="text-align:right"' in doc.html
    assert "<s>old</s>" in doc.html
    assert '<a href="https://example.com"' in doc.html
    assert "http://README.md" not in doc.html  # no fuzzy linkify of file names


def test_footnotes_are_namespaced_per_document(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "Text[^1]\n\n[^1]: Note\n")
    assert 'id="fn-doc-page-1"' in doc.html and 'href="#fn-doc-page-1"' in doc.html


def test_task_lists(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "- [x] done\n- [ ] todo\n- plain\n")
    assert '<ul class="contains-task-list">' in doc.html
    assert '<span class="task-box checked"></span> done' in doc.html
    assert '<span class="task-box"></span> todo' in doc.html


def test_gfm_alerts(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "> [!WARNING]\n> Careful **now**\n\n> plain quote\n")
    assert '<blockquote class="alert alert-warning">' in doc.html
    assert '<p class="alert-title">Warning</p>' in doc.html
    assert "<p>Careful <strong>now</strong></p>" in doc.html
    assert "<blockquote>\n<p>plain quote</p>" in doc.html


def test_definition_lists_and_blockquotes(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "Term\n: Definition\n")
    assert "<dl>" in doc.html and "<dd>Definition</dd>" in doc.html


def test_code_highlighting(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "```python\nprint('x')\n```\n\n```unknownlang\na < b\n```\n")
    assert '<pre class="highlight"><code class="language-python"><span class="nb">print</span>' in doc.html
    assert "a &lt; b" in doc.html


def test_rtl_paragraph_detection(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "مرحبا بالعالم\n\nHello\n\n- שלום\n")
    assert '<p dir="rtl">مرحبا بالعالم</p>' in doc.html
    assert "<p>Hello</p>" in doc.html
    assert '<li dir="rtl">' in doc.html
    assert first_strong_direction("123 abc") == "ltr" and first_strong_direction("123") is None


def test_unicode_content_preserved(make_tree, make_renderer):
    text = "# 多言語\n\nFrançais, Deutsch ß, Español ñ, 中文, 日本語, 한국어, हिन्दी, עברית, العربية\n"
    doc = render(make_tree, make_renderer, text)
    for word in ("Français", "ß", "ñ", "中文", "日本語", "한국어", "हिन्दी", "עברית", "العربية"):
        assert word in doc.html


# -- Links and images --------------------------------------------------------------

def test_cross_document_links_rewritten(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "[a](<other.md#Deep Dive>) [b](#local) [c](https://x.org)",
                 extra={"other.md": "# Other\n## Deep Dive\n"})
    assert 'href="#doc-other--deep-dive"' in doc.html
    assert 'href="#doc-page--local"' in doc.html
    assert 'href="https://x.org" class="external"' in doc.html


def test_raw_html_links_and_images_rewritten(make_tree, make_renderer):
    from PIL import Image
    root = make_tree({"img/x.png": b""})
    Image.new("RGB", (4, 4)).save(root / "img/x.png")
    doc = render(make_tree, make_renderer, '<img src="img/x.png" width="10">\n\n<a href="other.md">o</a>\n',
                 extra={"other.md": "# O"})
    assert (root / "img/x.png").resolve().as_uri() in doc.html
    assert 'href="#doc-other"' in doc.html


def test_missing_image_placeholder(make_tree, make_renderer, diagnostics):
    doc = render(make_tree, make_renderer, "![Alt text](missing.png)")
    assert '<span class="missing-image" title="missing.png">Image not available: Alt text</span>' in doc.html
    assert diagnostics.problems[0].code == "missing-image"


def test_ado_page_toc_and_subpages(make_tree, make_renderer):
    from mdbookpdf.markdown_renderer import SubPage
    root = make_tree({"page.md": "x"})
    renderer = make_renderer(root, [root / "page.md"])
    doc = renderer.render(root / "page.md", "# T\n\n[[_TOC_]]\n\n## One\n### Two\n\n[[_TOSP_]]\n",
                          DocumentSettings(), "T", [SubPage("Child", "doc-child")])
    assert '<li class="page-toc-level-1"><a href="#doc-page--one">One</a></li>' in doc.html
    assert '<li class="page-toc-level-2"><a href="#doc-page--two">Two</a></li>' in doc.html
    assert '<ul class="subpages-list"><li><a href="#doc-child">Child</a></li></ul>' in doc.html


def test_include_directive(make_tree, make_renderer):
    doc = render(make_tree, make_renderer, "[!INCLUDE [x](inc/part.md)]\n",
                 extra={"inc/part.md": "---\ntitle: ignored\n---\n**Included** text"})
    assert "<strong>Included</strong> text" in doc.html


# -- Diagrams ------------------------------------------------------------------------

def test_diagram_fence_becomes_figure(make_tree, make_renderer, monkeypatch, tmp_path):
    png = tmp_path / "d.png"
    png.write_bytes(b"x")
    monkeypatch.setattr(DiagramService, "render",
                        lambda self, lang, src, origin: DiagramImage(png, "mermaid", 320.0))
    doc = render(make_tree, make_renderer, "```mermaid\ngraph TD; A-->B\n```\n")
    assert '<figure class="diagram diagram-mermaid">' in doc.html
    assert png.resolve().as_uri() in doc.html and 'style="width: 320px"' in doc.html


def test_diagram_fallback_when_renderer_missing(make_tree, make_renderer, monkeypatch, diagnostics):
    from mdbookpdf import diagrams
    monkeypatch.setattr(diagrams, "_which", lambda parts: None)
    doc = render(make_tree, make_renderer, "```plantuml\nA -> B\n```\n",
                 options=DiagramOptions(plantuml_mode="command"))
    assert '<div class="diagram-unavailable">' in doc.html and "A -&gt; B" in doc.html
    assert diagnostics.problems[0].code == "plantuml-unavailable"
