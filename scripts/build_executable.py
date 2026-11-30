"""Build a single-file ``mdbookpdf`` executable with PyInstaller (Windows or Linux).

    pip install -e ".[dev]"
    python scripts/build_executable.py                    # -> dist/mdbookpdf(.exe)

WeasyPrint needs Pango at run time.

* Linux: the executable uses the system's Pango (``libpango-1.0-0``), which is
  usually present or a single ``apt install`` away.
* Windows: pass ``--gtk-dir`` (or set ``WEASYPRINT_DLL_DIRECTORIES``) pointing
  at a folder with the Pango DLLs, e.g. MSYS2's ``ucrt64\\bin``. The DLLs and
  their dependencies, plus the fontconfig configuration, are bundled so the
  .exe runs on machines without GTK.

Mermaid CLI and PlantUML are external tools and are not bundled.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "scripts" / "pyinstaller_entry.py"
WINDOWS_PANGO_DLLS = [
    "libgobject-2.0-0.dll", "libpango-1.0-0.dll", "libpangoft2-1.0-0.dll", "libharfbuzz-0.dll",
    "libharfbuzz-subset-0.dll", "libfontconfig-1.dll",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gtk-dir", default=os.environ.get("WEASYPRINT_DLL_DIRECTORIES"),
                        help="Windows: folder containing the Pango/GTK DLLs to bundle.")
    parser.add_argument("--onedir", action="store_true", help="Build a folder instead of a single file.")
    parser.add_argument("--name", default="mdbookpdf")
    args = parser.parse_args()

    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller", str(ENTRY),
        "--name", args.name, "--noconfirm", "--clean", "--console",
        "--onedir" if args.onedir else "--onefile",
        "--collect-data", "mdbookpdf", "--collect-submodules", "mdbookpdf",
        "--collect-data", "weasyprint", "--collect-data", "pyphen",
        "--collect-submodules", "pygments", "--collect-data", "linkify_it",
        "--copy-metadata", "weasyprint", "--copy-metadata", "mdbookpdf",
        "--exclude-module", "tkinter", "--exclude-module", "playwright",
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build"),
    ]
    env = os.environ.copy()
    if os.name == "nt":
        if not args.gtk_dir:
            print("warning: no --gtk-dir given; the .exe will need Pango installed separately "
                  "(WEASYPRINT_DLL_DIRECTORIES).", file=sys.stderr)
        else:
            gtk = Path(args.gtk_dir.split(os.pathsep)[0]).resolve()
            env["PATH"] = f"{gtk}{os.pathsep}{env.get('PATH', '')}"  # lets PyInstaller find DLL dependencies
            for dll in WINDOWS_PANGO_DLLS:
                if (gtk / dll).is_file():
                    cmd += ["--add-binary", f"{gtk / dll}{sep}gtk"]
            fonts_conf = gtk.parent / "etc" / "fonts"
            if fonts_conf.is_dir():
                cmd += ["--add-data", f"{fonts_conf}{sep}gtk/etc/fonts"]
    print(" ".join(cmd))
    result = subprocess.run(cmd, env=env, check=False)
    if result.returncode != 0:
        return result.returncode
    exe = ROOT / "dist" / (args.name + (".exe" if os.name == "nt" else ""))
    if exe.exists():
        target = exe.with_name(f"{args.name}-{platform.system().lower()}-{platform.machine().lower()}{exe.suffix}")
        shutil.copy2(exe, target)
        print(f"Built {exe} (copy: {target.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
