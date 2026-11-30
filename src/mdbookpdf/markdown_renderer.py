"""Markdown to HTML, with the extensions technical documentation needs.

Supported syntax:

* CommonMark plus the GitHub-Flavored Markdown extensions: tables,
  strikethrough, autolinks, task lists, footnotes, and alerts (``> [!NOTE]``).
* Azure DevOps wiki: ``::: mermaid`` blocks, ``[[_TOC_]]``, ``[[_TOSP_]]``,
  image sizes (``![x](a.png =400x)``), wiki-absolute links, ``.order`` files.
* Microsoft Learn / Azure Pipelines docs: ``> [!NOTE]`` alerts,
  ``[!INCLUDE [x](file.md)]``, ``:::image ...:::``; ``moniker`` and ``zone``
  fences are dropped.
* Attribute lists (``{#id .class width=300}``), definition lists, and
  Pygments syntax highlighting.
* Mermaid and PlantUML fenced code blocks, rendered to images.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.rules_core import StateCore
from markdown_it.token import Token
from mdit_py_plugins.attrs import attrs_block_plugin, attrs_plugin
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.footnote import footnote_plugin
from pygments import highlight as pygments_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

from mdbookpdf.diagnostics import Diagnostics
from mdbookpdf.diagrams import DiagramService
from mdbookpdf.frontmatter import DocumentSettings, split_front_matter
from mdbookpdf.images import ImageProcessor
from mdbookpdf.links import LinkResolver, heading_anchor, is_external
from mdbookpdf.slugs import SlugRegistry, slugify

PAGE_TOC_MARKER = "MDBOOKPDF-PAGE-TOC-PLACEHOLDER"
SUBPAGES_MARKER = "MDBOOKPDF-SUBPAGES-PLACEHOLDER"
ALERT_TYPES = ("NOTE", "TIP", "IMPORTANT", "WARNING", "CAUTION")
MAX_INCLUDE_DEPTH = 5

_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_ADO_DIAGRAM_OPEN_RE = re.compile(r"^\s*:::\s*(mermaid|plantuml|puml)\s*$", re.IGNORECASE)
_ADO_CONTAINER_CLOSE_RE = re.compile(r"^\s*:::\s*$")
_DROP_FENCE_RE = re.compile(
    r"^\s*:::\s*(?:moniker|zone|row|column|no-loc)(?:[\s-].*)?:{0,3}\s*$", re.IGNORECASE)
_MS_IMAGE_RE = re.compile(r":::image\s+(?P<attrs>[^:]*?):::(?:\s*:::image-end:::)?", re.IGNORECASE)
_MS_ATTR_RE = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"')
_INCLUDE_RE = re.compile(r"\[!INCLUDE\s*\[[^\]]*\]\(([^)]+)\)\]", re.IGNORECASE)
_ADO_IMAGE_SIZE_RE = re.compile(r"(!\[[^\]]*\]\()\s*(<[^>]+>|[^)\s]+)\s+=(\d*)x(\d*)\s*\)")
_HTML_SRC_RE = re.compile(r"(<img\b[^>]*?\bsrc\s*=\s*)([\"'])(.*?)\2", re.IGNORECASE | re.DOTALL)
_HTML_HREF_RE = re.compile(r"(<a\b[^>]*?\bhref\s*=\s*)([\"'])(.*?)\2", re.IGNORECASE | re.DOTALL)


@dataclass
class Heading:
    level: int
    text: str
    anchor: str
    slug: str


@dataclass
class SubPage:
    title: str
    anchor: str


@dataclass
class RenderedDocument:
    path: Path
    doc_id: str
    title: str
    html: str
    headings: list[Heading]
    settings: DocumentSettings


@dataclass
class _DocContext:
    path: Path
    doc_id: str
    source_label: str
    slugs: SlugRegistry = field(default_factory=SlugRegistry)
    headings: list[Heading] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pre-processing (dialect normalisation before parsing)
# ---------------------------------------------------------------------------

def preprocess(text: str, path: Path, read_include: Callable[[Path, int], str] | None = None,
               depth: int = 0) -> str:
    """Rewrite Azure DevOps and Microsoft Learn syntax into CommonMark/GFM.

    Code fences are left untouched.
    """
    out: list[str] = []
    fence: tuple[str, int] | None = None
    in_ado_diagram = False
    for line in text.splitlines():
        match = _FENCE_RE.match(line)
        if fence is not None:
            out.append(line)
            if match and match.group(2)[0] == fence[0] and len(match.group(2)) >= fence[1] \
                    and not match.group(3).strip():
                fence = None
            continue
        if in_ado_diagram:
            if _ADO_CONTAINER_CLOSE_RE.match(line):
                out.append("```")
                in_ado_diagram = False
            else:
                out.append(line)
            continue
        if match:
            fence = (match.group(2)[0], len(match.group(2)))
            out.append(line)
            continue
        ado = _ADO_DIAGRAM_OPEN_RE.match(line)
        if ado:
            out.append("```" + ado.group(1).lower())
            in_ado_diagram = True
            continue
        if _DROP_FENCE_RE.match(line):
            continue
        stripped = line.strip()
        if stripped.lower() == "[[_toc_]]":
            out.extend(["", f'<div class="page-toc">{PAGE_TOC_MARKER}</div>', ""])
            continue
        if stripped.lower() == "[[_tosp_]]":
            out.extend(["", f'<div class="subpages">{SUBPAGES_MARKER}</div>', ""])
            continue
        if read_include is not None and stripped.upper().startswith("[!INCLUDE"):
            line = _INCLUDE_RE.sub(lambda m: read_include(path.parent / m.group(1).strip(), depth + 1), line)
        elif stripped.lower().startswith(":::image"):
            line = _MS_IMAGE_RE.sub(_ms_image, line)
        if "=" in line and "![" in line:
            line = _outside_code_spans(line, lambda seg: _ADO_IMAGE_SIZE_RE.sub(_ado_image_size, seg))
        out.append(line)
    if in_ado_diagram:
        out.append("```")
    return "\n".join(out) + "\n"


_CODE_SPAN_RE = re.compile(r"(`+)(?:.+?)\1")


def _outside_code_spans(line: str, transform: Callable[[str], str]) -> str:
    """Apply ``transform`` to the parts of ``line`` that are not inline code spans."""
    parts, last = [], 0
    for match in _CODE_SPAN_RE.finditer(line):
        parts.append(transform(line[last:match.start()]))
        parts.append(match.group(0))
        last = match.end()
    parts.append(transform(line[last:]))
    return "".join(parts)


def _ms_image(match: re.Match[str]) -> str:
    attrs = dict(_MS_ATTR_RE.findall(match.group("attrs")))
    alt = attrs.get("alt-text", "").replace("]", "\\]")
    return f"![{alt}]({attrs.get('source', '')})"


def _ado_image_size(match: re.Match[str]) -> str:
    width, height = match.group(3), match.group(4)
    attrs = " ".join(a for a in (f"width={width}" if width else "", f"height={height}" if height else "") if a)
    url = match.group(2)
    return f"{match.group(1)}{url}){{{attrs}}}" if attrs else f"{match.group(1)}{url})"


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------

def inline_text(token: Token) -> str:
    parts: list[str] = []
    for child in token.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif child.type == "image":
            parts.append(child.content)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def first_strong_direction(text: str) -> str | None:
    for ch in text:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            return "rtl"
        if bidi == "L":
            return "ltr"
    return None


def _strip_leading_chars(children: list[Token], count: int) -> None:
    """Remove ``count`` characters from the start of an inline token's text children."""
    while count > 0 and children:
        child = children[0]
        if child.type != "text":
            break
        if len(child.content) <= count:
            count -= len(child.content)
            children.pop(0)
        else:
            child.content = child.content[count:]
            count = 0
    while children and children[0].type == "text" and not children[0].content.strip():
        children.pop(0)
    if children and children[0].type in ("softbreak", "hardbreak"):
        children.pop(0)
    if children and children[0].type == "text":
        children[0].content = children[0].content.lstrip()


def _html_token(content: str, block: bool = False) -> Token:
    token = Token("html_block" if block else "html_inline", "", 0)
    token.content = content
    return token


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

class MarkdownRenderer:
    def __init__(self, source_dir: Path, resolver: LinkResolver, images: ImageProcessor,
                 diagrams: DiagramService, diagnostics: Diagnostics, *, inject_titles: bool = True) -> None:
        self.source_dir = source_dir.resolve()
        self.resolver = resolver
        self.images = images
        self.diagrams = diagrams
        self.diagnostics = diagnostics
        self.inject_titles = inject_titles
        self._formatter = HtmlFormatter(nowrap=True)
        self.md = self._build_parser()

    # -- parser configuration -----------------------------------------------
    def _build_parser(self) -> MarkdownIt:
        md = MarkdownIt("commonmark", {"html": True, "linkify": True, "typographer": False})
        md.enable(["table", "strikethrough", "linkify"])
        # Only link text with a scheme or "www.": fuzzy matching turns "README.md" into http://README.md.
        md.linkify.set({"fuzzy_link": False, "fuzzy_email": False})
        md.use(footnote_plugin)
        md.use(deflist_plugin)
        md.use(attrs_plugin)
        md.use(attrs_block_plugin)
        md.core.ruler.push("mdbookpdf_headings", self._rule_headings)
        md.core.ruler.push("mdbookpdf_alerts", self._rule_alerts)
        md.core.ruler.push("mdbookpdf_tasks", self._rule_tasks)
        md.core.ruler.push("mdbookpdf_links_images", self._rule_links_images)
        md.core.ruler.push("mdbookpdf_direction", self._rule_direction)
        md.add_render_rule("fence", self._render_fence)
        md.add_render_rule("code_block", self._render_code_block)
        return md

    # -- core rules ------------------------------------------------------------
    @staticmethod
    def _ctx(state: StateCore) -> _DocContext:
        return state.env["mdbookpdf"]

    def _rule_headings(self, state: StateCore) -> None:
        ctx = self._ctx(state)
        tokens = state.tokens
        for i, token in enumerate(tokens):
            if token.type != "heading_open" or i + 1 >= len(tokens):
                continue
            text = inline_text(tokens[i + 1])
            custom = token.attrGet("id")
            slug = ctx.slugs.unique(str(custom) if custom else slugify(text), fallback="section")
            anchor = heading_anchor(ctx.doc_id, slug)
            token.attrSet("id", anchor)
            ctx.headings.append(Heading(int(token.tag[1]), text, anchor, slug))
        self.resolver.known_anchors[ctx.doc_id] = {h.slug for h in ctx.headings}

    def _rule_alerts(self, state: StateCore) -> None:
        tokens = state.tokens
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token.type == "blockquote_open" and i + 2 < len(tokens) \
                    and tokens[i + 1].type == "paragraph_open" and tokens[i + 2].type == "inline":
                inline = tokens[i + 2]
                match = re.match(r"^\[!(" + "|".join(ALERT_TYPES) + r")\][ \t]*(?:\n|$)", inline.content,
                                 re.IGNORECASE)
                if match:
                    kind = match.group(1).lower()
                    token.attrJoin("class", f"alert alert-{kind}")
                    _strip_leading_chars(inline.children or [], len(kind) + 3)
                    inline.content = inline.content[match.end():]
                    tokens.insert(i + 1, _html_token(
                        f'<p class="alert-title">{kind.capitalize()}</p>\n', block=True))
            i += 1

    def _rule_tasks(self, state: StateCore) -> None:
        tokens = state.tokens
        for i, token in enumerate(tokens):
            if token.type != "list_item_open":
                continue
            j = i + 1
            if j < len(tokens) and tokens[j].type == "paragraph_open":
                j += 1
            if j >= len(tokens) or tokens[j].type != "inline":
                continue
            inline = tokens[j]
            match = re.match(r"^\[([ xX])\](?:\s|$)", inline.content)
            if not match or not inline.children or inline.children[0].type != "text":
                continue
            checked = match.group(1) in "xX"
            _strip_leading_chars(inline.children, 3)
            inline.content = inline.content[3:].lstrip()
            css = "task-box checked" if checked else "task-box"
            inline.children.insert(0, _html_token(f'<span class="{css}"></span> '))
            token.attrJoin("class", "task-list-item")
            # Mark the enclosing list.
            for k in range(i - 1, -1, -1):
                if tokens[k].type in ("bullet_list_open", "ordered_list_open") and tokens[k].level == token.level - 1:
                    if "contains-task-list" not in str(tokens[k].attrGet("class") or ""):
                        tokens[k].attrJoin("class", "contains-task-list")
                    break

    def _rule_links_images(self, state: StateCore) -> None:
        ctx = self._ctx(state)
        for token in state.tokens:
            if token.type in ("html_block", "html_inline"):
                token.content = self._rewrite_html(token.content, ctx)
            if token.type != "inline" or not token.children:
                continue
            new_children: list[Token] = []
            for child in token.children:
                if child.type == "link_open":
                    href = str(child.attrGet("href") or "")
                    child.attrSet("href", self.resolver.resolve(href, ctx.path))
                    if is_external(href):
                        child.attrJoin("class", "external")
                elif child.type == "image":
                    src = str(child.attrGet("src") or "")
                    uri = self.images.resolve(src, ctx.path)
                    if uri is None:
                        alt = html.escape(child.content or src)
                        new_children.append(_html_token(
                            f'<span class="missing-image" title="{html.escape(src)}">'
                            f'Image not available: {alt or html.escape(src)}</span>'))
                        continue
                    child.attrSet("src", uri)
                elif child.type == "html_inline":
                    child.content = self._rewrite_html(child.content, ctx)
                new_children.append(child)
            token.children = new_children

    def _rewrite_html(self, content: str, ctx: _DocContext) -> str:
        if "<img" in content.lower():
            def fix_src(m: re.Match[str]) -> str:
                uri = self.images.resolve(html.unescape(m.group(3)), ctx.path)
                return f"{m.group(1)}{m.group(2)}{html.escape(uri) if uri else m.group(3)}{m.group(2)}"
            content = _HTML_SRC_RE.sub(fix_src, content)
        if "<a" in content.lower():
            def fix_href(m: re.Match[str]) -> str:
                href = self.resolver.resolve(html.unescape(m.group(3)), ctx.path)
                return f"{m.group(1)}{m.group(2)}{html.escape(href)}{m.group(2)}"
            content = _HTML_HREF_RE.sub(fix_href, content)
        return content

    def _rule_direction(self, state: StateCore) -> None:
        tokens = state.tokens
        for i, token in enumerate(tokens):
            if token.type != "inline" or i == 0:
                continue
            if first_strong_direction(token.content) != "rtl":
                continue
            opener = tokens[i - 1]
            if opener.type == "paragraph_open" and opener.hidden and i >= 2 and tokens[i - 2].type == "list_item_open":
                opener = tokens[i - 2]
            if opener.type in ("paragraph_open", "heading_open", "th_open", "td_open", "list_item_open",
                               "dt_open", "dd_open"):
                opener.attrSet("dir", "rtl")

    # -- render rules ---------------------------------------------------------
    def _highlight(self, code: str, lang: str) -> str:
        lang_class = f' class="language-{html.escape(lang)}"' if lang else ""
        try:
            lexer = get_lexer_by_name(lang, stripall=False) if lang else None
        except ClassNotFound:
            lexer = None
        body = pygments_highlight(code, lexer, self._formatter) if lexer else html.escape(code)
        return f'<pre class="highlight"><code{lang_class}>{body}</code></pre>\n'

    def _render_fence(self, tokens, idx, options, env) -> str:  # noqa: ANN001
        token = tokens[idx]
        info = (token.info or "").strip()
        lang = info.split(maxsplit=1)[0] if info else ""
        lang = lang.strip("{}.")
        kind = self.diagrams.kind_for(lang)
        if kind:
            ctx: _DocContext = env["mdbookpdf"]
            image = self.diagrams.render(lang, token.content, ctx.source_label)
            if image is not None:
                style = f' style="width: {image.display_width_px:.0f}px"' if image.display_width_px else ""
                label = "Mermaid diagram" if kind == "mermaid" else "PlantUML diagram"
                return (f'<figure class="diagram diagram-{kind}"><img src="{html.escape(image.uri)}" '
                        f'alt="{label}"{style}></figure>\n')
            title = "Mermaid" if kind == "mermaid" else "PlantUML"
            return (f'<div class="diagram-unavailable"><p class="diagram-unavailable-title">'
                    f'{title} diagram (not rendered)</p>{self._highlight(token.content, "text")}</div>\n')
        return self._highlight(token.content, lang)

    def _render_code_block(self, tokens, idx, options, env) -> str:  # noqa: ANN001
        return self._highlight(tokens[idx].content, "")

    # -- public API -------------------------------------------------------------
    def read_include(self, path: Path, depth: int) -> str:
        if depth > MAX_INCLUDE_DEPTH:
            self.diagnostics.warn("include", f"include depth exceeded at {path.name}")
            return ""
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError:
            self.diagnostics.warn("include", f"included file {path} not found")
            return ""
        _, body, _ = split_front_matter(text)
        return preprocess(body, path, self.read_include, depth).strip()

    def render(self, path: Path, body: str, settings: DocumentSettings, fallback_title: str,
               subpages: list[SubPage] | None = None) -> RenderedDocument:
        doc_id = self.resolver.doc_id(path)
        label = self._rel(path)
        ctx = _DocContext(path=path.resolve(), doc_id=doc_id, source_label=label)
        text = preprocess(body, path, self.read_include)
        env = {"mdbookpdf": ctx, "docId": doc_id}
        html_out = self.md.render(text, env).replace("↩︎", "↩")

        h1 = next((h for h in ctx.headings if h.level == 1), None)
        title = settings.title or (h1.text if h1 else fallback_title)
        if self.inject_titles and h1 is None:
            slug = ctx.slugs.unique(slugify(title), fallback="title")
            anchor = heading_anchor(doc_id, slug)
            dir_attr = ' dir="rtl"' if first_strong_direction(title) == "rtl" else ""
            html_out = f'<h1 id="{anchor}" class="injected-title"{dir_attr}>{html.escape(title)}</h1>\n' + html_out
            ctx.headings.insert(0, Heading(1, title, anchor, slug))

        if PAGE_TOC_MARKER in html_out:
            html_out = html_out.replace(PAGE_TOC_MARKER, self._page_toc(ctx.headings))
        if SUBPAGES_MARKER in html_out:
            html_out = html_out.replace(SUBPAGES_MARKER, self._subpages(subpages or []))
        return RenderedDocument(path=path, doc_id=doc_id, title=title, html=html_out,
                                headings=ctx.headings, settings=settings)

    @staticmethod
    def _page_toc(headings: list[Heading]) -> str:
        entries = [h for h in headings if h.level > 1] or headings
        if not entries:
            return ""
        base = min(h.level for h in entries)
        items = "".join(
            f'<li class="page-toc-level-{h.level - base + 1}"><a href="#{h.anchor}">{html.escape(h.text)}</a></li>'
            for h in entries)
        return f'<ul class="page-toc-list">{items}</ul>'

    @staticmethod
    def _subpages(pages: list[SubPage]) -> str:
        if not pages:
            return ""
        items = "".join(f'<li><a href="#{p.anchor}">{html.escape(p.title)}</a></li>' for p in pages)
        return f'<ul class="subpages-list">{items}</ul>'

    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.source_dir).as_posix()
        except ValueError:
            return str(path)
