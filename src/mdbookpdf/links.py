"""Rewrite hyperlinks so they work inside a single combined PDF.

* External URLs (``https:``, ``mailto:`` ...) are left as they are.
* ``#heading`` links within a document point to that document's own anchors.
* Links to other Markdown files (``../guide/setup.md#install``), including
  Azure DevOps wiki links without ``.md`` and wiki-absolute links
  (``/Guide/Setup``), become anchors inside the book.
* Links to local files that are not in the book become absolute ``file:`` URIs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from mdbookpdf.diagnostics import Diagnostics
from mdbookpdf.slugs import SlugRegistry, slugify

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:[\\/]")


def is_external(href: str) -> bool:
    return bool(_SCHEME_RE.match(href)) and not _WINDOWS_DRIVE_RE.match(href) and not href.startswith("file:")


def heading_anchor(doc_id: str, heading_slug: str) -> str:
    return f"{doc_id}--{heading_slug}"


@dataclass(frozen=True)
class DocRef:
    doc_id: str
    path: Path


class LinkResolver:
    def __init__(self, source_dir: Path, documents: list[Path], diagnostics: Diagnostics) -> None:
        self.source_dir = source_dir.resolve()
        self.diagnostics = diagnostics
        self._by_path: dict[Path, DocRef] = {}
        self._by_key: dict[str, DocRef] = {}
        self._by_ado_key: dict[str, DocRef] = {}
        registry = SlugRegistry()
        for path in documents:
            resolved = path.resolve()
            if resolved in self._by_path:
                continue
            try:
                rel = resolved.relative_to(self.source_dir).with_suffix("").as_posix()
            except ValueError:
                rel = resolved.stem
            doc_id = registry.unique("doc-" + (slugify(rel.replace("/", "-")) or "page"))
            ref = DocRef(doc_id, resolved)
            self._by_path[resolved] = ref
            self._by_key[self._key(resolved)] = ref
            self._by_ado_key.setdefault(self._ado_key(resolved), ref)
        # Heading anchors known per document, filled in while rendering.
        self.known_anchors: dict[str, set[str]] = {}

    @staticmethod
    def _key(path: Path) -> str:
        return path.with_suffix("").as_posix().casefold()

    @classmethod
    def _ado_key(cls, path: Path) -> str:
        # Azure DevOps wiki links write spaces in page names as '-' and literal '-' as %2D.
        return cls._key(path).replace(" ", "-").replace("%2d", "-")

    def doc_id(self, path: Path) -> str:
        return self._by_path[path.resolve()].doc_id

    def lookup(self, path: Path) -> DocRef | None:
        resolved = path.resolve()
        if resolved in self._by_path:
            return self._by_path[resolved]
        # Azure DevOps wiki links leave out the extension: /Folder/Page -> Folder/Page.md
        ref = self._by_key.get(self._key(resolved))
        if ref:
            return ref
        return self._by_ado_key.get(self._ado_key(resolved))

    def resolve(self, href: str, current: Path) -> str:
        """Return the rewritten href for a link found in document ``current``."""
        href = href.strip()
        if not href or is_external(href):
            return href
        current_ref = self._by_path.get(current.resolve())
        if href.startswith("#"):
            fragment = unquote(href[1:])
            if current_ref is None:
                return href
            return "#" + self._fragment_anchor(current_ref, fragment)

        parts = urlsplit(href)
        raw_path = unquote(parts.path)
        fragment = unquote(parts.fragment) if parts.fragment else ""
        if href.startswith("file:"):
            return href
        candidate = self._candidate_paths(raw_path, current)
        for path in candidate:
            ref = self.lookup(path)
            if ref is not None:
                if fragment:
                    return "#" + self._fragment_anchor(ref, fragment)
                return "#" + ref.doc_id
        for path in candidate:
            if path.exists():
                return path.resolve().as_uri() + (f"#{parts.fragment}" if parts.fragment else "")
        self.diagnostics.warn("broken-link", f"link target {href!r} not found in the book", self._rel(current))
        return href

    def _fragment_anchor(self, ref: DocRef, fragment: str) -> str:
        known = self.known_anchors.get(ref.doc_id)
        slug = fragment if known is not None and fragment in known else slugify(fragment)
        return heading_anchor(ref.doc_id, slug)

    def _candidate_paths(self, raw_path: str, current: Path) -> list[Path]:
        if not raw_path:
            return [current]
        candidates: list[Path] = []
        if _WINDOWS_DRIVE_RE.match(raw_path) or (raw_path.startswith("/") and Path(raw_path).exists()
                                                 and not (self.source_dir / raw_path.lstrip("/")).exists()):
            candidates.append(Path(raw_path))
        if raw_path.startswith("/"):
            # Azure DevOps wiki-absolute link: relative to the wiki root.
            candidates.append(self.source_dir / raw_path.lstrip("/"))
        else:
            candidates.append(current.parent / raw_path)
        return candidates

    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.source_dir).as_posix()
        except ValueError:
            return str(path)
