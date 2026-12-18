"""The public classes: Document, Node, CssQuery and XPathQuery."""

import re
import threading

from . import _attrs as at
from . import _decode as dec
from . import _forms
from . import _jsonld
from . import _links
from . import _markdown
from . import _readability
from . import _sanitize
from . import _text
from ._chars import SPACE, ByteOffsets, ascii_lower, trim_range
from ._css import CssMatcher, CssSelectorError, CssTree, element_at
from ._jsonld import StructuredData, StructuredDataError, StructuredDataSource, StructuredItem  # noqa: F401
from ._parser import BOM, COMMENT, NAMES, is_raw_text, parse_tags
from ._query import ANY, Query
from ._readability import ReadableArticle  # noqa: F401
from ._xpath import XPathError, XPathMatcher

INF = float("inf")
TEXT_SPECIAL = re.compile(r"[<&\r]")
# whitespace to collapse in trimmed text: a line break, tab or other space than ' ', or a space before more whitespace
NEEDS_COLLAPSE = re.compile("[" + re.escape(SPACE.replace(" ", "")) + "]| [" + re.escape(SPACE) + "]")
# pre, listing, plaintext: their text keeps its whitespace
_PRE_KEYS = (NAMES.index("pre"), NAMES.index("listing"), NAMES.index("plaintext"))

# ----- query caches: the string methods compile a query once -----

_lock = threading.Lock()
_css_cache = {}
_xpath_cache = {}


def _cached(cache, key, compile_):
    q = cache.get(key)
    if q is not None:
        return q
    q = compile_(key)
    with _lock:
        if len(cache) >= 1024:
            cache.clear()  # dynamically built queries must not grow the cache forever
        cache[key] = q
    return q


def _css(selector):
    if not isinstance(selector, str):
        raise TypeError("a CSS selector must be a str")
    return _cached(_css_cache, selector, CssMatcher)


def _xpath(expression):
    if not isinstance(expression, str):
        raise TypeError("an XPath expression must be a str")
    return _cached(_xpath_cache, expression, XPathMatcher)


def _source_text(html):
    if isinstance(html, str):
        return html
    if isinstance(html, (bytes, bytearray, memoryview)):
        return bytes(html).decode("utf-8", "replace")
    raise TypeError("parse() takes a str or bytes")


def parse(html, url=None):
    """Parses an HTML or XML page. Bytes are read as UTF-8 (invalid sequences become U+FFFD).

    With url, relative links (Node.href, Node.src) are resolved against it.
    """
    return Document(html, url)


def decode_html(text):
    """Decodes the character references of a text (CR LF and a lone CR become LF)."""
    if not isinstance(text, str):
        raise TypeError("decode_html() takes a str")
    return dec.decode(text, False)


def html_to_text(html):
    """The visible text of an HTML fragment: tags removed, whitespace collapsed, entities decoded."""
    if not isinstance(html, str):
        raise TypeError("html_to_text() takes a str")
    return _text.clear_tags(html)


def html_to_text_line_breaks(html):
    """The text of an HTML fragment with the visible line structure kept."""
    if not isinstance(html, str):
        raise TypeError("html_to_text_line_breaks() takes a str")
    return _text.clear_tags_line_breaks(html)


def html_to_markdown(html, *, links=True, images=True):
    """An HTML fragment or page as Markdown; see Document.markdown(). "" for "". Links and images stay as written:
    to make them absolute, parse the page with its URL and call markdown() on the document."""
    if not isinstance(html, str):
        raise TypeError("html_to_markdown() takes a str")
    return _markdown.convert_document(Document(html), links, images) if html else ""


def json_ld(html, url=None):
    """The JSON-LD of an HTML page (str or bytes); see Document.json_ld(). With url, relative addresses that the
    getters give are made absolute against it. An empty page gives no items."""
    if not isinstance(html, (str, bytes, bytearray, memoryview)):
        raise TypeError("json_ld() takes a str or bytes")
    return _jsonld.read_document(Document(html, url)) if len(html) else _jsonld.EMPTY


def article(html, url=None):
    """The article of an HTML page (str or bytes); see Document.article(). None for an empty page and for a page in
    which no text was found. With url, the links and images of the article are absolute."""
    if not isinstance(html, (str, bytes, bytearray, memoryview)):
        raise TypeError("article() takes a str or bytes")
    return _readability.extract(Document(html, url)) if len(html) else None


def _readable_args(min_content_length, min_score):
    if not isinstance(min_content_length, int) or isinstance(min_content_length, bool):
        raise TypeError("min_content_length must be an int")
    if not isinstance(min_score, (int, float)) or isinstance(min_score, bool):
        raise TypeError("min_score must be a number")


def is_probably_readable(html, *, min_content_length=140, min_score=20.0):
    """Whether an HTML page (str or bytes) probably has an article to take; see Document.is_probably_readable().
    False for an empty page."""
    if not isinstance(html, (str, bytes, bytearray, memoryview)):
        raise TypeError("is_probably_readable() takes a str or bytes")
    _readable_args(min_content_length, min_score)
    return bool(len(html)) and _readability.is_probably_readable(Document(html), min_content_length, min_score)


def _policy(allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties,
            removed_with_content, allow_data_attributes, allow_data_images, absolute_urls, link_rel):
    return _sanitize.policy(allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties,
                            removed_with_content, allow_data_attributes, allow_data_images, absolute_urls, link_rel)


def _sanitize_document(doc, policy):
    html = _sanitize.xml_as_html(doc.src)
    if html is not None:
        doc = Document(html, doc.url or None)
    return _sanitize.sanitize_document(doc, policy)


def sanitize_html(html, *, allowed_tags=None, allowed_attributes=None, url_attributes=None, allowed_schemes=None,
                  allowed_css_properties=None, removed_with_content=None, allow_data_attributes=False,
                  allow_data_images=False, absolute_urls=True, link_rel=None):
    """An HTML fragment or page made safe to put in a page; see Document.sanitize(). "" for "". Links stay as written:
    to make them absolute, parse the page with its URL and call sanitize() on the document."""
    if not isinstance(html, str):
        raise TypeError("sanitize_html() takes a str")
    policy = _policy(allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties,
                     removed_with_content, allow_data_attributes, allow_data_images, absolute_urls, link_rel)
    return _sanitize_document(Document(html), policy) if html else ""


class Document:
    """A parsed HTML or XML page: a flat list of tags in document order.

    `len(doc)`, `doc[i]` (negative indexes too) and iteration give the tags, comments included.
    """

    __slots__ = ("src", "_url", "keys", "customs", "parents", "depths", "starts", "ends", "inner_starts",
                 "inner_ends", "lower_tags", "_tree", "_base", "_base_parsed", "_offsets", "_has_pre", "__weakref__")

    def __init__(self, html, url=None):
        src = _source_text(html)
        if src.startswith(BOM):
            src = src[1:]
        if url is not None and not isinstance(url, str):
            raise TypeError("url must be a str")
        self.src = src
        self._url = url or ""
        (self.keys, self.customs, self.parents, self.depths, self.starts, self.ends, self.inner_starts,
         self.inner_ends) = parse_tags(src)
        self.lower_tags = {}
        self._tree = None
        self._base = None
        self._base_parsed = False
        self._offsets = None
        self._has_pre = None  # whether the page has a pre, listing or plaintext (see has_pre)

    # ----- internals shared by the query engines -----

    def css_tree(self):
        t = self._tree
        if t is None:
            t = self._tree = CssTree(self)
        return t

    def base(self):
        """The page URL parsed once, for resolving relative links."""
        if not self._base_parsed:
            self._base = _links.absolute_url(self._url)
            self._base_parsed = True
        return self._base

    def byte_offset(self, i):
        if self._offsets is None:
            self._offsets = ByteOffsets(self.src)
        return self._offsets(i)

    def name_of(self, i):
        k = self.keys[i]
        return NAMES[k] if k >= 0 else self.customs[i]

    def body_of(self, i):
        start = self.inner_starts[i]
        end = self.inner_ends[i]
        if start < 0 or end <= 0:
            return ""
        return self.src[start:end + 1].strip(SPACE)

    def text_of(self, i):
        """The visible text in one line, as jsoup's text(): <br>, block elements and table cells separate words, inline
        tags do not, whitespace and line breaks collapse to one space; inside <pre> whitespace is kept; script, style,
        textarea, title, ... are their content as written."""
        body = self.body_of(i)
        # no tags, references, CR or whitespace to collapse: the body is the text
        if TEXT_SPECIAL.search(body) is None and NEEDS_COLLAPSE.search(body) is None:
            return body
        leaf = not self.has_children_at(i)
        # script, style, textarea, title, ... without child tags: their content is text as written
        if leaf and is_raw_text(self.keys[i]):
            return dec.decode(body, False) if "&" in body or "\r" in body else body
        plain = leaf and "<" not in body
        if plain and NEEDS_COLLAPSE.search(body) is None:
            return dec.decode(body, False) if "&" in body or "\r" in body else body
        # <pre> and what is in it keep their whitespace (looked up only when there is whitespace to keep)
        in_pre = self.in_pre_at(i)
        if plain and in_pre:
            return dec.decode(body, False) if "&" in body or "\r" in body else body
        return _text.clear_tags(body, in_pre)

    def is_raw_text_at(self, i):
        return not self.has_children_at(i) and is_raw_text(self.keys[i])

    def has_pre(self):
        """Whether the page has a pre, listing or plaintext, looked up once: most pages have none, and then text_of
        does not look for one around each tag."""
        v = self._has_pre
        if v is None:
            keys = set(self.keys)
            v = self._has_pre = any(k in keys for k in _PRE_KEYS)
        return v

    def in_pre_at(self, i):
        """Whether the tag i is pre, listing or plaintext, or inside one."""
        if not self.has_pre():
            return False
        keys, parents = self.keys, self.parents
        while i >= 0:
            if keys[i] in _PRE_KEYS:
                return True
            i = parents[i]
        return False

    def has_children_at(self, i):
        return i + 1 < len(self.starts) and self.starts[i + 1] < self.ends[i]

    def source_of(self, i):
        src = self.src
        start = self.starts[i]
        end = self.ends[i]
        if self.inner_starts[i] > 0 and self.inner_ends[i] > 0:
            length = self.inner_starts[i] - start - 2
        elif 0 < end and end - 1 < len(src) and src[end - 1] == "/":
            length = end - start - 2
        else:
            length = end - start - 1
        return trim_range(src, start + 1, start + 1 + length)

    def next_matching(self, i, q):
        starts = self.starts
        end = self.ends[i]
        for k in range(i + 1, len(starts)):
            if starts[k] > end and q.matches(self, k):
                return k
        return -1

    def sibling_matching(self, i, q, forward):
        # deeper tags are inside the siblings; a shallower one ends (or is) the parent
        depths = self.depths
        depth = depths[i]
        count = len(depths)
        step = 1 if forward else -1
        k = i + step
        while 0 <= k < count and depths[k] >= depth:
            if depths[k] == depth and q.matches(self, k):
                return k
            k += step
        return -1

    def _node(self, i):
        return Node(self, i) if i >= 0 else None

    def _nodes(self, indexes):
        return [Node(self, i) for i in indexes]

    # ----- the public API -----

    @property
    def url(self):
        """The page URL given to parse(), or ""."""
        return self._url

    @property
    def source(self):
        """The page source."""
        return self.src

    def __len__(self):
        return len(self.keys)

    def __getitem__(self, index):
        if not isinstance(index, int):
            raise TypeError("tag indexes must be integers")
        n = len(self.keys)
        i = index + n if index < 0 else index
        if i < 0 or i >= n:
            raise IndexError("tag index out of range")
        return Node(self, i)

    def __iter__(self):
        for i in range(len(self.keys)):
            yield Node(self, i)

    def __repr__(self):
        return f"<Document url={self._url!r} tags={len(self.keys)}>"

    def find(self, name=None, **criteria):
        """The first tag that matches: by name (any name, case-insensitive) and the criteria; or None."""
        r = Query.of(name, criteria).scan(self, 0, INF, True)
        return Node(self, r[0]) if r else None

    def find_all(self, name=None, **criteria):
        """All tags that match, in document order."""
        return self._nodes(Query.of(name, criteria).scan(self, 0, INF, False))

    def css(self, selector):
        """The tags that match the CSS selector (querySelectorAll). Raises CssSelectorError on an invalid one."""
        return self._nodes(_css(selector).scan(self, None, 0, INF, False))

    def css_first(self, selector):
        """The first tag that matches the CSS selector (querySelector), or None."""
        r = _css(selector).scan(self, None, 0, INF, True)
        return Node(self, r[0]) if r else None

    def xpath(self, expression):
        """The tags the XPath 1.0 expression selects."""
        return self._nodes(_xpath(expression).tags(self, None))

    def xpath_first(self, expression):
        """The first tag the XPath expression selects, or None."""
        r = _xpath(expression).tags(self, None)
        return Node(self, r[0]) if r else None

    def xpath_values(self, expression):
        """The values the XPath expression selects: decoded attributes, text(), visible text of tags, or the result
        of count(), sum(), string(), ..."""
        return _xpath(expression).values(self, None)

    def xpath_value(self, expression):
        """The first value the XPath expression selects, or ""."""
        v = _xpath(expression).value(self, None)
        return "" if v is None else v

    def forms(self):
        """All forms of the document, in document order."""
        return [Form(Node(self, i)) for i in _forms.forms(self, 0, INF)]

    def markdown(self, *, links=True, images=True):
        """The whole document as Markdown (CommonMark with the GitHub tables, strikethrough and task lists):
        headings, lists, links, images, tables, code blocks, quotes and emphasis. Only what a browser shows is text;
        links and images are absolute when the document has a URL. links=False keeps only the text of links,
        images=False leaves images out. Lines end with LF; no line break at the start or the end."""
        return _markdown.convert_document(self, links, images)

    def sanitize(self, *, allowed_tags=None, allowed_attributes=None, url_attributes=None, allowed_schemes=None,
                 allowed_css_properties=None, removed_with_content=None, allow_data_attributes=False,
                 allow_data_images=False, absolute_urls=True, link_rel=None):
        """The whole document made safe to put in a page (untrusted HTML: comments, posts, e-mails, scraped pages).
        Only the allowed tags, attributes, URL schemes and CSS properties are kept; a tag that is not allowed is left
        out and its text stays; script, style, form controls, frames and media go with their content. Event handlers,
        srcdoc, script, style, template, svg, math and the other tags whose content a browser does not read as HTML
        are never kept, whatever the options say. The result is written anew: lower-case tags, attributes in double
        quotes, every text and value escaped, every element closed. Relative links are made absolute when the
        document has a URL.

        Options: allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties and
        removed_with_content are sets of names that replace the defaults (SANITIZE_ALLOWED_TAGS and the other
        SANITIZE_* frozensets; case is ignored); allow_data_attributes keeps data-*; allow_data_images keeps
        data:image/... in img src (not svg); absolute_urls=False keeps relative links as written; link_rel is the rel
        every kept link gets in place of its own (e.g. "nofollow noopener")."""
        policy = _policy(allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties,
                         removed_with_content, allow_data_attributes, allow_data_images, absolute_urls, link_rel)
        return _sanitize_document(self, policy)


    def json_ld(self):
        """The structured data of the page read from its <script type="application/ld+json"> blocks: the products,
        offers, breadcrumbs, articles and organizations it describes for search engines (schema.org).

        `items` are the items at the top of the blocks (arrays and "@graph" opened); find() and find_all() find a type
        at any depth, find_by_id() and get_items() follow {"@id"} references. The getters take the different ways
        sites write one thing: 1990 and "1990" (and "1 990,50") give the same get_decimal(), a value or an array of
        them, &amp; in strings decoded; addresses are made absolute against the page URL. A block that is not JSON is
        read again with the usual mistakes put right (raw line breaks and bad escapes in strings, trailing commas,
        comments, CDATA, several objects in one block); what still fails is in `errors`. Nothing is raised."""
        return _jsonld.read_document(self)

    def article(self):
        """The main content of the page by the method of Mozilla's Readability (the reader view of Firefox): the
        article without the menus, sidebars, comments, ads and footers around it, with its title, author, date,
        excerpt, site and image (JSON-LD first, then the meta tags). None when no text was found.

        The page is not changed: the parts that are not the article are marked in the tag list, its text is counted in
        one pass, and the article is written as clean HTML by the sanitizer (ReadableArticle.content), from which
        markdown and text_content are made. Parse the page with its URL to get absolute links and images."""
        return _readability.extract(self)

    def is_probably_readable(self, *, min_content_length=140, min_score=20.0):
        """A quick test of whether the page has an article to take: enough paragraphs of text that are shown and are
        not in parts that look like sidebars or comments (Readability's isProbablyReaderable). Much faster than
        article(): use it to pass over lists, search results and other pages without an article.

        A paragraph counts when it has at least min_content_length chars of text; the page is readable when the
        paragraphs give more than min_score, each one the square root of its length less min_content_length."""
        _readable_args(min_content_length, min_score)
        return _readability.is_probably_readable(self, min_content_length, min_score)


class Node:
    """One tag of a document. Positions (pos) are byte offsets into the UTF-8 source.

    Nodes compare equal when they are the same tag of the same document, and are hashable.
    """

    __slots__ = ("_doc", "_i")

    def __init__(self, doc, index):
        self._doc = doc
        self._i = index

    @property
    def name(self):
        """The lower-case tag name ("div", "!--" for comments, "custom-tag", ...)."""
        return self._doc.name_of(self._i)

    @property
    def index(self):
        """The position of the tag in the document."""
        return self._i

    @property
    def depth(self):
        """The nesting depth: 0 for top-level tags."""
        return self._doc.depths[self._i]

    @property
    def pos(self):
        """The byte offsets of the opening '<' and of the last '>' in the UTF-8 source."""
        d = self._doc
        # the end is the last byte of the last char (a cut-off page ends inside the text)
        return d.byte_offset(d.starts[self._i]), d.byte_offset(d.ends[self._i] + 1) - 1

    @property
    def text(self):
        """The visible text: tags, comments, script and style removed, entities decoded, whitespace collapsed."""
        return self._doc.text_of(self._i)

    @property
    def text_line_breaks(self):
        """The text with the visible line structure kept: <br> and block elements give new lines, p and headings
        paragraphs."""
        d = self._doc
        if d.inner_starts[self._i] < 0 or d.inner_ends[self._i] <= 0:
            return ""
        return _text.clear_tags_line_breaks(d.body_of(self._i))

    @property
    def body(self):
        """The inner HTML (trimmed); "" for tags that are not closed."""
        return self._doc.body_of(self._i)

    @property
    def outer_html(self):
        """The source of the whole element; "" for tags that are not closed."""
        d = self._doc
        i = self._i
        if d.inner_starts[i] <= 0 or d.inner_ends[i] <= 0:
            return ""
        return trim_range(d.src, d.starts[i], d.ends[i] + 1)

    @property
    def source(self):
        """The opening tag without '<' and '>': the name and the attributes."""
        return self._doc.source_of(self._i)

    @property
    def attrs(self):
        """The attributes as a dict of decoded values, names in lower case (the first of a repeated name wins)."""
        d = self._doc
        i = self._i
        out = {}
        if d.keys[i] == COMMENT:
            return out
        s = at.AttrScanner(d, i)
        while s.next():
            name = s.name()
            key = name.lower()
            if key not in out:
                out[key] = at.attr_value(d, i, ascii_lower(name))
        return out

    def attributes(self):
        """All attributes in source order, as a browser reads them: names in lower case, values decoded, and of
        attributes with the same name only the first one (<a id=1 ID=2> has one id, "1"). Empty for a comment, a
        doctype or an XML declaration."""
        d = self._doc
        i = self._i
        out = []
        if not element_at(d, i):
            return out
        src = d.src
        seen = set()
        s = at.AttrScanner(d, i)
        while s.next():
            name = _lower_name(s.name())
            if name in seen:
                continue
            seen.add(name)
            vs = s.value_start
            raw = "" if vs < 0 else src[vs:vs + s.value_length]
            value = dec.decode(raw, True) if "&" in raw or "\r" in raw else raw
            out.append(Attribute(name, value, src, vs, s.value_length))
        return out

    def attr(self, name):
        """The decoded value of the first attribute with the name (case-insensitive); "" when it is missing."""
        return at.attr_value(self._doc, self._i, ascii_lower(name))

    def attr_raw(self, name):
        """The value of the attribute as written in the source."""
        return at.attr_raw(self._doc, self._i, ascii_lower(name))

    def has_class(self, class_):
        """Whether one of the space-separated classes equals class_ (case-insensitive)."""
        return at.has_class(self._doc, self._i, class_)

    @property
    def href(self):
        """The link a browser follows: href decoded and made absolute against the page URL. An empty or missing
        href gives the page URL."""
        d = self._doc
        return _links.correct_link(at.attr_raw(d, self._i, "href"), d.url, d.base())

    @property
    def src(self):
        """src decoded and made absolute against the page URL."""
        d = self._doc
        return _links.correct_link(at.attr_raw(d, self._i, "src"), d.url, d.base())

    def href_from(self, base_url):
        """href resolved against base_url instead of the page URL."""
        return _links.correct_link(at.attr_raw(self._doc, self._i, "href"), base_url, _links.absolute_url(base_url))

    def src_from(self, base_url):
        """src resolved against base_url instead of the page URL."""
        return _links.correct_link(at.attr_raw(self._doc, self._i, "src"), base_url, _links.absolute_url(base_url))

    @property
    def mailto(self):
        """The address of a mailto: link, or ""."""
        return _links.after_scheme(at.attr_raw(self._doc, self._i, "href"), "mailto")

    @property
    def tel(self):
        """The number of a tel: link, or ""."""
        return _links.after_scheme(at.attr_raw(self._doc, self._i, "href"), "tel")

    @property
    def text_after(self):
        """The source text right after the tag up to the next '<'."""
        src = self._doc.src
        start = self._doc.ends[self._i] + 1
        if start >= len(src):
            return ""
        nxt = src.find("<", start)
        return src[start:] if nxt < 0 else src[start:nxt]

    # ----- navigation -----

    @property
    def parent(self):
        """The enclosing tag, or None."""
        return self._doc._node(self._doc.parents[self._i])

    @property
    def children(self):
        """The direct children."""
        d = self._doc
        ends = d.ends
        depths = d.depths
        depth = depths[self._i] + 1
        end = ends[self._i]
        out = []
        i = self._i + 1
        count = len(ends)
        while i < count and ends[i] <= end:
            if depths[i] == depth:
                out.append(Node(d, i))
            i += 1
        return out

    @property
    def has_children(self):
        """Whether another tag starts inside this one."""
        return self._doc.has_children_at(self._i)

    @property
    def next(self):
        """The tag that follows in document order (the first child, if there is one), or None."""
        i = self._i + 1
        return Node(self._doc, i) if i < len(self._doc.keys) else None

    @property
    def previous(self):
        """The tag before this one in document order, or None."""
        return Node(self._doc, self._i - 1) if self._i > 0 else None

    @property
    def next_sibling(self):
        """The next tag at the same level inside the same parent, or None."""
        return self._doc._node(self._doc.sibling_matching(self._i, ANY, True))

    @property
    def previous_sibling(self):
        """The previous tag at the same level inside the same parent, or None."""
        return self._doc._node(self._doc.sibling_matching(self._i, ANY, False))

    # ----- search -----

    def find(self, name=None, **criteria):
        """The first tag inside this one that matches, or None."""
        d = self._doc
        r = Query.of(name, criteria).scan(d, self._i + 1, d.ends[self._i], True)
        return Node(d, r[0]) if r else None

    def find_all(self, name=None, **criteria):
        """All tags inside this one that match."""
        d = self._doc
        return d._nodes(Query.of(name, criteria).scan(d, self._i + 1, d.ends[self._i], False))

    def matches(self, name=None, **criteria):
        """Whether this tag matches."""
        return Query.of(name, criteria).matches(self._doc, self._i)

    def find_parent(self, name=None, **criteria):
        """The nearest enclosing tag that matches, or None."""
        q = Query.of(name, criteria)
        d = self._doc
        p = d.parents[self._i]
        while p >= 0:
            if q.matches(d, p):
                return Node(d, p)
            p = d.parents[p]
        return None

    def find_next(self, name=None, **criteria):
        """The first tag after the end of this one that matches (tags inside it are skipped), or None."""
        return self._doc._node(self._doc.next_matching(self._i, Query.of(name, criteria)))

    def find_next_sibling(self, name=None, **criteria):
        """The next sibling that matches, or None."""
        return self._doc._node(self._doc.sibling_matching(self._i, Query.of(name, criteria), True))

    def find_previous_sibling(self, name=None, **criteria):
        """The nearest previous sibling that matches, or None."""
        return self._doc._node(self._doc.sibling_matching(self._i, Query.of(name, criteria), False))

    def text_after_until(self, name=None, **criteria):
        """The source between the end of this tag and the next tag that matches; "" when there is none."""
        d = self._doc
        k = d.next_matching(self._i, Query.of(name, criteria))
        if k < 0:
            return ""
        start = d.ends[self._i] + 1
        end = d.starts[k]
        return d.src[start:end] if start < end else ""

    def css(self, selector):
        """The tags inside this one that match the CSS selector; it may start with '>' for the children."""
        d = self._doc
        return d._nodes(_css(selector).scan(d, self._i, self._i + 1, d.ends[self._i], False))

    def css_first(self, selector):
        """The first tag inside this one that matches the CSS selector, or None."""
        d = self._doc
        r = _css(selector).scan(d, self._i, self._i + 1, d.ends[self._i], True)
        return Node(d, r[0]) if r else None

    def css_matches(self, selector):
        """Whether this tag matches the CSS selector (element.matches())."""
        return _css(selector).matches(self._doc, self._i)

    def xpath(self, expression):
        """The tags the XPath expression selects, relative paths starting at this tag."""
        return self._doc._nodes(_xpath(expression).tags(self._doc, self._i))

    def xpath_first(self, expression):
        """The first tag the XPath expression selects from this tag, or None."""
        r = _xpath(expression).tags(self._doc, self._i)
        return Node(self._doc, r[0]) if r else None

    def xpath_values(self, expression):
        """The values the XPath expression selects from this tag."""
        return _xpath(expression).values(self._doc, self._i)

    def xpath_value(self, expression):
        """The first value the XPath expression selects from this tag, or ""."""
        v = _xpath(expression).value(self._doc, self._i)
        return "" if v is None else v

    # ----- forms -----

    def form(self):
        """The form of the tag: the tag itself when it is a <form>; for a control with form="id" the form with that
        id; otherwise the nearest enclosing <form>. None when there is none."""
        k = _forms.form_of(self._doc, self._i)
        return Form(Node(self._doc, k)) if k >= 0 else None

    def forms(self):
        """The forms inside this tag, in document order."""
        d = self._doc
        return [Form(Node(d, i)) for i in _forms.forms(d, self._i + 1, d.ends[self._i])]

    # ----- Markdown -----

    def markdown(self, *, links=True, images=True):
        """The tag as Markdown: the tag itself with its content, so a heading gives "## Title", a link
        "[text](address)", a table a table. "" when nothing in it is shown. Options as for Document.markdown()."""
        return _markdown.convert_tag(self._doc, self._i, links, images)

    def sanitize(self, *, allowed_tags=None, allowed_attributes=None, url_attributes=None, allowed_schemes=None,
                 allowed_css_properties=None, removed_with_content=None, allow_data_attributes=False,
                 allow_data_images=False, absolute_urls=True, link_rel=None):
        """The tag with its content, sanitized; the tag itself is kept only when it is allowed (a body gives its
        content). Options as for Document.sanitize()."""
        policy = _policy(allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties,
                         removed_with_content, allow_data_attributes, allow_data_images, absolute_urls, link_rel)
        return _sanitize.sanitize_tag(self._doc, self._i, policy)

    def __eq__(self, other):
        return isinstance(other, Node) and other._doc is self._doc and other._i == self._i

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash((id(self._doc), self._i))

    def __repr__(self):
        source = self.source
        short = source[:80]
        more = "..." if len(short) < len(source) else ""
        return f"<Node {self._i} <{short}{more}>>"


def _lower_name(name):
    """An attribute name in lower case as .NET ToLowerInvariant makes it: char by char, and a char whose lower case
    is more than one char (U+0130) stays as it is."""
    if name.isascii():
        return name.lower()
    out = []
    for c in name:
        lc = c.lower()
        out.append(lc if len(lc) == 1 else c)
    return "".join(out)


class Attribute:
    """An attribute of a tag, as Node.attributes() returns it: the name in lower case and the value decoded, as a
    browser reads them. `name, value = attribute` unpacks it."""

    __slots__ = ("_name", "_value", "_src", "_start", "_length")

    def __init__(self, name, value, src, start, length):
        self._name = name
        self._value = value
        self._src = src
        self._start = start
        self._length = length

    @property
    def name(self):
        """The name in lower case (DATA-ID: data-id)."""
        return self._name

    @property
    def value(self):
        """The value with character references decoded (title="It&#39;s": It's), as Node.attr() returns it; "" for an
        attribute without a value (<input disabled>)."""
        return self._value

    @property
    def body(self):
        """The value exactly as written in the source, as Node.attr_raw() returns it."""
        return "" if self._start < 0 else self._src[self._start:self._start + self._length]

    @property
    def has_value(self):
        """Whether the attribute has a value: False for <input disabled>, True for disabled=""."""
        return self._start >= 0

    def __iter__(self):
        yield self._name
        yield self._value

    def __eq__(self, other):
        if not isinstance(other, Attribute):
            return NotImplemented
        return (self._name, self._value, self.body, self.has_value) == \
            (other._name, other._value, other.body, other.has_value)

    def __hash__(self):
        return hash((self._name, self._value, self.body, self.has_value))

    def __str__(self):
        return f'{self._name}="{self._value}"' if self._start >= 0 else self._name

    def __repr__(self):
        return f"<Attribute {self}>"


class Form:
    """A <form> and what a browser would send when it is submitted: action, method, enctype and fields(). Get one
    with Node.form() or Document.forms()."""

    __slots__ = ("_node",)

    def __init__(self, node):
        if not isinstance(node, Node) or node._doc.keys[node._i] != _forms.FORM:
            raise TypeError("expected a <form> Node")
        self._node = node

    @property
    def node(self):
        """The <form> tag."""
        return self._node

    @property
    def action(self):
        """The URL the form is sent to: the action attribute decoded and made absolute against the page URL, or the
        page URL when the form has no action."""
        return _forms.action(self._node._doc, self._node._i)

    @property
    def method(self):
        """"get" (the default), "post" or "dialog", in lower case."""
        return _forms.method(self._node._doc, self._node._i)

    @property
    def enctype(self):
        """"application/x-www-form-urlencoded" (the default), "multipart/form-data" or "text/plain"."""
        return _forms.enctype(self._node._doc, self._node._i)

    def controls(self):
        """The controls of the form in document order: the input, select, textarea and button tags inside it, and
        those outside it that name it with form="id"."""
        d = self._node._doc
        return d._nodes(_forms.controls(d, self._node._i))

    def fields(self, submitter=None):
        """The (name, value) pairs a browser sends when the form is submitted, in document order: ready for
        urllib.parse.urlencode(form.fields()) or requests' data=. As in a browser:

        - controls without a name and disabled ones (disabled, or inside <fieldset disabled>) are left out;
        - a checkbox or radio button is sent only when checked, with its value or "on"; of the radio buttons with
          one name only the last checked one is;
        - a select sends its selected options; one without multiple sends its last selected option, or the first
          option that is not disabled when none is selected; an option without a value sends its text;
        - a textarea sends its text; line breaks are sent as CR LF;
        - submit buttons are sent only as the submitter: pass the button that is "clicked" (an ASP.NET postback
          often needs it); an image button sends name.x=0 and name.y=0;
        - file inputs are left out.
        """
        d = self._node._doc
        if submitter is None:
            k = -1
        elif isinstance(submitter, Node):
            k = submitter._i if submitter._doc is d else -1
        else:
            raise TypeError("submitter must be a Node or None")
        return _forms.fields(d, self._node._i, k)

    def __eq__(self, other):
        return isinstance(other, Form) and other._node == self._node

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(("form", self._node))

    def __str__(self):
        return f"{self.method.upper()} {self.action}"

    def __repr__(self):
        return f"<Form {self}>"


def _target(obj):
    if isinstance(obj, Document):
        return obj, None
    if isinstance(obj, Node):
        return obj._doc, obj._i
    raise TypeError("expected a Document or a Node")


class CssQuery:
    """A compiled CSS selector: compile once, use on any number of pages and threads."""

    __slots__ = ("_m",)

    def __init__(self, selector):
        if not isinstance(selector, str):
            raise TypeError("a CSS selector must be a str")
        self._m = CssMatcher(selector)

    @property
    def selector(self):
        return self._m.selector

    def all(self, target, /):
        """The matching tags in a document, or inside a node."""
        d, i = _target(target)
        if i is None:
            return d._nodes(self._m.scan(d, None, 0, INF, False))
        return d._nodes(self._m.scan(d, i, i + 1, d.ends[i], False))

    def first(self, target, /):
        """The first matching tag in a document, or inside a node, or None."""
        d, i = _target(target)
        if i is None:
            r = self._m.scan(d, None, 0, INF, True)
        else:
            r = self._m.scan(d, i, i + 1, d.ends[i], True)
        return Node(d, r[0]) if r else None

    def matches(self, node, /):
        """Whether the tag matches (element.matches())."""
        if not isinstance(node, Node):
            raise TypeError("expected a Node")
        return self._m.matches(node._doc, node._i)

    def __repr__(self):
        return f"CssQuery({self._m.selector!r})"


class XPathQuery:
    """A compiled XPath 1.0 expression: compile once, use on any number of pages and threads."""

    __slots__ = ("_m",)

    def __init__(self, expression):
        if not isinstance(expression, str):
            raise TypeError("an XPath expression must be a str")
        self._m = XPathMatcher(expression)

    @property
    def expression(self):
        return self._m.expression

    @property
    def is_node_set(self):
        """Whether the expression gives tags (a node-set), not a number, string or boolean."""
        return self._m.is_node_set

    def nodes(self, target, /):
        """The selected tags, evaluated on a document or from a node."""
        d, i = _target(target)
        return d._nodes(self._m.tags(d, i))

    def values(self, target, /):
        """The values of the selected nodes, or the result of the expression as one value."""
        d, i = _target(target)
        return self._m.values(d, i)

    def value(self, target, /):
        """The value of the first selected node, or the result of the expression; None when it selects nothing."""
        d, i = _target(target)
        return self._m.value(d, i)

    def __repr__(self):
        return f"XPathQuery({self._m.expression!r})"


__all__ = ["Attribute", "CssQuery", "CssSelectorError", "Document", "Form", "Node", "XPathError", "XPathQuery", "decode_html",
           "html_to_text", "html_to_text_line_breaks", "parse"]
