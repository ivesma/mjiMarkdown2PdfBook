"""The interface PDF engines implement.

An engine turns one HTML document (one *section* of the book) into PDF bytes
and reports where its anchors and internal links ended up. Coordinates are
PDF points with the origin at the bottom-left of the page. The assembler uses
them to recreate every internal link and bookmark after the sections are
merged, which is what keeps cross-section links working.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(frozen=True)
class InternalLink:
    page: int
    rect: tuple[float, float, float, float]
    target: str


@dataclass
class RenderResult:
    pdf: bytes
    page_sizes: list[tuple[float, float]]
    anchors: dict[str, tuple[int, float, float]] = field(default_factory=dict)
    links: list[InternalLink] = field(default_factory=list)
    # Link annotations whose URI starts with one of these are removed after merging.
    strip_uri_prefixes: tuple[str, ...] = ()

    @property
    def page_count(self) -> int:
        return len(self.page_sizes)


class PdfEngine(ABC):
    name: str = "engine"
    #: Extra CSS this engine needs (added after themes).
    extra_css: str = ""

    @abstractmethod
    def render(self, html: str, base_url: str, *, anchor_texts: dict[str, str] | None = None,
               label: str = "section") -> RenderResult:
        """Render ``html``. ``anchor_texts`` maps anchor ids to heading text, in document order."""

    @property
    def version(self) -> str:
        return "unknown"

    def close(self) -> None:  # noqa: B027 - optional hook
        """Release resources (browsers, temp files)."""

    def __enter__(self) -> PdfEngine:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
