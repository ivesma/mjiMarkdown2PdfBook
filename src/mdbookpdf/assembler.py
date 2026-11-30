"""Merge rendered sections into the final PDF with pypdf.

Steps:

1. Append every section's pages in order. Sections can have different page sizes.
2. Recreate each internal link as an explicit GoTo to its destination page and
   position, which makes links work across section boundaries.
3. Build the nested bookmark (outline) tree.
4. Add page labels (cover, i, ii, ... for the front matter, then 1, 2, 3 ...),
   document metadata and viewer preferences.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import pypdf
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import ArrayObject, BooleanObject, DictionaryObject, Fit, NameObject, TextStringObject

from mdbookpdf import __version__
from mdbookpdf.diagnostics import Diagnostics
from mdbookpdf.engines.base import RenderResult

log = logging.getLogger("mdbookpdf.assembler")


@dataclass
class Section:
    name: str
    result: RenderResult
    #: PDF page-label style: "/D" decimal, "/r" lower roman, None for prefix-only labels.
    label_style: str | None = "/D"
    label_prefix: str | None = None
    #: Sections sharing a label group continue numbering (content sections).
    label_group: str | None = None


@dataclass
class OutlineEntry:
    title: str
    level: int
    anchor: str


@dataclass
class Metadata:
    title: str
    author: str | None = None
    subject: str | None = None
    keywords: list[str] | None = None
    language: str | None = None
    producer: str | None = None


@dataclass
class AnchorPosition:
    page: int
    x: float
    y: float


def global_anchor_map(sections: list[Section]) -> tuple[dict[str, AnchorPosition], list[int]]:
    """Map anchor ids to positions in the merged document; also return each section's first page index."""
    anchors: dict[str, AnchorPosition] = {}
    offsets: list[int] = []
    offset = 0
    for section in sections:
        offsets.append(offset)
        for name, (page, x, y) in section.result.anchors.items():
            anchors.setdefault(name, AnchorPosition(offset + page, x, y))
        offset += section.result.page_count
    return anchors, offsets


class Assembler:
    def __init__(self, diagnostics: Diagnostics) -> None:
        self.diagnostics = diagnostics

    def assemble(self, sections: list[Section], outline: list[OutlineEntry], metadata: Metadata,
                 output: Path, *, bookmark_depth: int = 6, extra_outline: list[tuple[str, str]] | None = None) -> int:
        anchors, offsets = global_anchor_map(sections)
        writer = PdfWriter()
        for section in sections:
            writer.append(PdfReader(BytesIO(section.result.pdf)), import_outline=False)

        self._strip_sentinel_links(writer, sections, offsets)
        self._add_links(writer, sections, offsets, anchors)
        self._add_outline(writer, outline, anchors, bookmark_depth, extra_outline or [])
        self._add_page_labels(writer, sections, offsets)
        self._add_metadata(writer, metadata)

        try:
            writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
        except Exception:  # noqa: BLE001 - optimisation only
            log.debug("compress_identical_objects failed", exc_info=True)

        output.parent.mkdir(parents=True, exist_ok=True)
        tmp = output.with_name(output.name + ".tmp")
        with open(tmp, "wb") as handle:
            writer.write(handle)
        os.replace(tmp, output)
        return len(writer.pages)

    # -- links ---------------------------------------------------------------
    @staticmethod
    def _strip_sentinel_links(writer: PdfWriter, sections: list[Section], offsets: list[int]) -> None:
        for section, offset in zip(sections, offsets, strict=True):
            prefixes = section.result.strip_uri_prefixes
            if not prefixes:
                continue
            for index in range(offset, offset + section.result.page_count):
                page = writer.pages[index]
                annots = page.get("/Annots")
                if not annots:
                    continue
                kept = ArrayObject()
                for ref in annots.get_object():
                    annot = ref.get_object()
                    action = annot.get("/A")
                    uri = str(action.get_object().get("/URI", "")) if action is not None else ""
                    if not uri.startswith(prefixes):
                        kept.append(ref)
                page[NameObject("/Annots")] = kept

    def _add_links(self, writer: PdfWriter, sections: list[Section], offsets: list[int],
                   anchors: dict[str, AnchorPosition]) -> None:
        added = 0
        for section, offset in zip(sections, offsets, strict=True):
            for link in section.result.links:
                target = anchors.get(link.target)
                if target is None:
                    self.diagnostics.warn("broken-anchor", f"no target for internal link #{link.target}",
                                          section.name)
                    continue
                annotation = Link(rect=link.rect, border=[0, 0, 0], target_page_index=target.page,
                                  fit=Fit.xyz(left=max(0.0, target.x - 2), top=target.y + 2))
                writer.add_annotation(page_number=offset + link.page, annotation=annotation)
                added += 1
        log.debug("Added %d internal links", added)

    # -- outline -------------------------------------------------------------
    def _add_outline(self, writer: PdfWriter, outline: list[OutlineEntry], anchors: dict[str, AnchorPosition],
                     max_depth: int, extra: list[tuple[str, str]]) -> None:
        for title, anchor in extra:
            position = anchors.get(anchor)
            if position is not None:
                writer.add_outline_item(title=title, page_number=position.page, fit=Fit.xyz(left=0, top=position.y + 2))
        stack: list[tuple[int, object]] = []
        for entry in outline:
            if entry.level > max_depth:
                continue
            position = anchors.get(entry.anchor)
            if position is None:
                self.diagnostics.warn("bookmark", f"heading {entry.title!r} was not found in the output")
                continue
            while stack and stack[-1][0] >= entry.level:
                stack.pop()
            parent = stack[-1][1] if stack else None
            item = writer.add_outline_item(title=entry.title, page_number=position.page, parent=parent,
                                           fit=Fit.xyz(left=0, top=position.y + 2), is_open=entry.level <= 1)
            stack.append((entry.level, item))
        writer.page_mode = "/UseOutlines"

    # -- labels & metadata ---------------------------------------------------
    @staticmethod
    def _add_page_labels(writer: PdfWriter, sections: list[Section], offsets: list[int]) -> None:
        index = 0
        while index < len(sections):
            section = sections[index]
            start = offsets[index]
            end_index = index
            if section.label_group:
                while end_index + 1 < len(sections) and sections[end_index + 1].label_group == section.label_group:
                    end_index += 1
            end = offsets[end_index] + sections[end_index].result.page_count - 1
            if end >= start:
                writer.set_page_label(start, end, style=section.label_style, prefix=section.label_prefix, start=1)
            index = end_index + 1

    @staticmethod
    def _add_metadata(writer: PdfWriter, metadata: Metadata) -> None:
        now = datetime.now(timezone.utc).strftime("D:%Y%m%d%H%M%S+00'00'")
        info = {
            "/Title": metadata.title,
            "/Creator": f"mdbookpdf {__version__}",
            "/Producer": metadata.producer or f"mdbookpdf {__version__} + pypdf {pypdf.__version__}",
            "/CreationDate": now,
            "/ModDate": now,
        }
        if metadata.author:
            info["/Author"] = metadata.author
        if metadata.subject:
            info["/Subject"] = metadata.subject
        if metadata.keywords:
            info["/Keywords"] = ", ".join(metadata.keywords)
        writer.add_metadata(info)
        root = writer._root_object  # noqa: SLF001 - pypdf has no public API for /Lang
        if metadata.language:
            root[NameObject("/Lang")] = TextStringObject(metadata.language)
        prefs = DictionaryObject()
        prefs[NameObject("/DisplayDocTitle")] = BooleanObject(True)
        root[NameObject("/ViewerPreferences")] = prefs
