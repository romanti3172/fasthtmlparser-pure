"""Fast HTML / XML parser for scraping with XPath 1.0 and CSS selectors, in pure Python.

A pure-Python port of z3l.FastHtmlParser: a page becomes a flat list of tags that hold only positions in the source;
text, attributes and entities are read when they are asked for. The API is the one of the `fasthtmlparser` package
(Rust inside), so code runs on either.

    >>> import fasthtmlparser_pure as fh
    >>> doc = fh.parse('<ul><li class="a">one<li>two</ul>')
    >>> [li.text for li in doc.css("li")]
    ['one', 'two']
    >>> doc.xpath_value("count(//li)")
    '2'
"""

from ._api import (
    Attribute,
    CssQuery,
    CssSelectorError,
    Document,
    Form,
    Node,
    ReadableArticle,
    StructuredData,
    StructuredDataError,
    StructuredDataSource,
    StructuredItem,
    XPathError,
    XPathQuery,
    article,
    decode_html,
    html_to_markdown,
    html_to_text,
    html_to_text_line_breaks,
    is_probably_readable,
    json_ld,
    parse,
    sanitize_html,
)
from ._sanitize import (
    ALLOWED_ATTRIBUTES as SANITIZE_ALLOWED_ATTRIBUTES,
    ALLOWED_CSS_PROPERTIES as SANITIZE_ALLOWED_CSS_PROPERTIES,
    ALLOWED_SCHEMES as SANITIZE_ALLOWED_SCHEMES,
    ALLOWED_TAGS as SANITIZE_ALLOWED_TAGS,
    REMOVED_WITH_CONTENT as SANITIZE_REMOVED_WITH_CONTENT,
    URL_ATTRIBUTES as SANITIZE_URL_ATTRIBUTES,
)

__version__ = "1.10.0"

__all__ = [
    "Attribute",
    "CssQuery",
    "CssSelectorError",
    "Document",
    "Form",
    "Node",
    "ReadableArticle",
    "XPathError",
    "XPathQuery",
    "article",
    "decode_html",
    "html_to_markdown",
    "html_to_text",
    "html_to_text_line_breaks",
    "is_probably_readable",
    "json_ld",
    "parse",
    "sanitize_html",
    "StructuredData",
    "StructuredDataError",
    "StructuredDataSource",
    "StructuredItem",
    "SANITIZE_ALLOWED_ATTRIBUTES",
    "SANITIZE_ALLOWED_CSS_PROPERTIES",
    "SANITIZE_ALLOWED_SCHEMES",
    "SANITIZE_ALLOWED_TAGS",
    "SANITIZE_REMOVED_WITH_CONTENT",
    "SANITIZE_URL_ATTRIBUTES",
]
