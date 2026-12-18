"""The main content of a page by the method of Mozilla's Readability (the reader view of Firefox), on the tag list as
the parser recorded it: nothing is removed or moved, what Readability removes is marked.

Port of Core/Readability (ArticleExtractor.cs, ArticleExtractor.Metadata.cs) and ReadableArticle.cs of
z3l.FastHtmlParser; the result is the same char for char.

1. Scripts, styles, form controls, menus, hidden elements and, by their class and id, the parts that are unlikely to be
   content (sidebars, comments, footers, ads) are marked as left out.
2. The text of every element is counted once, in one pass: its length, commas and the text of its links.
3. Each paragraph (p, pre, td, a div with no blocks in it, the loose text of a div) of 25 chars and more gives points to
   its parent, half of them to the grandparent and less to the next three ancestors; an ancestor starts with points for
   its tag and its class and id. The points of an element are lowered by the share of link text.
4. The element with most points, moved up the tree where its ancestors are as good, is the article, together with
   those of its siblings that are good enough.
5. In the article, the parts that look like lists of links, forms, share buttons or ads are left out, and the rest is
   written by the sanitizer with the attributes of content only.
6. When the article has less than 500 chars of text, it is looked for again with fewer rules, and the longest one is
   taken.

Lengths are counted as .NET counts them, in UTF-16 code units: a char above U+FFFF is two.
"""

import math
import re
import unicodedata

from . import _decode as dec
from . import _jsonld
from . import _markdown
from . import _text
from ._attrs import AttrScanner, attr_value
from ._chars import SPACE, SPACE_RUNS, ascii_lower, utf16_length
from ._parser import COMMENT, DOCTYPE, F_VOID, FLAGS, KEYS, NAMES, XML_DECLARATION
from ._sanitize import REMOVED_WITH_CONTENT, Policy, Writer

FLAG_STRIP_UNLIKELYS = 1
FLAG_WEIGHT_CLASSES = 2
FLAG_CLEAN_CONDITIONALLY = 4
CHAR_THRESHOLD = 500
TOP_CANDIDATES = 5

# A byline, a title heading, an ad label are short: an element with more markup than this is none of them, and its
# text is not read (on deeply nested markup reading it for every element would take quadratic time).
SHORT_ELEMENT_CHARS = 4096

# attribute flags
HIDDEN = 1
UNLIKELY_ROLE = 2
AUTHOR_MARK = 4
HASH_LINK = 8
PRESENTATION = 16
ITEMPROP_NAME = 32
MODAL_DIALOG = 64
# table hints
NOT_DATA_TABLE = 1
HAS_SUMMARY = 2
# ancestors
IN_TABLE = 1
IN_CODE = 2
IN_FIGURE = 4

_TAG_COUNT = len(NAMES)


def _k(name):
    return KEYS[name]


def _flags(names):
    flags = [False] * _TAG_COUNT
    for n in names.split():
        flags[KEYS[n]] = True
    return flags


A, ARTICLE, ASIDE, BODY, BR, BUTTON, CAPTION, CODE, COL, COLGROUP, DIV, EMBED, FIELDSET, FIGURE, FOOTER, FORM = map(
    _k, "a article aside body br button caption code col colgroup div embed fieldset figure footer form".split())
H1, H2, H3, H4, H5, H6, HEAD, HTML, IFRAME, IMG, INPUT, LI, META, OBJECT, OL, P, PRE, SCRIPT, SECTION, SELECT = map(
    _k, "h1 h2 h3 h4 h5 h6 head html iframe img input li meta object ol p pre script section select".split())
STYLE, TABLE, TD, TEXTAREA, TFOOT, TH, THEAD, TITLE, TR, UL, NOSCRIPT, TEMPLATE = map(
    _k, "style table td textarea tfoot th thead title tr ul noscript template".split())
HEADINGS = frozenset((H1, H2, H3, H4, H5, H6))

REMOVED_TAGS = _flags(
    "script style noscript template title meta link base svg iframe object embed applet canvas audio video button "
    "select textarea input option optgroup datalist dialog frameset frame noembed noframes param source track map area")

# The tags whose presence makes a div a container rather than a paragraph (Readability's DIV_TO_P_ELEMS).
DIV_TO_P_TAGS = _flags("blockquote dl div img ol p pre table ul")

# The tags that end a run of loose text in a div.
BLOCK_TAGS = _flags(
    "address article aside blockquote details dialog dd div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 "
    "h5 h6 header hgroup hr li main nav ol p pre section table ul tr td th tbody thead tfoot caption img body html")

# Readability's "textish" tags of _getTextDensity: span, li, td and DIV_TO_P_ELEMS.
TEXTISH_TAGS = _flags("span li td blockquote dl div img ol p pre table ul")

# the tags of the article that keep their name; another one (a td, a form, a span) is written as a div
COMMON_TAGS = _flags("div article section p ol ul pre blockquote table figure main h1 h2 h3 h4 h5 h6 body html")

DATA_HINT_TAGS = frozenset((THEAD, TFOOT, COLGROUP, COL, TH))

INITIAL_SCORE = [0] * _TAG_COUNT
for _n, _v in (("div", 5), ("pre", 3), ("td", 3), ("blockquote", 3), ("address", -3), ("ol", -3), ("ul", -3),
               ("dl", -3), ("dd", -3), ("dt", -3), ("li", -3), ("form", -3), ("h1", -5), ("h2", -5), ("h3", -5),
               ("h4", -5), ("h5", -5), ("h6", -5), ("th", -5)):
    INITIAL_SCORE[KEYS[_n]] = _v

UNLIKELY_ROLES = ("menu", "menubar", "complementary", "navigation", "alert", "alertdialog", "dialog")

COMMAS = frozenset(",،﹐︐︑⹁⸴⸲，")


def _content_policy():
    """What the article keeps: the tags and attributes of content, no classes, ids or styles."""
    p = Policy(
        # the text of a formula stays, as text
        removed_with_content=REMOVED_WITH_CONTENT - {"math"},
        allowed_tags=frozenset((
            "a", "abbr", "address", "article", "b", "bdi", "bdo", "big", "blockquote", "br", "caption", "center",
            "cite", "code", "col", "colgroup", "data", "dd", "del", "details", "dfn", "div", "dl", "dt", "em",
            "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "i", "img", "ins", "kbd", "li",
            "main", "mark", "ol", "p", "picture", "pre", "q", "rp", "rt", "ruby", "s", "samp", "section", "small",
            "source", "span", "strike", "strong", "sub", "summary", "sup", "table", "tbody", "td", "tfoot", "th",
            "thead", "time", "tr", "tt", "u", "ul", "var", "wbr",
        )),
        allowed_attributes=frozenset((
            "abbr", "alt", "cite", "colspan", "datetime", "dir", "headers", "height", "href", "lang", "open",
            "reversed", "rowspan", "scope", "sizes", "span", "src", "srcset", "start", "title", "type", "value",
            "width",
        )),
    )
    p.lazy_images = True
    return p


_CONTENT_POLICY = None

# ----- .NET's regular expressions -----

# \s of .NET: what char.IsWhiteSpace sees (Python's \s also takes U+001C..U+001F)
_S = "[" + re.escape(SPACE) + "]"


# Python's IGNORECASE also matches U+0130, U+0131 (i), U+212A (k) and U+017F (s) to ASCII letters; .NET's (with
# CultureInvariant) does not. They are matched as a letter that is in no pattern: a word char, as they are.
_NOT_ASCII_FOLD = {0x130: "\u4e00", 0x131: "\u4e00", 0x212A: "\u4e00", 0x17F: "\u4e00"}
_FOLDS = re.compile("[\u0130\u0131\u212a\u017f]")


def _unfold(s):
    return s if s.isascii() or _FOLDS.search(s) is None else s.translate(_NOT_ASCII_FOLD)


class _NetRegex:
    """A regular expression of .NET with RegexOptions.IgnoreCase | CultureInvariant; \\s is char.IsWhiteSpace."""

    __slots__ = ("_re",)

    def __init__(self, pattern):
        self._re = re.compile(pattern.replace(r"\s", _S), re.IGNORECASE)

    def search(self, s):
        return self._re.search(_unfold(s))

    def finditer(self, s):
        return self._re.finditer(_unfold(s))


def _net(pattern):
    return _NetRegex(pattern)


UNLIKELY = _net(r"-ad-|ai2html|banner|breadcrumbs|combx|comment|community|cover-wrap|disqus|extra|footer|gdpr|header|"
                r"legends|menu|related|remark|replies|rss|shoutbox|sidebar|skyscraper|social|sponsor|supplemental|"
                r"ad-break|agegate|pagination|pager|popup|yom-remote")
MAYBE_CANDIDATE = _net(r"and|article|body|column|content|main|mathjax|shadow")
POSITIVE = _net(r"article|body|content|entry|hentry|h-entry|main|page|pagination|post|text|blog|story")
NEGATIVE = _net(r"-ad-|hidden|^hid$| hid$| hid |^hid |banner|combx|comment|com-|contact|footer|gdpr|masthead|media|"
                r"meta|outbrain|promo|related|scroll|share|shoutbox|sidebar|skyscraper|sponsor|shopping|tags|widget")
BYLINE = _net(r"byline|author|dateline|writtenby|p-author")
HIDDEN_STYLE = _net(r"display\s*:\s*none|visibility\s*:\s*hidden")
VIDEOS = _net(r"\/\/(www\.)?((dailymotion|youtube|youtube-nocookie|player\.vimeo|v\.qq|bilibili|live.bilibili)\.com|"
              r"(archive|upload\.wikimedia)\.org|player\.twitch\.tv)")
AD_WORDS = _net("^(ad(vertising|vertisement)?|pub(licité)?|werb(ung)?|广告|Рекла"
                "ма|Anuncio)$")
LOADING_WORDS = _net("^((loading|正在加载|Загрузка|chargement|"
                     "cargando)(…|\\.\\.\\.)?)$")

# the title
SEPARATOR = re.compile(" [\\|\\-–—\\\\/>»] ")
HIERARCHICAL = re.compile(" [\\\\/>»] ")
BEFORE_LAST_SEPARATOR = re.compile("(.*)[\\|\\-–—\\\\/>»] .*")
AFTER_FIRST_SEPARATOR = re.compile("[^\\|\\-–—\\\\/>»]*[\\|\\-–—\\\\/>»](.*)")
SEPARATOR_CHARS = re.compile("[\\|\\-–—\\\\/>»]+")


# \w of .NET: letters, non-spacing marks, decimal digits and connector punctuation, of one UTF-16 unit (a char above
# U+FFFF is two surrogates, which are not word chars); Python's \w differs (it has No and Nl, and not Mn)
_WORD_CATEGORIES = frozenset(("Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Nd", "Pc"))
_word_class = None


def _net_word_class():
    global _word_class
    if _word_class is None:
        ranges = []
        start = None
        for c in range(0x10000):
            word = unicodedata.category(chr(c)) in _WORD_CATEGORIES  # surrogates are Cs
            if word and start is None:
                start = c
            elif not word and start is not None:
                ranges.append((start, c - 1))
                start = None
        if start is not None:
            ranges.append((start, 0xFFFF))
        _word_class = "".join(re.escape(chr(a)) if a == b else re.escape(chr(a)) + "-" + re.escape(chr(b))
                              for a, b in ranges)
    return _word_class


_patterns = {}


def _word_pattern(name):
    """The patterns that use .NET's \\w, compiled when first used."""
    p = _patterns.get(name)
    if p is None:
        w = _net_word_class()
        if name == "words":
            p = re.compile("[^" + w + "]+")
        elif name == "word":
            p = re.compile("[" + w + "]")
        elif name == "meta_property":
            # A name that ends there: "og:image" is not the start of "og:image:type" (whose "image/jpeg" took the
            # place of the image's address). The start is free, as in Readability: "og:article:author" gives
            # "article:author".
            p = _net(r"\s*(article|dc|dcterm|og|twitter)\s*:\s*(author|creator|description|published_time|title|"
                     r"site_name|image|image:src|image:url|image:secure_url)(?![" + w + r":.\-])\s*")
        _patterns[name] = p
    return p


META_NAME = _net(r"^\s*(?:(dc|dcterm|og|twitter|parsely|weibo:(article|webpage))\s*[-\.:]\s*)?(author|creator|"
                 r"pub-date|description|title|site_name|date|image|image:src)\s*$")


def _is_word(c):
    """A word char for .NET's \\b: \\w, and ZWNJ and ZWJ."""
    if c < "\x80":
        return c.isalnum() or c == "_"
    return c == "\u200c" or c == "\u200d" or _word_pattern("word").match(c) is not None


def _share_match(s):
    """(\\b|_)(share|sharedaddy)(\\b|_), with \\b as .NET sees it."""
    for start, end in _share_places(s):
        if start > 0 and s[start - 1] != "_" and _is_word(s[start - 1]):
            continue
        if end < len(s) and s[end] != "_" and _is_word(s[end]):
            continue
        return True
    return False


_SHARE_AT = re.compile(r"share(?:daddy)?", re.IGNORECASE)


def _share_places(s):
    """Every place where "share" or "sharedaddy" stands, with both lengths."""
    s = _unfold(s)
    pos = 0
    while True:
        m = _SHARE_AT.search(s, pos)
        if m is None:
            return
        start = m.start()
        yield start, start + 5
        if m.end() - start == 10:
            yield start, start + 10
        pos = start + 1


def _lower_invariant(s):
    """ToLowerInvariant: char by char. Python's lower() maps U+0130 to "i\u0307" (.NET keeps it) and U+03A3 by its
    place in the word (.NET always gives U+03C3)."""
    if s.isascii():
        return s.lower()
    return "\u0130".join(part.replace("\u03a3", "\u03c3").lower() for part in s.split("\u0130"))


def _div(a, b):
    """a / b as a .NET double: no exception for 0."""
    if b == 0:
        return math.nan if a == 0 or a != a else (math.inf if (a > 0) == (math.copysign(1, b) > 0) else -math.inf)
    return a / b


def _trim(s):
    return s.strip(SPACE)


def _is_element(key, custom):
    if key >= 0:
        return key != COMMENT and key != DOCTYPE and key != XML_DECLARATION
    return bool(custom) and custom[0] != "!" and custom[0] != "?"


def _decode_attr(raw):
    return dec.decode(raw, True) if "&" in raw or "\r" in raw else raw


def _open_end(doc, i):
    return doc.inner_starts[i] - 1 if doc.inner_starts[i] > 0 and doc.inner_ends[i] > 0 else doc.ends[i]


# ----- the text -----

_MARKUP_OR_REF = re.compile("[<&]")
_ASTRAL = re.compile("[\U00010000-\U0010ffff]")


def _visible(t):
    """t as the counting passes read it: markup that starts with '<' and a letter, '/', '!' or '?' is dropped up to its
    '>' (the rest of t when there is none), a character reference is one char (its first UTF-16 unit; a char above
    U+FFFF from a reference is one char)."""
    m = _MARKUP_OR_REF.search(t)
    if m is None:
        return t
    out = []
    i = 0
    n = len(t)
    search = _MARKUP_OR_REF.search
    while m is not None:
        j = m.start()
        if j > i:
            out.append(t[i:j])
        if t[j] == "<":
            if j + 1 < n and (("a" <= t[j + 1] <= "z") or ("A" <= t[j + 1] <= "Z") or t[j + 1] in "/!?"):
                close = t.find(">", j + 1)
                if close < 0:
                    return "".join(out)
                i = close + 1
            else:
                out.append("<")
                i = j + 1
        else:
            decoded, consumed = dec.decode_reference(t, j + 1)
            if decoded is None or consumed == 0:
                out.append("&")
                i = j + 1
            else:
                c = decoded[0]
                out.append("" if c > "￿" else c)  # one UTF-16 unit, not whitespace
                i = j + 1 + consumed
        m = search(t, i)
    if i < n:
        out.append(t[i:])
    return "".join(out)


def raw_text_length(doc, index):
    """The length of the text of an element as the DOM's textContent.trim() gives it: every char counts, whitespace
    too, a character reference as one; scripts, styles and comments give nothing."""
    inner_starts = doc.inner_starts
    inner_ends = doc.inner_ends
    if inner_starts[index] <= 0 or inner_ends[index] <= 0:
        return 0
    src = doc.src
    starts = doc.starts
    ends = doc.ends
    keys = doc.keys
    customs = doc.customs
    count = len(keys)
    end = min(inner_ends[index] + 1, len(src))
    pos = inner_starts[index]
    parts = []
    k = index + 1
    while k < count:
        cs = starts[k]
        if cs >= end:
            break
        if cs > pos:
            parts.append(_visible(src[pos:cs]))
        key = keys[k]
        if not _is_element(key, customs[k]) or key == SCRIPT or key == STYLE or key == NOSCRIPT or key == TEMPLATE:
            ce = ends[k] + 1
            if ce > pos:
                pos = ce
            child_end = ends[k]
            while k + 1 < count and starts[k + 1] <= child_end:
                k += 1
        else:
            p = inner_starts[k] if inner_starts[k] > 0 and inner_ends[k] > 0 else ends[k] + 1
            if p > pos:
                pos = p
        k += 1
    if end > pos:
        parts.append(_visible(src[pos:end]))
    return utf16_length("".join(parts).strip(SPACE))


def _count_text(t):
    """(length, words, commas) of a piece of text: whitespace runs as one char."""
    v = _visible(t)
    if not v:
        return 0, 0, 0
    stripped = SPACE_RUNS.sub("", v)
    runs = 0 if len(stripped) == len(v) else len(SPACE_RUNS.findall(v))
    words = len(stripped)
    if not stripped.isascii():
        words += len(_ASTRAL.findall(stripped))
        commas = sum(1 for c in stripped if c in COMMAS)
    else:
        commas = stripped.count(",")
    return words + runs, words, commas


# ----- the statistics of the elements -----

class _Stats:
    """The counts of every element, as lists by tag index (Stats of ArticleExtractor.cs)."""

    __slots__ = ("own", "text", "commas", "link", "inline_text", "inline_commas", "p", "img", "li", "input",
                 "embed", "tr", "td", "th", "tables", "heading_text", "list_text", "textish_text", "words",
                 "all_words", "elements", "max_cells", "block_inside", "any_block", "data_hints", "video",
                 "data_table_inside", "reached")

    def __init__(self, n):
        for name in self.__slots__:
            setattr(self, name, [False] * n if name in ("block_inside", "any_block", "data_hints", "video",
                                                         "data_table_inside", "reached") else [0] * n)


class _Attempt:
    __slots__ = ("content", "text_length", "byline")

    def __init__(self):
        self.content = ""
        self.text_length = 0
        self.byline = None


class Extractor:
    def __init__(self, doc):
        self.doc = doc
        self.count = len(doc.keys)
        self.cls = [None] * self.count
        self.id = [None] * self.count
        self.attributes = bytearray(self.count)
        self.table_hints = bytearray(self.count)
        self.ancestors = bytearray(self.count)
        self.metadata = None
        self.data_tables = None
        self.page_byline = None
        self._read_attributes()

    # ----- the attributes -----

    def _read_attributes(self):
        doc = self.doc
        src = doc.src
        keys = doc.keys
        customs = doc.customs
        parents = doc.parents
        ancestors = self.ancestors
        cls = self.cls
        ids = self.id
        attributes = self.attributes
        table_hints = self.table_hints
        for i in range(self.count):
            parent = parents[i]
            if parent >= 0:
                inherited = ancestors[parent]
                pk = keys[parent]
                if pk == TABLE:
                    inherited |= IN_TABLE
                elif pk == CODE or pk == PRE:
                    inherited |= IN_CODE
                elif pk == FIGURE:
                    inherited |= IN_FIGURE
                ancestors[i] = inherited

            if not _is_element(keys[i], customs[i]):
                continue

            scanner = AttrScanner(doc, i)
            flags = 0
            modal = False
            dialog = False
            while scanner.next():
                ns = scanner.name_start
                name = ascii_lower(src[ns:ns + scanner.name_length])
                vs = scanner.value_start
                value = src[vs:vs + scanner.value_length] if vs >= 0 else ""
                if name == "class":
                    if cls[i] is None:
                        cls[i] = _decode_attr(value)
                elif name == "id":
                    if ids[i] is None:
                        ids[i] = _decode_attr(value)
                elif name == "hidden":
                    flags |= HIDDEN
                elif name == "aria-hidden":
                    if ascii_lower(_trim(value)) == "true":
                        flags |= HIDDEN
                elif name == "style":
                    if HIDDEN_STYLE.search(_decode_attr(value)):
                        flags |= HIDDEN
                elif name == "role":
                    role = ascii_lower(_trim(value))
                    if role in UNLIKELY_ROLES:
                        flags |= UNLIKELY_ROLE
                    if role == "presentation":
                        flags |= PRESENTATION
                    if role == "dialog":
                        dialog = True
                elif name == "aria-modal":
                    modal = ascii_lower(_trim(value)) == "true"
                elif name == "summary":
                    if _trim(value):
                        table_hints[i] |= HAS_SUMMARY
                elif name == "datatable":
                    if _trim(value) == "0":
                        table_hints[i] |= NOT_DATA_TABLE
                elif name == "rel":
                    if ascii_lower(_trim(value)) == "author":
                        flags |= AUTHOR_MARK
                elif name == "itemprop":
                    lv = ascii_lower(value)
                    if "author" in lv:
                        flags |= AUTHOR_MARK
                    if "name" in lv:
                        flags |= ITEMPROP_NAME
                elif name == "href":
                    if value.lstrip(SPACE)[:1] == "#":
                        flags |= HASH_LINK
            if modal and dialog:
                flags |= MODAL_DIALOG
            attributes[i] = flags

    def match_string(self, i):
        c = self.cls[i]
        d = self.id[i]
        return (d or "") if c is None else c if d is None else c + " " + d

    def class_weight(self, i, flags):
        if not flags & FLAG_WEIGHT_CLASSES:
            return 0
        weight = 0
        c = self.cls[i]
        if c:
            if NEGATIVE.search(c):
                weight -= 25
            if POSITIVE.search(c):
                weight += 25
        d = self.id[i]
        if d:
            if NEGATIVE.search(d):
                weight -= 25
            if POSITIVE.search(d):
                weight += 25
        return weight

    def text(self, i):
        return self.doc.text_of(i)

    # ----- one run -----

    def run(self):
        doc = self.doc
        self.metadata = md = self.read_metadata()
        title = md["title"] if md["title"] is not None else self.article_title()

        best = None
        flags = FLAG_STRIP_UNLIKELYS | FLAG_WEIGHT_CLASSES | FLAG_CLEAN_CONDITIONALLY
        while True:
            attempt = self.grab(flags, title)
            if best is None or attempt.text_length > best.text_length:
                best = attempt
            if attempt.text_length >= CHAR_THRESHOLD:
                break
            if flags & FLAG_STRIP_UNLIKELYS:
                flags &= ~FLAG_STRIP_UNLIKELYS
            elif flags & FLAG_WEIGHT_CLASSES:
                flags &= ~FLAG_WEIGHT_CLASSES
            elif flags & FLAG_CLEAN_CONDITIONALLY:
                flags &= ~FLAG_CLEAN_CONDITIONALLY
            else:
                break

        if best.text_length == 0:
            return None

        excerpt = md["excerpt"]
        if excerpt is None or not _trim(excerpt):
            from ._api import Document
            p = Document(best.content).find("p")
            excerpt = None if p is None else p.text

        byline = md["byline"] if md["byline"] is not None else self.page_byline
        return ReadableArticle(
            best.content, doc.url or None,
            title=_null_if_empty(title),
            byline=_null_if_empty(byline),
            excerpt=_null_if_empty(excerpt),
            site_name=_null_if_empty(md["site_name"]),
            published_time=_null_if_empty(md["published_time"]),
            image=_null_if_empty(md["image"]),
            language=_null_if_empty(self.language()),
        )

    def grab(self, flags, title):
        global _CONTENT_POLICY
        doc = self.doc
        keys = doc.keys
        attempt = _Attempt()
        excluded, attempt.byline = self.exclude(flags, title)
        stats = self.count_stats(excluded)

        top, score, initialized = self.top_candidate(flags, stats)
        siblings = self.siblings(top, flags, stats, score, initialized) if top >= 0 else self.fallback(stats)

        clean = self.clean(flags, excluded, stats)

        policy = _CONTENT_POLICY
        if policy is None:
            policy = _CONTENT_POLICY = _content_policy()

        # Readability's renames: a div with no blocks in it is a paragraph, an h1 in the article an h2, and a part of
        # the article that is not a common block (a td, a form, a span) a div.
        renames = [None] * self.count
        reached = stats.reached
        any_block = stats.any_block
        for i in range(self.count):
            if not reached[i]:
                continue
            key = keys[i]
            if key == DIV and not any_block[i]:
                renames[i] = "p"
            elif key == H1:
                renames[i] = "h2"
        for s in siblings:
            key = keys[s]
            if key < 0 or not COMMON_TAGS[key]:
                renames[s] = "div"

        writer = Writer(doc, policy)
        starts = doc.starts
        ends = doc.ends
        for s in siblings:
            if clean[s]:
                continue
            writer.write(s, starts[s], ends[s], clean, renames)
        attempt.content = "".join(writer.out)
        attempt.text_length = utf16_length(_text.clear_tags(attempt.content))
        return attempt

    # ----- what is left out -----

    def exclude(self, flags, title):
        """The tags left out of this attempt, with what is inside them; the byline found in the page, if it is
        used."""
        doc = self.doc
        keys = doc.keys
        customs = doc.customs
        parents = doc.parents
        starts = doc.starts
        ends = doc.ends
        count = self.count
        attributes = self.attributes
        ancestors = self.ancestors
        cls = self.cls
        ids = self.id
        excluded = [False] * count
        strip = bool(flags & FLAG_STRIP_UNLIKELYS)
        look_for_byline = self.metadata["byline"] is None and self.page_byline is None
        look_for_title = bool(title)
        byline = None

        for i in range(count):
            parent = parents[i]
            key = keys[i]
            if parent >= 0 and excluded[parent] or not _is_element(key, customs[i]):
                excluded[i] = True
                continue
            attrs = attributes[i]
            if key >= 0 and REMOVED_TAGS[key] or attrs & HIDDEN or attrs & MODAL_DIALOG:
                excluded[i] = True
                continue
            if key == HTML or key == HEAD:
                continue

            if (look_for_byline and ends[i] - starts[i] <= SHORT_ELEMENT_CHARS
                    and (attrs & AUTHOR_MARK
                         or (cls[i] is not None or ids[i] is not None) and BYLINE.search(self.match_string(i)))):
                # Readability measures textContent with its whitespace, only trimmed: a block laid out over many
                # indented lines is no byline
                raw_length = raw_text_length(doc, i)
                text = self.text(i) if 0 < raw_length < 100 else None
                if text:
                    # a part of it marked as the name is the more exact byline
                    end = ends[i]
                    k = i + 1
                    while k < count and starts[k] <= end:
                        if attributes[k] & ITEMPROP_NAME:
                            item_name = self.text(k)
                            if item_name:
                                text = item_name
                                break
                        k += 1
                    byline = text
                    self.page_byline = text  # found once: Readability keeps it for the next attempts
                    look_for_byline = False
                    excluded[i] = True
                    continue

            if look_for_title and (key == H1 or key == H2) and ends[i] - starts[i] <= SHORT_ELEMENT_CHARS:
                heading = self.text(i)
                if heading and text_similarity(title, heading) > 0.75:
                    look_for_title = False
                    excluded[i] = True
                    continue

            if strip and key != BODY:
                if attrs & UNLIKELY_ROLE:
                    excluded[i] = True
                    continue
                if key != A and not ancestors[i] & (IN_TABLE | IN_CODE) and (cls[i] is not None or ids[i] is not None):
                    match = self.match_string(i)
                    if UNLIKELY.search(match) and not MAYBE_CANDIDATE.search(match):
                        excluded[i] = True
                        continue
        return excluded, byline

    # ----- the text -----

    def count_stats(self, excluded):
        """The text of every element that is not left out, counted in one pass: each piece of text between two tags
        belongs to the innermost element open there, and then to all its ancestors."""
        doc = self.doc
        src = doc.src
        keys = doc.keys
        customs = doc.customs
        parents = doc.parents
        starts = doc.starts
        ends = doc.ends
        inner_starts = doc.inner_starts
        inner_ends = doc.inner_ends
        count = self.count
        st = _Stats(count)
        own = st.own
        words = st.words
        commas = st.commas
        inline_commas = st.inline_commas
        reached = st.reached
        n_src = len(src)

        def gap(frm, to, owner):
            if to > n_src:
                to = n_src
            if to <= frm:
                return
            length, w, c = _count_text(src[frm:to])
            own[owner] += length
            words[owner] += w
            commas[owner] += c
            inline_commas[owner] += c

        stack = []
        pos = 0
        i = 0
        while i < count:
            tag_start = starts[i]
            while stack and ends[stack[-1]] < tag_start:
                open_ = stack.pop()
                gap(pos, inner_ends[open_] + 1, open_)
                e = ends[open_] + 1
                if e > pos:
                    pos = e
            if stack:
                gap(pos, tag_start, stack[-1])

            container = inner_starts[i] > 0 and inner_ends[i] > 0
            pos = inner_starts[i] if container else ends[i] + 1

            if excluded[i]:
                key = keys[i]
                if stack and key >= 0 and _is_element(key, customs[i]):
                    owner = stack[-1]
                    if key == INPUT or key == SELECT or key == TEXTAREA or key == BUTTON:
                        st.input[owner] += 1
                    elif key == IFRAME or key == OBJECT or key == EMBED:
                        if self.is_video(i):
                            st.video[owner] = True
                        else:
                            st.embed[owner] += 1
                node_end = ends[i]
                if pos < node_end + 1:
                    pos = node_end + 1
                while i + 1 < count and starts[i + 1] <= node_end:
                    i += 1
                i += 1
                continue

            reached[i] = True
            key = keys[i]
            if container and not (key >= 0 and FLAGS[key] & F_VOID):
                stack.append(i)
            i += 1

        while stack:
            open_ = stack.pop()
            gap(pos, inner_ends[open_] + 1, open_)
            e = ends[open_] + 1
            if e > pos:
                pos = e

        # From the last tag to the first: every element is done before its parent.
        text = st.text
        link = st.link
        inline_text = st.inline_text
        all_words = st.all_words
        p_ = st.p
        img = st.img
        li = st.li
        inp = st.input
        embed = st.embed
        tr = st.tr
        td = st.td
        th = st.th
        tables = st.tables
        data_hints = st.data_hints
        heading_text = st.heading_text
        list_text = st.list_text
        textish_text = st.textish_text
        video = st.video
        elements = st.elements
        max_cells = st.max_cells
        data_table_inside = st.data_table_inside
        block_inside = st.block_inside
        any_block = st.any_block
        attributes = self.attributes
        for i in range(count - 1, -1, -1):
            if not reached[i]:
                continue
            key = keys[i]
            text[i] += own[i]
            inline_text[i] += own[i]
            all_words[i] += words[i]
            ti = text[i]
            if key == A:
                link[i] = int(ti * 0.3) if attributes[i] & HASH_LINK else ti

            parent = parents[i]
            if parent < 0 or not reached[parent]:
                continue

            text[parent] += ti
            all_words[parent] += all_words[i]
            commas[parent] += commas[i]
            link[parent] += link[i]
            p_[parent] += p_[i] + (key == P)
            img[parent] += img[i] + (key == IMG)
            li[parent] += li[i] + (key == LI)
            inp[parent] += inp[i]
            embed[parent] += embed[i]
            tr[parent] += tr[i] + (key == TR)
            td[parent] += td[i] + (key == TD)
            th[parent] += th[i] + (key == TH)
            tables[parent] += tables[i] + (key == TABLE)
            if data_hints[i] or key in DATA_HINT_TAGS or key == CAPTION and ti > 0:
                data_hints[parent] = True
            heading_text[parent] += heading_text[i] + (ti if key in HEADINGS else 0)
            list_text[parent] += ti if key == UL or key == OL else list_text[i]
            textish_text[parent] += textish_text[i] + (ti if key >= 0 and TEXTISH_TAGS[key] else 0)
            if video[i]:
                video[parent] = True
            elements[parent] += 1
            cells = td[i] + th[i] if key == TR else max_cells[i]
            if cells > max_cells[parent]:
                max_cells[parent] = cells
            if data_table_inside[i] or key == TABLE and self.is_data_table(i, st):
                data_table_inside[parent] = True

            if key >= 0:
                block = BLOCK_TAGS[key]
                div_to_p = DIV_TO_P_TAGS[key]
            else:
                block = div_to_p = False
            if block_inside[i] or div_to_p:
                block_inside[parent] = True
            if any_block[i] or block or div_to_p:
                any_block[parent] = True
            if not block:
                inline_text[parent] += inline_text[i]
                inline_commas[parent] += inline_commas[i]
        return st

    def is_video(self, i):
        doc = self.doc
        src = doc.src
        scanner = AttrScanner(doc, i)
        while scanner.next():
            vs = scanner.value_start
            if vs >= 0 and VIDEOS.search(src[vs:vs + scanner.value_length]):
                return True
        if doc.keys[i] == OBJECT and doc.inner_starts[i] > 0 and doc.inner_ends[i] >= doc.inner_starts[i]:
            return VIDEOS.search(src[doc.inner_starts[i]:doc.inner_ends[i] + 1]) is not None
        return False

    # ----- the candidates -----

    def top_candidate(self, flags, st):
        doc = self.doc
        keys = doc.keys
        parents = doc.parents
        count = self.count
        score = [0.0] * count
        initialized = [False] * count
        merged = [False] * count
        reached = st.reached
        block_inside = st.block_inside
        text = st.text
        commas = st.commas
        inline_text = st.inline_text
        inline_commas = st.inline_commas

        for i in range(count):
            if not reached[i] or merged[i]:
                continue
            key = keys[i]
            paragraph = (key == P or key == PRE or key == TD or key == SECTION or key == H2 or key == H3 or key == H4
                         or key == H5 or key == H6 or key == DIV and not block_inside[i])

            # A div with only a <p> in it and no text of its own is that paragraph (Readability puts the p in its
            # place).
            if key == DIV and st.elements[i] == 1 and st.words[i] == 0 and _link_density(st, i) < 0.25:
                only = self.only_child(i, st)
                if only >= 0 and keys[only] == P:
                    merged[only] = True
                    paragraph = True

            if paragraph:
                if text[i] >= 25 and parents[i] >= 0:
                    self.score(parents[i], 1 + commas[i] + 1 + min(text[i] // 100, 3), flags, score, initialized)
            elif key == DIV and inline_text[i] >= 25:
                # the loose text of a div with blocks in it: Readability puts it in a <p> of its own
                self.score(i, 1 + inline_commas[i] + 1 + min(inline_text[i] // 100, 3), flags, score, initialized)

        # the points of an element are lowered by the share of the text of its links
        candidates = []
        for i in range(count):
            if not initialized[i]:
                continue
            score[i] *= 1 - _link_density(st, i)
            candidates.append(i)
        if not candidates:
            return -1, score, initialized

        candidates.sort(key=lambda c: (-score[c], c))
        top = candidates[0]
        if keys[top] == BODY or keys[top] == HTML:
            return -1, score, initialized

        # When three of the other good candidates are inside one ancestor of the best one, that ancestor is the
        # article.
        alternatives = [candidates[k] for k in range(1, min(TOP_CANDIDATES, len(candidates)))
                        if _div(score[candidates[k]], score[top]) >= 0.75]
        if len(alternatives) >= 3:
            ancestor = parents[top]
            while ancestor >= 0 and not self.is_body(ancestor):
                inside = sum(1 for a in alternatives if self.is_ancestor(ancestor, a))
                if inside >= 3:
                    top = ancestor
                    break
                ancestor = parents[ancestor]
        if not initialized[top]:
            self.initialize(top, flags, score, initialized)

        # Up the tree while the parent has more points; an ancestor with much less ends the search.
        parent_of_top = parents[top]
        last_score = score[top]
        threshold = last_score / 3
        while parent_of_top >= 0 and not self.is_body(parent_of_top):
            if not initialized[parent_of_top]:
                parent_of_top = parents[parent_of_top]
                continue
            parent_score = score[parent_of_top]
            if parent_score < threshold:
                break
            if parent_score > last_score:
                top = parent_of_top
                break
            last_score = parent_score
            parent_of_top = parents[parent_of_top]

        # An only child is its parent's content.
        parent = parents[top]
        while parent >= 0 and not self.is_body(parent) and st.elements[parent] == 1:
            top = parent
            parent = parents[top]
        if not initialized[top]:
            self.initialize(top, flags, score, initialized)
        return top, score, initialized

    def score(self, start, points, flags, score, initialized):
        keys = self.doc.keys
        parents = self.doc.parents
        ancestor = start
        level = 0
        while level < 5 and ancestor >= 0:
            # Readability skips the root element: its parent is the document
            if keys[ancestor] != HTML:
                if not initialized[ancestor]:
                    self.initialize(ancestor, flags, score, initialized)
                divider = 1 if level == 0 else 2 if level == 1 else level * 3
                score[ancestor] += points / divider
            level += 1
            ancestor = parents[ancestor]

    def initialize(self, i, flags, score, initialized):
        initialized[i] = True
        key = self.doc.keys[i]
        score[i] = (INITIAL_SCORE[key] if key >= 0 else 0) + self.class_weight(i, flags)

    def is_body(self, i):
        key = self.doc.keys[i]
        return key == BODY or key == HTML

    def is_ancestor(self, ancestor, i):
        parents = self.doc.parents
        p = parents[i]
        while p >= 0:
            if p == ancestor:
                return True
            p = parents[p]
        return False

    def only_child(self, parent, st):
        doc = self.doc
        starts = doc.starts
        parents = doc.parents
        reached = st.reached
        end = doc.ends[parent]
        i = parent + 1
        while i < self.count and starts[i] <= end:
            if parents[i] == parent and reached[i]:
                return i
            i += 1
        return -1

    def children(self, parent, st):
        """The elements of an element, in order, that are not left out."""
        doc = self.doc
        starts = doc.starts
        parents = doc.parents
        reached = st.reached
        end = doc.ends[parent] if parent >= 0 else math.inf
        result = []
        for i in range(parent + 1, self.count):
            if starts[i] > end:
                break
            if parents[i] == parent and reached[i]:
                result.append(i)
        return result

    def siblings(self, top, flags, st, score, initialized):
        """The best one and those of its siblings that are good enough."""
        parent = self.doc.parents[top]
        if parent < 0:
            return [top]

        keys = self.doc.keys
        result = []
        threshold = max(10, score[top] * 0.2)
        top_class = self.cls[top]
        for sibling in self.children(parent, st):
            if sibling == top:
                result.append(sibling)
                continue

            bonus = 0
            if top_class and top_class == self.cls[sibling]:
                bonus += score[top] * 0.2

            if initialized[sibling] and score[sibling] + bonus >= threshold:
                result.append(sibling)
            elif keys[sibling] == P:
                t = st.text[sibling]
                density = _link_density(st, sibling)
                if t > 80 and density < 0.25:
                    result.append(sibling)
                elif t < 80 and t > 0 and density == 0:
                    text = self.text(sibling)
                    if ". " in text or text.endswith("."):
                        result.append(sibling)
        return result

    def fallback(self, st):
        """No candidate: the body is the article (or the whole page, when it has no body)."""
        keys = self.doc.keys
        reached = st.reached
        for i in range(self.count):
            if keys[i] == BODY and reached[i]:
                return [i]
        return self.children(-1, st)

    # ----- cleaning the article -----

    def clean(self, flags, excluded, st):
        """The parts of the article that are left out of it: lists of links, forms, share buttons and the like."""
        doc = self.doc
        keys = doc.keys
        parents = doc.parents
        count = self.count
        clean = list(excluded)
        conditionally = bool(flags & FLAG_CLEAN_CONDITIONALLY)
        reached = st.reached
        text = st.text

        self.data_tables = data_tables = [False] * count
        for i in range(count):
            if reached[i] and keys[i] == TABLE:
                data_tables[i] = self.is_data_table(i, st)

        cls = self.cls
        ids = self.id
        for i in range(count):
            if not reached[i] or clean[i]:
                continue
            parent = parents[i]
            if parent >= 0 and clean[parent]:
                clean[i] = True
                continue

            key = keys[i]

            # headings that look like the parts of a page around the article
            if (key == H1 or key == H2) and self.class_weight(i, flags) < 0:
                clean[i] = True
                continue

            if (cls[i] is not None or ids[i] is not None) and text[i] < 500 and _share_match(self.match_string(i)):
                clean[i] = True
                continue

            # what Readability's _clean removes from the article
            if key == ASIDE or key == FOOTER:
                clean[i] = True
                continue

            # an empty paragraph
            if ((key == P or key == DIV and not st.any_block[i]) and st.all_words[i] == 0 and st.img[i] == 0
                    and st.embed[i] == 0 and not st.video[i]):
                clean[i] = True
                continue

            if conditionally and (key == FORM or key == FIELDSET or key == TABLE or key == UL or key == DIV):
                clean[i] = self.should_clean(i, key, flags, st)
        return clean

    def should_clean(self, i, key, flags, st):
        """Readability's _cleanConditionally: whether an element of the article is more likely not a part of it."""
        doc = self.doc
        t = st.text[i]
        is_list = key == UL or key == OL or t > 0 and st.list_text[i] / t > 0.9

        if key == TABLE and self.data_tables[i]:
            return False
        if self.ancestors[i] & IN_TABLE and self.in_data_table(i):
            return False
        if self.ancestors[i] & IN_CODE:
            return False
        if st.data_table_inside[i]:
            return False

        weight = self.class_weight(i, flags)
        if weight < 0:
            return True
        if st.commas[i] >= 10:
            return False
        if st.video[i]:
            return False

        if t < 40 and doc.ends[i] - doc.starts[i] <= SHORT_ELEMENT_CHARS:
            text = self.text(i)
            if AD_WORDS.search(text) or LOADING_WORDS.search(text):
                return True

        p = st.p[i]
        img = st.img[i]
        li = st.li[i] - 100
        inp = st.input[i]
        embed = st.embed[i]
        link_density = _link_density(st, i)
        heading_density = 0 if t == 0 else st.heading_text[i] / t
        text_density = 0 if t == 0 else st.textish_text[i] / t
        in_figure = bool(self.ancestors[i] & IN_FIGURE)

        remove = ((not in_figure and img > 1 and p / img < 0.5)
                  or (not is_list and li > p)
                  or (inp > p // 3)
                  or (not is_list and not in_figure and heading_density < 0.9 and t < 25 and (img == 0 or img > 2)
                      and link_density > 0)
                  or (not is_list and weight < 25 and link_density > 0.2)
                  or (weight >= 25 and link_density > 0.5)
                  or (embed == 1 and t < 75 or embed > 1)
                  or (img == 0 and text_density == 0))

        # a list of images stays: every item holds one image
        if remove and is_list and st.li[i] == img and img > 0:
            return False
        return remove

    def is_data_table(self, i, st):
        """Readability's _markDataTables: a table of data, not of the layout of the page."""
        if self.attributes[i] & PRESENTATION or self.table_hints[i] & NOT_DATA_TABLE:
            return False
        if self.table_hints[i] & HAS_SUMMARY or st.data_hints[i]:
            return True
        if st.tables[i] > 0:
            return False  # a table with tables in it is the layout of a page
        rows = st.tr[i]
        columns = st.max_cells[i]
        if rows == 1 or columns == 1:
            return False
        if rows >= 10 or columns > 4:
            return True
        return rows * columns > 10

    def in_data_table(self, i):
        parents = self.doc.parents
        data_tables = self.data_tables
        p = parents[i]
        while p >= 0:
            if data_tables[p]:
                return True
            p = parents[p]
        return False

    def language(self):
        keys = self.doc.keys
        for i in range(self.count):
            if keys[i] == HTML:
                return _trim(attr_value(self.doc, i, "lang"))
        return None

    # ----- the metadata: JSON-LD first, then the meta tags -----

    def read_metadata(self):
        doc = self.doc
        src = doc.src
        keys = doc.keys
        json_ld = self.read_json_ld()
        values = {}

        meta_property = _word_pattern("meta_property")
        for i in range(self.count):
            if keys[i] != META:
                continue
            name = prop = content = None
            scanner = AttrScanner(doc, i)
            while scanner.next():
                vs = scanner.value_start
                if vs < 0:
                    continue
                ns = scanner.name_start
                attribute = ascii_lower(src[ns:ns + scanner.name_length])
                value = src[vs:vs + scanner.value_length]
                if attribute == "name":
                    if name is None:
                        name = _decode_attr(value)
                elif attribute == "property":
                    if prop is None:
                        prop = _decode_attr(value)
                elif attribute == "content":
                    if content is None:
                        content = _decode_attr(value)
            if content is None or not _trim(content):
                continue
            content = _trim(content)

            matched = False
            if prop is not None:
                for m in meta_property.finditer(prop):
                    key = _lower_invariant(SPACE_RUNS.sub("", m.group()))
                    values[key] = content  # the last one counts, as in Readability
                    matched = True
            if not matched and name is not None and META_NAME.search(name):
                key = _lower_invariant(SPACE_RUNS.sub("", name)).replace(".", ":")
                values[key] = content

        def get(*names):
            for k in names:
                v = values.get(k)
                if v is not None and _trim(v):
                    return v
            return None

        def first(a, b):
            return a if a is not None else b

        md = {
            "title": first(json_ld.get("title"), get("dc:title", "dcterm:title", "og:title", "weibo:article:title",
                                                     "weibo:webpage:title", "title", "twitter:title",
                                                     "parsely-title")),
            "byline": first(json_ld.get("byline"), get("dc:creator", "dcterm:creator", "author", "parsely-author")),
            "excerpt": first(json_ld.get("excerpt"), get("dc:description", "dcterm:description", "og:description",
                                                         "weibo:article:description", "weibo:webpage:description",
                                                         "description", "twitter:description")),
            "site_name": first(json_ld.get("site_name"), get("og:site_name")),
            "published_time": first(json_ld.get("published_time"), get("article:published_time", "parsely-pub-date",
                                                                       "dc:date", "dcterm:date")),
            "image": first(json_ld.get("image"), get("og:image", "twitter:image", "twitter:image:src", "og:image:url",
                                                     "og:image:secure_url")),
        }

        # article:author is often the address of the author's page, which is no name
        if md["byline"] is None:
            author = get("article:author")
            if author is not None and "://" not in author:
                md["byline"] = author

        for k in ("title", "byline", "excerpt", "site_name", "published_time"):
            md[k] = _tidy(md[k])
        md["image"] = None if md["image"] is None else _web_address(self.resolve(_trim(md["image"])))
        return md

    def resolve(self, url):
        """A URL from the metadata made absolute against the page, when the page has an address."""
        base = self.doc.base()
        if base is None or _absolute_not_file(url):
            return url
        return _jsonld.resolve(url, base)

    def read_json_ld(self):
        """The metadata of the first item of an article type in the JSON-LD of the page. The blocks are read by the
        JSON-LD reader (arrays and "@graph" opened, broken blocks put right where it can be done); the fields are
        taken as Readability takes them. {"@id"} references are not followed on purpose: on real pages the publisher
        they lead to is the company rather than the site, and the "primaryimage" may be any picture of the text,
        while og:site_name and og:image, which come next, are what the site meant."""
        if not any(k == SCRIPT for k in self.doc.keys):
            return {}
        for item in _jsonld.read_document(self.doc).items:
            for t in item.types:
                if _is_article_type(t):
                    return self.read_article(item.value)
        return {}

    def read_article(self, article):
        md = {}
        # strings as written: entities are decoded once, by _tidy, as for the meta tags
        name = _string(article, "name")
        headline = _string(article, "headline")
        if name is not None and headline is not None and name != headline:
            # both: the name, unless only the headline is like the title of the page
            page_title = self.article_title()
            md["title"] = (headline if page_title is not None and text_similarity(headline, page_title) > 0.75
                           and text_similarity(name, page_title) <= 0.75 else name)
        else:
            md["title"] = headline if headline is not None else name

        if "author" in article:
            md["byline"] = _names(article["author"])

        md["excerpt"] = _string(article, "description")
        publisher = article.get("publisher")
        if isinstance(publisher, dict):
            md["site_name"] = _string(publisher, "name")
        md["published_time"] = _string(article, "datePublished")
        if "image" in article:
            md["image"] = _image_url(article["image"])
        return md

    # ----- the title -----

    def page_title(self):
        keys = self.doc.keys
        for i in range(self.count):
            if keys[i] == TITLE:
                text = self.text(i)
                return _trim(text) if text and _trim(text) else None
        return None

    def article_title(self):
        """Readability's _getArticleTitle: the <title> without the name of the site ("Title | Site", "Site: Title"),
        or the only <h1> when the title is too short or too long."""
        original = self.page_title()
        if original is None:
            return self.heading()

        title = original
        hierarchical = False

        if SEPARATOR.search(title):
            hierarchical = HIERARCHICAL.search(title) is not None
            # before the last separator; if that is too short, after the first one
            title = BEFORE_LAST_SEPARATOR.sub(r"\1", original)
            if _word_count(title) < 3:
                title = AFTER_FIRST_SEPARATOR.sub(r"\1", original)
        elif ": " in title:
            heading = False
            keys = self.doc.keys
            want = _trim(title)
            for i in range(self.count):
                if keys[i] == H1 or keys[i] == H2:
                    if _trim(self.text(i)) == want:
                        heading = True
                        break
            if not heading:
                title = original[original.rfind(":") + 1:]
                if _word_count(title) < 3:
                    title = original[original.find(":") + 1:]
                elif _word_count(original[:original.find(":")]) > 5:
                    title = original
        elif utf16_length(title) > 150 or utf16_length(title) < 15:
            h1 = self.heading()
            if h1 is not None:
                title = h1

        title = SPACE_RUNS.sub(" ", _trim(title))
        words = _word_count(title)
        if words <= 4 and (not hierarchical or words != _word_count(SEPARATOR_CHARS.sub("", original)) - 1):
            title = original
        return title

    def heading(self):
        """The text of the only <h1> of the page; None when it has none or more than one."""
        keys = self.doc.keys
        found = None
        for i in range(self.count):
            if keys[i] != H1:
                continue
            if found is not None:
                return None
            found = self.text(i) or ""
        return _trim(found) if found and _trim(found) else None


def _link_density(st, i):
    t = st.text[i]
    return 0 if t == 0 else st.link[i] / t


def _null_if_empty(value):
    if value is None:
        return None
    value = _trim(value)
    return value or None


def _word_count(text):
    return sum(1 for w in SPACE_RUNS.split(_trim(text)) if w)


def text_similarity(a, b):
    """How much of b is in a, by words: 1 when every word of b is in a."""
    words = _word_pattern("words")
    tokens_a = {t for t in words.split(_lower_invariant(a)) if t}
    tokens_b = [t for t in words.split(_lower_invariant(b)) if t]
    if not tokens_a or not tokens_b:
        return 0
    unique = [t for t in tokens_b if t not in tokens_a]
    # the tokens are of word chars, which are all of one UTF-16 unit
    distance = len(" ".join(unique)) / len(" ".join(tokens_b))
    return 1 - distance


def _tidy(value):
    if value is None:
        return None
    # the values may hold entities written twice ("&amp;amp;") and line breaks
    value = _trim(SPACE_RUNS.sub(" ", dec.decode(value, False)))
    return value or None


_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):")


def _absolute_not_file(url):
    """Whether System.Uri reads url as an absolute address that is not a file: it has a scheme of more than one letter
    (one letter is a drive), other than file."""
    m = _SCHEME.match(url)
    return m is not None and len(m.group(1)) > 1 and ascii_lower(m.group(1)) != "file"


def _web_address(url):
    """The address when it is an http or https one (made absolute, or relative on a page without an address); None
    otherwise."""
    if not url:
        return None
    m = _SCHEME.match(url)
    if m is not None:
        scheme = ascii_lower(m.group(1))
        if scheme != "http" and scheme != "https":
            return None  # another scheme, a file or a drive letter, or an address that cannot be read
        rest = url[m.end():]
        if rest[:2].replace("\\", "/") == "//":
            cut = len(rest)
            for c in "/?#\\":
                k = rest.find(c, 2)
                if 0 <= k < cut:
                    cut = k
            if not _jsonld._valid_authority(rest[2:cut]):
                return None
        return url
    # relative: it has no scheme of its own, unless a ':' comes before any '/', '?' or '#'
    colon = url.find(":")
    if colon < 0:
        return url
    stop = min((k for k in (url.find("/"), url.find("?"), url.find("#")) if k >= 0), default=-1)
    return None if stop < 0 or colon < stop else url


ARTICLE_TYPES = frozenset((
    "Article", "AdvertiserContentArticle", "NewsArticle", "AnalysisNewsArticle", "AskPublicNewsArticle",
    "BackgroundNewsArticle", "OpinionNewsArticle", "ReportageNewsArticle", "ReviewNewsArticle", "Report",
    "SatiricalArticle", "ScholarlyArticle", "MedicalScholarlyArticle", "SocialMediaPosting", "BlogPosting",
    "LiveBlogPosting", "DiscussionForumPosting", "TechArticle", "APIReference", "Recipe", "HowTo",
))


def _is_article_type(t):
    if not t:
        return False
    slash = t.rfind("/")
    if slash >= 0:
        t = t[slash + 1:]  # "http://example.org/vocab/NewsArticle"
    return t in ARTICLE_TYPES


def _string(obj, name):
    value = obj.get(name)
    if isinstance(value, str) and _trim(value):
        return _trim(value)
    return None


def _names(author):
    """"name" of an object, the names of a list of them joined with ", ", or a plain string."""
    if isinstance(author, str):
        return author
    if isinstance(author, dict):
        return _string(author, "name")
    if isinstance(author, list):
        names = [_trim(one) for one in map(_names, author) if one]
        return ", ".join(names) if names else None
    return None


def _image_url(image):
    if isinstance(image, str):
        return image
    if isinstance(image, dict):
        url = _string(image, "url")
        return url if url is not None else _string(image, "contentUrl")
    if isinstance(image, list):
        for item in image:
            url = _image_url(item)
            if url:
                return url
    return None


# ----- the entry points -----

def _has_attribute(doc, i, name):
    src = doc.src
    scanner = AttrScanner(doc, i)
    while scanner.next():
        ns = scanner.name_start
        if scanner.name_length == len(name) and ascii_lower(src[ns:ns + scanner.name_length]) == name:
            return True
    return False


def extract(doc):
    if not doc.keys:
        return None
    return Extractor(doc).run()


def is_probably_readable(doc, min_content_length, min_score):
    """Readability's isProbablyReaderable: enough shown paragraphs of text outside the parts that look like
    sidebars."""
    keys = doc.keys
    parents = doc.parents
    starts = doc.starts
    ends = doc.ends
    src = doc.src
    count = len(keys)
    with_br = set()
    for i in range(count):
        if keys[i] == BR:
            parent = parents[i]
            if parent >= 0 and keys[parent] == DIV:
                with_br.add(parent)

    score = 0.0
    # The text of each candidate is read from its own markup: paragraphs nested in each other would read the same
    # text again and again. Past this many chars read the page counts as not readable.
    budget = 4 * len(src) + 65536
    for i in range(count):
        key = keys[i]
        if not (key == P or key == PRE or key == ARTICLE or i in with_br):
            continue

        if _has_attribute(doc, i, "hidden"):
            continue
        cls = attr_value(doc, i, "class")
        if ascii_lower(_trim(attr_value(doc, i, "aria-hidden"))) == "true" and "fallback-image" not in cls:
            continue
        if HIDDEN_STYLE.search(attr_value(doc, i, "style")):
            continue

        match = cls + " " + attr_value(doc, i, "id")
        if UNLIKELY.search(match) and not MAYBE_CANDIDATE.search(match):
            continue

        if key == P:
            a = parents[i]
            in_item = False
            while a >= 0:
                if keys[a] == LI:
                    in_item = True
                    break
                a = parents[a]
            if in_item:
                continue

        # textContent.trim(): the whitespace inside counts
        budget -= ends[i] - starts[i]
        if budget < 0:
            return False
        length = raw_text_length(doc, i)
        if length < min_content_length:
            continue

        score += math.sqrt(length - min_content_length)
        if score > min_score:
            return True
    return False


class ReadableArticle:
    """The main content of a page, as article() found it: the text of the article without the menus, sidebars,
    comments, ads and footers around it, and what the page says about it (title, author, date, site, image)."""

    __slots__ = ("_content", "_url", "_title", "_byline", "_excerpt", "_site_name", "_published_time", "_image",
                 "_language", "_text", "_markdown")

    def __init__(self, content, url, *, title=None, byline=None, excerpt=None, site_name=None, published_time=None,
                 image=None, language=None):
        self._content = content
        self._url = url
        self._title = title
        self._byline = byline
        self._excerpt = excerpt
        self._site_name = site_name
        self._published_time = published_time
        self._image = image
        self._language = language
        self._text = None
        self._markdown = None

    @property
    def title(self):
        """The title: from the page's metadata (JSON-LD, Open Graph, Twitter, Dublin Core), otherwise its <title>
        without the site name, or its only <h1>. None when the page has none."""
        return self._title

    @property
    def byline(self):
        """The author: from the metadata, otherwise from a byline in the page ("By John Smith"). None when not
        found."""
        return self._byline

    @property
    def excerpt(self):
        """A short description: from the metadata, otherwise the first paragraph of the article."""
        return self._excerpt

    @property
    def site_name(self):
        """The name of the site (og:site_name, the publisher in JSON-LD). None when not found."""
        return self._site_name

    @property
    def published_time(self):
        """The publication time as the page gives it (datePublished, article:published_time), usually ISO 8601
        (datetime.fromisoformat reads most). None when not found."""
        return self._published_time

    @property
    def image(self):
        """The main image (og:image, twitter:image, the image in JSON-LD), absolute when the page has a URL. None when
        not found."""
        return self._image

    @property
    def language(self):
        """The language of the page (<html lang>). None when not given."""
        return self._language

    @property
    def content(self):
        """The article as clean HTML: paragraphs, headings, lists, tables, links, images, quotes and code, without
        scripts, styles, classes, ids, forms and the parts that are not the article. Links and images are absolute
        when the page has a URL. It is safe to show: it is written by the sanitizer (sanitize())."""
        return self._content

    @property
    def text_content(self):
        """The text of the article, with its paragraphs and lines."""
        t = self._text
        if t is None:
            t = self._text = _text.clear_tags_line_breaks(self._content) or ""
        return t

    @property
    def markdown(self):
        """The article as Markdown: headings, lists, links, images, tables, code blocks and quotes."""
        m = self._markdown
        if m is None:
            from ._api import Document
            m = self._markdown = _markdown.convert_document(Document(self._content, self._url), True, True)
        return m

    @property
    def length(self):
        """The length of text_content (in chars, as len(); .NET counts UTF-16 code units, which differs only for
        chars above U+FFFF)."""
        return len(self.text_content)

    def __repr__(self):
        return f"<ReadableArticle {self._title!r} ({self.length} chars)>"
