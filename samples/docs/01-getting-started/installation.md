---
title: Installation
---

# Installation

## Requirements

| Component | Version | Required | Notes |
|:----------|:-------:|:--------:|------:|
| Python | 3.10+ | ✅ | CPython on Windows or Linux |
| Pango | 1.44+ | ✅ | Used by WeasyPrint for text layout |
| Mermaid CLI | 10+ | ➖ | `npm i -g @mermaid-js/mermaid-cli` |
| PlantUML | 1.2023+ | ➖ | JAR, native, Docker or server |

## Install the package

```bash
python -m venv .venv
. .venv/bin/activate
pip install mdbookpdf
mdbookpdf doctor
```

On Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install mdbookpdf
```

## Build your first book

```python
from pathlib import Path
from mdbookpdf.config import BookConfig
from mdbookpdf.builder import BookBuilder

result = BookBuilder(BookConfig(source_dir=Path("docs"), title="My Book")).build()
print(f"{result.pages} pages written to {result.output}")
```

> [!NOTE]
> Rendered diagrams and converted images are cached in `.mdbookpdf-cache`, so later builds are fast.

> [!WARNING]
> Remote images are downloaded at build time. Use `--offline` in locked-down build agents.

### Checklist

- [x] Install Python
- [x] Install mdbookpdf
- [ ] Install Mermaid CLI
- [ ] Install PlantUML

### Inline formatting

Text can be **bold**, *italic*, ***both***, ~~struck through~~, `inline code`, or a
[link to the welcome page](../index.md). Keyboard keys: <kbd>Ctrl</kbd> + <kbd>P</kbd>.

Footnotes are supported[^weasy] and numbered per document[^order].

Term
: Definition lists work too.

[^weasy]: WeasyPrint is the default PDF engine; Playwright/Chromium is the fallback.
[^order]: Ordering comes from `toc.yml`, `book.json`, `.order` files or natural file-name order.
