"""Conformance of the features with z3l.FastHtmlParser (.NET): testdata/features holds what the .NET version makes of
the parser's conformance pages (expected-conformance) and of the feature pages (expected), written by
tools/conformance (see its README). Checked: attributes(), the forms and form(), markdown(), sanitize(), json_ld(), article() and
is_probably_readable()."""

import json
import os
from pathlib import Path

import pytest

import fasthtmlparser_pure as fh
from fasthtmlparser_pure._chars import utf16_length
from jsonld_dump import AS_TEXT, dump

ROOT = Path(__file__).parent.parent / "testdata"
PAGE_URL = "https://Example.com:443/catalog/page-1.html?sort=asc#top"

SETS = (
    (ROOT / "conformance" / "input", ROOT / "features" / "expected-conformance"),
    (ROOT / "features" / "input", ROOT / "features" / "expected"),
)
PAGES = [
    pytest.param(inp / f"{p.stem}.html", p, id=f"{exp.name}/{p.stem}")
    for inp, exp in SETS
    for p in sorted(exp.glob("*.json"))
]


def fields_json(fields):
    return [[name, value] for name, value in fields]


@pytest.mark.parametrize(("page", "expected"), PAGES)
def test_attributes_and_forms(page, expected):
    doc = fh.parse(page.read_bytes(), url=PAGE_URL)
    want = json.loads(expected.read_text(encoding="utf-8"))

    attributes = []
    for n in doc:
        row = [[a.name, a.value, a.body, a.has_value] for a in n.attributes()]
        if row:
            attributes.append([n.index, row])
    assert attributes == want["attributes"]

    forms = []
    for f in doc.forms():
        controls = f.controls()
        forms.append({
            "tag": f.node.index,
            "action": f.action,
            "method": f.method,
            "enctype": f.enctype,
            "controls": [c.index for c in controls],
            "fields": fields_json(f.fields()),
            "fieldsBySubmitter": [[c.index, fields_json(f.fields(c))] for c in controls],
        })
    assert forms == want["forms"]

    form_of = [[n.index, f.node.index] for n in doc if (f := n.form()) is not None]
    assert form_of == want["formOf"]


def test_every_page_is_there():
    for inp, exp in SETS:
        assert sorted(p.stem for p in inp.glob("*.html")) == sorted(p.stem for p in exp.glob("*.json"))


def markdown_scopes(doc):
    """[tag, markdown(), markdown(no links, no images)] for the first six blocks, as tools/conformance picks them."""
    scopes = doc.css("article, main, table, ul, ol, blockquote, pre, dl, form, p")[:6]
    return [[n.index, n.markdown(), n.markdown(links=False, images=False)] for n in scopes]


@pytest.mark.parametrize(("page", "expected"), PAGES)
def test_markdown(page, expected):
    source = page.read_bytes()
    doc = fh.parse(source, url=PAGE_URL)
    want = json.loads(expected.read_text(encoding="utf-8"))["markdown"]

    assert doc.markdown() == want["page"]
    assert doc.markdown(links=False, images=False) == want["pageNoLinksNoImages"]
    assert doc.markdown(images=False) == want["pageLinksOnly"]
    assert fh.html_to_markdown(doc.source) == want["text"]
    assert markdown_scopes(doc) == want["scopes"]


# The two option sets of tools/conformance/Features.cs besides the default one, so that every switch is used.
SANITIZE_A = dict(
    link_rel="nofollow noopener",
    allowed_attributes=fh.SANITIZE_ALLOWED_ATTRIBUTES - {"style"},
    allowed_tags=fh.SANITIZE_ALLOWED_TAGS | {"iframe"},
    removed_with_content=fh.SANITIZE_REMOVED_WITH_CONTENT - {"iframe"},
    allowed_schemes=fh.SANITIZE_ALLOWED_SCHEMES | {"ftp"},
    allowed_css_properties=fh.SANITIZE_ALLOWED_CSS_PROPERTIES - {"color"},
)
SANITIZE_B = dict(allow_data_attributes=True, allow_data_images=True, absolute_urls=False)


@pytest.mark.parametrize(("page", "expected"), PAGES)
def test_sanitize(page, expected):
    doc = fh.parse(page.read_bytes(), url=PAGE_URL)
    want = json.loads(expected.read_text(encoding="utf-8"))["sanitize"]

    assert doc.sanitize() == want["page"]
    assert doc.sanitize(**SANITIZE_A) == want["pageA"]
    assert doc.sanitize(**SANITIZE_B) == want["pageB"]
    assert fh.sanitize_html(doc.source) == want["text"]
    scopes = doc.css("article, main, table, ul, ol, blockquote, pre, dl, form, p")[:6]
    assert [[n.index, n.sanitize()] for n in scopes] == want["scopes"]


@pytest.mark.parametrize(("page", "expected"), PAGES)
def test_json_ld(page, expected):
    """Every field of jsonLd: the items (types, id, position, value compared as JSON with numbers as text, every
    getter of every property), the positions of the errors, find_all() for every type and find_by_id() for every id."""
    doc = fh.parse(page.read_bytes(), url=PAGE_URL)
    want = json.loads(expected.read_text(encoding="utf-8"), **AS_TEXT)
    want = dict(want)["jsonLd"]
    assert json.loads(dump(doc.json_ld()), **AS_TEXT) == want


def article_json(article):
    """The fields of tools/conformance/Features.cs. length is .NET's: UTF-16 code units of the text with the line
    breaks of Environment.NewLine, which was "\r\n" where the data was made (the text itself is written with "\n")."""
    if article is None:
        return None
    return {
        "title": article.title,
        "byline": article.byline,
        "excerpt": article.excerpt,
        "siteName": article.site_name,
        "publishedTime": article.published_time,
        "image": article.image,
        "language": article.language,
        "content": article.content,
        "textContent": article.text_content,
        "length": utf16_length(article.text_content) + article.text_content.count("\n"),
    }


@pytest.mark.parametrize(("page", "expected"), PAGES)
def test_article(page, expected):
    """Every field of article() and is_probably_readable(), byte for byte."""
    doc = fh.parse(page.read_bytes(), url=PAGE_URL)
    want = json.loads(expected.read_text(encoding="utf-8"))
    assert doc.is_probably_readable() == want["probablyReadable"]
    assert article_json(doc.article()) == want["article"]


# The test pages of Mozilla Readability (github.com/mozilla/readability, test/test-pages; Apache License 2.0) are not
# in this repository: expected-articles holds only what the .NET version makes of them. To check against them, clone
# that repository and set FHP_READABILITY_PAGES to its test/test-pages folder (CI does).
ARTICLE_URL = "http://fakehost/test/page.html"
READABILITY_PAGES = os.environ.get("FHP_READABILITY_PAGES")
MOZILLA = sorted((ROOT / "features" / "expected-articles").glob("*.json"))


@pytest.mark.skipif(not READABILITY_PAGES, reason="FHP_READABILITY_PAGES is not set")
def test_mozilla_pages_are_all_there():
    pages = sorted(p.name for p in Path(READABILITY_PAGES).iterdir() if (p / "source.html").is_file())
    assert pages == sorted(p.stem for p in MOZILLA)


@pytest.mark.skipif(not READABILITY_PAGES, reason="FHP_READABILITY_PAGES is not set")
@pytest.mark.parametrize("expected", MOZILLA, ids=[p.stem for p in MOZILLA])
def test_article_mozilla(expected):
    doc = fh.parse((Path(READABILITY_PAGES) / expected.stem / "source.html").read_bytes(), url=ARTICLE_URL)
    want = json.loads(expected.read_text(encoding="utf-8"))
    assert doc.is_probably_readable() == want["probablyReadable"]
    assert article_json(doc.article()) == want["article"]
