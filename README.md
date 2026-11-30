# mdbookpdf

Turn a folder of Markdown documents into a single PDF book with a cover, table of contents,
bookmarks, clickable links, rendered Mermaid and PlantUML diagrams, custom CSS themes, multilingual
Unicode text and mixed page sizes.

```bash
mdbookpdf build docs/ --output book.pdf --style corporate.css \
  --title "Platform Engineering Guide" --author "Martin Ives"
```

Built on **markdown-it-py**, **Jinja2**, **WeasyPrint**, **pypdf**, **Pillow**, **Mermaid CLI** and
**PlantUML**, with **Playwright/Chromium** as a fallback PDF engine.

---

## Contents

- [Features](#features)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Command-line reference](#command-line-reference)
- [Book configuration (`book.yml` / `book.json`)](#book-configuration)
- [Document order](#document-order)
- [Front matter and mixed page sizes](#front-matter-and-mixed-page-sizes)
- [Markdown support](#markdown-support)
- [Images](#images)
- [Diagrams](#diagrams)
- [Styling and themes](#styling-and-themes)
- [How it works](#how-it-works)
- [Docker](#docker)
- [Executables](#executables)
- [CI/CD (Azure Pipelines)](#cicd-azure-pipelines)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)

## Features

| Area | What you get |
| --- | --- |
| Input | Recursive folder scan; every file read as UTF-8; CommonMark, GFM, Azure DevOps wiki and Azure Pipelines / Microsoft Learn syntax |
| Order | Folder hierarchy with natural sort (`2-x` before `10-x`), Azure DevOps `.order` files, or an explicit `toc.yml` / `book.json` manifest |
| Markdown | Headings, lists, task lists, tables, code blocks with syntax highlighting, blockquotes, GFM alerts, footnotes, definition lists, inline formatting, raw HTML, attribute lists |
| Images | PNG, JPEG, GIF, SVG (kept as vectors), WebP/BMP/TIFF (converted to PNG); relative, wiki-absolute and filesystem paths; aspect ratio kept; large images scaled down; EXIF rotation applied; missing images produce a warning and a placeholder |
| Links | External URLs stay clickable; links between documents (`../guide/setup.md#install`, `/Guide/Setup`) become internal PDF links, including across sections with different page sizes |
| TOC | Cover page and a table of contents with page numbers and dot leaders; nested PDF bookmarks that follow the folder hierarchy; roman page labels (i, ii) for the front matter |
| Diagrams | Mermaid (`mmdc`) and PlantUML (`plantuml`, JAR, Docker or server), rendered to images and cached by content hash |
| Styling | Built-in `default`, `corporate` and `dark` themes; your own CSS controls fonts, colours, margins, headers and footers, page breaks, tables, code and the TOC |
| Page sizes | `page-size` / `orientation` in front matter: A4 portrait, A3 landscape and Letter can all appear in one PDF |
| PDF | Embedded, subset fonts; searchable Unicode text; bookmarks; internal and external links; page numbers and page labels; Title, Author, Subject, Keywords and Lang metadata |
| Platforms | Windows, Linux, macOS; Docker image; single-file executables |

## Installation

Requires Python 3.10 or later. WeasyPrint also needs the **Pango** text library:

| Platform | Pango install |
| --- | --- |
| Debian / Ubuntu | `sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core fonts-noto-cjk` |
| Fedora / RHEL | `sudo dnf install pango google-noto-sans-fonts google-noto-sans-cjk-fonts` |
| macOS | `brew install pango` |
| Windows | Install [MSYS2](https://www.msys2.org/), run `pacman -S mingw-w64-ucrt-x86_64-pango`, then set `WEASYPRINT_DLL_DIRECTORIES=C:\msys64\ucrt64\bin`. Or use the standalone `.exe`, which bundles Pango |

```bash
pip install .                    # from a clone of this repository
pip install ".[playwright]"      # optional: Chromium fallback engine
playwright install chromium      #           (only if you installed the extra above)
mdbookpdf doctor                 # check engines, diagram tools and fonts
```

Optional diagram tools:

```bash
npm install -g @mermaid-js/mermaid-cli     # Mermaid (mmdc)
# PlantUML: any one of
#   - a 'plantuml' launcher on PATH (apt install plantuml / brew install plantuml / choco install plantuml)
#   - Java + plantuml.jar  (--plantuml-jar path or PLANTUML_JAR=path)
#   - Docker               (--plantuml-mode docker)
```

For the full set of languages, install fonts that cover them: the Noto families on Linux. Windows
already ships Segoe UI, Microsoft YaHei, Yu Gothic, Malgun Gothic and Nirmala UI, which the
built-in font stacks use.

## Quick start

```bash
mdbookpdf build samples/docs -o platform-guide.pdf
```

The [`samples/docs`](samples/docs) book covers every feature: multilingual text, tables, images in
all formats, Mermaid and PlantUML, Azure DevOps wiki syntax, an A3 landscape chapter and a US
Letter appendix. Its settings are in [`samples/docs/book.yml`](samples/docs/book.yml).

From Python:

```python
from pathlib import Path
from mdbookpdf.builder import BookBuilder
from mdbookpdf.config import BookConfig

result = BookBuilder(BookConfig(source_dir=Path("docs"), title="My Book", styles=["corporate"])).build()
print(result.output, result.pages, result.warnings)
```

## Command-line reference

```text
mdbookpdf build SOURCE [options]     Build a PDF from the Markdown files in SOURCE
mdbookpdf doctor                     Check engines, diagram renderers and fonts
mdbookpdf themes                     List built-in themes
mdbookpdf --version
```

| Option | Description |
| --- | --- |
| `-o, --output FILE` | Output PDF (default: `<folder-name>.pdf` in the current folder) |
| `-s, --style NAME` | Theme or CSS file; repeatable, later files override earlier ones |
| `--title`, `--subtitle`, `--author`, `--subject`, `--keywords "a, b"` | Cover text and PDF metadata |
| `--language CODE` | Document language (`en`, `fr`, `ar`, `ja`, ...), also stored in the PDF |
| `--doc-version`, `--date` | Shown on the cover |
| `-c, --config FILE` | `book.yml` / `book.json` (found automatically in SOURCE) |
| `--manifest FILE`, `--order auto\|alpha\|manifest` | Document ordering (see [Document order](#document-order)) |
| `--page-size A4`, `--orientation portrait` | Default page geometry |
| `--toc/--no-toc`, `--toc-depth N`, `--bookmark-depth N` | Table of contents and bookmark depth |
| `--cover/--no-cover`, `--cover-image FILE` | Cover page |
| `--outline nested\|flat` | Bookmarks follow the folder hierarchy (`nested`) or heading levels only |
| `--inject-titles/--no-inject-titles` | Add an H1 to documents that have none (on by default) |
| `--highlight-style NAME` | Pygments style for code (default chosen by the theme) |
| `--template-dir DIR` | Override `page.html.j2`, `cover.html.j2`, `toc.html.j2`, `content.html.j2` |
| `--engine auto\|weasyprint\|playwright` | PDF engine (`auto` tries WeasyPrint, then Playwright) |
| `--exclude GLOB` | Skip files or folders; repeatable |
| `--cache-dir DIR`, `--no-cache` | Cache for diagrams and converted images (default `./.mdbookpdf-cache`) |
| `--offline` | Never fetch remote images |
| `--max-image-pixels N` | Downscale raster images whose longest side exceeds N px (default 3000) |
| `--diagrams/--no-diagrams` | Turn diagram rendering on or off |
| `--mermaid-cmd`, `--mermaid-format png\|svg`, `--mermaid-theme`, `--puppeteer-config` | Mermaid options |
| `--plantuml-mode auto\|command\|jar\|docker\|server`, `--plantuml-cmd`, `--plantuml-jar`, `--plantuml-server`, `--plantuml-format svg\|png` | PlantUML options |
| `--strict` | Exit with code 2 if there were any warnings (useful in CI) |
| `--keep-html DIR` | Save the intermediate HTML, for debugging CSS |
| `-v` / `-vv` / `-q` | More, debug or less output |

Exit codes: `0` success, `1` error, `2` warnings in `--strict` mode.

## Book configuration

`book.yml`, `book.yaml` or `book.json` in the source folder is loaded automatically. Command-line
options override it. Relative paths are resolved from the config file's folder.

```yaml
title: Platform Engineering Guide
subtitle: Internal handbook
author: Martin Ives
subject: Platform engineering practices
keywords: [platform, azure devops, kubernetes]
language: en
version: "2.1"
style: [corporate, styles/overrides.css]
page-size: A4
orientation: portrait
toc-depth: 3
cover-image: images/logo.png
exclude: ["drafts/*", "includes/*"]
mermaid: { theme: neutral, format: png, scale: 2 }
plantuml: { mode: jar, jar: /opt/plantuml/plantuml.jar, format: svg }
chapters:                       # optional explicit order (see below)
  - index.md
  - { file: architecture/index.md, title: Architecture, children: [architecture/overview.md] }
  - appendix/                   # a folder entry is expanded automatically
```

## Document order

The first of these that applies is used:

1. **`--manifest FILE`**: a `toc.yml` or a `book.json` / `book.yml` with `chapters`.
2. **`chapters`** in `book.yml` / `book.json`.
3. **`toc.yml`** (DocFX style) in the source folder:

   ```yaml
   - name: Introduction
     href: intro.md
   - name: Architecture          # a group with no page of its own
     items:
       - href: architecture/overview.md
       - href: architecture/landscape.md
   - href: appendix/             # folder: expanded with the rules below
   - href: reference/toc.yml     # nested manifest
   ```

4. **The filesystem**: folders in natural order, with
   - `index.md`, `README.md` or `_index.md` as the folder's own first page;
   - Azure DevOps **`.order`** files (one page name per line) taking precedence in their folder;
   - the Azure DevOps wiki layout `Page.md` + `Page/` making the folder's pages sub-pages of `Page.md`.

`--order alpha` ignores manifests and `.order` files. Hidden folders, `node_modules` and the cache
folder are always skipped.

## Front matter and mixed page sizes

```markdown
---
title: System Landscape          # TOC/bookmark title; injected as an H1 if the page has none
page-size: A3                    # A0-A6, B3-B5, Letter, Legal, Tabloid, Executive or "210mm 297mm"
orientation: landscape           # portrait | landscape  (or: landscape: true)
lang: ja                         # language for fonts and hyphenation
dir: rtl                         # rtl | ltr | auto
class: wide-tables               # extra CSS class on the <article>
toc: false                       # leave this document out of the TOC and bookmarks
page-break: false                # don't start this document on a new page
draft: true                      # leave this document out of the book entirely
---
```

Consecutive documents with the same page geometry are rendered together as one **section**. Each
section is rendered on its own with WeasyPrint, and the sections are merged with pypdf. Page
numbering continues across sections, and links, TOC entries and bookmarks that point into another
section still work (see [How it works](#how-it-works)).

## Markdown support

| Syntax | Example |
| --- | --- |
| CommonMark | headings, emphasis, lists, code, blockquotes, links, images, HTML |
| GFM | tables with alignment, `~~strike~~`, autolinks, `- [x] tasks`, footnotes `[^1]`, alerts `> [!NOTE]` / `[!TIP]` / `[!IMPORTANT]` / `[!WARNING]` / `[!CAUTION]` |
| Azure DevOps wiki | `::: mermaid` blocks, `[[_TOC_]]` (page TOC), `[[_TOSP_]]` (sub-page list), `![x](a.png =300x200)` sizes, wiki-absolute links `/Folder/Page`, page titles from file names (`Getting-Started.md` becomes "Getting Started"), `.order` |
| Microsoft Learn / Azure Pipelines docs | `> [!NOTE]` alerts, `[!INCLUDE [x](includes/file.md)]`, `:::image type="content" source="..." alt-text="...":::`; `::: moniker` and `::: zone` markers are removed |
| Extras | `{#id .class width=300}` attributes, definition lists, Pygments highlighting for 500+ languages |

Right-to-left paragraphs (Arabic, Hebrew) are detected automatically and given `dir="rtl"`.

## Images

| Reference | Resolved against |
| --- | --- |
| `img/a.png`, `../img/a.png` | the referencing document's folder (then the book root) |
| `/.attachments/a.png` | the book root (Azure DevOps convention), then the filesystem root |
| `C:\pics\a.png`, `file:///...` | the filesystem |
| `https://...` | downloaded at build time (skipped with `--offline`) |

PNG, JPEG and GIF are embedded as they are. WebP, BMP and TIFF are converted to PNG in the cache.
SVG is embedded as vector graphics. Images wider than the page are scaled to fit, keeping their
aspect ratio. Very large images (over `--max-image-pixels`) are downscaled to keep the PDF small.
A missing image produces a `missing-image` warning and a visible placeholder; the build carries on.

## Diagrams

````markdown
```mermaid
flowchart LR
  A --> B
```

```plantuml
Alice -> Bob : hello
```
````

`puml` and `uml` work as PlantUML fence names too; `@startuml`/`@enduml` are added if missing.
Rendered images are stored in `<cache>/diagrams/<kind>-<sha256>.<ext>`, and the hash covers the
diagram source and every option, so an unchanged diagram is never rendered twice. If a renderer
is missing or a diagram fails, the source is shown in a highlighted box, a warning is printed and
the build continues.

- **Mermaid** defaults to PNG at 2× scale. Mermaid's SVG uses HTML labels (`<foreignObject>`),
  which WeasyPrint cannot draw; with `--mermaid-format svg` mdbookpdf asks Mermaid for plain SVG
  text labels instead. In containers, pass a Puppeteer config with `--no-sandbox`
  (`--puppeteer-config`, or the `MDBOOKPDF_PUPPETEER_CONFIG` environment variable).
- **PlantUML** defaults to SVG. `auto` mode uses `plantuml` on PATH, then `PLANTUML_JAR` + Java.
  `docker` mode runs `plantuml/plantuml`. `server` mode sends the diagram source to the URL you
  give, so use it only with a server you trust.

## Styling and themes

Stylesheets load in this order:

1. built-in `base.css`: page structure (running header and footer, cover and TOC pages, breaks);
2. your themes (`--style`, repeatable): `default` (used if you give none), `corporate`, `dark`, or your own CSS;
3. generated page geometry for each section (from front matter or `--page-size`).

`--style corporate.css` is looked up as given, then in the source folder, then in `<source>/styles/`,
then among the built-in themes. To start your own theme, copy one from
[`src/mdbookpdf/styles/`](src/mdbookpdf/styles), or see the small override in
[`samples/docs/styles/sample-brand.css`](samples/docs/styles/sample-brand.css).

Selectors you can style:

| Selector | Element |
| --- | --- |
| `@page`, `@page cover`, `@page toc` | margins, header and footer margin boxes, page backgrounds |
| `string(chapter)`, `string(book-title)`, `counter(page)` | running header and footer content |
| `article.document`, `article.document h1` | each source document; H1 sets the running chapter title |
| `.book-toc`, `.toc-level-1` … `.toc-level-6`, `.toc-title` | table of contents (`a::after { content: leader('.') attr(data-page) }`) |
| `.cover`, `.cover-title`, `.cover-subtitle`, `.cover-author`, `.cover-meta`, `.cover-image` | cover page |
| `pre.highlight`, `code`, `table`, `th`, `td`, `blockquote` | content |
| `blockquote.alert-note` / `-tip` / `-important` / `-warning` / `-caution`, `.alert-title` | alerts |
| `figure.diagram-mermaid`, `figure.diagram-plantuml`, `.diagram-unavailable` | diagrams |
| `.missing-image`, `.task-box(.checked)`, `.page-toc`, `.subpages`, `section.footnotes` | everything else |
| `.page-break` | forces a page break (`<div class="page-break"></div>`) |

A theme picks its code colours with a comment, e.g. `/* mdbookpdf: highlight-style=monokai */`.

## How it works

```mermaid
flowchart LR
  D[Discover & order<br/>toc.yml / .order / folders] --> P[Front matter +<br/>markdown-it-py]
  P --> X[Diagrams: mmdc / PlantUML<br/>cached by hash]
  P --> I[Images: resolve,<br/>convert, downscale]
  P --> G[Group by page geometry]
  G --> R[WeasyPrint renders each section<br/>and reports anchor + link positions]
  R --> T[Cover + TOC rendered<br/>with real page numbers]
  T --> M[pypdf merge: GoTo links,<br/>nested bookmarks, page labels, metadata]
```

The pipeline lives in `src/mdbookpdf/builder.py`:

1. Content sections are rendered in order, so each one knows the page number it starts on.
   CSS `@page :first { counter-reset: page N }` keeps the numbering continuous.
2. WeasyPrint's `Document` API reports where every anchor and internal link landed on its page.
   Internal link annotations are taken out of each section and recreated after the merge as
   explicit GoTo destinations, which is how links work across sections with different page sizes.
3. The cover and TOC are rendered last, using the now-known page numbers, and put at the front.
4. pypdf merges the sections; adds the bookmark tree (nested by folder depth and heading level),
   page labels (`Cover`, `i`, `ii`, `1`, `2`, ...), metadata and `/Lang`; and sets the viewer to
   open with bookmarks showing.

The Playwright/Chromium fallback works the same way, but finds heading positions by searching the
page text, and turns sentinel URLs into internal links.

## Docker

The image includes WeasyPrint, Noto fonts (Latin, Arabic, Hebrew, Devanagari, CJK), Mermaid CLI
with Chromium, and PlantUML with Java and Graphviz.

```bash
docker build -t mdbookpdf .
docker run --rm -v "$PWD:/work" mdbookpdf build docs --output book.pdf --style corporate
# PowerShell:  docker run --rm -v "${PWD}:/work" mdbookpdf build docs --output book.pdf
# run the test suite inside the image:
docker run --rm --entrypoint sh mdbookpdf -c "pip install --user pytest && cd /opt/mdbookpdf && python -m pytest -q -p no:cacheprovider"
```

## Executables

```bash
pip install -e ".[dev]"
python scripts/build_executable.py                         # Linux: uses the system Pango at run time
python scripts/build_executable.py --gtk-dir C:\msys64\ucrt64\bin   # Windows: bundles Pango + fontconfig
```

This produces `dist/mdbookpdf(.exe)`, a single file. On Windows, the bundled Pango DLLs mean the
`.exe` needs nothing else installed. Mermaid CLI and PlantUML stay external tools.

## CI/CD (Azure Pipelines)

[`azure-pipelines.yml`](azure-pipelines.yml) runs:

- **Test**: ruff; pytest on Ubuntu (Python 3.10–3.13) and Windows (Pango from the agent's MSYS2),
  including the real-WeasyPrint integration tests; JUnit and coverage reports.
- **Package**: wheel and sdist; Linux and Windows executables (smoke-tested on the sample book);
  the Docker image, which runs the test suite with Mermaid and PlantUML, builds the sample book in
  `--strict` mode and publishes it as an artifact. The image is pushed to a registry when the
  `dockerRegistryServiceConnection` variable is set.

To publish your own documentation from a pipeline:

```yaml
- script: |
    pip install mdbookpdf     # or: docker run ... mdbookpdf build ...
    mdbookpdf build docs --output $(Build.ArtifactStagingDirectory)/docs.pdf --style corporate --strict
- publish: $(Build.ArtifactStagingDirectory)/docs.pdf
  artifact: documentation
```

## Development

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                        # unit tests use a fake PDF engine; integration tests need Pango
ruff check src tests scripts
python scripts/generate_sample_images.py          # regenerate the sample images
```

| Module | Responsibility |
| --- | --- |
| `discovery.py` | file discovery, `.order`, `toc.yml` / `book.json` manifests |
| `frontmatter.py`, `pagesize.py` | per-document settings and page geometry |
| `markdown_renderer.py` | markdown-it-py setup, dialect preprocessing, token rules (ids, alerts, tasks, RTL, links) |
| `links.py`, `images.py`, `diagrams.py` | link rewriting, image handling, diagram rendering and caching |
| `html_builder.py`, `templates/`, `styles/` | Jinja2 templates and CSS |
| `engines/` | WeasyPrint (primary) and Playwright (fallback) engines |
| `assembler.py` | pypdf merge: links, bookmarks, labels, metadata |
| `builder.py`, `cli.py` | pipeline and command line |

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `WeasyPrint could not be loaded` | Install Pango (see [Installation](#installation)). On Windows, set `WEASYPRINT_DLL_DIRECTORIES` |
| Boxes (tofu) instead of CJK, Arabic or Devanagari | Install fonts for that script (`fonts-noto-cjk`, `fonts-noto-core`) and run `mdbookpdf doctor` |
| `mermaid-unavailable` warning | `npm i -g @mermaid-js/mermaid-cli`, or `--mermaid-cmd "npx -y @mermaid-js/mermaid-cli"` |
| `mmdc` fails with "Could not find Chrome" | Recent npm versions block Puppeteer's postinstall download. Run `npx puppeteer browsers install chrome-headless-shell`, or set `PUPPETEER_EXECUTABLE_PATH` to an installed Chrome or Chromium |
| Mermaid fails in Docker/CI with sandbox errors | `--puppeteer-config` pointing to `{"args": ["--no-sandbox"]}` |
| `plantuml-unavailable` warning | Install PlantUML, set `PLANTUML_JAR`, or use `--plantuml-mode docker` |
| A broken-link warning for a cross-document link | Check the relative path; Azure DevOps style `/Folder/Page` links are resolved from the book root |
| Styles don't apply as expected | `--keep-html out/` and open the HTML in a browser; WeasyPrint warnings show with `-vv` |

## Known limitations

- **pymdown-extensions** is a Python-Markdown plugin set and doesn't work with markdown-it-py.
  The same features come from `mdit-py-plugins` (footnotes, attributes, definition lists) and
  mdbookpdf's own token rules (tasks, alerts, Azure DevOps and Microsoft Learn syntax).
- Merging sections with pypdf keeps text, fonts, links and bookmarks, but drops WeasyPrint's
  tagged-PDF structure tree and PDF/A identification. Use a single page geometry and WeasyPrint
  directly if you need archival PDF/A.
- The Playwright fallback puts link and bookmark destinations at the top of the right page rather
  than at the exact heading. Running headers need Chromium 131 or later.
- Math (LaTeX) is not rendered.
