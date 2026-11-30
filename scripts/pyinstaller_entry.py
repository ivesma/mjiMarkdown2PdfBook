"""Entry point for the PyInstaller executable.

When Pango DLLs were bundled (Windows), point WeasyPrint and fontconfig at
them before WeasyPrint is imported.
"""

import os
import sys
from pathlib import Path


def _use_bundled_gtk() -> None:
    base = Path(getattr(sys, "_MEIPASS", ""))
    gtk = base / "gtk"
    if getattr(sys, "frozen", False) and gtk.is_dir():
        os.environ.setdefault("WEASYPRINT_DLL_DIRECTORIES", str(gtk))
        fonts_conf = gtk / "etc" / "fonts" / "fonts.conf"
        if fonts_conf.is_file():
            os.environ.setdefault("FONTCONFIG_FILE", str(fonts_conf))
            os.environ.setdefault("FONTCONFIG_PATH", str(fonts_conf.parent))


_use_bundled_gtk()

from mdbookpdf.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
