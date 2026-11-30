"""The build pipeline: Markdown folder in, PDF book out.

1. Find documents and order them (folder hierarchy, ``.order``, or a manifest).
2. Parse front matter and render each document to HTML. Diagrams and images
   are resolved and cached along the way.
3. Group consecutive documents with the same page geometry into sections.
4. Render each content section with the PDF engine, in order, so every
   section knows the page number it starts on.
5. Render the cover and table of contents now that all page numbers are known.
6. Merge everything with pypdf, adding links, bookmarks, page labels and metadata.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from mdbookpdf.assembler import Assembler, Metadata, OutlineEntry, Section, global_anchor_map
from mdbookpdf.config import BookConfig
from mdbookpdf.diagnostics import Diagnostics, MdBookPdfError
from mdbookpdf.diagrams import DiagramService
from mdbookpdf.discovery import BookNode, build_book_tree
from mdbookpdf.engines import PdfEngine, create_engine
from mdbookpdf.frontmatter import DocumentSettings, settings_from_metadata, split_front_matter
from mdbookpdf.html_builder import HtmlBuilder, TocEntry
from mdbookpdf.images import ImageProcessor
from mdbookpdf.links import LinkResolver
from mdbookpdf.markdown_renderer import MarkdownRenderer, RenderedDocument, SubPage, first_strong_direction
from mdbookpdf.pagesize import PageGeometry
from mdbookpdf.styles import highlight_style_from, pygments_css, resolve_styles

log = logging.getLogger("mdbookpdf")


@dataclass
class SourceDocument:
    path: Path
    node: BookNode
    depth: int
    body: str
    settings: DocumentSettings


@dataclass
class ContentGroup:
    geometry: PageGeometry
    documents: list[RenderedDocument] = field(default_factory=list)


@dataclass
class BuildResult:
    output: Path
    pages: int
    documents: int
    sections: int
    diagrams_rendered: int
    warnings: list[str]
    seconds: float


class BookBuilder:
    def __init__(self, config: BookConfig, diagnostics: Diagnostics | None = None,
                 engine: PdfEngine | None = None) -> None:
        self.config = config
        self.diagnostics = diagnostics or Diagnostics()
        self._engine = engine
        self.source_dir = config.source_dir.resolve()

    # -- stage 1: discovery ------------------------------------------------
    def load_tree(self) -> BookNode:
        output = self.config.resolved_output.resolve()
        return build_book_tree(self.source_dir, self.diagnostics, order=self.config.order,
                               manifest=self.config.manifest, chapters=self.config.chapters,
                               exclude=self.config.exclude,
                               extra_excluded=[self.config.resolved_cache_dir, output.parent / ".mdbookpdf-cache"])

    def read_documents(self, tree: BookNode) -> list[SourceDocument]:
        default_geometry = self.config.default_geometry
        documents: list[SourceDocument] = []
        seen: set[Path] = set()
        for node, depth in tree.walk():
            if node.path is None:
                continue
            path = node.path.resolve()
            if path in seen:
                self.diagnostics.warn("duplicate", "document listed more than once; using first occurrence",
                                      self._rel(path))
                continue
            seen.add(path)
            raw = path.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                self.diagnostics.warn("encoding", f"file is not valid UTF-8 ({exc.reason} at byte {exc.start}); "
                                      "invalid bytes were replaced", self._rel(path))
                text = raw.decode("utf-8-sig", errors="replace")
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            meta, body, error = split_front_matter(text)
            if error:
                self.diagnostics.warn("front-matter", error, self._rel(path))
            settings = settings_from_metadata(meta, default_geometry, self.diagnostics, self._rel(path))
            if settings.exclude:
                log.info("Skipping %s (excluded by front matter)", self._rel(path))
                continue
            documents.append(SourceDocument(path, node, depth, body, settings))
        if not documents:
            raise MdBookPdfError(f"No Markdown documents found in {self.source_dir}.")
        return documents

    # -- stage 2: markdown -> html --------------------------------------------
    def render_documents(self, sources: list[SourceDocument]) -> list[RenderedDocument]:
        cfg = self.config
        cache_dir = cfg.resolved_cache_dir
        resolver = LinkResolver(self.source_dir, [s.path for s in sources], self.diagnostics)
        images = ImageProcessor(self.source_dir, cache_dir, self.diagnostics, max_pixels=cfg.max_image_pixels,
                                offline=cfg.offline, use_cache=cfg.use_cache)
        self.diagrams = DiagramService(cfg.diagrams, cache_dir, self.diagnostics, use_cache=cfg.use_cache)
        renderer = MarkdownRenderer(self.source_dir, resolver, images, self.diagrams, self.diagnostics,
                                    inject_titles=cfg.inject_titles)
        rendered: list[RenderedDocument] = []
        for source in sources:
            subpages = []
            for child in source.node.children:
                first = child.first_document()
                if first is not None and resolver.lookup(first) is not None:
                    subpages.append(SubPage(child.title, resolver.doc_id(first)))
            log.info("Rendering %s", self._rel(source.path))
            rendered.append(renderer.render(source.path, source.body, source.settings, source.node.title, subpages))
        return rendered

    # -- stage 3: outline and grouping --------------------------------------
    def build_outline(self, tree: BookNode, rendered: list[RenderedDocument]) -> list[OutlineEntry]:
        by_path = {doc.path.resolve(): doc for doc in rendered}
        nested = self.config.outline != "flat"
        entries: list[OutlineEntry] = []
        emitted: set[Path] = set()
        for node, depth in tree.walk():
            base = depth if nested else 0
            doc = by_path.get(node.path.resolve()) if node.path is not None else None
            if doc is None or doc.path.resolve() in emitted:
                if node.path is None and node.children:
                    first = node.first_document()
                    target = by_path.get(first.resolve()) if first is not None else None
                    if target is not None:
                        entries.append(OutlineEntry(node.title, base + 1, target.doc_id))
                continue
            emitted.add(doc.path.resolve())
            if not doc.settings.in_toc or not doc.headings:
                continue
            top = min(h.level for h in doc.headings)
            for index, heading in enumerate(doc.headings):
                level = base + (heading.level - top) + 1
                # A manifest title for the document's top heading takes precedence.
                title = node.title if (index == 0 and node.title_explicit and heading.level == top) else heading.text
                anchor = doc.doc_id if index == 0 else heading.anchor
                entries.append(OutlineEntry(title, level, anchor))
        return entries

    def group_sections(self, rendered: list[RenderedDocument]) -> list[ContentGroup]:
        default = self.config.default_geometry
        groups: list[ContentGroup] = []
        for doc in rendered:
            geometry = doc.settings.geometry or default
            if not groups or groups[-1].geometry.key != geometry.key:
                groups.append(ContentGroup(geometry))
            groups[-1].documents.append(doc)
        return groups

    # -- stage 4-6: render and assemble ---------------------------------------
    def build(self) -> BuildResult:
        started = time.perf_counter()
        cfg = self.config
        tree = self.load_tree()
        sources = self.read_documents(tree)
        log.info("Found %d documents", len(sources))
        rendered = self.render_documents(sources)
        outline = self.build_outline(tree, rendered)
        groups = self.group_sections(rendered)

        stylesheets = resolve_styles(cfg.styles, self.source_dir)
        highlight_css = pygments_css(highlight_style_from(stylesheets, cfg.highlight_style))
        engine = self._engine or create_engine(cfg.engine, offline=cfg.offline)
        owns_engine = self._engine is None
        try:
            html = HtmlBuilder(title=cfg.resolved_title, author=cfg.author, language=cfg.language,
                               stylesheets=stylesheets, highlight_css=highlight_css, engine_name=engine.name,
                               engine_css=engine.extra_css, source_dir=self.source_dir,
                               template_dir=Path(cfg.template_dir) if cfg.template_dir else None)
            base_url = self.source_dir.as_uri() + "/"
            content_sections = self._render_content(engine, html, groups, base_url)
            front_sections = self._render_front(engine, html, outline, content_sections, base_url)
            sections = front_sections + content_sections
            output = cfg.resolved_output.resolve()
            producer = f"mdbookpdf + {engine.name} {engine.version}"
            metadata = Metadata(title=cfg.resolved_title, author=cfg.author, subject=cfg.subject,
                                keywords=cfg.keywords, language=cfg.language, producer=producer)
            extra = [(cfg.toc_title, "mdbookpdf-toc")] if cfg.toc else []
            pages = Assembler(self.diagnostics).assemble(sections, outline, metadata, output,
                                                         bookmark_depth=cfg.bookmark_depth, extra_outline=extra)
        finally:
            if owns_engine:
                engine.close()
        result = BuildResult(output=output, pages=pages, documents=len(rendered), sections=len(content_sections),
                             diagrams_rendered=self.diagrams.rendered,
                             warnings=[str(p) for p in self.diagnostics.problems],
                             seconds=time.perf_counter() - started)
        return result

    def _render_content(self, engine: PdfEngine, html: HtmlBuilder, groups: list[ContentGroup],
                        base_url: str) -> list[Section]:
        sections: list[Section] = []
        next_page = 1
        for index, group in enumerate(groups, start=1):
            markup = html.content_section(group.documents, group.geometry, next_page, index)
            self._keep_html(f"section-{index:03d}.html", markup)
            anchor_texts: dict[str, str] = {}
            for doc in group.documents:
                if doc.headings:
                    anchor_texts[doc.doc_id] = doc.headings[0].text
                for heading in doc.headings:
                    anchor_texts[heading.anchor] = heading.text
            log.info("Rendering section %d/%d (%s, %d document(s))", index, len(groups),
                     group.geometry.describe(), len(group.documents))
            result = engine.render(markup, base_url, anchor_texts=anchor_texts, label=f"section {index}")
            sections.append(Section(name=f"section {index} ({group.documents[0].path.name})", result=result,
                                    label_style="/D", label_group="content"))
            next_page += result.page_count
        return sections

    def _render_front(self, engine: PdfEngine, html: HtmlBuilder, outline: list[OutlineEntry],
                      content: list[Section], base_url: str) -> list[Section]:
        cfg = self.config
        geometry = cfg.default_geometry
        sections: list[Section] = []
        if cfg.cover:
            cover_image = None
            if cfg.cover_image:
                path = Path(cfg.cover_image)
                if not path.is_absolute():
                    path = self.source_dir / path
                if path.is_file():
                    cover_image = path.resolve().as_uri()
                else:
                    self.diagnostics.warn("missing-image", f"cover image {cfg.cover_image!r} not found")
            markup = html.cover(geometry, subtitle=cfg.subtitle, version=cfg.version, date=cfg.resolved_date,
                                cover_image=cover_image)
            self._keep_html("cover.html", markup)
            sections.append(Section("cover", engine.render(markup, base_url, label="cover"),
                                    label_style=None, label_prefix="Cover"))
        if cfg.toc:
            anchors, offsets = global_anchor_map(content)
            entries = []
            for entry in outline:
                if entry.level > cfg.toc_depth:
                    continue
                position = anchors.get(entry.anchor)
                label = str(position.page + 1) if position else ""
                entries.append(TocEntry(entry.title, entry.level, entry.anchor, label,
                                        rtl=first_strong_direction(entry.title) == "rtl"))
            markup = html.toc(entries, geometry, cfg.toc_title)
            self._keep_html("toc.html", markup)
            sections.append(Section("table of contents", engine.render(markup, base_url, label="toc"),
                                    label_style="/r"))
        return sections

    # -- helpers ---------------------------------------------------------------
    def _keep_html(self, name: str, markup: str) -> None:
        if self.config.keep_html:
            target = Path(self.config.keep_html)
            target.mkdir(parents=True, exist_ok=True)
            (target / name).write_text(markup, encoding="utf-8")

    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.source_dir).as_posix()
        except ValueError:
            return str(path)
