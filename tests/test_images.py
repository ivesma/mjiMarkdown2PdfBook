from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from PIL import Image

from mdbookpdf.images import ImageProcessor


def make_image(path: Path, size=(100, 50), fmt=None, exif_orientation=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, (200, 30, 30))
    kwargs = {}
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif
    img.save(path, fmt, **kwargs)
    return path


def proc(tmp_path, diagnostics, **kw):
    return ImageProcessor(tmp_path / "docs", tmp_path / "cache", diagnostics, **kw)


def test_relative_png_passthrough(tmp_path, diagnostics):
    img = make_image(tmp_path / "docs/guide/img/a.png")
    uri = proc(tmp_path, diagnostics).resolve("img/a.png", tmp_path / "docs/guide/page.md")
    assert uri == img.resolve().as_uri()


def test_root_relative_path_resolves_against_book_root(tmp_path, diagnostics):
    img = make_image(tmp_path / "docs/.attachments/b.png")
    uri = proc(tmp_path, diagnostics).resolve("/.attachments/b.png", tmp_path / "docs/x/y/page.md")
    assert uri == img.resolve().as_uri()


def test_absolute_filesystem_path(tmp_path, diagnostics):
    img = make_image(tmp_path / "elsewhere/c.jpg")
    uri = proc(tmp_path, diagnostics).resolve(str(img), tmp_path / "docs/page.md")
    assert uri == img.resolve().as_uri()


def test_url_encoded_name(tmp_path, diagnostics):
    img = make_image(tmp_path / "docs/my image.png")
    assert proc(tmp_path, diagnostics).resolve("my%20image.png", tmp_path / "docs/p.md") == img.resolve().as_uri()


def test_missing_image_warns_and_returns_none(tmp_path, diagnostics):
    assert proc(tmp_path, diagnostics).resolve("nope.png", tmp_path / "docs/p.md") is None
    assert diagnostics.problems[0].code == "missing-image"


def test_webp_converted_to_png(tmp_path, diagnostics):
    make_image(tmp_path / "docs/chart.webp", fmt="WEBP")
    uri = proc(tmp_path, diagnostics).resolve("chart.webp", tmp_path / "docs/p.md")
    assert uri.endswith(".png") and "/cache/images/" in uri
    with Image.open(Path(url2pathname(urlsplit(uri).path))) as converted:
        assert converted.format == "PNG"


def test_large_image_downscaled_preserving_aspect_ratio(tmp_path, diagnostics):
    make_image(tmp_path / "docs/huge.png", size=(4000, 1000))
    p = proc(tmp_path, diagnostics, max_pixels=1000)
    out = p.prepare((tmp_path / "docs/huge.png").resolve())
    with Image.open(out) as img:
        assert img.size == (1000, 250)


def test_exif_rotation_is_applied(tmp_path, diagnostics):
    make_image(tmp_path / "docs/rot.jpg", size=(200, 100), fmt="JPEG", exif_orientation=6)
    out = proc(tmp_path, diagnostics).prepare((tmp_path / "docs/rot.jpg").resolve())
    assert out.suffix == ".jpg"
    with Image.open(out) as img:
        assert img.size == (100, 200)


def test_svg_kept_as_vector(tmp_path, diagnostics):
    svg = tmp_path / "docs/d.svg"
    svg.parent.mkdir(parents=True)
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>', encoding="utf-8")
    assert proc(tmp_path, diagnostics).resolve("d.svg", tmp_path / "docs/p.md") == svg.resolve().as_uri()


def test_remote_and_data_uris(tmp_path, diagnostics):
    p = proc(tmp_path, diagnostics)
    assert p.resolve("https://example.com/x.png", tmp_path / "docs/p.md") == "https://example.com/x.png"
    assert p.resolve("data:image/png;base64,AAAA", tmp_path / "docs/p.md").startswith("data:")
    offline = proc(tmp_path, diagnostics, offline=True)
    assert offline.resolve("https://example.com/x.png", tmp_path / "docs/p.md") is None


def test_corrupt_image_warns(tmp_path, diagnostics):
    bad = tmp_path / "docs/bad.webp"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b"not an image")
    assert proc(tmp_path, diagnostics).resolve("bad.webp", tmp_path / "docs/p.md") is None
    assert diagnostics.problems[0].code == "bad-image"
