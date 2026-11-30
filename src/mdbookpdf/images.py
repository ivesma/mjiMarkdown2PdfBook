"""Find images, normalise their format and size, and return URIs the PDF engine can load.

* Relative paths are resolved against the referencing document. Paths that
  start with ``/`` are tried against the book root first (Azure DevOps wiki
  convention, e.g. ``/.attachments/x.png``), then as filesystem paths.
* PNG, JPEG and GIF are used as they are, unless they are larger than
  ``max_pixels`` on their longest side or have EXIF rotation, in which case
  a corrected copy is written to the cache.
* WebP, BMP and TIFF are converted to PNG, so every engine and viewer can show them.
* SVG is embedded as vector graphics. With the optional ``cairosvg`` package
  installed it can be rasterised instead (``rasterize_svg``).
* A missing or unreadable image produces a warning; the caller then shows a placeholder.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError

from mdbookpdf.diagnostics import Diagnostics

log = logging.getLogger("mdbookpdf.images")

PASSTHROUGH_RASTER = {".png", ".jpg", ".jpeg", ".gif"}
CONVERT_RASTER = {".webp", ".bmp", ".tif", ".tiff", ".ico"}
VECTOR = {".svg"}


class ImageProcessor:
    def __init__(self, source_dir: Path, cache_dir: Path, diagnostics: Diagnostics, *,
                 max_pixels: int = 3000, offline: bool = False, use_cache: bool = True,
                 rasterize_svg: bool = False) -> None:
        self.source_dir = source_dir.resolve()
        self.cache_dir = cache_dir / "images"
        self.diagnostics = diagnostics
        self.max_pixels = max_pixels
        self.offline = offline
        self.use_cache = use_cache
        self.rasterize_svg = rasterize_svg

    # -- public API ----------------------------------------------------------
    def resolve(self, src: str, current: Path) -> str | None:
        """Return a URI for ``src`` as referenced from ``current``, or None if it is missing."""
        src = (src or "").strip()
        if not src:
            return None
        lowered = src.lower()
        if lowered.startswith("data:"):
            return src
        if lowered.startswith(("http://", "https://")):
            if self.offline:
                self.diagnostics.warn("remote-image", f"offline mode: skipping remote image {src}",
                                      self._rel(current))
                return None
            return src
        path = self.find(src, current)
        if path is None:
            self.diagnostics.warn("missing-image", f"image {src!r} not found", self._rel(current))
            return None
        try:
            return self.prepare(path).as_uri()
        except (OSError, UnidentifiedImageError, ValueError) as exc:
            self.diagnostics.warn("bad-image", f"cannot read image {src!r}: {exc}", self._rel(current))
            return None

    def find(self, src: str, current: Path) -> Path | None:
        if src.lower().startswith("file:"):
            parsed = urlsplit(src)
            raw = unquote(parsed.path)
            if len(raw) > 2 and raw[0] == "/" and raw[2] == ":":  # file:///C:/x.png
                raw = raw[1:]
            candidates = [Path(raw)]
        elif len(src) > 2 and src[1] == ":" and src[2] in ("\\", "/"):  # Windows drive path
            candidates = [Path(unquote(src))]
        else:
            raw = unquote(urlsplit(src).path) if "://" not in src else src
            raw = raw.split("?", 1)[0]
            candidates = []
            if raw.startswith("/") or raw.startswith("\\"):
                candidates.append(self.source_dir / raw.lstrip("/\\"))
                candidates.append(Path(raw))
            elif len(raw) > 2 and raw[1] == ":":
                candidates.append(Path(raw))
            else:
                candidates.append(current.parent / raw)
                candidates.append(self.source_dir / raw)
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
        return None

    def prepare(self, path: Path) -> Path:
        """Return the file to embed for ``path``: the original or a converted copy in the cache."""
        suffix = path.suffix.lower()
        if suffix in VECTOR:
            return self._rasterize_svg(path) if self.rasterize_svg else path
        if suffix in PASSTHROUGH_RASTER:
            with Image.open(path) as img:
                too_big = max(img.size) > self.max_pixels > 0
                rotated = _needs_exif_transpose(img)
                if not too_big and not rotated:
                    return path
            return self._convert(path, keep_format=True)
        # WebP, BMP, TIFF, or anything else Pillow can open.
        return self._convert(path, keep_format=False)

    # -- helpers -------------------------------------------------------------
    def _cache_name(self, path: Path, ext: str, extra: str = "") -> Path:
        stat = path.stat()
        digest = hashlib.sha256(
            f"{path}|{stat.st_mtime_ns}|{stat.st_size}|{self.max_pixels}|{extra}".encode()).hexdigest()[:24]
        return self.cache_dir / f"{path.stem[:40]}-{digest}{ext}"

    def _convert(self, path: Path, keep_format: bool) -> Path:
        jpeg = keep_format and path.suffix.lower() in (".jpg", ".jpeg")
        target = self._cache_name(path, ".jpg" if jpeg else ".png")
        if self.use_cache and target.is_file() and target.stat().st_size > 0:
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(path) as img:
            img.seek(0)
            img = ImageOps.exif_transpose(img)
            if self.max_pixels > 0 and max(img.size) > self.max_pixels:
                log.info("Downscaling %s from %sx%s", path.name, *img.size)
                img.thumbnail((self.max_pixels, self.max_pixels), Image.Resampling.LANCZOS)
            if jpeg:
                img.convert("RGB").save(target, "JPEG", quality=90, optimize=True)
            else:
                if img.mode not in ("RGB", "RGBA", "L", "LA", "P"):
                    img = img.convert("RGBA")
                img.save(target, "PNG", optimize=True)
        return target

    def _rasterize_svg(self, path: Path) -> Path:
        try:
            import cairosvg  # type: ignore[import-not-found]
        except (ImportError, OSError):
            self.diagnostics.warn("svg", "cairosvg is not available; embedding SVG as vector", self._rel(path))
            return path
        target = self._cache_name(path, ".png", "svg")
        if not (self.use_cache and target.is_file()):
            target.parent.mkdir(parents=True, exist_ok=True)
            cairosvg.svg2png(url=str(path), write_to=str(target), scale=2)
        return target

    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.source_dir).as_posix()
        except ValueError:
            return str(path)


def _needs_exif_transpose(img: Image.Image) -> bool:
    try:
        orientation = img.getexif().get(0x0112, 1)
    except Exception:  # noqa: BLE001 - malformed EXIF should never stop a build
        return False
    return orientation not in (None, 1)


def image_size(path: Path) -> tuple[int, int] | None:
    try:
        with Image.open(path) as img:
            return img.size
    except (OSError, UnidentifiedImageError):
        return None
