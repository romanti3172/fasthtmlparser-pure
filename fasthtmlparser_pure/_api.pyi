import enum
from collections.abc import Iterable, Iterator
from decimal import Decimal
from typing import Any, final

class CssSelectorError(ValueError):
    """An invalid CSS selector."""

class XPathError(ValueError):
    """An invalid XPath expression, or one that cannot be evaluated."""

def parse(html: str | bytes, url: str | None = None) -> Document:
    """Parses an HTML or XML page. Bytes are read as UTF-8 (invalid sequences become U+FFFD).

    With url, relative links (Node.href, Node.src) are resolved against it.
    """

def decode_html(text: str) -> str:
    """Decodes the character references of a text (CR LF and a lone CR become LF)."""

def html_to_text(html: str) -> str:
    """The visible text of an HTML fragment: tags removed, whitespace collapsed, entities decoded."""

def html_to_text_line_breaks(html: str) -> str:
    """The text of an HTML fragment with the visible line structure kept."""
def html_to_markdown(html: str, *, links: bool = True, images: bool = True) -> str:
    """An HTML fragment or page as Markdown; see Document.markdown(). "" for "". Links and images stay as written."""
def sanitize_html(
    html: str, *, allowed_tags: Iterable[str] | None = None, allowed_attributes: Iterable[str] | None = None,
    url_attributes: Iterable[str] | None = None, allowed_schemes: Iterable[str] | None = None,
    allowed_css_properties: Iterable[str] | None = None, removed_with_content: Iterable[str] | None = None,
    allow_data_attributes: bool = False, allow_data_images: bool = False, absolute_urls: bool = True,
    link_rel: str | None = None,
) -> str:
    """An HTML fragment or page made safe to put in a page; see Document.sanitize(). "" for "". Links stay as written."""

def json_ld(html: str | bytes, url: str | None = None) -> StructuredData:
    """The JSON-LD of an HTML page; see Document.json_ld(). With url, the addresses the getters give are made absolute
    against it. An empty page gives no items."""

def article(html: str | bytes, url: str | None = None) -> ReadableArticle | None:
    """The article of an HTML page; see Document.article(). None for an empty page and for a page in which no text was
    found. With url, the links and images of the article are absolute."""

def is_probably_readable(html: str | bytes, *, min_content_length: int = 140, min_score: float = 20.0) -> bool:
    """Whether an HTML page probably has an article to take; see Document.is_probably_readable(). False for an empty
    page."""

@final
class Document:
    """A parsed HTML or XML page: a flat list of tags in document order.

    `len(doc)`, `doc[i]` (negative indexes too) and iteration give the tags, comments included.
    """

    def __new__(cls, html: str | bytes, url: str | None = None) -> Document: ...
    @property
    def url(self) -> str:
        """The page URL given to parse(), or ""."""
    @property
    def source(self) -> str:
        """The page source."""
    def __len__(self) -> int: ...
    def __getitem__(self, index: int) -> Node: ...
    def __iter__(self) -> Iterator[Node]: ...
    def find(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> Node | None:
        """The first tag that matches: by name (any name, case-insensitive) and the criteria; or None.

        class_: one of the space-separated classes (case-insensitive); attr: (name, decoded value);
        text: the visible text; body: the inner HTML; source: the opening tag without '<' and '>'.
        """
    def find_all(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> list[Node]:
        """All tags that match, in document order."""
    def css(self, selector: str) -> list[Node]:
        """The tags that match the CSS selector (querySelectorAll). Raises CssSelectorError on an invalid one."""
    def css_first(self, selector: str) -> Node | None:
        """The first tag that matches the CSS selector (querySelector), or None."""
    def xpath(self, expression: str) -> list[Node]:
        """The tags the XPath 1.0 expression selects. Raises XPathError on an invalid expression or one that
        gives a number, string or boolean (use xpath_value)."""
    def xpath_first(self, expression: str) -> Node | None:
        """The first tag the XPath expression selects, or None."""
    def xpath_values(self, expression: str) -> list[str]:
        """The values the XPath expression selects: decoded attributes, text(), visible text of tags, or the
        result of count(), sum(), string(), ..."""
    def xpath_value(self, expression: str) -> str:
        """The first value the XPath expression selects, or ""."""
    def forms(self) -> list[Form]:
        """All forms of the document, in document order."""
    def markdown(self, *, links: bool = True, images: bool = True) -> str:
        """The whole document as Markdown (CommonMark with the GitHub tables, strikethrough and task lists).
        links=False keeps only the text of links, images=False leaves images out."""
    def sanitize(
        self, *, allowed_tags: Iterable[str] | None = None, allowed_attributes: Iterable[str] | None = None,
        url_attributes: Iterable[str] | None = None, allowed_schemes: Iterable[str] | None = None,
        allowed_css_properties: Iterable[str] | None = None, removed_with_content: Iterable[str] | None = None,
        allow_data_attributes: bool = False, allow_data_images: bool = False, absolute_urls: bool = True,
        link_rel: str | None = None,
    ) -> str:
        """The whole document made safe to put in a page: only the allowed tags, attributes, URL schemes and CSS
        properties are kept (the sets replace the SANITIZE_* defaults); event handlers, srcdoc, script, style,
        template, svg and math never are. Written anew: lower-case tags, quoted and escaped values, every element
        closed; relative links made absolute when the document has a URL."""
    def json_ld(self) -> StructuredData:
        """The structured data of the page read from its <script type="application/ld+json"> blocks (schema.org):
        items with arrays and "@graph" opened, find() / find_all() at any depth, getters that take the different ways
        sites write one thing. A block that is not JSON is read again with the usual mistakes put right; what still
        fails is in `errors`. Nothing is raised."""
    def article(self) -> ReadableArticle | None:
        """The main content of the page by the method of Mozilla's Readability (the reader view of Firefox): the
        article without the menus, sidebars, comments, ads and footers around it, with its title, author, date,
        excerpt, site and image (JSON-LD first, then the meta tags). None when no text was found. The page is not
        changed; the article is written as clean HTML by the sanitizer. Parse the page with its URL to get absolute
        links and images."""
    def is_probably_readable(self, *, min_content_length: int = 140, min_score: float = 20.0) -> bool:
        """A quick test of whether the page has an article to take: enough paragraphs of shown text outside the parts
        that look like sidebars or comments (Readability's isProbablyReaderable). Much faster than article(). A
        paragraph counts with at least min_content_length chars; the page is readable when the paragraphs give more
        than min_score, each one the square root of its length less min_content_length."""

@final
class Node:
    """One tag of a document. Positions are byte offsets into the UTF-8 source.

    Nodes compare equal when they are the same tag of the same document, and are hashable.
    """

    @property
    def name(self) -> str:
        """The lower-case tag name ("div", "!--" for comments, "custom-tag", ...)."""
    @property
    def index(self) -> int:
        """The position of the tag in the document."""
    @property
    def depth(self) -> int:
        """The nesting depth: 0 for top-level tags."""
    @property
    def pos(self) -> tuple[int, int]:
        """The byte offsets of the opening '<' and of the last '>' in the UTF-8 source."""
    @property
    def text(self) -> str:
        """The visible text: tags, comments, script and style removed, entities decoded, whitespace collapsed."""
    @property
    def text_line_breaks(self) -> str:
        """The text with the visible line structure kept: <br> and block elements give new lines, p and
        headings paragraphs."""
    @property
    def body(self) -> str:
        """The inner HTML (trimmed); "" for tags that are not closed."""
    @property
    def outer_html(self) -> str:
        """The source of the whole element; "" for tags that are not closed."""
    @property
    def source(self) -> str:
        """The opening tag without '<' and '>': the name and the attributes."""
    @property
    def attrs(self) -> dict[str, str]:
        """The attributes as a dict of decoded values, names in lower case (the first of a repeated name wins)."""
    def attributes(self) -> list[Attribute]:
        """All attributes in source order, as a browser reads them: names in lower case, values decoded, and of
        attributes with the same name only the first one (<a id=1 ID=2> has one id, "1"). Empty for a comment, a
        doctype or an XML declaration."""
    def attr(self, name: str) -> str:
        """The decoded value of the first attribute with the name (case-insensitive); "" when it is missing."""
    def attr_raw(self, name: str) -> str:
        """The value of the attribute as written in the source."""
    def has_class(self, class_: str) -> bool:
        """Whether one of the space-separated classes equals class_ (case-insensitive)."""
    @property
    def href(self) -> str:
        """The link a browser follows: href decoded and made absolute against the page URL. An empty or missing
        href gives the page URL."""
    @property
    def src(self) -> str:
        """src decoded and made absolute against the page URL."""
    def href_from(self, base_url: str) -> str:
        """href resolved against base_url instead of the page URL."""
    def src_from(self, base_url: str) -> str:
        """src resolved against base_url instead of the page URL."""
    @property
    def mailto(self) -> str:
        """The address of a mailto: link, or ""."""
    @property
    def tel(self) -> str:
        """The number of a tel: link, or ""."""
    @property
    def text_after(self) -> str:
        """The source text right after the tag up to the next '<'."""
    @property
    def parent(self) -> Node | None:
        """The enclosing tag, or None."""
    @property
    def children(self) -> list[Node]:
        """The direct children."""
    @property
    def has_children(self) -> bool:
        """Whether another tag starts inside this one."""
    @property
    def next(self) -> Node | None:
        """The tag that follows in document order (the first child, if there is one), or None."""
    @property
    def previous(self) -> Node | None:
        """The tag before this one in document order, or None."""
    @property
    def next_sibling(self) -> Node | None:
        """The next tag at the same level inside the same parent, or None."""
    @property
    def previous_sibling(self) -> Node | None:
        """The previous tag at the same level inside the same parent, or None."""
    def find(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> Node | None:
        """The first tag inside this one that matches, or None."""
    def find_all(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> list[Node]:
        """All tags inside this one that match."""
    def matches(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> bool:
        """Whether this tag matches."""
    def find_parent(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> Node | None:
        """The nearest enclosing tag that matches, or None."""
    def find_next(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> Node | None:
        """The first tag after the end of this one that matches (tags inside it are skipped), or None."""
    def find_next_sibling(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> Node | None:
        """The next sibling that matches, or None."""
    def find_previous_sibling(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> Node | None:
        """The nearest previous sibling that matches, or None."""
    def text_after_until(
        self,
        name: str | None = None,
        *,
        class_: str | None = None,
        id: str | None = None,
        attr: tuple[str, str] | None = None,
        text: str | None = None,
        id_starts_with: str | None = None,
        text_starts_with: str | None = None,
        body: str | None = None,
        body_starts_with: str | None = None,
        source: str | None = None,
    ) -> str:
        """The source between the end of this tag and the next tag that matches; "" when there is none."""
    def css(self, selector: str) -> list[Node]:
        """The tags inside this one that match the CSS selector; it may start with '>' for the children."""
    def css_first(self, selector: str) -> Node | None:
        """The first tag inside this one that matches the CSS selector, or None."""
    def css_matches(self, selector: str) -> bool:
        """Whether this tag matches the CSS selector (element.matches())."""
    def xpath(self, expression: str) -> list[Node]:
        """The tags the XPath expression selects, relative paths starting at this tag."""
    def xpath_first(self, expression: str) -> Node | None:
        """The first tag the XPath expression selects from this tag, or None."""
    def xpath_values(self, expression: str) -> list[str]:
        """The values the XPath expression selects from this tag."""
    def xpath_value(self, expression: str) -> str:
        """The first value the XPath expression selects from this tag, or ""."""
    def form(self) -> Form | None:
        """The form of the tag: the tag itself when it is a <form>; for a control with form="id" the form with that
        id; otherwise the nearest enclosing <form>. None when there is none."""
    def forms(self) -> list[Form]:
        """The forms inside this tag, in document order."""
    def markdown(self, *, links: bool = True, images: bool = True) -> str:
        """The tag as Markdown: the tag itself with its content. "" when nothing in it is shown."""
    def sanitize(
        self, *, allowed_tags: Iterable[str] | None = None, allowed_attributes: Iterable[str] | None = None,
        url_attributes: Iterable[str] | None = None, allowed_schemes: Iterable[str] | None = None,
        allowed_css_properties: Iterable[str] | None = None, removed_with_content: Iterable[str] | None = None,
        allow_data_attributes: bool = False, allow_data_images: bool = False, absolute_urls: bool = True,
        link_rel: str | None = None,
    ) -> str:
        """The tag with its content, sanitized; the tag itself is kept only when it is allowed. Options as for
        Document.sanitize()."""
    def __eq__(self, other: object) -> bool: ...
    def __hash__(self) -> int: ...


@final
class Attribute:
    """An attribute of a tag, as Node.attributes() returns it: the name in lower case and the value decoded, as a
    browser reads them. `name, value = attribute` unpacks it."""
    @property
    def name(self) -> str:
        """The name in lower case (DATA-ID: data-id)."""
    @property
    def value(self) -> str:
        """The value with character references decoded (title="It&#39;s": It's), as Node.attr() returns it; "" for an
        attribute without a value (<input disabled>)."""
    @property
    def body(self) -> str:
        """The value exactly as written in the source, as Node.attr_raw() returns it."""
    @property
    def has_value(self) -> bool:
        """Whether the attribute has a value: False for <input disabled>, True for disabled=""."""
    def __iter__(self) -> Iterator[str]: ...
    def __eq__(self, other: object) -> bool: ...
    def __hash__(self) -> int: ...


@final
class Form:
    """A <form> and what a browser would send when it is submitted: action, method, enctype and fields(). Get one
    with Node.form() or Document.forms()."""
    def __new__(cls, node: Node) -> Form:
        """The form of a <form> node; TypeError for another tag."""
    @property
    def node(self) -> Node:
        """The <form> tag."""
    @property
    def action(self) -> str:
        """The URL the form is sent to: the action attribute decoded and made absolute against the page URL, or the
        page URL when the form has no action."""
    @property
    def method(self) -> str:
        """"get" (the default), "post" or "dialog", in lower case."""
    @property
    def enctype(self) -> str:
        """"application/x-www-form-urlencoded" (the default), "multipart/form-data" or "text/plain"."""
    def controls(self) -> list[Node]:
        """The controls of the form in document order: the input, select, textarea and button tags inside it, and
        those outside it that name it with form="id"."""
    def fields(self, submitter: Node | None = None) -> list[tuple[str, str]]:
        """The (name, value) pairs a browser sends when the form is submitted, in document order: ready for
        urllib.parse.urlencode(form.fields()) or requests' data=. Submit buttons are sent only as the submitter;
        disabled and nameless controls, unchecked boxes and file inputs are left out."""
    def __eq__(self, other: object) -> bool: ...
    def __hash__(self) -> int: ...

@final
class CssQuery:
    """A compiled CSS selector: compile once, use on any number of pages and threads."""

    def __new__(cls, selector: str) -> CssQuery: ...
    @property
    def selector(self) -> str: ...
    def all(self, target: Document | Node, /) -> list[Node]:
        """The matching tags in a document, or inside a node."""
    def first(self, target: Document | Node, /) -> Node | None:
        """The first matching tag in a document, or inside a node, or None."""
    def matches(self, node: Node, /) -> bool:
        """Whether the tag matches (element.matches())."""

@final
class XPathQuery:
    """A compiled XPath 1.0 expression: compile once, use on any number of pages and threads."""

    def __new__(cls, expression: str) -> XPathQuery: ...
    @property
    def expression(self) -> str: ...
    @property
    def is_node_set(self) -> bool:
        """Whether the expression gives tags (a node-set), not a number, string or boolean."""
    def nodes(self, target: Document | Node, /) -> list[Node]:
        """The selected tags, evaluated on a document or from a node."""
    def values(self, target: Document | Node, /) -> list[str]:
        """The values of the selected nodes, or the result of the expression as one value."""
    def value(self, target: Document | Node, /) -> str | None:
        """The value of the first selected node, or the result of the expression; None when it selects nothing."""

class StructuredDataSource(enum.Enum):
    """Where on the page a StructuredItem was written. Every source gives its items in the form of JSON-LD."""

    JSON_LD = "JsonLd"
    MICRODATA = "Microdata"
    OPEN_GRAPH = "OpenGraph"

@final
class StructuredDataError:
    """A block of structured data that could not be read, even after the usual mistakes of sites were put right."""

    @property
    def source(self) -> StructuredDataSource: ...
    @property
    def position(self) -> int:
        """Where the block starts in the page: the UTF-8 byte offset of its '<script'."""
    @property
    def message(self) -> str:
        """What is wrong, as the JSON reader said it."""

@final
class StructuredData:
    """The structured data of a page: the items it describes (a product with its offers, breadcrumbs, an article...)."""

    @property
    def items(self) -> list[StructuredItem]:
        """The items at the top of the blocks, in the order of the page; arrays and "@graph" are opened."""
    @property
    def errors(self) -> list[StructuredDataError]:
        """The blocks that could not be read."""
    def find_all(self, type: str) -> list[StructuredItem]:
        """Every item of the type, at the top or inside another one, in the order of the page; compared without the
        schema.org prefix and the case ("product" finds "https://schema.org/Product", not "ProductGroup")."""
    def find(self, type: str) -> StructuredItem | None:
        """The first item of the type (see find_all), or None."""
    def find_by_id(self, id: str) -> StructuredItem | None:
        """The item with this "@id" as it is written; a reference (an object with only "@id") does not count."""

@final
class StructuredItem:
    """One item: a product, an offer, a breadcrumb list, an article, a person... with its properties as the page
    wrote them. Read them through the get_* methods, which take the different ways sites write one thing."""

    @property
    def types(self) -> list[str]:
        """The "@type"s without the schema.org prefix; empty when there is none."""
    @property
    def id(self) -> str | None:
        """The "@id" as it is written, trimmed; None when there is none."""
    @property
    def source(self) -> StructuredDataSource: ...
    @property
    def position(self) -> int:
        """The UTF-8 byte offset of the '<script' of its block (of the item at the top for one inside another)."""
    @property
    def value(self) -> dict[str, Any]:
        """The item as a dict: numbers as int or Decimal, of a repeated name the last value, strings as written."""
    def to_json(self) -> str:
        """The item as compact JSON: numbers and strings as the page wrote them, repeated names kept."""
    def is_type(self, type: str) -> bool:
        """Whether the item is of the type, compared without the schema.org prefix and the case."""
    def has(self, property: str) -> bool:
        """Whether the item has the property, whatever its value."""
    def get_string(self, property: str) -> str | None:
        """The value as text: a string trimmed with HTML entities decoded, a number as written, "true" / "false"; the
        first one of an array; the "@value" of a value object. None when missing, empty or an item."""
    def get_strings(self, property: str) -> list[str]:
        """Every value of the property as text (see get_string)."""
    def get_decimal(self, property: str) -> Decimal | None:
        """The value as a number: a JSON number, or a string such as "1990", "1 990,50" or "1,990.50". The first
        one of an array. None when missing or not a number (or not one that .NET's decimal holds)."""
    def get_url(self, property: str) -> str | None:
        """The value as an address, absolute against the page URL: a string, or the "url", "contentUrl" or "@id"
        of an item (an ImageObject; a reference is followed). The first one of an array."""
    def get_urls(self, property: str) -> list[str]:
        """Every address of the property (see get_url)."""
    def get_item(self, property: str) -> StructuredItem | None:
        """The first item of the property (see get_items), or None."""
    def get_items(self, property: str) -> list[StructuredItem]:
        """The items of the property: one for an object, those of an array; a reference ({"@id":"#offer"}) gives the
        item with that id on the page when there is one."""

@final
class ReadableArticle:
    """The main content of a page, as article() found it, and what the page says about it."""

    @property
    def title(self) -> str | None:
        """From the metadata (JSON-LD, Open Graph, Twitter, Dublin Core), otherwise the <title> without the site
        name, or the only <h1>."""
    @property
    def byline(self) -> str | None:
        """The author: from the metadata, otherwise from a byline in the page ("By John Smith")."""
    @property
    def excerpt(self) -> str | None:
        """A short description: from the metadata, otherwise the first paragraph of the article."""
    @property
    def site_name(self) -> str | None:
        """og:site_name, the publisher in JSON-LD."""
    @property
    def published_time(self) -> str | None:
        """As the page gives it (datePublished, article:published_time), usually ISO 8601."""
    @property
    def image(self) -> str | None:
        """The main image (og:image, twitter:image, JSON-LD): an http(s) address, absolute when the page has a URL."""
    @property
    def language(self) -> str | None:
        """<html lang>."""
    @property
    def content(self) -> str:
        """The article as clean HTML, written by the sanitizer: no scripts, styles, classes, ids or forms; links and
        images absolute when the page has a URL. Safe to show."""
    @property
    def text_content(self) -> str:
        """The text of the article, with its paragraphs and lines."""
    @property
    def markdown(self) -> str:
        """The article as Markdown."""
    @property
    def length(self) -> int:
        """len(text_content)."""
