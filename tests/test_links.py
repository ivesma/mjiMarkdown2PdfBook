from mdbookpdf.links import LinkResolver, is_external


def make(root, diagnostics, files=("index.md", "guide/setup.md", "guide/Page Name.md")):
    for f in files:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("x", encoding="utf-8")
    return LinkResolver(root, [root / f for f in files], diagnostics)


def test_external_links_untouched(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    for href in ("https://example.com/a?b#c", "mailto:a@b.c", "ftp://x"):
        assert r.resolve(href, tmp_path / "index.md") == href
    assert is_external("https://x") and not is_external("C:\\docs\\a.md") and not is_external("a.md")


def test_doc_ids_are_unique_and_stable(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    assert r.doc_id(tmp_path / "index.md") == "doc-index"
    assert r.doc_id(tmp_path / "guide/setup.md") == "doc-guide-setup"


def test_same_document_fragment(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    assert r.resolve("#My Section", tmp_path / "index.md") == "#doc-index--my-section"


def test_relative_markdown_link_with_fragment(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    assert r.resolve("guide/setup.md#Install Steps", tmp_path / "index.md") == "#doc-guide-setup--install-steps"
    assert r.resolve("../index.md", tmp_path / "guide/setup.md") == "#doc-index"


def test_ado_wiki_absolute_link_without_extension(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    assert r.resolve("/guide/setup", tmp_path / "index.md") == "#doc-guide-setup"
    assert r.resolve("/guide/Page-Name", tmp_path / "index.md") == "#" + r.doc_id(tmp_path / "guide/Page Name.md")


def test_url_encoded_link(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    assert r.resolve("guide/Page%20Name.md", tmp_path / "index.md") == "#" + r.doc_id(tmp_path / "guide/Page Name.md")


def test_known_custom_anchor_is_kept_verbatim(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    r.known_anchors["doc-guide-setup"] = {"CustomID"}
    assert r.resolve("guide/setup.md#CustomID", tmp_path / "index.md") == "#doc-guide-setup--CustomID"


def test_local_non_markdown_file_becomes_file_uri(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    (tmp_path / "data.csv").write_text("a,b", encoding="utf-8")
    assert r.resolve("data.csv", tmp_path / "index.md").startswith("file:")


def test_broken_link_warns(tmp_path, diagnostics):
    r = make(tmp_path, diagnostics)
    assert r.resolve("nowhere.md", tmp_path / "index.md") == "nowhere.md"
    assert diagnostics.problems[0].code == "broken-link"
