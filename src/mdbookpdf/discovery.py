"""Find Markdown files and arrange them into a book tree.

Ordering sources, in order of precedence:

1. An explicit manifest: ``--manifest`` / ``chapters`` in ``book.json``/``book.yml`` /
   a ``toc.yml`` (DocFX style) in the source folder.
2. Azure DevOps wiki ``.order`` files in each folder.
3. Natural alphabetical order, so ``2-setup.md`` sorts before ``10-deploy.md``.

Folder rules:

* ``README.md``, ``index.md`` or ``_index.md`` is the folder's own page and is
  placed before the folder's other documents.
* Azure DevOps style ``Page.md`` next to a ``Page/`` folder: the folder's pages
  become sub-pages of ``Page.md``.
"""

from __future__ import annotations

import fnmatch
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from mdbookpdf.diagnostics import Diagnostics, MdBookPdfError
from mdbookpdf.slugs import natural_key, title_from_filename

MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown", ".mkd"}
INDEX_NAMES = ("index", "readme", "_index")
MANIFEST_NAMES = ("toc.yml", "toc.yaml")
ALWAYS_EXCLUDED_DIRS = {"node_modules", "__pycache__", ".mdbookpdf-cache", "venv", ".venv"}


@dataclass
class BookNode:
    """One entry in the book tree. ``path`` is None for a folder with no index page."""

    title: str
    path: Path | None = None
    children: list[BookNode] = field(default_factory=list)
    title_explicit: bool = False

    def walk(self, depth: int = 0) -> Iterator[tuple[BookNode, int]]:
        """Pre-order traversal yielding ``(node, depth)``; the root itself is skipped."""
        for child in self.children:
            yield child, depth
            yield from child.walk(depth + 1)

    def documents(self) -> list[Path]:
        return [node.path for node, _ in self.walk() if node.path is not None]

    def first_document(self) -> Path | None:
        if self.path is not None:
            return self.path
        for child in self.children:
            found = child.first_document()
            if found is not None:
                return found
        return None


def is_markdown(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in MARKDOWN_SUFFIXES


class Discoverer:
    def __init__(self, source_dir: Path, diagnostics: Diagnostics, *, exclude: list[str] | None = None,
                 use_order_files: bool = True, extra_excluded: list[Path] | None = None) -> None:
        self.source_dir = source_dir.resolve()
        self.diagnostics = diagnostics
        self.exclude = list(exclude or [])
        self.use_order_files = use_order_files
        self.extra_excluded = [p.resolve() for p in (extra_excluded or [])]

    # -- filesystem ordering -------------------------------------------------
    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.source_dir).as_posix()
        except ValueError:
            return path.as_posix()

    def _excluded(self, path: Path) -> bool:
        name = path.name
        if path.is_dir() and (name.startswith(".") or name in ALWAYS_EXCLUDED_DIRS):
            return True
        resolved = path.resolve()
        if any(resolved == ex or ex in resolved.parents for ex in self.extra_excluded):
            return True
        rel = self._rel(path)
        return any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat) for pat in self.exclude)

    def _has_markdown(self, folder: Path) -> bool:
        for child in folder.iterdir():
            if self._excluded(child):
                continue
            if is_markdown(child) or (child.is_dir() and self._has_markdown(child)):
                return True
        return False

    def _read_order(self, folder: Path) -> list[str]:
        order_file = folder / ".order"
        if not (self.use_order_files and order_file.is_file()):
            return []
        try:
            lines = order_file.read_text(encoding="utf-8-sig").splitlines()
        except OSError as exc:
            self.diagnostics.warn("order", f"cannot read .order file: {exc}", self._rel(order_file))
            return []
        return [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]

    def scan_folder(self, folder: Path) -> tuple[Path | None, list[BookNode]]:
        """Return ``(index_page, ordered_children)`` for ``folder``."""
        files: dict[str, Path] = {}
        dirs: dict[str, Path] = {}
        index: Path | None = None
        for child in folder.iterdir():
            if self._excluded(child):
                continue
            if is_markdown(child):
                # Prefer index.md over README.md over _index.md when several exist.
                if child.stem.lower() in INDEX_NAMES and (
                        index is None
                        or INDEX_NAMES.index(child.stem.lower()) < INDEX_NAMES.index(index.stem.lower())):
                    if index is not None:
                        files[index.stem] = index
                    index = child
                    continue
                files[child.stem] = child
            elif child.is_dir() and self._has_markdown(child):
                dirs[child.name] = child

        names = sorted(set(files) | set(dirs), key=natural_key)
        ordered = self._read_order(folder)
        if ordered:
            listed = [n for n in ordered if n in files or n in dirs]
            for missing in (n for n in ordered if n not in files and n not in dirs):
                self.diagnostics.warn("order", f".order lists {missing!r} but no such page exists",
                                      self._rel(folder / ".order"))
            names = listed + [n for n in names if n not in listed]

        children: list[BookNode] = []
        for name in names:
            md_file, sub_dir = files.get(name), dirs.get(name)
            if md_file is not None and sub_dir is not None:
                # Azure DevOps wiki layout: Page.md + Page/ (sub-pages).
                sub_index, sub_children = self.scan_folder(sub_dir)
                if sub_index is not None:
                    sub_children.insert(0, BookNode(self._title_for(sub_index), sub_index))
                children.append(BookNode(title_from_filename(name), md_file, sub_children))
            elif md_file is not None:
                children.append(BookNode(title_from_filename(name), md_file))
            elif sub_dir is not None:
                sub_index, sub_children = self.scan_folder(sub_dir)
                children.append(BookNode(title_from_filename(name), sub_index, sub_children))
        return index, children

    def _title_for(self, path: Path) -> str:
        if path.stem.lower() in INDEX_NAMES:
            return title_from_filename(path.parent.name)
        return title_from_filename(path.stem)

    def from_filesystem(self) -> BookNode:
        index, children = self.scan_folder(self.source_dir)
        root = BookNode("root")
        if index is not None:
            root.children.append(BookNode(self._title_for(index) if index.parent != self.source_dir
                                          else title_from_filename(self.source_dir.name), index))
        root.children.extend(children)
        return root

    # -- manifest ordering ---------------------------------------------------
    def from_manifest(self, items: list[Any], base_dir: Path, source: str, _depth: int = 0) -> list[BookNode]:
        if _depth > 10:
            raise MdBookPdfError(f"Manifest nesting is too deep (circular include?) in {source}")
        nodes: list[BookNode] = []
        for item in items or []:
            if isinstance(item, str):
                item = {"href": item}
            if not isinstance(item, dict):
                self.diagnostics.warn("manifest", f"ignoring unrecognised entry {item!r}", source)
                continue
            title = item.get("name") or item.get("title")
            href = item.get("href") or item.get("file") or item.get("path") or item.get("src")
            sub_items = item.get("items") or item.get("children") or item.get("sections") or item.get("chapters")
            node: BookNode | None = None
            if href:
                target = (base_dir / str(href)).resolve()
                if target.is_file() and target.name.lower() in MANIFEST_NAMES:
                    nested = load_manifest_file(target)
                    node = BookNode(str(title or title_from_filename(target.parent.name)), None,
                                    self.from_manifest(nested, target.parent, self._rel(target), _depth + 1),
                                    title_explicit=bool(title))
                elif target.is_file():
                    node = BookNode(str(title) if title else self._title_for(target), target,
                                    title_explicit=bool(title))
                elif target.is_dir():
                    index, children = self.scan_folder(target)
                    node = BookNode(str(title) if title else title_from_filename(target.name), index, children,
                                    title_explicit=bool(title))
                else:
                    self.diagnostics.warn("manifest", f"entry {href!r} does not exist", source)
                    if not sub_items:
                        continue
            if node is None:
                node = BookNode(str(title or "Untitled"), None, title_explicit=bool(title))
            if sub_items:
                node.children.extend(self.from_manifest(sub_items, base_dir, source, _depth + 1))
            nodes.append(node)
        return nodes


def load_manifest_file(path: Path) -> list[Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, yaml.YAMLError) as exc:
        raise MdBookPdfError(f"Cannot read manifest {path}: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("items") or data.get("chapters") or data.get("toc") or []
    if not isinstance(data, list):
        raise MdBookPdfError(f"Manifest {path} must be a list of entries.")
    return data


def build_book_tree(source_dir: Path, diagnostics: Diagnostics, *, order: str = "auto",
                    manifest: str | Path | None = None, chapters: list[Any] | None = None,
                    exclude: list[str] | None = None, extra_excluded: list[Path] | None = None) -> BookNode:
    source_dir = source_dir.resolve()
    if not source_dir.is_dir():
        raise MdBookPdfError(f"Source folder {source_dir} does not exist or is not a folder.")
    discoverer = Discoverer(source_dir, diagnostics, exclude=exclude, use_order_files=(order != "alpha"),
                            extra_excluded=extra_excluded)

    if order in ("auto", "manifest"):
        if manifest:
            manifest_path = Path(manifest)
            if not manifest_path.is_absolute():
                manifest_path = (source_dir / manifest_path) if (source_dir / manifest_path).exists() \
                    else manifest_path.resolve()
            if not manifest_path.is_file():
                raise MdBookPdfError(f"Manifest {manifest} not found.")
            if manifest_path.suffix.lower() == ".json" or manifest_path.name.lower().startswith("book."):
                from mdbookpdf.config import load_config_file
                data = load_config_file(manifest_path)
                items = data.get("chapters") or data.get("toc") or data.get("sections") or []
            else:
                items = load_manifest_file(manifest_path)
            return BookNode("root", None, discoverer.from_manifest(items, manifest_path.parent, manifest_path.name))
        if chapters:
            return BookNode("root", None, discoverer.from_manifest(chapters, source_dir, "book config"))
        for name in MANIFEST_NAMES:
            candidate = source_dir / name
            if candidate.is_file():
                return BookNode("root", None,
                                discoverer.from_manifest(load_manifest_file(candidate), source_dir, name))
        if order == "manifest":
            raise MdBookPdfError(
                "--order manifest was requested but no manifest was found (toc.yml, book.json "
                "'chapters', or --manifest).")
    return discoverer.from_filesystem()
