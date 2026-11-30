from mdbookpdf.diagnostics import Diagnostics
from mdbookpdf.frontmatter import settings_from_metadata, split_front_matter
from mdbookpdf.pagesize import parse_page_geometry

A4 = parse_page_geometry("A4")


def test_split_front_matter():
    meta, body, error = split_front_matter("---\npage-size: A3\norientation: landscape\n---\n# Title\n")
    assert meta == {"page-size": "A3", "orientation": "landscape"}
    assert body == "# Title\n"
    assert error is None


def test_no_front_matter_and_bom_is_stripped():
    meta, body, _ = split_front_matter("﻿# Hello")
    assert meta == {} and body == "# Hello"


def test_invalid_yaml_reports_error_and_strips_block():
    meta, body, error = split_front_matter("---\nkey: [unclosed\n---\nbody")
    assert meta == {} and body == "body" and "invalid YAML" in error


def test_horizontal_rule_is_not_front_matter():
    text = "Intro\n\n---\n\nMore"
    assert split_front_matter(text)[1] == text


def test_settings_from_metadata_geometry_and_flags():
    d = Diagnostics()
    s = settings_from_metadata({"pageSize": "A3", "orientation": "landscape", "title": "Big",
                                "toc": False, "page_break": "no", "lang": "ja", "dir": "RTL",
                                "class": ["wide", "dense"]}, A4, d, "x.md")
    assert s.geometry.css_size == "420mm 297mm"
    assert s.title == "Big" and s.in_toc is False and s.page_break is False
    assert s.lang == "ja" and s.direction == "rtl" and s.css_class == "wide dense"
    assert d.count == 0


def test_landscape_boolean_shortcut():
    s = settings_from_metadata({"landscape": True}, A4, Diagnostics(), "x.md")
    assert s.geometry.orientation == "landscape" and s.geometry.name == "A4"


def test_bad_page_size_warns_and_falls_back():
    d = Diagnostics()
    s = settings_from_metadata({"page-size": "Z9"}, A4, d, "x.md")
    assert s.geometry is None
    assert d.problems[0].code == "page-size"


def test_exclude_and_draft():
    assert settings_from_metadata({"draft": True}, A4, Diagnostics(), "x").exclude
    assert settings_from_metadata({"exclude": "yes"}, A4, Diagnostics(), "x").exclude
