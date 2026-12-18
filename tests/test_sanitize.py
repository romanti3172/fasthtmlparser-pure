"""sanitize(): the cases of SanitizerTests.cs (known XSS vectors, URLs, styles, options), the hostile markup of
ArticleAndSanitizerHardeningTests.cs (linear time) and the random-markup check: what is sanitized has only allowed tags
and attributes as a tokenizer reads it (html.parser of the standard library here, AngleSharp in .NET), and sanitizing
it again changes nothing."""

import gc
import os
import random
import time
from html.parser import HTMLParser

import pytest

import fasthtmlparser_pure as fh


def S(html, **options):
    return fh.sanitize_html(html, **options)


KNOWN = [
    ("<script>alert(1)</script>hello", "hello"),
    ("<img src=x onerror=alert(1)>", '<img src="x">'),
    ('<a href="javascript:alert(1)">x</a>', "<a>x</a>"),
    ('<a href="JaVaScRiPt:alert(1)">x</a>', "<a>x</a>"),
    ('<a href="jav&#x09;ascript:alert(1)">x</a>', "<a>x</a>"),
    ('<a href="jav&#x0A;ascript:alert(1)">x</a>', "<a>x</a>"),
    ('<a href=" &#14; javascript:alert(1)">x</a>', "<a>x</a>"),
    ('<a href="java script:alert(1)">x</a>', "<a>x</a>"),
    ('<a href="&#106;&#97;&#118;&#97;&#115;&#99;&#114;&#105;&#112;&#116;&#58;alert(1)">x</a>', "<a>x</a>"),
    ('<a href="vbscript:msgbox(1)">x</a>', "<a>x</a>"),
    ('<a href="data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==">x</a>', "<a>x</a>"),
    ("<svg><style><img src=x onerror=alert(1)></style></svg>", ""),
    ("<svg onload=alert(1)><circle r=1></circle></svg>after", "after"),
    ("<math><mtext><table><mglyph><style><img src=x onerror=alert(1)>", ""),
    ('<noscript><p title="</noscript><img src=x onerror=alert(1)>"></noscript>', ""),
    ("<template><img src=x onerror=1></template>t", "t"),
    ("<title><img src=x onerror=alert(1)></title><style>*{}</style><xmp><script>alert(1)</script></xmp>", ""),
    ('<iframe src="https://evil"></iframe><iframe srcdoc="<script>alert(1)</script>"></iframe>x', "x"),
    ('<form action="x"><input name=a><button>Go</button></form>after', "after"),
    ('<object data="x.swf"></object><embed src="x.swf">e', "e"),
    ('<base href="https://evil/"><meta http-equiv="refresh" content="0;url=javascript:alert(1)">'
     "<link rel=stylesheet href=x>", ""),
    ('<div onmouseover="alert(1)" ONCLICK=x OnFocus=y>t</div>', "<div>t</div>"),
    ('<img src=1 alt="x`onerror=alert(1)`">', '<img src="1" alt="x`onerror=alert(1)`">'),
    ("<img src=\"a\" alt='\"><script>alert(1)</script>'>",
     '<img src="a" alt="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;">'),
    ('<p title="a\nb" title="second">x</p>', '<p title="a\nb">x</p>'),
    ("<!-- <img src=x onerror=alert(1)> -->c", "c"),
    # A browser reads "<![CDATA[<img ...>" as a bogus comment; the parser finds the img in it. What is kept of it is
    # checked as any other tag, so the result is still safe.
    ("<![CDATA[<img src=x onerror=alert(1)>]]>d", '<img src="x">]]&gt;d'),
    ("a < b > c &amp; &lt;script&gt; &copy; &nbsp;x", "a &lt; b &gt; c &amp; &lt;script&gt; © &nbsp;x"),
    ("<b>unclosed <i>tags", "<b>unclosed <i>tags</i></b>"),
    ("<b><i>bold italic</b> rest</i>", "<b><i>bold italic</i></b> rest"),
    ("<p>one<p>two", "<p>one</p><p>two</p>"),
    ("<ul><li>a<li>b</ul>", "<ul><li>a</li><li>b</li></ul>"),
    ("<table><tr><td>1<td>2</table>", "<table><tr><td>1</td><td>2</td></tr></table>"),
    ("<font color=red face=x size=1>red</font> <center>c</center>",
     '<font color="red" face="x" size="1">red</font> <center>c</center>'),
    ("<x-widget>custom</x-widget>", "custom"),
    ('<img src="x" <script>', ""),
    ("text <img src=x onerror=alert(1)", "text "),
    ("</p></div>stray end tags</b>", "stray end tags"),
    ("<br/><hr/><wbr>", "<br><hr><wbr>"),
    ("<div/>x", "<div></div>x"),
]


@pytest.mark.parametrize(("html", "expected"), KNOWN)
def test_known_cases(html, expected):
    assert S(html) == expected


def test_urls_relative_and_allowed_schemes_stay():
    assert S('<a href="/rel/path">r</a><a href=#top>h</a><a href=?q=1>q</a><a href="mailto:a@b.c">m</a>'
             '<a href="tel:+123">t</a><a href="https://ok.com/a?b=1&amp;c=2">ok</a>') == (
        '<a href="/rel/path">r</a><a href="#top">h</a><a href="?q=1">q</a><a href="mailto:a@b.c">m</a>'
        '<a href="tel:+123">t</a><a href="https://ok.com/a?b=1&amp;c=2">ok</a>')


def test_urls_are_made_absolute_with_the_page_url():
    doc = fh.parse('<a href="../x?a=1&amp;b=2">x</a><img src="i.png" srcset="s.png 1x, //cdn.example.com/b.png 2x">',
                   url="https://example.com/blog/post/")
    assert doc.sanitize() == (
        '<a href="https://example.com/blog/x?a=1&amp;b=2">x</a><img src="https://example.com/blog/post/i.png" '
        'srcset="https://example.com/blog/post/s.png 1x, https://cdn.example.com/b.png 2x">')
    assert doc.sanitize(absolute_urls=False) == (
        '<a href="../x?a=1&amp;b=2">x</a><img src="i.png" srcset="s.png 1x, //cdn.example.com/b.png 2x">')


def test_srcset_loses_only_the_bad_candidates():
    assert S('<img srcset="a.png 1x, javascript:alert(1) 2x, b.png 3x">') == '<img srcset="a.png 1x, b.png 3x">'
    assert S('<img srcset="javascript:alert(1) 2x">') == "<img>"


def test_data_images_only_when_allowed():
    html = '<img src="data:image/png;base64,iVBORw0KGgo="><img src="data:image/svg+xml;base64,PHN2Zz4=">'
    assert S(html) == "<img><img>"
    assert S(html, allow_data_images=True) == '<img src="data:image/png;base64,iVBORw0KGgo="><img>'


def test_styles_keep_only_plain_allowed_declarations():
    assert S('<p style="color:red;background:url(javascript:alert(1));width:expression(alert(1));'
             "font-family: 'Times New Roman';position:fixed\">s</p>") == (
        "<p style=\"color: red; font-family: 'Times New Roman'\">s</p>")
    assert S('<p style="color:\\72 ed; behavior:url(x.htc); -moz-binding:url(x)">s</p>') == "<p>s</p>"
    assert S('<p style="color: red /* */">s</p>') == "<p>s</p>"
    assert S("<p style=\"background-image: image-set('x.png' 1x)\">s</p>") == "<p>s</p>"
    assert S('<p style="color:red">s</p>', allowed_attributes=fh.SANITIZE_ALLOWED_ATTRIBUTES - {"style"}) == "<p>s</p>"


def test_attributes_first_of_the_same_name_is_kept_in_lower_case():
    assert S("<div ID=a id=b class=c CLASS=d>t</div>") == '<div id="a" class="c">t</div>'


def test_options_change_what_is_kept():
    options = dict(
        allow_data_attributes=True,
        link_rel="nofollow noopener",
        allowed_tags=(fh.SANITIZE_ALLOWED_TAGS | {"iframe"}) - {"b"},
        allowed_attributes=fh.SANITIZE_ALLOWED_ATTRIBUTES | {"allowfullscreen"},
    )
    assert S('<iframe src="https://www.youtube.com/embed/x" allowfullscreen srcdoc="<b>"></iframe><b>bold</b>'
             '<span data-id=7 onclick=x>s</span><a href=/x rel=author>l</a><a rel=author>no href</a>', **options) == (
        '<iframe src="https://www.youtube.com/embed/x" allowfullscreen></iframe>bold<span data-id="7">s</span>'
        '<a href="/x" rel="nofollow noopener">l</a><a>no href</a>')

    # what is removed with its content keeps its text when it is taken out of the set
    assert S("<button>Go</button>", removed_with_content=fh.SANITIZE_REMOVED_WITH_CONTENT - {"button"}) == "Go"


def test_forbidden_tags_are_never_written_even_when_allowed():
    tags = fh.SANITIZE_ALLOWED_TAGS | {"script", "style", "svg", "math", "template", "noscript", "xmp", "plaintext",
                                       "base", "meta", "link"}
    attributes = fh.SANITIZE_ALLOWED_ATTRIBUTES | {"onclick", "srcdoc"}
    assert S("<script>alert(1)</script><style>p{}</style><svg><g></g></svg><p onclick=x srcdoc=y>x</p>",
             allowed_tags=tags, allowed_attributes=attributes) == "<p>x</p>"


def test_a_tag_gives_the_tag_with_its_content_a_document_all_of_it():
    doc = fh.parse("<html><body><div id=a onclick=x><p>one</p><script>x</script></div><p>two</p></body></html>")
    assert doc.find("div").sanitize() == '<div id="a"><p>one</p></div>'
    assert doc.sanitize() == '<div id="a"><p>one</p></div><p>two</p>'
    assert fh.sanitize_html("") == ""
    with pytest.raises(TypeError):
        fh.sanitize_html(None)


def test_readme_examples():
    assert S('<p onclick="steal()">Hi <script>alert(1)</script></p>') == "<p>Hi </p>"
    assert S('<p onclick="steal()">Hi <script>alert(1)</script><a href="javascript:x()">me</a></p>') == (
        "<p>Hi <a>me</a></p>")
    assert S('<b onclick="x()">bold</b>') == "<b>bold</b>"
    assert fh.parse("<a href=/x>x</a>", url="https://example.com/post").sanitize(link_rel="nofollow") == (
        '<a href="https://example.com/x" rel="nofollow">x</a>')


def test_options_are_checked():
    with pytest.raises(TypeError):
        S("<b>x</b>", allowed_tags="b")  # a str is not a set of names
    with pytest.raises(TypeError):
        S("<b>x</b>", allowed_tags=[1])
    with pytest.raises(TypeError):
        S("<b>x</b>", link_rel=1)
    assert S("<B>x</B>", allowed_tags=["B"]) == "<b>x</b>"  # case is ignored
    assert S('<a href=/x rel=me>x</a>', link_rel="  ") == '<a href="/x" rel="me">x</a>'  # blank: the link's own


def test_an_xml_page_is_sanitized_as_html():
    assert fh.parse('<?xml version="1.0"?><p>a<div>b</div>').sanitize() == "<p>a</p><div>b</div>"


# ----- hostile markup: linear time -----

MANY = 100_000
HOSTILE = {
    "deep divs": lambda: "<div>" * MANY + "text, with commas" + "</div>" * MANY,
    "deep divs with line breaks": lambda: "<div>x<br>" * (MANY // 4) + "</div>" * (MANY // 4),
    "deep headings": lambda: "<title>A title of the page here</title>" + "<h2>" * MANY + "x" + "</h2>" * MANY,
    "deep bylines": lambda: '<div class="author">' * MANY + "x" + "</div>" * MANY,
    "deep articles": lambda: "<article>" * (MANY // 4) + "text of an article, long enough to count. " * 10
    + "</article>" * (MANY // 4),
    "deep spans": lambda: "<span>" * MANY + "x",
    "unclosed paragraphs": lambda: "<p>a" * MANY,
    "unclosed list items": lambda: "<ul>" + "<li>a" * MANY,
    "unclosed cells": lambda: "<table><tr><td>a" * (MANY // 4),
    "cells out of tables": lambda: "<p><td><div>a" * (MANY // 4),
    "many paragraphs": lambda: "<div>" + '<div class="x"><p>Some text, with commas, long enough to count as a '
    'paragraph.</p></div>' * (MANY // 4) + "</div>",
}


@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_markup_is_sanitized_in_linear_time(name):
    doc = fh.parse("<html><body>" + HOSTILE[name]() + "</body></html>")
    started = time.perf_counter()
    sanitized = doc.sanitize()
    # a second or two when linear (pure Python, slow CI runner); quadratic would take many minutes
    assert time.perf_counter() - started < 30, name
    assert fh.sanitize_html(sanitized) == sanitized, name


def test_deep_nesting_scales_linearly():
    def run(n):
        doc = fh.parse("<div>" * n + "x" + "</div>" * n)
        # the garbage collector and, on PyPy, the JIT warming up make single runs noisy: best of several, GC off
        gc.collect()
        gc.disable()
        try:
            started = time.perf_counter()
            doc.sanitize()
            return time.perf_counter() - started
        finally:
            gc.enable()

    for _ in range(3):
        run(20_000)
    small = min(run(20_000) for _ in range(3))
    large = min(run(80_000) for _ in range(3))
    assert large < small * 4 * 3, (small, large)  # 4x the markup: well under 12x the time


# ----- random markup -----

PIECES = [
    "<p>", "</p>", '<div class="a">', "</div>", "<b>", "</b>", "<i>", "</i>", '<a href="/x">', '<a href="javascript:alert(1)">',
    '<a href="jav&#x09;ascript:1">', '<a href="  JAVASCRIPT:1">', "</a>", "<img src=x onerror=alert(1)>",
    '<img src="data:text/html,x">', "<script>alert(1)</script>", "<script>", "</script>", "<style>b{}</style>",
    "<svg><a href=javascript:1>s</a></svg>", "<math><mi>x</mi><style><img src=x onerror=1></style></math>", "<table>",
    "<tr>", "<td>", "</td>", "</table>", "<ul>", "<li>", "</ul>", "<!--", "-->", "<!-- c -->", "<![CDATA[", "]]>",
    "<noscript>", "</noscript>", "<template>", "</template>", "<textarea>", "</textarea>", "<title>", "</title>", "<xmp>",
    "</xmp>", "<iframe src=x>", "</iframe>", "<form>", '<input value="x">', "<select><option>o</select>", '<p title="',
    '">', "'", '"', "<", ">", "&", "&lt;", "&gt;", "&amp;", "&quot;", "&#60;", "&#x3c;", "text", " ", "\n",
    '<span style="color:red;background:url(x)">', '<span style="x:expression(1)">', "</span>", '<p onclick="x">',
    "<div/>", "<br/>", "<x-y>", "</x-y>", "<!doctype html>", "<base href=x>", "<meta charset=x>", "<plaintext>",
    "<object data=x>", "</object>", '<a href="&#106;avascript:1">', '<img srcset="a 1x, javascript:1 2x">',
    "<p/onclick=1>", "<img/src=x/onerror=1>", "<a href=x id=a id=b ID=c>", "<IMG SRC=x ONERROR=1>", "</", "<!",
    "<?xml x?>", "<h1>", "</h1>", "<blockquote>", "</blockquote>", "<code>", "</code>",
]


class _Tags(HTMLParser):
    """The start tags and attributes as a tokenizer reads them."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, attrs))

    def unknown_decl(self, data):
        self.tags.append(("<![" + data, []))

    def handle_comment(self, data):
        self.tags.append(("<!--", []))

    def handle_decl(self, decl):
        self.tags.append(("<!", []))

    def handle_pi(self, data):
        self.tags.append(("<?", []))


def check(sanitized, source):
    p = _Tags()
    p.feed(sanitized)
    p.close()
    for tag, attrs in p.tags:
        assert tag in fh.SANITIZE_ALLOWED_TAGS, f"<{tag}> from: {source!r}\n=> {sanitized!r}"
        for name, value in attrs:
            assert name in fh.SANITIZE_ALLOWED_ATTRIBUTES, f"{name} on <{tag}> from: {source!r}"
            assert not name.startswith("on"), source
            if name in ("href", "src", "cite", "srcset"):
                compact = "".join(c for c in value or "" if c > " ").lower()
                assert "javascript:" not in compact and "vbscript:" not in compact and not compact.startswith("data:"), (
                    f'{name}="{value}" from: {source!r}')
            if name == "style":
                v = (value or "").lower()
                assert "url" not in v and "expression" not in v and "\\" not in v, source


def test_random_markup_has_only_what_is_allowed_and_a_second_pass_changes_nothing():
    # FHP_FUZZ_CASES and FHP_FUZZ_SEED run a longer check locally: FHP_FUZZ_CASES=1000000 pytest ...
    cases = int(os.environ.get("FHP_FUZZ_CASES", "3000"))
    rnd = random.Random(int(os.environ.get("FHP_FUZZ_SEED", "20261122")))
    for _ in range(cases):
        source = "".join(rnd.choice(PIECES) for _ in range(rnd.randint(1, 24)))
        once = S(source)
        check(once, source)
        assert S(once) == once, "not stable: " + repr(source)
