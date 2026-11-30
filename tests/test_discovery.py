import json

import pytest

from mdbookpdf.diagnostics import Diagnostics, MdBookPdfError
from mdbookpdf.discovery import build_book_tree


def rels(tree, root):
    return [p.relative_to(root.resolve()).as_posix() for p in tree.documents()]


def test_natural_order_index_first_and_recursion(make_tree, diagnostics):
    root = make_tree({
        "README.md": "# Home",
        "10-deploy.md": "x",
        "2-setup.md": "x",
        "guide/index.md": "# Guide",
        "guide/b.md": "x",
        "guide/a.md": "x",
        "notes.txt": "ignored",
        ".git/config.md": "hidden",
        "node_modules/pkg/readme.md": "ignored",
    })
    tree = build_book_tree(root, diagnostics)
    assert rels(tree, root) == ["README.md", "2-setup.md", "10-deploy.md", "guide/index.md", "guide/a.md", "guide/b.md"]
    guide = tree.children[-1]
    assert guide.title == "Guide" and [c.title for c in guide.children] == ["A", "B"]


def test_index_preferred_over_readme(make_tree, diagnostics):
    root = make_tree({"index.md": "i", "README.md": "r", "z.md": "z"})
    assert rels(build_book_tree(root, diagnostics), root) == ["index.md", "README.md", "z.md"]


def test_ado_order_file_and_page_folder_pairing(make_tree, diagnostics):
    root = make_tree({
        ".order": "Zeta\nAlpha\nMissing\n",
        "Alpha.md": "a",
        "Zeta.md": "z",
        "Zeta/Child-Two.md": "c2",
        "Zeta/Child-One.md": "c1",
        "Beta.md": "b",
    })
    tree = build_book_tree(root, diagnostics)
    assert rels(tree, root) == ["Zeta.md", "Zeta/Child-One.md", "Zeta/Child-Two.md", "Alpha.md", "Beta.md"]
    assert tree.children[0].title == "Zeta"
    assert [c.title for c in tree.children[0].children] == ["Child One", "Child Two"]
    assert any(p.code == "order" and "Missing" in p.message for p in diagnostics.problems)


def test_alpha_order_ignores_order_file(make_tree, diagnostics):
    root = make_tree({".order": "b\na\n", "a.md": "", "b.md": ""})
    assert rels(build_book_tree(root, diagnostics, order="alpha"), root) == ["a.md", "b.md"]


def test_toc_yml_manifest(make_tree, diagnostics):
    root = make_tree({
        "toc.yml": "- name: Start\n  href: intro.md\n- name: Part One\n  items:\n    - href: part/b.md\n"
                   "    - href: part/a.md\n- href: extra/\n- href: missing.md\n",
        "intro.md": "", "part/a.md": "", "part/b.md": "", "extra/x.md": "", "unlisted.md": "",
    })
    tree = build_book_tree(root, diagnostics)
    assert rels(tree, root) == ["intro.md", "part/b.md", "part/a.md", "extra/x.md"]
    assert tree.children[0].title == "Start" and tree.children[0].title_explicit
    assert tree.children[1].path is None and tree.children[1].title == "Part One"
    assert any(p.code == "manifest" for p in diagnostics.problems)


def test_book_json_manifest_via_option(make_tree, diagnostics):
    root = make_tree({
        "book.json": json.dumps({"title": "T", "chapters": ["b.md", {"file": "a.md", "title": "First",
                                                                      "children": ["c.md"]}]}),
        "a.md": "", "b.md": "", "c.md": "",
    })
    tree = build_book_tree(root, diagnostics, manifest="book.json")
    assert rels(tree, root) == ["b.md", "a.md", "c.md"]
    assert tree.children[1].children[0].path.name == "c.md"


def test_chapters_from_config(make_tree, diagnostics):
    root = make_tree({"a.md": "", "b.md": ""})
    tree = build_book_tree(root, diagnostics, chapters=["b.md", "a.md"])
    assert rels(tree, root) == ["b.md", "a.md"]


def test_manifest_order_required_but_missing(make_tree, diagnostics):
    root = make_tree({"a.md": ""})
    with pytest.raises(MdBookPdfError):
        build_book_tree(root, diagnostics, order="manifest")


def test_exclude_globs(make_tree, diagnostics):
    root = make_tree({"a.md": "", "drafts/b.md": "", "includes/_x.md": ""})
    tree = build_book_tree(root, diagnostics, exclude=["drafts", "includes/*"])
    assert rels(tree, root) == ["a.md"]


def test_missing_folder_raises(tmp_path):
    with pytest.raises(MdBookPdfError):
        build_book_tree(tmp_path / "nope", Diagnostics())


def test_sample_book_order():
    from conftest import SAMPLES
    from mdbookpdf.config import load_config_file

    d = Diagnostics()
    cfg = load_config_file(SAMPLES / "book.yml")
    tree = build_book_tree(SAMPLES, d, exclude=cfg["exclude"])
    docs = rels(tree, SAMPLES)
    assert docs[0] == "index.md"
    assert docs.index("04-azure-devops/Wiki-Features.md") < docs.index("04-azure-devops/pipelines.md")
    assert not any("includes" in p for p in docs)
    assert d.count == 0
