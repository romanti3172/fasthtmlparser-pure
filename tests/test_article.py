"""article() and is_probably_readable(): the cases of ArticleTests.cs and SanitizerAndReadabilityPackageTests.cs, the
hostile markup of ArticleAndSanitizerHardeningTests.cs (linear time), and the Mozilla test pages compared by words with
Mozilla's own expected articles (the byte-for-byte comparison with .NET is in test_conformance_features.py)."""

import gc
import json
import os
import re
import time
from pathlib import Path

import pytest

import fasthtmlparser_pure as fh
from test_markdown import FIXTURES, read
from test_sanitize import HOSTILE

PARAGRAPH = ("The quick brown fox jumps over the lazy dog, again and again, while the reporters watch, take notes, and "
             "ask whether the dog will ever wake up, which, as everyone knows, it never does before noon.")


def page(head, body):
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8">{head}</head><body>{body}</body></html>'


NEWS_BODY = (
    '<nav class="menu"><ul><li><a href="/">Home</a></li><li><a href="/news">News</a></li><li><a href="/sport">Sport'
    '</a></li></ul></nav>'
    '<div class="sidebar"><h3>Popular</h3><ul><li><a href="/a">Another story people read</a></li><li><a href="/b">'
    'And one more story</a></li></ul></div>'
    '<div id="main"><article class="post">'
    "<h1>Foxes and dogs: a story of a long morning</h1>"
    '<p class="byline">By <a rel="author" href="/authors/jane">Jane Doe</a></p>'
    f"<p>{PARAGRAPH}</p>"
    '<p style="color:red" onclick="track()">A second paragraph, with <a href="/more">a link</a> and <b>bold</b> text, '
    "long enough to count as a paragraph of the story and not as a caption, as the rules say.</p>"
    '<img data-src="/img/fox.jpg" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="A fox">'
    "<script>var tracking = 1;</script>"
    f"<p>{PARAGRAPH} {PARAGRAPH}</p>"
    '<div class="share-buttons"><a href="https://twitter.com/share">Tweet</a> <a href="https://facebook.com/share">'
    "Share</a></div>"
    "<p hidden>A hidden paragraph that a reader does not see, so it is not a part of the article that is shown.</p>"
    "</article></div>"
    '<div id="comments"><h3>Comments</h3><p>First! What a great story about a fox, I loved every word of it, really.'
    "</p></div>"
    '<footer class="footer"><p>Copyright 2026 Example News. All rights reserved. Terms of use and privacy policy.</p>'
    "</footer>"
)


def test_the_article_is_the_story_without_the_rest_of_the_page():
    article = fh.parse(page("<title>Foxes and dogs: a story of a long morning | Example News</title>", NEWS_BODY),
                       url="https://news.example.com/2026/11/foxes").article()

    assert article is not None
    text = article.text_content
    assert "The quick brown fox jumps over the lazy dog" in text
    assert "A second paragraph" in text
    for not_article in ("Home", "Popular", "First!", "Copyright", "tracking", "hidden paragraph", "Tweet"):
        assert not_article not in text, not_article

    # clean HTML: no scripts, handlers, styles, classes; the links and the lazy image absolute
    content = article.content
    assert not re.search("onclick|style=|class=|<script", content, re.IGNORECASE), content
    assert '<a href="https://news.example.com/more">a link</a>' in content
    assert '<img src="https://news.example.com/img/fox.jpg" alt="A fox">' in content
    assert "[a link](https://news.example.com/more)" in article.markdown
    assert "![A fox](https://news.example.com/img/fox.jpg)" in article.markdown

    assert article.title == "Foxes and dogs: a story of a long morning"
    assert article.byline == "By Jane Doe"  # the text of the byline element, as Readability takes it
    assert article.language == "en"
    assert article.length == len(article.text_content)
    assert article.excerpt.startswith("The quick brown fox")


def test_metadata_from_json_ld_comes_first():
    json_ld = (
        '<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebSite","name":'
        '"Site"},{"@type":"NewsArticle","headline":"Foxes and dogs","author":[{"@type":"Person","name":"Jane Doe"},'
        '{"name":"John Roe"}],"datePublished":"2026-11-20T08:00:00Z","description":"What the fox did.","publisher":'
        '{"name":"Example News"},"image":{"@type":"ImageObject","url":"/img/lead.jpg"}}]}</script>')
    meta = ('<meta property="og:title" content="OG title"><meta property="og:site_name" content="OG site">'
            '<meta name="author" content="Meta Author"><meta property="og:image" '
            'content="https://cdn.example.com/og.jpg">')

    article = fh.parse(page("<title>Page title</title>" + json_ld + meta, NEWS_BODY),
                       url="https://news.example.com/2026/11/foxes").article()

    assert article is not None
    assert article.title == "Foxes and dogs"
    assert article.byline == "Jane Doe, John Roe"
    assert article.excerpt == "What the fox did."
    assert article.site_name == "Example News"
    assert article.published_time == "2026-11-20T08:00:00Z"
    assert article.image == "https://news.example.com/img/lead.jpg"


def test_metadata_from_json_ld_references_leave_it_to_the_meta_tags_yoast():
    # Yoast gives the author, the publisher and the image as {"@id"} references into the graph. They are not
    # followed, as in Readability: the publisher is the company, not the site, and the "primaryimage" may be any
    # picture of the text, so og:site_name and og:image win
    json_ld = (
        '<script type="application/ld+json">{"@context":"https://schema.org","@graph":['
        '{"@type":"Article","@id":"https://news.example.com/foxes/#article","headline":"Foxes and dogs",'
        '"author":{"@id":"https://news.example.com/#/schema/person/jane"},"publisher":{"@id":'
        '"https://news.example.com/#organization"},"image":{"@id":"https://news.example.com/foxes/#primaryimage"},'
        '"datePublished":"2026-11-20T08:00:00+00:00"},'
        '{"@type":"ImageObject","@id":"https://news.example.com/foxes/#primaryimage","url":'
        '"https://news.example.com/img/lead.jpg"},'
        '{"@type":"Organization","@id":"https://news.example.com/#organization","name":"Example News"},'
        '{"@type":"Person","@id":"https://news.example.com/#/schema/person/jane","name":"Jane Doe"}]}</script>')
    meta = ('<meta property="og:site_name" content="OG site"><meta property="og:image" '
            'content="https://cdn.example.com/og.jpg">')

    article = fh.parse(page("<title>Page title</title>" + json_ld + meta, NEWS_BODY),
                       url="https://news.example.com/foxes/").article()

    assert article is not None
    assert article.title == "Foxes and dogs"
    assert article.published_time == "2026-11-20T08:00:00+00:00"
    assert article.site_name == "OG site"
    assert article.image == "https://cdn.example.com/og.jpg"


def test_metadata_from_json_ld_as_sites_write_it():
    # a raw line break in a string and a trailing semicolon: not JSON, read anyway
    json_ld = ('<script type="application/ld+json">\n{"@type":"NewsArticle","headline":"Foxes and dogs",'
               '"description":"What the fox\ndid.","author":"Jane Doe"};\n</script>')

    article = fh.parse(page("<title>Page title</title>" + json_ld, NEWS_BODY), url="https://news.example.com/x").article()

    assert article.title == "Foxes and dogs"
    assert article.excerpt == "What the fox did."
    assert article.byline == "Jane Doe"


def test_image_is_the_image_not_its_type_or_size():
    # og:image:type came after og:image and took its place: "image/jpeg" as the address of the image
    meta = ('<meta property="og:image" content="https://cdn.example.com/lead.webp">'
            '<meta property="og:image:width" content="1920"><meta property="og:image:type" content="image/jpeg">'
            '<meta property="og:title:alt" content="not the title"><meta property="og:title" content="The title">')
    article = fh.parse(page(meta, NEWS_BODY), url="https://news.example.com/x").article()

    assert article.image == "https://cdn.example.com/lead.webp"
    assert article.title == "The title"


@pytest.mark.parametrize("image", ["javascript:alert(1)", "data:image/svg+xml,<svg onload=alert(1)>", "vbscript:x"])
def test_image_is_a_web_address_only(image):
    meta = f'<meta property="og:image" content="{image}">'
    assert fh.parse(page(meta, NEWS_BODY), url="https://news.example.com/x").article().image is None
    assert fh.parse(page(meta, NEWS_BODY)).article().image is None
    assert fh.article(page('<meta property="og:image" content="/img/a.png">', NEWS_BODY)).image == "/img/a.png"


def test_metadata_from_meta_tags_when_there_is_no_json_ld():
    meta = ('<meta property="og:title" content="The &amp; title"><meta property="og:site_name" content="Example News">'
            '<meta name="author" content="Meta Author"><meta property="article:published_time" content="2026-11-21">'
            '<meta name="description" content="A description."><meta name="twitter:image" content="/t.jpg">'
            '<script type="application/ld+json">{ broken json</script>')

    article = fh.parse(page("<title>Page title</title>" + meta, NEWS_BODY), url="https://news.example.com/x").article()

    assert article is not None
    assert article.title == "The & title"
    assert article.byline == "Meta Author"
    assert article.excerpt == "A description."
    assert article.site_name == "Example News"
    assert article.published_time == "2026-11-21"
    assert article.image == "https://news.example.com/t.jpg"


@pytest.mark.parametrize(("title", "expected"), [
    ("A long article title about foxes | Example News", "A long article title about foxes"),
    ("Example News - A long article title about foxes and dogs", "A long article title about foxes and dogs"),
    ("Example News: A long article title about foxes", "A long article title about foxes"),
    ("Short | Site", "Short | Site"),
])
def test_title_without_the_site_name(title, expected):
    article = fh.parse(page(f"<title>{title}</title>", f"<div><p>{PARAGRAPH}</p><p>{PARAGRAPH}</p></div>")).article()
    assert article.title == expected


def test_a_page_without_text_has_no_article():
    assert fh.parse("").article() is None
    assert fh.parse("<html><body><script>x()</script><img src=a.png></body></html>").article() is None
    assert fh.article("") is None
    assert fh.article(b"") is None


def test_a_short_page_still_gives_its_text():
    # less than 500 chars: Readability tries again with fewer rules and takes the longest result
    article = fh.parse(page("<title>Note</title>", '<div class="comment"><p>Only a short note here, in a part named '
                                                   'comment.</p></div>')).article()
    assert article is not None
    assert article.text_content == "Only a short note here, in a part named comment."


def test_data_tables_are_kept_layout_lists_of_links_are_not():
    rows = "".join(f"<tr><td>Fox {i}</td><td>{i * 3} kg</td><td>Forest</td></tr>" for i in range(1, 13))
    body = (f'<div class="content"><p>{PARAGRAPH}</p><table><tr><th>Name</th><th>Weight</th><th>Home</th></tr>{rows}'
            f'</table><p>{PARAGRAPH}</p><ul class="related"><li><a href="/1">Related one</a></li><li><a href="/2">'
            "Related two</a></li></ul></div>")

    article = fh.parse(page("<title>Foxes by weight in a forest near us</title>", body)).article()

    assert article is not None
    assert "<th>Weight</th>" in article.content
    assert "| Fox 12 | 36 kg | Forest |" in article.markdown
    assert "Related one" not in article.text_content, article.content


def test_is_probably_readable_for_an_article_not_for_a_list_of_links():
    assert fh.parse(page("", NEWS_BODY)).is_probably_readable()
    assert fh.parse(page("", NEWS_BODY)).is_probably_readable(min_content_length=100, min_score=5)

    links = "".join(f'<li><a href="/{i}">Story number {i}</a></li>' for i in range(1, 51))
    assert not fh.parse(page("", f"<ul>{links}</ul>")).is_probably_readable()
    assert not fh.parse(page("", f"<p hidden>{PARAGRAPH}{PARAGRAPH}{PARAGRAPH}</p>")).is_probably_readable()
    assert not fh.is_probably_readable("")


@pytest.mark.parametrize(("path", "url"), FIXTURES)
def test_the_fixture_pages_give_an_article_or_nothing_and_never_raise(path, url):
    article = fh.parse(read(path), url=url).article()
    if article is not None:
        assert article.length > 0, path
        assert isinstance(article.markdown, str)


# ----- the entry points for a string (SanitizerAndReadabilityPackageTests.cs) -----

def test_article_of_a_string_is_the_article_of_the_parsed_page():
    html = ('<html><head><title>A story</title></head><body>'
            "<article><p>The quick brown fox jumps over the lazy dog, again and again, while the reporters watch, take "
            "notes, and ask.</p><p>A second paragraph, long enough to count as one, with <a href=\"/more\">a link</a> "
            "in it, as the rules say.</p></article></body></html>")

    article = fh.article(html, "https://example.com/news/1")
    expected = fh.parse(html, url="https://example.com/news/1").article()

    assert article is not None
    assert article.content == expected.content
    assert article.title == expected.title
    assert "[a link](https://example.com/more)" in article.markdown
    assert fh.article(html.encode()).content == fh.parse(html).article().content

    assert not fh.is_probably_readable(html)
    assert fh.is_probably_readable(html, min_content_length=50, min_score=5)
    assert fh.is_probably_readable(html.encode(), min_content_length=50, min_score=5.5)


def test_the_arguments_are_checked():
    with pytest.raises(TypeError):
        fh.article(None)
    with pytest.raises(TypeError):
        fh.is_probably_readable(None)
    with pytest.raises(TypeError):
        fh.parse("<p>x</p>").is_probably_readable(min_content_length="1")
    with pytest.raises(TypeError):
        fh.parse("<p>x</p>").is_probably_readable(min_score=None)
    with pytest.raises(TypeError):
        fh.parse("<p>x</p>").is_probably_readable(140)  # keyword-only


def test_the_article_is_a_snapshot_of_the_fields():
    article = fh.article(page("<title>Foxes and dogs: a story of a long morning | Example News</title>", NEWS_BODY))
    assert article.markdown is article.markdown  # made once
    assert article.text_content is article.text_content
    assert "ReadableArticle" in repr(article)
    with pytest.raises(AttributeError):
        article.title = "x"


# ----- hostile markup: linear time (ArticleAndSanitizerHardeningTests.cs) -----

@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_markup_is_read_in_linear_time(name):
    doc = fh.parse("<html><body>" + HOSTILE[name]() + "</body></html>")
    started = time.perf_counter()
    doc.article()
    doc.is_probably_readable()
    # seconds when linear (pure Python, a slow CI runner, PyPy warming up); quadratic would take many minutes
    assert time.perf_counter() - started < 60, name


def test_deep_nesting_scales_linearly():
    def run(n):
        doc = fh.parse('<div class="author">' * n + "x, y" + "</div>" * n)
        # the garbage collector and, on PyPy, the JIT warming up make single runs noisy: best of several, GC off
        gc.collect()
        gc.disable()
        try:
            started = time.perf_counter()
            doc.article()
            doc.is_probably_readable()
            return time.perf_counter() - started
        finally:
            gc.enable()

    for _ in range(2):
        run(10_000)
    small = min(run(10_000) for _ in range(3))
    large = min(run(40_000) for _ in range(3))
    assert large < small * 4 * 3, (small, large)  # 4x the markup: well under 12x the time


# ----- Mozilla's test pages, by words -----

READABILITY_PAGES = os.environ.get("FHP_READABILITY_PAGES")


def _words(text):
    return [w for w in re.split(r"\W+", text.lower()) if w]


def _f1(actual, expected):
    a = _words(actual)
    e = _words(expected)
    if not a and not e:
        return 1.0
    bag = {}
    for w in e:
        bag[w] = bag.get(w, 0) + 1
    common = 0
    for w in a:
        if bag.get(w, 0) > 0:
            bag[w] -= 1
            common += 1
    if common == 0:
        return 0.0
    precision = common / len(a)
    recall = common / len(e)
    return 2 * precision * recall / (precision + recall)


@pytest.mark.skipif(not READABILITY_PAGES, reason="FHP_READABILITY_PAGES is not set")
def test_mozilla_test_pages_give_the_same_articles():
    """Each article compared with Mozilla's expected one word by word (F1), and the metadata field by field: the
    thresholds of ArticleTests.MozillaTestPages_GiveTheSameArticles."""
    total = 0.0
    pages = fields = same = 0
    report = []
    for d in sorted(Path(READABILITY_PAGES).iterdir()):
        if not (d / "source.html").is_file():
            continue
        expected = fh.html_to_text((d / "expected.html").read_text(encoding="utf-8"))
        metadata = json.loads((d / "expected-metadata.json").read_text(encoding="utf-8"))
        article = fh.parse((d / "source.html").read_bytes(), url="http://fakehost/test/page.html").article()
        f1 = _f1(fh.html_to_text(article.content) if article else "", expected)
        total += f1
        pages += 1
        if f1 < 0.8:
            report.append(f"{d.name}: F1 {f1:.2f}")
        for name, value in (("title", article and article.title), ("byline", article and article.byline),
                            ("excerpt", article and article.excerpt), ("siteName", article and article.site_name),
                            ("publishedTime", article and article.published_time),
                            ("lang", article and article.language)):
            want = metadata.get(name)
            if not isinstance(want, str):
                continue
            fields += 1
            if " ".join(want.split()) == " ".join((value or "").split()):
                same += 1
    assert total / pages >= 0.98, "\n".join(report)
    assert same / fields >= 0.97
