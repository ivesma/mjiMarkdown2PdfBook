import json

import pytest
from click.testing import CliRunner

from mdbookpdf import __version__
from mdbookpdf.cli import build_config, cli
from mdbookpdf.config import BookConfig, apply_config_mapping
from mdbookpdf.diagnostics import MdBookPdfError
from mdbookpdf.styles import builtin_themes, highlight_style_from, pygments_css, resolve_style, resolve_styles

# -- styles --------------------------------------------------------------------


def test_builtin_themes_present():
    assert {"default", "corporate", "dark"} <= set(builtin_themes())


def test_resolve_style_search_order(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    (docs / "styles").mkdir(parents=True)
    (docs / "styles" / "brand.css").write_text("h1{}", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert resolve_style("brand", docs) == (docs / "styles" / "brand.css").resolve()
    assert resolve_style("corporate.css", docs).name == "corporate.css"
    (tmp_path / "corporate.css").write_text("/* local override */", encoding="utf-8")
    assert resolve_style("corporate.css", docs) == (tmp_path / "corporate.css").resolve()
    with pytest.raises(MdBookPdfError):
        resolve_style("nope.css", docs)


def test_resolve_styles_always_starts_with_base(tmp_path):
    paths = resolve_styles([], tmp_path)
    assert [p.name for p in paths] == ["base.css", "default.css"]
    assert [p.name for p in resolve_styles(["dark"], tmp_path)] == ["base.css", "dark.css"]


def test_highlight_directive_in_theme(tmp_path):
    assert highlight_style_from(resolve_styles(["dark"], tmp_path)) == "monokai"
    assert highlight_style_from(resolve_styles(["dark"], tmp_path), explicit="friendly") == "friendly"
    with pytest.raises(MdBookPdfError):
        highlight_style_from([], explicit="no-such-style")
    assert ".highlight" in pygments_css("monokai")


# -- config ----------------------------------------------------------------------


def test_apply_config_mapping_aliases_and_paths(tmp_path):
    cfg = apply_config_mapping(BookConfig(), {
        "title": "T", "page-size": "A3", "toc-depth": 2, "style": "dark", "keywords": "a, b",
        "output": "out/book.pdf", "mermaid": {"theme": "forest", "format": "svg"},
        "plantuml": {"jar": "/opt/p.jar"}, "unknown": 1,
    }, base_dir=tmp_path)
    assert cfg.title == "T" and cfg.page_size == "A3" and cfg.toc_depth == 2
    assert cfg.styles == ["dark"] and cfg.keywords == ["a", "b"]
    assert cfg.output == tmp_path / "out/book.pdf"
    assert cfg.diagrams.mermaid_theme == "forest" and cfg.diagrams.mermaid_format == "svg"
    assert cfg.diagrams.plantuml_jar == "/opt/p.jar"


def test_cli_overrides_config_file(tmp_path):
    (tmp_path / "book.json").write_text(json.dumps({"title": "From file", "author": "A"}), encoding="utf-8")
    cfg = build_config(tmp_path, None, {"title": "From CLI", "styles": ("corporate.css",), "author": None,
                                        "mermaid_format": "svg"})
    assert cfg.title == "From CLI" and cfg.author == "A" and cfg.styles == ["corporate.css"]
    assert cfg.diagrams.mermaid_format == "svg"


def test_default_output_and_title(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    docs = tmp_path / "platform-docs"
    docs.mkdir()
    cfg = BookConfig(source_dir=docs)
    assert cfg.resolved_output == tmp_path / "platform-docs.pdf"
    assert cfg.resolved_title == "Platform Docs"


# -- CLI ---------------------------------------------------------------------------


def test_cli_help_and_version():
    runner = CliRunner()
    result = runner.invoke(cli, ["--version"])
    assert result.exit_code == 0 and __version__ in result.output
    result = runner.invoke(cli, ["build", "--help"])
    assert result.exit_code == 0
    for option in ("--output", "--style", "--title", "--author", "--page-size", "--engine", "--strict"):
        assert option in result.output


def test_cli_themes():
    result = CliRunner().invoke(cli, ["themes"])
    assert result.exit_code == 0 and "corporate" in result.output


def test_cli_build_with_fake_engine(tmp_path, monkeypatch, fake_engine):
    from mdbookpdf import builder

    monkeypatch.setattr(builder, "create_engine", lambda name, offline=False: fake_engine)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A\n\n![missing](x.png)\n", encoding="utf-8")
    out = tmp_path / "book.pdf"
    runner = CliRunner()
    result = runner.invoke(cli, ["build", str(docs), "-o", str(out), "--title", "T", "--author", "Me",
                                 "--cache-dir", str(tmp_path / "c")])
    assert result.exit_code == 0, result.output
    assert out.is_file()
    strict = runner.invoke(cli, ["build", str(docs), "-o", str(out), "--strict", "--cache-dir", str(tmp_path / "c")])
    assert strict.exit_code == 2


def test_cli_build_error_exit_code(tmp_path):
    docs = tmp_path / "empty"
    docs.mkdir()
    result = CliRunner().invoke(cli, ["build", str(docs), "-o", str(tmp_path / "x.pdf"), "--engine", "playwright"])
    assert result.exit_code == 1
