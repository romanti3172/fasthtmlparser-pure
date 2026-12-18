"""Untrusted HTML made safe to put in a page: the allowed part of a document written anew, in one pass over the tag list.

Port of Core/Sanitizer (SanitizerPolicy.cs, SanitizerWriter.cs) and SanitizeOptions.cs of z3l.FastHtmlParser; the
output is the same char for char.

Nothing of the input is copied as it is: a kept tag is written by its lower-case name with its kept attributes in double
quotes (their values decoded, checked and escaped), every text is decoded and escaped, comments and what is left of
markup in the text (end tags, a tag cut off) are dropped, and every element that is opened is closed where the parser
ended it. A browser therefore reads the result as it was written, whatever the parser made of the input: the result has
only allowed tags, and no text in it can start markup.
"""

import re
from bisect import bisect_right

from . import _decode as dec
from ._attrs import AttrScanner, open_tag_end
from ._chars import SPACE, SPACE_SET, ascii_lower
from ._links import resolve_link
from ._parser import (BOM, COMMENT, DOCTYPE, F_CLOSES_P, F_VOID, FLAGS, KEYS, NAMES, P_RULE, RULES, XML_DECLARATION,
                      lookup_tag)

# ----- the options (SanitizeOptions.cs) -----

ALLOWED_TAGS = frozenset((
    "a", "abbr", "acronym", "address", "area", "article", "aside", "b", "bdi", "bdo", "big", "blockquote", "br",
    "caption", "center", "cite", "code", "col", "colgroup", "data", "dd", "del", "details", "dfn", "dir", "div",
    "dl", "dt", "em", "figcaption", "figure", "font", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hgroup", "hr", "i", "img", "ins", "kbd", "li", "main", "map", "mark", "menu", "nav", "ol", "p", "picture",
    "pre", "q", "rp", "rt", "ruby", "s", "samp", "section", "small", "source", "span", "strike", "strong", "sub",
    "summary", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "time", "tr", "tt", "u", "ul", "var", "wbr",
))

ALLOWED_ATTRIBUTES = frozenset((
    "abbr", "align", "alt", "axis", "bgcolor", "border", "cellpadding", "cellspacing", "cite", "class", "clear",
    "color", "cols", "colspan", "compact", "coords", "datetime", "dir", "face", "headers", "height", "href",
    "hreflang", "hspace", "id", "lang", "nowrap", "open", "rel", "rev", "reversed", "rowspan", "rules", "scope",
    "shape", "size", "sizes", "span", "src", "srcset", "start", "style", "summary", "target", "title", "type",
    "usemap", "valign", "value", "vspace", "width",
))

URL_ATTRIBUTES = frozenset((
    "action", "background", "cite", "data", "formaction", "href", "icon", "longdesc", "manifest", "ping",
    "poster", "profile", "src", "srcset", "usemap", "xlink:href",
))

ALLOWED_SCHEMES = frozenset(("http", "https", "mailto", "tel"))

ALLOWED_CSS_PROPERTIES = frozenset((
    "background-color", "border", "border-bottom", "border-bottom-color", "border-bottom-style",
    "border-bottom-width", "border-collapse", "border-color", "border-left", "border-left-color",
    "border-left-style", "border-left-width", "border-radius", "border-right", "border-right-color",
    "border-right-style", "border-right-width", "border-spacing", "border-style", "border-top", "border-top-color",
    "border-top-style", "border-top-width", "border-width", "caption-side", "clear", "color", "direction",
    "display", "float", "font", "font-family", "font-size", "font-style", "font-variant", "font-weight", "height",
    "letter-spacing", "line-height", "list-style-position", "list-style-type", "margin", "margin-bottom",
    "margin-left", "margin-right", "margin-top", "max-height", "max-width", "min-height", "min-width", "padding",
    "padding-bottom", "padding-left", "padding-right", "padding-top", "table-layout", "text-align",
    "text-decoration", "text-indent", "text-transform", "unicode-bidi", "vertical-align", "white-space", "width",
    "word-break", "word-spacing", "word-wrap",
))

REMOVED_WITH_CONTENT = frozenset((
    "applet", "audio", "button", "canvas", "datalist", "embed", "frame", "frameset", "iframe", "math",
    "noembed", "noframes", "noscript", "object", "plaintext", "script", "select", "style", "svg", "template",
    "textarea", "title", "video", "xmp",
))

# Never written, whatever the options say: a browser does not read their content as HTML (raw text, foreign content,
# a template), or they change how the rest of the page is read (base, meta, link).
FORBIDDEN = ("script style template noscript noembed noframes xmp plaintext base meta link frame frameset svg math "
             "!-- !doctype ?xml listing").split()


def fold(s):
    """The key a set of the options compares by: OrdinalIgnoreCase, char by char upper case."""
    if s.isascii():
        return s.upper()
    out = []
    for ch in s:
        u = ch.upper()
        out.append(u if len(u) == 1 else ch)
    return "".join(out)


def _folded(name, value, default):
    if value is None:
        value = default
    elif isinstance(value, (str, bytes)) or not hasattr(value, "__iter__"):
        raise TypeError(f"{name} must be a set (or another iterable) of str")
    out = set()
    for v in value:
        if not isinstance(v, str):
            raise TypeError(f"{name} must hold str")
        out.add(fold(v))
    return out


_TAG_COUNT = len(NAMES)
_PLAIN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9-]*\Z")


class Policy:
    """The options read once: the known tags as flags by key, the sets folded for lookups."""

    __slots__ = ("allowed", "removed", "allowed_tags", "removed_tags", "attributes", "url_attributes", "schemes",
                 "css_properties", "data_attributes", "data_images", "absolute_urls", "link_rel", "lazy_images")

    def __init__(self, allowed_tags=None, allowed_attributes=None, url_attributes=None, allowed_schemes=None,
                 allowed_css_properties=None, removed_with_content=None, allow_data_attributes=False,
                 allow_data_images=False, absolute_urls=True, link_rel=None):
        self.allowed_tags = _folded("allowed_tags", allowed_tags, ALLOWED_TAGS)
        self.removed_tags = _folded("removed_with_content", removed_with_content, REMOVED_WITH_CONTENT)
        self.attributes = _folded("allowed_attributes", allowed_attributes, ALLOWED_ATTRIBUTES)
        self.url_attributes = _folded("url_attributes", url_attributes, URL_ATTRIBUTES)
        self.schemes = _folded("allowed_schemes", allowed_schemes, ALLOWED_SCHEMES)
        self.css_properties = _folded("allowed_css_properties", allowed_css_properties, ALLOWED_CSS_PROPERTIES)
        self.data_attributes = bool(allow_data_attributes)
        self.data_images = bool(allow_data_images)
        self.absolute_urls = bool(absolute_urls)
        if link_rel is not None and not isinstance(link_rel, str):
            raise TypeError("link_rel must be a str or None")
        link_rel = link_rel.strip(SPACE) if link_rel else ""
        self.link_rel = link_rel or None
        self.lazy_images = False  # for the article extractor: lazy images get their real address

        allowed = [False] * _TAG_COUNT
        removed = [False] * _TAG_COUNT
        # the names are folded to upper case; the tag names are lower case ASCII
        for name in self.allowed_tags:
            k = lookup_tag(name)
            if k >= 0 and ascii_lower(name) == NAMES[k]:
                allowed[k] = True
        for name in self.removed_tags:
            k = lookup_tag(name)
            if k >= 0 and ascii_lower(name) == NAMES[k]:
                removed[k] = True
        for name in FORBIDDEN:
            allowed[KEYS[name]] = False
        self.allowed = allowed
        self.removed = removed

    def allows_custom(self, name):
        """Whether a custom tag (a name that is not a known tag) is kept: it is in the set and is a plain name."""
        return fold(name) in self.allowed_tags and _PLAIN_NAME.match(name) is not None


_default_policy = None


def policy(allowed_tags=None, allowed_attributes=None, url_attributes=None, allowed_schemes=None,
           allowed_css_properties=None, removed_with_content=None, allow_data_attributes=False,
           allow_data_images=False, absolute_urls=True, link_rel=None):
    global _default_policy
    if (allowed_tags is None and allowed_attributes is None and url_attributes is None and allowed_schemes is None
            and allowed_css_properties is None and removed_with_content is None and not allow_data_attributes
            and not allow_data_images and absolute_urls and link_rel is None):
        p = _default_policy
        if p is None:
            p = _default_policy = Policy()
        return p
    return Policy(allowed_tags, allowed_attributes, url_attributes, allowed_schemes, allowed_css_properties,
                  removed_with_content, allow_data_attributes, allow_data_images, absolute_urls, link_rel)


# ----- entry points -----

def xml_as_html(src):
    """A page that starts with "<?xml" is parsed as XML, without the rules by which HTML closes tags (a <p> before a
    <div>). A browser reads the result as HTML, and there "<?xml ...>" is a comment: so is "<!xml ...>", which keeps the
    parser in HTML. The source to parse again, or None for any other page."""
    start = 0
    n = len(src)
    while start < n and (src[start] in SPACE_SET or src[start] == BOM):
        start += 1
    if ascii_lower(src[start:start + 5]) != "<?xml":
        return None
    return src[:start + 1] + "!" + src[start + 2:]


def sanitize_document(doc, policy):
    w = Writer(doc, policy)
    w.write(0, 0, INT_MAX)
    return "".join(w.out)


def sanitize_tag(doc, i, policy):
    w = Writer(doc, policy)
    w.write(i, doc.starts[i], doc.ends[i])
    return "".join(w.out)


# ----- the writer -----

INT_MAX = 2 ** 31 - 1

# How many open elements end_implied looks through for the one to end. The parser nests at most 512 deep; the bound
# keeps markup nested deeper than that, or open elements that are not nested (thousands of unclosed <font>), from
# making the pass quadratic.
MAX_IMPLIED_SCAN = 1024

A = KEYS["a"]
IMG = KEYS["img"]
TABLE = KEYS["table"]
TABLE_PARTS = frozenset(KEYS[n] for n in "tr td th tbody thead tfoot caption col colgroup".split())
P_TARGET_KEYS = P_RULE.k
# the tags before which a browser may end open elements
IMPLIES_ENDS = [bool(FLAGS[k] & F_CLOSES_P) or RULES[k] is not None for k in range(len(NAMES))]

TEXT_SPECIAL = re.compile("[<&>\r\xa0]")
ESCAPE = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "\xa0": "&nbsp;", "\0": "�"})
ATTRIBUTE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9\-_:.]*\Z")
CONTROLS = "".join(map(chr, range(0x21)))  # what a browser trims from a URL: C0 controls and space
URL_BREAKS = re.compile("[\t\n\r]")
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+\-.]*:")
SCHEME_END = re.compile("[:/?#]")
DATA_IMAGE_TYPES = ("image/png", "image/gif", "image/jpeg", "image/jpg", "image/webp", "image/avif", "image/bmp",
                    "image/x-icon", "image/vnd.microsoft.icon")
LAZY_NAMES = frozenset(("data-src", "data-original", "data-lazy-src", "data-lazy", "data-url", "data-hi-res-src"))
PLACEHOLDER_WORDS = ("blank", "placeholder", "loading", "lazy", "spacer", "pixel")
CSS_NAME = re.compile(r"[A-Za-z-]*\Z")
PLAIN_CSS = re.compile(r"[A-Za-z0-9 #%.,()\-+!/_'\"]*\Z")
FORBIDDEN_CSS = ("URL", "IMAGE", "EXPRESSION", "ELEMENT(", "PAINT(", "BINDING", "BEHAVIOR", "JAVASCRIPT", "VBSCRIPT",
                 "SRC(")

# the frames of the open elements: [end, inner end, name, key, closed]
_END = 0
_INNER_END = 1
_NAME = 2
_KEY = 3
_CLOSED = 4  # its end tag is already written: a tag the browser ends there was written inside it


def _decode(raw):
    return dec.decode(raw, True) if "&" in raw or "\r" in raw else raw


def _is_element(key, custom):
    if key >= 0:
        return key != COMMENT and key != DOCTYPE and key != XML_DECLARATION
    return bool(custom) and custom[0] != "!" and custom[0] != "?"


class Writer:
    def __init__(self, doc, policy):
        self.doc = doc
        self.src = doc.src
        self.policy = policy
        self.out = []
        self.frames = []
        self.open_tables = 0  # written <table> elements that are open: the parts of a table are kept only in one
        self.open_by_key = [0] * _TAG_COUNT  # per tag, the written elements that are open and not ended early

    def write(self, first, start, end, excluded=None, renames=None):
        """src[start..end]: first is the first tag that starts in it. Tags marked in excluded are left out with their
        content; a kept tag with a name in renames is written by that name (it must be an allowed one)."""
        doc = self.doc
        src = self.src
        keys = doc.keys
        customs = doc.customs
        starts = doc.starts
        ends = doc.ends
        inner_starts = doc.inner_starts
        inner_ends = doc.inner_ends
        policy = self.policy
        allowed = policy.allowed
        removed = policy.removed
        frames = self.frames
        out = self.out
        count = len(keys)
        if end >= len(src):
            end = len(src) - 1
        if start > end:
            return

        base_frames = len(frames)
        pos = start

        i = first
        while i < count:
            tag_start = starts[i]
            if tag_start > end:
                break

            while len(frames) > base_frames and frames[-1][_END] < tag_start:
                pos = self.close(pos)
            if tag_start > pos:
                self.text(pos, tag_start)

            container = inner_starts[i] > 0 and inner_ends[i] > 0
            pos = inner_starts[i] if container else ends[i] + 1

            key = keys[i]
            if (excluded is not None and excluded[i]) or not _is_element(key, customs[i]):
                skip = True
            elif ((allowed[key] if key >= 0 else policy.allows_custom(customs[i]))
                  and (self.open_tables > 0 or key not in TABLE_PARTS)):
                renamed = renames[i] if renames is not None else None
                name = renamed or (NAMES[key] if key >= 0 else customs[i])
                name_key = key
                if key >= 0 and renamed:
                    k = lookup_tag(renamed)
                    if k >= 0:
                        name_key = k
                if name_key >= 0 and IMPLIES_ENDS[name_key]:
                    self.end_implied(name_key, base_frames)
                if open_tag_end(doc, i) - tag_start - 1 == len(name) and renamed is None:
                    out.append("<" + name + ">")  # no attributes
                else:
                    self.open_tag(name, key, i)

                if key >= 0 and FLAGS[key] & F_VOID:
                    skip = True  # nothing is written inside a void element
                elif container:
                    frames.append([ends[i], inner_ends[i], name, name_key, False])
                    if name_key >= 0:
                        self.open_by_key[name_key] += 1
                    if name_key == TABLE:
                        self.open_tables += 1
                    skip = False
                else:
                    # not closed and with no content (<p> at the end of the page, <div/>): closed right away
                    out.append("</" + name + ">")
                    skip = True
            else:
                # left out; its content stays unless it is one of the tags removed with it
                skip = removed[key] if key >= 0 else fold(customs[i]) in policy.removed_tags

            if skip:
                node_end = ends[i]
                if pos < node_end + 1:
                    pos = node_end + 1
                i = bisect_right(starts, node_end, i + 1) - 1
            i += 1

        while len(frames) > base_frames:
            pos = self.close(pos)
        self.text(pos, end + 1)

    def end_implied(self, key, base_frames):
        """Writes the end tags that a browser puts before a tag of key: a block ends an open <p>, an <li> the open
        <li>, with the elements inside them. The parser ended them already, unless a tag between them that stops the
        rule (a <td> out of a table, a <button>) is left out of the result: then they are ended here, as a browser that
        reads the result will end them."""
        if key < 0:
            return
        open_by_key = self.open_by_key
        if FLAGS[key] & F_CLOSES_P and any(open_by_key[k] for k in P_TARGET_KEYS):
            self._end_implied(P_RULE.t, P_RULE.s, base_frames)
        rule = RULES[key]
        if rule is not None and any(open_by_key[k] for k in rule.k):
            self._end_implied(rule.t, rule.s, base_frames)

    def _end_implied(self, targets, stops, base_frames):
        frames = self.frames
        n = len(frames)
        last = max(base_frames, n - MAX_IMPLIED_SCAN)
        for j in range(n - 1, last - 1, -1):
            frame = frames[j]
            fk = frame[_KEY]
            if frame[_CLOSED] or fk < 0:
                continue
            if targets[fk]:
                out = self.out
                for k in range(n - 1, j - 1, -1):
                    inner = frames[k]
                    if inner[_CLOSED]:
                        continue
                    inner[_CLOSED] = True
                    ik = inner[_KEY]
                    if ik >= 0:
                        self.open_by_key[ik] -= 1
                    if ik == TABLE:
                        self.open_tables -= 1
                    out.append("</" + inner[_NAME] + ">")
                return
            if stops[fk]:
                return

    def close(self, pos):
        frame = self.frames.pop()
        self.text(pos, frame[_INNER_END] + 1)
        if not frame[_CLOSED]:
            k = frame[_KEY]
            if k >= 0:
                self.open_by_key[k] -= 1
            if k == TABLE:
                self.open_tables -= 1
            self.out.append("</" + frame[_NAME] + ">")
        end = frame[_END] + 1
        return end if end > pos else pos

    # ----- text -----

    def text(self, frm, to):
        """src[frm..to) as text: what is left of markup in it (end tags, a tag the parser did not record, a tag cut off
        at the end) is dropped, character references are decoded, and '&', '<', '>' and U+00A0 are written as
        references."""
        src = self.src
        if to > len(src):
            to = len(src)
        if to <= frm:
            return
        t = src[frm:to]
        out = self.out
        m = TEXT_SPECIAL.search(t)
        if m is None:
            out.append(t)
            return
        n = len(t)
        i = 0
        search = TEXT_SPECIAL.search
        while m is not None:
            special = m.start()
            if special > i:
                out.append(t[i:special])
            i = special
            c = t[i]
            if c == "<":
                if i + 1 < n and (("a" <= t[i + 1] <= "z") or ("A" <= t[i + 1] <= "Z") or t[i + 1] in "/!?"):
                    close = t.find(">", i + 1)
                    if close < 0:
                        return  # an unfinished tag: the rest is markup
                    i = close + 1
                    m = search(t, i)
                    continue
                out.append("&lt;")
            elif c == "&":
                decoded, consumed = dec.decode_reference(t, i + 1)
                if decoded is not None:
                    out.append(decoded.translate(ESCAPE))
                    i += consumed + 1
                    m = search(t, i)
                    continue
                out.append("&amp;")
            elif c == ">":
                out.append("&gt;")
            elif c == "\r":
                # a browser reads CR LF and a lone CR as LF
                if i + 1 >= n or t[i + 1] != "\n":
                    out.append("\n")
            else:
                out.append("&nbsp;")
            i += 1
            m = search(t, i)
        if i < n:
            out.append(t[i:])

    # ----- tags and attributes -----

    def open_tag(self, name, key, i):
        policy = self.policy
        src = self.src
        out = self.out
        out.append("<" + name)

        scanner = AttrScanner(self.doc, i)
        is_link = key == A
        is_image = key == IMG
        has_href = False
        link_rel = policy.link_rel

        # The names written, to write each one once: a browser keeps the first of the same name.
        written = []

        lazy_source = self.lazy_source(i) if is_image and policy.lazy_images else None

        while scanner.next():
            raw_name = src[scanner.name_start:scanner.name_start + scanner.name_length]
            if ATTRIBUTE_NAME.match(raw_name) is None:
                continue
            name_l = raw_name.lower()  # ASCII
            if name_l[:2] == "on":
                continue  # event handlers
            if name_l == "srcdoc":
                continue
            if is_link and link_rel is not None and name_l == "rel":
                continue

            data = len(name_l) > 5 and name_l[:5] == "data-"
            if not (data and policy.data_attributes) and name_l.upper() not in policy.attributes:
                continue

            if name_l in written:
                continue

            vs = scanner.value_start
            raw_value = src[vs:vs + scanner.value_length] if vs >= 0 else ""
            if is_image and lazy_source is not None and name_l == "src":
                value = self.check_url(lazy_source, True)
                if value is None:
                    continue
            elif name_l == "style":
                value = None if vs < 0 else self.sanitize_style(_decode(raw_value))
                if not value:
                    continue
            elif name_l.upper() in policy.url_attributes:
                if vs < 0:
                    continue
                if name_l == "srcset":
                    value = self.check_srcset(_decode(raw_value))
                else:
                    value = self.check_url(_decode(raw_value), is_image and name_l == "src")
                if value is None:
                    continue
                if is_link and name_l == "href":
                    has_href = True
            else:
                value = None if vs < 0 else _decode(raw_value)

            if len(written) < 32:
                written.append(name_l)
            self.write_attribute(name_l, value)

        if lazy_source is not None and "src" not in written:
            lazy = self.check_url(lazy_source, True)
            if lazy is not None:
                self.write_attribute("src", lazy)

        if is_link and has_href and link_rel is not None:
            self.write_attribute("rel", link_rel)

        out.append(">")

    def write_attribute(self, name, value):
        if value is None:
            self.out.append(" " + name)
        else:
            self.out.append(" " + name + '="' + value.translate(ESCAPE) + '"')

    def lazy_source(self, i):
        """The address of a lazy image (data-src, data-original, ...) when its src is missing or a placeholder (a data:
        URL, a "blank" or "loading" picture). None when the image has its own."""
        src_text = self.src
        scanner = AttrScanner(self.doc, i)
        src = None
        lazy = None
        while scanner.next():
            vs = scanner.value_start
            if vs < 0 or scanner.value_length == 0:
                continue
            name = ascii_lower(src_text[scanner.name_start:scanner.name_start + scanner.name_length])
            value = src_text[vs:vs + scanner.value_length]
            if name == "src":
                if src is None:
                    src = _decode(value)
            elif lazy is None and name in LAZY_NAMES:
                decoded = _decode(value).strip(SPACE)
                if decoded and fold(decoded[:5]) != "DATA:":
                    lazy = decoded

        if lazy is None:
            return None
        s = src.strip(SPACE) if src is not None else ""
        if not s:
            return lazy
        folded = fold(s)
        placeholder = folded[:5] == "DATA:" or any(fold(w) in folded for w in PLACEHOLDER_WORDS)
        return lazy if placeholder else None

    # ----- URLs -----

    def check_url(self, decoded, image_source):
        """The URL to write, or None to leave the attribute out: a URL with a scheme must have an allowed one; a
        relative URL is kept, made absolute when the options ask for it and the page has an address."""
        # As a browser reads a URL: no leading and trailing C0 controls and spaces, no tabs and line breaks anywhere.
        value = decoded.strip(CONTROLS)
        if "\t" in value or "\n" in value or "\r" in value:
            value = URL_BREAKS.sub("", value)
        if not value:
            return value

        m = SCHEME.match(value)
        if m is not None:
            policy = self.policy
            scheme = value[:m.end() - 1]
            if scheme.upper() in policy.schemes:
                return value
            if image_source and policy.data_images and scheme.lower() == "data" and _is_data_image(value):
                return value
            return None
        m = SCHEME_END.search(value)
        if m is not None and m.group() == ":":
            return None  # a ':' after anything else: no browser can read a scheme in it
        return self.absolute(value) if self.policy.absolute_urls else value

    def absolute(self, relative):
        doc = self.doc
        base = doc.base()
        if base is None:
            return relative
        absolute = resolve_link(relative, base)
        if absolute is None:
            return relative
        # made from the page's own address, so its scheme is the page's: still checked, as every other one is
        m = SCHEME.match(absolute)
        if m is not None and fold(absolute[:m.end() - 1]) in self.policy.schemes:
            return absolute
        return relative

    def check_srcset(self, srcset):
        """The candidates of a srcset with an allowed URL, joined with ", "; None when none is left."""
        parts = []
        s = srcset
        n = len(s)
        i = 0
        while i < n:
            while i < n and (s[i] in SPACE_SET or s[i] == ","):
                i += 1
            if i >= n:
                break

            url_start = i
            while i < n and s[i] not in SPACE_SET:
                i += 1
            url = s[url_start:i]
            descriptor = ""
            if url.endswith(","):
                url = url.rstrip(",")
            else:
                descriptor_start = i
                while i < n and s[i] != ",":
                    i += 1
                descriptor = s[descriptor_start:i].strip(SPACE)

            if not url:
                continue
            # a data: URL holds commas: its candidate cannot be split from the next one safely
            if fold(url[:5]) == "DATA:":
                return ", ".join(parts) if parts else None

            checked = self.check_url(url, False)
            if checked:
                parts.append(checked + " " + descriptor if descriptor else checked)
        return ", ".join(parts) if parts else None

    # ----- CSS -----

    def sanitize_style(self, css):
        """The declarations of a style attribute with an allowed property and a plain value, as "name: value; ...".
        A value is plain when it has no backslash (no CSS escapes), no comment, no '<', no ';' in quotes, its quotes are
        paired, and it calls no function that loads or runs something (url, image, expression, ...)."""
        if not css:
            return None
        properties = self.policy.css_properties
        result = []
        for declaration in css.split(";"):
            colon = declaration.find(":")
            if colon <= 0:
                continue
            name = declaration[:colon].strip(SPACE)
            value = declaration[colon + 1:].strip(SPACE)
            if (not name or not value or CSS_NAME.match(name) is None or name.upper() not in properties
                    or not _is_plain_css_value(value)):
                continue
            result.append(name.lower() + ": " + value)
        return "; ".join(result) if result else None


def _is_data_image(url):
    rest = url[5:]
    for t in DATA_IMAGE_TYPES:
        n = len(t)
        if len(rest) > n and rest[n] in ";," and fold(rest[:n]) == t.upper():
            return True
    return False


def _is_plain_css_value(value):
    if PLAIN_CSS.match(value) is None:
        for c in value:
            if c < "\x80":
                if PLAIN_CSS.match(c) is None:
                    return False
            elif c > "￿" or not c.isalpha():
                # a font name in another script; outside the BMP a char is two surrogates in .NET: no letter
                return False
    if value.count("'") & 1 or value.count('"') & 1:
        return False
    if "/*" in value:
        return False
    folded = fold(value)
    for function in FORBIDDEN_CSS:
        if function in folded:
            return False
    return True
