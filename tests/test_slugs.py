import pytest

from mdbookpdf.slugs import SlugRegistry, natural_key, slugify, title_from_filename


@pytest.mark.parametrize(("text", "expected"), [
    ("Hello World", "hello-world"),
    ("Héllo, World!", "héllo-world"),
    ("C++ & Rust: a comparison", "c--rust-a-comparison"),
    ("日本語 ガイド", "日本語-ガイド"),
    ("دليل المنصة", "دليل-المنصة"),
    ("  trailing  ", "trailing"),
])
def test_slugify(text, expected):
    assert slugify(text) == expected


def test_slug_registry_makes_unique():
    reg = SlugRegistry()
    assert [reg.unique("intro"), reg.unique("intro"), reg.unique("intro")] == ["intro", "intro-1", "intro-2"]
    assert reg.unique("") == "section"


def test_slug_registry_avoids_collision_with_existing_suffix():
    reg = SlugRegistry()
    reg.unique("a-1")
    assert reg.unique("a") == "a"
    assert reg.unique("a") == "a-2"


@pytest.mark.parametrize(("stem", "title"), [
    ("Getting-Started", "Getting Started"),
    ("01-installation", "Installation"),
    ("2_setup_guide", "Setup guide"),
    ("Q%2DA-Session", "Q-A Session"),
    ("1.2-release-notes", "Release notes"),
    ("README", "README"),
])
def test_title_from_filename(stem, title):
    assert title_from_filename(stem) == title


def test_natural_sort():
    names = ["10-deploy", "2-setup", "1-intro", "Appendix"]
    assert sorted(names, key=natural_key) == ["1-intro", "2-setup", "10-deploy", "Appendix"]
