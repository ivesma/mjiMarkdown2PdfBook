"""Build the HTML for each render pass (cover, table of contents, content sections) with Jinja2."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jinja2 import ChoiceLoader, Environment, FileSystemLoader, PackageLoader, select_autoescape

from mdbookpdf import __version__
from mdbookpdf.markdown_renderer import RenderedDocument
from mdbookpdf.pagesize import PageGeometry


@dataclass
class TocEntry:
    title: str
    level: int
    anchor: str
    page_label: str
    rtl: bool = False


def css_string(value: str) -> str:
    """Quote ``value`` as a CSS string literal."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{escaped}"'


class HtmlBuilder:
    def __init__(self, *, title: str, author: str | None, language: str, stylesheets: list[Path],
                 highlight_css: str, engine_name: str, engine_css: str = "",
                 template_dir: Path | None = None, source_dir: Path | None = None) -> None:
        loaders = []
        if template_dir:
            loaders.append(FileSystemLoader(str(template_dir)))
        loaders.append(PackageLoader("mdbookpdf", "templates"))
        self.env = Environment(loader=ChoiceLoader(loaders), autoescape=select_autoescape(["html", "j2"]),
                               trim_blocks=True, lstrip_blocks=True)
        self.title = title
        self.author = author
        self.language = language
        self.stylesheet_uris = [p.resolve().as_uri() for p in stylesheets]
        self.highlight_css = highlight_css
        self.engine_name = engine_name
        self.engine_css = engine_css
        self.source_dir = source_dir

    # -- CSS generated per pass ------------------------------------------------
    def _meta_css(self) -> str:
        # Comes before the themes, so a theme can override any of it.
        return f"html {{ string-set: book-title {css_string(self.title)}; }}"

    def _section_css(self, geometry: PageGeometry, start_page: int | None) -> str:
        # Comes after the themes: page geometry is controlled by front matter, not by a theme.
        max_image_height = geometry.height_mm * 0.72
        parts = [
            f"@page {{ size: {geometry.css_size}; }}",
            f"article.document img, figure.diagram img {{ max-height: {max_image_height:.0f}mm; }}",
        ]
        if start_page is not None:
            parts.append(f"@page :first {{ counter-reset: page {start_page}; }}")
        if self.engine_css:
            parts.append(self.engine_css)
        return "\n".join(parts)

    def _page(self, body: str, body_class: str, geometry: PageGeometry, start_page: int | None) -> str:
        return self.env.get_template("page.html.j2").render(
            lang=self.language, title=self.title, author=self.author, version=__version__,
            meta_css=self._meta_css(), stylesheets=self.stylesheet_uris, highlight_css=self.highlight_css,
            section_css=self._section_css(geometry, start_page),
            body_class=f"mdbookpdf {body_class} engine-{self.engine_name}", body=body)

    # -- public API ----------------------------------------------------------------
    def content_section(self, documents: list[RenderedDocument], geometry: PageGeometry, start_page: int,
                        index: int) -> str:
        docs = []
        for doc in documents:
            try:
                source = doc.path.resolve().relative_to(self.source_dir).as_posix() if self.source_dir else doc.path.name
            except ValueError:
                source = doc.path.name
            docs.append({"doc_id": doc.doc_id, "html": doc.html, "settings": doc.settings, "source": source})
        body = self.env.get_template("content.html.j2").render(documents=docs)
        orientation = geometry.orientation
        return self._page(body, f"section-content section-{index} page-{orientation}", geometry, start_page)

    def cover(self, geometry: PageGeometry, *, subtitle: str | None, version: str | None, date: str | None,
              cover_image: str | None) -> str:
        body = self.env.get_template("cover.html.j2").render(
            title=self.title, subtitle=subtitle, author=self.author, version=version, date=date,
            cover_image=cover_image)
        return self._page(body, "section-cover", geometry, None)

    def toc(self, entries: list[TocEntry], geometry: PageGeometry, toc_title: str) -> str:
        body = self.env.get_template("toc.html.j2").render(entries=entries, toc_title=toc_title)
        return self._page(body, "section-toc", geometry, 1)
