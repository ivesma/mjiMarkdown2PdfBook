import pytest

from mdbookpdf.diagnostics import MdBookPdfError
from mdbookpdf.pagesize import parse_page_geometry


def test_default_is_a4_portrait():
    g = parse_page_geometry()
    assert (g.name, g.width_mm, g.height_mm, g.orientation) == ("A4", 210, 297, "portrait")


def test_a3_landscape_swaps_dimensions():
    g = parse_page_geometry("A3", "landscape")
    assert (g.width_mm, g.height_mm) == (420, 297)
    assert g.orientation == "landscape"
    assert g.css_size == "420mm 297mm"


def test_orientation_inside_size_string():
    assert parse_page_geometry("a4 landscape").orientation == "landscape"


def test_letter_is_case_insensitive():
    g = parse_page_geometry("letter")
    assert g.name == "Letter"
    assert g.css_size == "215.9mm 279.4mm"


def test_custom_dimensions_with_units():
    g = parse_page_geometry("8.5in x 11in")
    assert g.name == "custom"
    assert round(g.width_mm, 1) == 215.9 and round(g.height_mm, 1) == 279.4


def test_orientation_only_keeps_default_size():
    default = parse_page_geometry("A5")
    g = parse_page_geometry(None, "landscape", default=default)
    assert (g.width_mm, g.height_mm) == (210, 148)


def test_named_size_resets_to_portrait_when_no_orientation():
    landscape_default = parse_page_geometry("A4", "landscape")
    assert parse_page_geometry("A3", default=landscape_default).orientation == "portrait"


def test_same_geometry_has_same_key():
    assert parse_page_geometry("A4").key == parse_page_geometry("210mm 297mm").key


@pytest.mark.parametrize("bad", ["A9", "huge", "12 x 4"])
def test_unknown_size_raises(bad):
    with pytest.raises(MdBookPdfError):
        parse_page_geometry(bad)


def test_unknown_orientation_raises():
    with pytest.raises(MdBookPdfError):
        parse_page_geometry("A4", "sideways")
