"""Command-line interface: ``mdbookpdf build``, ``mdbookpdf doctor``, ``mdbookpdf themes``."""

from __future__ import annotations

import contextlib
import logging
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import click

from mdbookpdf import __version__
from mdbookpdf.config import BookConfig, apply_config_mapping, find_config_file, load_config_file
from mdbookpdf.diagnostics import Diagnostics, MdBookPdfError

EXIT_ERROR = 1
EXIT_STRICT = 2


def _configure_logging(verbose: int, quiet: bool) -> None:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
    level = logging.ERROR if quiet else (logging.WARNING, logging.INFO, logging.DEBUG)[min(verbose, 2)]
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)-7s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # WeasyPrint is chatty at INFO; only show it with -vv.
    logging.getLogger("weasyprint").setLevel(logging.DEBUG if verbose >= 2 else logging.ERROR)
    logging.getLogger("fontTools").setLevel(logging.WARNING)


def build_config(source: Path, config_file: Path | None, overrides: dict[str, Any]) -> BookConfig:
    """Combine defaults, ``book.json``/``book.yml`` and command-line overrides, in that order."""
    config = BookConfig(source_dir=source)
    path = config_file or find_config_file(source)
    if path is not None:
        if not path.is_file():
            raise MdBookPdfError(f"Config file {path} not found.")
        logging.getLogger("mdbookpdf").info("Using config %s", path)
        apply_config_mapping(config, load_config_file(path), base_dir=path.parent.resolve())
    diagram_keys = {k for k in vars(config.diagrams)}
    for key, value in overrides.items():
        if value is None or value == () or value == []:
            continue
        if key in diagram_keys:
            setattr(config.diagrams, key, value)
        else:
            setattr(config, key, list(value) if isinstance(value, tuple) else value)
    return config


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="mdbookpdf")
def cli() -> None:
    """Convert a folder of Markdown documents into a single PDF book."""


@cli.command()
@click.argument("source", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-o", "--output", type=click.Path(dir_okay=False, path_type=Path), help="Output PDF file.")
@click.option("-s", "--style", "styles", multiple=True,
              help="Stylesheet name or path (repeatable), e.g. corporate.css or dark.")
@click.option("--title", help="Book title (PDF metadata and cover).")
@click.option("--subtitle", help="Cover subtitle.")
@click.option("--author", help="Author (PDF metadata and cover).")
@click.option("--subject", help="PDF subject metadata.")
@click.option("--keywords", help="Comma-separated PDF keywords.")
@click.option("--language", help="Document language (BCP 47), e.g. en, fr, ar, ja.")
@click.option("--doc-version", "version", help="Version string shown on the cover.")
@click.option("--date", help="Date shown on the cover (default: today).")
@click.option("-c", "--config", "config_file", type=click.Path(dir_okay=False, path_type=Path),
              help="book.json / book.yml (default: auto-detected in SOURCE).")
@click.option("--manifest", help="Ordering manifest (toc.yml or book.json).")
@click.option("--order", type=click.Choice(["auto", "alpha", "manifest"]),
              help="auto: manifest > .order > alphabetical; alpha: ignore manifests and .order files.")
@click.option("--page-size", help="Default page size: A4, A3, Letter, Legal, or '210mm 297mm'.")
@click.option("--orientation", type=click.Choice(["portrait", "landscape"]), help="Default orientation.")
@click.option("--toc-depth", type=click.IntRange(1, 6), help="Heading levels in the table of contents.")
@click.option("--bookmark-depth", type=click.IntRange(1, 9), help="Heading levels in PDF bookmarks.")
@click.option("--toc/--no-toc", default=None, help="Include a table of contents.")
@click.option("--cover/--no-cover", default=None, help="Include a cover page.")
@click.option("--cover-image", help="Image for the cover page.")
@click.option("--outline", type=click.Choice(["nested", "flat"]),
              help="nested: bookmarks follow the folder hierarchy; flat: heading levels only.")
@click.option("--inject-titles/--no-inject-titles", default=None,
              help="Add an H1 (from front matter or file name) to documents without one.")
@click.option("--highlight-style", help="Pygments style for code blocks (e.g. friendly, monokai).")
@click.option("--template-dir", help="Folder with Jinja2 templates overriding the built-in ones.")
@click.option("--engine", type=click.Choice(["auto", "weasyprint", "playwright"]), help="PDF engine.")
@click.option("--exclude", multiple=True, help="Glob of files/folders to skip (repeatable).")
@click.option("--cache-dir", type=click.Path(file_okay=False, path_type=Path),
              help="Cache for rendered diagrams and converted images.")
@click.option("--no-cache", "no_cache", is_flag=True, help="Re-render all diagrams and images.")
@click.option("--offline", is_flag=True, default=None, help="Never fetch remote resources.")
@click.option("--max-image-pixels", type=int, help="Downscale raster images larger than this (longest side).")
@click.option("--diagrams/--no-diagrams", "diagrams_enabled", default=None, help="Render Mermaid/PlantUML.")
@click.option("--mermaid-cmd", "mermaid_command", help="Mermaid CLI command, e.g. 'mmdc' or 'npx -y @mermaid-js/mermaid-cli'.")
@click.option("--mermaid-format", type=click.Choice(["png", "svg"]), help="Mermaid output format.")
@click.option("--mermaid-theme", help="Mermaid theme: default, neutral, dark, forest.")
@click.option("--puppeteer-config", help="Puppeteer config JSON passed to mmdc (-p).")
@click.option("--plantuml-mode", type=click.Choice(["auto", "command", "jar", "docker", "server"]),
              help="How to run PlantUML.")
@click.option("--plantuml-cmd", "plantuml_command", help="PlantUML command (default: plantuml).")
@click.option("--plantuml-jar", help="Path to plantuml.jar (or set PLANTUML_JAR).")
@click.option("--plantuml-server", help="PlantUML server URL (sends diagram source to that server).")
@click.option("--plantuml-format", type=click.Choice(["svg", "png"]), help="PlantUML output format.")
@click.option("--strict", is_flag=True, default=None, help="Exit with code 2 if there were any warnings.")
@click.option("--keep-html", type=click.Path(file_okay=False, path_type=Path),
              help="Write the intermediate HTML to this folder (for debugging styles).")
@click.option("-v", "--verbose", count=True, help="More output (-vv for debug).")
@click.option("-q", "--quiet", is_flag=True, help="Only print errors.")
def build(source: Path, config_file: Path | None, verbose: int, quiet: bool, keywords: str | None,
          no_cache: bool, diagrams_enabled: bool | None, **options: Any) -> None:
    """Build a PDF book from the Markdown files in SOURCE."""
    _configure_logging(verbose, quiet)
    from mdbookpdf.builder import BookBuilder

    if keywords:
        options["keywords"] = [k.strip() for k in keywords.split(",") if k.strip()]
    if no_cache:
        options["use_cache"] = False
    if diagrams_enabled is not None:
        options["enabled"] = diagrams_enabled
    diagnostics = Diagnostics()
    try:
        config = build_config(source, config_file, options)
        result = BookBuilder(config, diagnostics).build()
    except MdBookPdfError as exc:
        click.secho(f"Error: {exc}", fg="red", err=True)
        sys.exit(EXIT_ERROR)
    except KeyboardInterrupt:  # pragma: no cover
        click.secho("Interrupted", fg="red", err=True)
        sys.exit(130)

    if not quiet:
        click.secho(f"Wrote {result.output} ({result.pages} pages, {result.documents} documents, "
                    f"{result.sections} section(s), {result.diagrams_rendered} diagram(s)) "
                    f"in {result.seconds:.1f}s", fg="green")
        if diagnostics.count:
            click.secho(diagnostics.summary(), fg="yellow", err=True)
    if config.strict and diagnostics.count:
        click.secho(f"Strict mode: failing because of {diagnostics.summary()}", fg="red", err=True)
        sys.exit(EXIT_STRICT)


@cli.command()
def themes() -> None:
    """List the built-in CSS themes."""
    from mdbookpdf.styles import builtin_styles_dir, builtin_themes

    for name in builtin_themes():
        click.echo(f"{name:12s} {builtin_styles_dir() / (name + '.css')}")


def _tool_version(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"error: {exc}"
    text = (proc.stdout or proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return text[0] if text else f"exit code {proc.returncode}"


@cli.command()
@click.option("--plantuml-jar", help="Path to plantuml.jar to check.")
def doctor(plantuml_jar: str | None) -> None:
    """Check which engines, diagram renderers and fonts are available."""
    from mdbookpdf.config import DiagramOptions
    from mdbookpdf.diagrams import DiagramCache, MermaidRenderer, PlantUmlRenderer

    def row(name: str, ok: bool, detail: str) -> None:
        mark = click.style("ok  ", fg="green") if ok else click.style("--  ", fg="yellow")
        click.echo(f"{mark}{name:22s} {detail}")

    click.echo(f"mdbookpdf {__version__} on Python {platform.python_version()} ({platform.platform()})")
    engine_ok = False
    try:
        from mdbookpdf.engines.weasyprint_engine import load_weasyprint
        wp = load_weasyprint()
        row("WeasyPrint", True, wp.__version__)
        engine_ok = True
    except MdBookPdfError as exc:
        row("WeasyPrint", False, str(exc)[:200])
    try:
        from importlib.metadata import version

        import playwright  # noqa: F401
        row("Playwright", True, version("playwright") + " (run 'playwright install chromium' if needed)")
        engine_ok = True
    except ImportError:
        row("Playwright", False, "not installed (optional fallback engine)")

    options = DiagramOptions(plantuml_jar=plantuml_jar)
    cache = DiagramCache(Path("."), enabled=False)
    mmdc = MermaidRenderer(options, cache).command()
    row("Mermaid CLI (mmdc)", bool(mmdc), _tool_version([*mmdc, "--version"]) if mmdc else MermaidRenderer.install_hint)
    mode, cmd = PlantUmlRenderer(options, cache).resolve_mode()
    row("PlantUML", bool(cmd), f"{mode}: {' '.join(cmd)}" if cmd else PlantUmlRenderer.install_hint)
    java = shutil.which("java")
    row("Java", bool(java), _tool_version([java, "-version"]) if java else "not found (needed for plantuml.jar)")
    row("Docker", bool(shutil.which("docker")), shutil.which("docker") or "not found (optional)")
    fc_list = shutil.which("fc-list")
    if fc_list:
        proc = subprocess.run([fc_list, ":", "family"], capture_output=True, check=False)
        names = proc.stdout.decode("utf-8", "replace")
        for script, probe in (("CJK", "Noto Sans CJK"), ("Arabic", "Noto Sans Arabic"),
                              ("Hebrew", "Noto Sans Hebrew"), ("Devanagari", "Noto Sans Devanagari")):
            row(f"Font: {script}", probe in names, probe if probe in names else f"{probe} not found")
    if not engine_ok:
        sys.exit(EXIT_ERROR)


def main() -> None:
    cli(prog_name="mdbookpdf")


if __name__ == "__main__":  # pragma: no cover
    main()
