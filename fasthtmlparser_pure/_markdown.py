"""HTML -> Markdown (CommonMark with the GitHub tables, strikethrough and task lists) in one pass over the tag list.

Port of Core/Markdown/MarkdownConverter*.cs from z3l.FastHtmlParser; the output is the same char for char.

The tags are read as the parser recorded them, in document order; the text is what the source has between them.
Elements that end with something (a block, a list item, "**") are kept on a stack of frames, by their position in the
source; all others (span, font, custom tags) need nothing: their end tags are skipped as markup in the text. What is
written before a piece of content (a line break, a blank line, the indent of a list, its marker, "**") is only noted
and written when the content comes, so empty elements give nothing and no line ends with a space. The time and the
size of the result grow linearly with the page on any markup.

The result is kept as a list of pieces; positions in it (_len and the ones noted from it) count chars of the result.
Where .NET counts UTF-16 code units and that matters (a char outside the BMP is two surrogates there), the helpers
below say so.
"""

import re
import unicodedata
from bisect import bisect_right

from . import _decode as dec
from ._attrs import AttrScanner, open_tag_end
from ._chars import SPACE, SPACE_SET, ascii_lower, utf16_length
from ._links import correct_link
from ._parser import KEYS, NAMES, is_markup_start, is_raw_text
from ._text import skip_markup

# ----- what a tag is in Markdown (MarkdownKinds.cs) -----

INLINE = 0  # span, font, label, custom tags, ...: only its content counts
SKIP = 1  # script, style, head, svg, select, ...: nothing of it is text of the page
BLOCK = 2  # div, p, section, ...: a paragraph of its own
HEADING = 3  # h1-h6
# inline pairs, in this order (see the wrappers)
STRONG = 4
EM = 5
DEL = 6
SUB = 7
SUP = 8
QUOTE = 9
LINK = 10
IMAGE = 11
CODE = 12  # code, kbd, samp, tt
PRE = 13  # pre, listing, xmp, plaintext
BR = 14
HR = 15
LIST = 16  # ul, menu, dir
ORDERED_LIST = 17
LIST_ITEM = 18
BLOCKQUOTE = 19
TERM = 20  # dt
DEFINITION = 21  # dd
TABLE = 22
TABLE_ROW = 23
TABLE_CELL = 24  # td, th
TABLE_PART = 25  # thead, tbody, tfoot
CAPTION = 26
INPUT = 27


def _kinds():
    kinds = [INLINE] * len(NAMES)

    def put(kind, names):
        for name in names.split():
            kinds[KEYS[name]] = kind

    put(SKIP, "head title script style noscript template noframes noembed !-- !doctype ?xml meta link base basefont "
              "bgsound param source track col colgroup datalist wbr area map frame frameset nextid spacer "
              "svg canvas iframe embed object applet audio video select option optgroup textarea keygen isindex "
              "progress meter")
    put(BLOCK, "html body p div section article aside nav header footer main address figure figcaption form fieldset "
               "legend details summary dialog dl hgroup search center marquee multicol")
    put(HEADING, "h1 h2 h3 h4 h5 h6")
    put(STRONG, "strong b")
    put(EM, "em i cite dfn var")
    put(DEL, "del s strike")
    put(SUB, "sub")
    put(SUP, "sup")
    put(QUOTE, "q")
    put(LINK, "a")
    put(IMAGE, "img")
    put(CODE, "code kbd samp tt")
    put(PRE, "pre listing xmp plaintext")
    put(BR, "br")
    put(HR, "hr")
    put(LIST, "ul menu dir")
    put(ORDERED_LIST, "ol")
    put(LIST_ITEM, "li")
    put(BLOCKQUOTE, "blockquote")
    put(TERM, "dt")
    put(DEFINITION, "dd")
    put(TABLE, "table")
    put(TABLE_ROW, "tr")
    put(TABLE_CELL, "td th")
    put(TABLE_PART, "thead tbody tfoot")
    put(CAPTION, "caption")
    put(INPUT, "input")
    return kinds


KIND = _kinds()
H1 = KEYS["h1"]
TH = KEYS["th"]
THEAD = KEYS["thead"]
CODE_KEY = KEYS["code"]

# ----- constants -----

# What separates the next content from what is written, in rising order.
NONE = 0
HARD = 1  # <br>: a line break inside a paragraph
LINE = 2  # the next line: a list item, a table row
BLANK = 3  # a blank line: the next block

INT_MAX = 2 ** 31 - 1
MAX_LIST_NUMBER = 999_999_999  # CommonMark: at most nine digits

# Deeper lists and quotes are not indented any more: every line of a page starts with at most this much.
MAX_PREFIX_DEPTH = 32
MAX_PREFIX_WIDTH = 64

MARKER_BULLET = 1
MARKER_DEFINITION = 2
MARKER_NUMBER = 3  # + the number

# What makes "**" before or after it count as emphasis where the text alone would not; nothing of it is shown.
EMPTY_COMMENT = "<!---->"

PAIR_MARKERS = {STRONG: "**", EM: "*", DEL: "~~"}
FIRST_CHAR = {STRONG: "*", EM: "*", DEL: "~", QUOTE: '"', LINK: "["}

# The chars that may need a backslash wherever they stand. '#', '-', '+', '>', '=' and digits only start something
# at the start of a block: see _block_start.
SPECIAL = frozenset("\\`*_[]<&|~")
ASCII_PUNCTUATION = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")  # char.IsPunctuation or char.IsSymbol in ASCII
_NON_ASCII_SPACE = "".join(c for c in SPACE if c > "\x7f")
# a run of whitespace: every char up to ' ' counts (control chars too), and the Unicode spaces
WHITESPACE_RUN = re.compile("[\x00-\x20" + _NON_ASCII_SPACE + "]+")
# a run of chars written as they are, whatever comes before them: no whitespace, nothing special, and none of the
# chars that end a "[text]" (see _write_text)
PLAIN_RUN = re.compile("[^\x00-\x20" + _NON_ASCII_SPACE + re.escape("\\`*_[]<&|~(:") + "]+")
BACKTICKS = re.compile("`+")
PLAIN_PATH_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~/?=&#+,;")
LANGUAGE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+-#._")
ASCII_LETTERS_DIGITS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
ASCII_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
RULE_CHARS = frozenset("-=_*|: \t")
SPACE_SPLIT = re.compile("[" + re.escape(SPACE) + "]+")
COLLECT_SPACE_RUN = WHITESPACE_RUN
# CollectText: runs of chars taken as they are
COLLECT_PLAIN = re.compile("[^<&\x00-\x20" + _NON_ASCII_SPACE + "]+")
COLLECT_PRESERVE = re.compile("[^<&\r]+")
COLLECT_PRESERVE_RAW = re.compile("[^\r]+")
REF_OR_MARKUP = re.compile("[<&]")


def _url_table(paired):
    table = {c: None for c in range(0x20)}  # tabs and line breaks are not part of an address
    table.update({0x20: "%20", 0x3C: "%3C", 0x3E: "%3E", 0x5C: "%5C"})
    if not paired:
        table.update({0x28: "%28", 0x29: "%29"})
    return table


URL_PAIRED = _url_table(True)
URL_UNPAIRED = _url_table(False)
TITLE_TABLE = {c: " " for c in range(0x20)}  # one line
TITLE_TABLE.update({0x22: '\\"', 0x5C: "\\\\"})

# ----- chars as .NET sees them: a char outside the BMP is two surrogates there -----

_PUNCT_CATEGORIES = frozenset(("Pc", "Pd", "Ps", "Pe", "Pi", "Pf", "Po", "Sm", "Sc", "Sk", "So"))
_LETTER_DIGIT_CATEGORIES = frozenset(("Lu", "Ll", "Lt", "Lm", "Lo", "Nd"))
_category = unicodedata.category


def is_space(c):
    """char.IsWhiteSpace, and every char up to ' '."""
    return c <= " " or c in SPACE_SET


def is_punct_or_symbol(c):
    """char.IsPunctuation(c) || char.IsSymbol(c): a surrogate is neither."""
    if c < "\x80":
        return c in ASCII_PUNCTUATION
    return c <= "￿" and _category(c) in _PUNCT_CATEGORIES


def is_punctuation(c):
    """A punctuation char for the rules of emphasis: Unicode punctuation and symbols, and surrogates (an emoji is
    one). A char outside the BMP is a surrogate in .NET."""
    if c < "\x80":
        return c in ASCII_PUNCTUATION
    return c > "￿" or _category(c) in _PUNCT_CATEGORIES or "\ud800" <= c <= "\udfff"


def is_letter_or_digit(c):
    """char.IsLetterOrDigit: a surrogate is neither."""
    if c < "\x80":
        return c in ASCII_LETTERS_DIGITS
    return c <= "￿" and _category(c) in _LETTER_DIGIT_CATEGORIES


def _upper_simple(s):
    """Upper case char by char, as OrdinalIgnoreCase compares (a char whose upper case is more than one stays)."""
    if s.isascii():
        return s.upper()
    out = []
    for ch in s:
        u = ch.upper()
        out.append(u if len(u) == 1 else ch)
    return "".join(out)


def equals_ignore_case(s, name):
    """s equals the ASCII lower-case name, OrdinalIgnoreCase."""
    if len(s) != len(name):
        return False
    if s.isascii():
        return s.lower() == name
    return _upper_simple(s) == name.upper()


def _trim(s):
    """String.Trim(): char.IsWhiteSpace from both ends."""
    return s.strip(SPACE)


def _decoded(raw):
    return dec.decode(raw, True) if "&" in raw or "\r" in raw else raw


def _digits(number):
    return len(str(number))


def _longest_run(text, c="`"):
    if c not in text:
        return 0
    return max(len(m) for m in BACKTICKS.findall(text))


def _count_parentheses(url, open_):
    """How many "(" are open after url; -1 when a ")" has none."""
    if "(" not in url and ")" not in url:
        return open_
    for c in url:
        if c == "(":
            open_ += 1
        elif c == ")":
            open_ -= 1
            if open_ < 0:
                return -1
    return open_


def _is_plain_path(link):
    """A link that is made absolute by putting it after the address of the site or of the folder of the page: a path of
    plain chars with nothing to resolve in it (no "." or ".." names, no "//", no percent-escapes), that starts with "/"
    or with a name."""
    first = link[0]
    if first == "/":
        if len(link) > 1 and link[1] == "/":
            return False
    elif first not in ASCII_LETTERS_DIGITS:
        return False
    if not PLAIN_PATH_CHARS.issuperset(link):
        return False
    # a name that is or ends with a dot, an empty name, an empty query or fragment
    return ("/." not in link and "./" not in link and "//" not in link and link[-1] not in ".?#"
            and ".?" not in link and ".#" not in link)


def _is_usable_url(url):
    """An address worth writing: not a script and not a file packed into the page."""
    if not url:
        return False
    # every scheme left out has a ':' among its first chars
    colon = url.find(":", 0, 12)
    if colon < 0:
        return True
    scheme = url[:colon]
    return not (equals_ignore_case(scheme, "javascript") or equals_ignore_case(scheme, "vbscript")
                or equals_ignore_case(scheme, "data"))


def _language_of(classes):
    for name in SPACE_SPLIT.split(classes):
        if not name:
            continue
        head = ascii_lower(name[:9])
        prefix = 9 if head == "language-" else 5 if head[:5] == "lang-" else 0
        if prefix == 0 or len(name) == prefix or len(name) > prefix + 32:
            continue
        name = name[prefix:]
        if not LANGUAGE_CHARS.issuperset(name):
            continue
        return name
    return ""


def _is_line_break_tag(text, i):
    """Whether the tag at i is a <br>."""
    return (i + 3 < len(text) and text[i + 1] in "bB" and text[i + 2] in "rR"
            and (text[i + 3] in ">/" or text[i + 3] in SPACE_SET))


def _is_rule_line(text, i):
    """Whether the text from i on has only what a rule ("---"), a heading underline ("===") or the second line of a
    table ("--- | ---") is made of."""
    for k in range(i, len(text)):
        if text[k] not in RULE_CHARS:
            return False
    return True


def _is_task_box(text, i):
    """Whether the '[' at i starts "[ ]" or "[x]"."""
    n = len(text)
    end = i + 1
    if end < n and text[end] in "xX":
        end += 1
    else:
        while end < n and is_space(text[end]):  # written as one space
            end += 1
        if end == i + 1:
            return False
    return end < n and text[end] == "]"


def _is_reference(text, i):
    """Whether the '&' at i starts what looks like a character reference: "&copy;", "&#169;"."""
    n = len(text)
    start = i + 1
    if start < n and text[start] == "#":
        start += 1
    end = start
    while end < n and end - start < 32 and text[end] in ASCII_LETTERS_DIGITS:
        end += 1
    return start < end < n and text[end] == ";"


def _parse_span(value, maximum):
    value = value.lstrip(SPACE)
    span = 0
    for c in value:
        if not ("0" <= c <= "9"):
            break
        span = span * 10 + ord(c) - 48
        if span > maximum:
            return maximum
    return 1 if span == 0 else span


class _Prefix:
    """What every line of a list item or of a quote starts with."""

    __slots__ = ("width", "marker", "other")

    def __init__(self, width, marker, other):
        self.width = width  # of a list item: its indent; 0: a quote, "> "
        self.marker = marker  # the marker that takes the place of the indent on the first line; 0 when it is written
        self.other = other  # "*" and "1)" in place of "-" and "1.": the list comes right after another of its kind


class _Table:
    __slots__ = ("end", "columns", "rows", "column", "row_end", "row_open", "header_row", "spans")

    def __init__(self, end=0, columns=0, header_row=False, spans=False):
        self.end = end  # the last char of the table
        self.columns = columns  # of its widest row
        self.rows = 0  # rows written
        self.column = 0  # in the open row: where the next cell goes
        self.row_end = 0  # the last char of the open row
        self.row_open = False
        self.header_row = header_row  # the first row is the heading row
        self.spans = spans  # a cell has a colspan or a rowspan


class _Scan:
    __slots__ = ("rows", "columns", "cells", "column", "row_end", "row_cells", "row_open", "row_in_head",
                 "row_all_headings", "header_row", "blocks", "spans")

    def __init__(self):
        self.rows = self.columns = self.cells = 0
        self.column = self.row_end = self.row_cells = 0
        self.row_open = self.row_in_head = self.row_all_headings = False
        self.header_row = self.blocks = self.spans = False


def convert_document(doc, links=True, images=True):
    """The whole document as Markdown."""
    return _convert(doc, 0, -1, 0, INT_MAX, links, images)


def convert_tag(doc, i, links=True, images=True):
    """A tag as Markdown: the tag itself with its content."""
    return _convert(doc, i, i, doc.starts[i], doc.ends[i], links, images)


def _convert(doc, first, root, start, end, links, images):
    """The Markdown of src[start..end]; first is the first tag that starts in it, root the tag that was asked for,
    or -1."""
    src = doc.src
    if end >= len(src):
        end = len(src) - 1
    if start > end:
        return ""
    # .NET counts the length of the page in UTF-16 code units
    length = end - start + 1 if src.isascii() else utf16_length(src[start:end + 1])
    c = _Converter(doc, links, images, length)
    c.run(first, root, start, end)
    return "".join(c.out)


class _Converter:
    def __init__(self, doc, links, images, length):
        self.doc = doc
        self.src = doc.src
        self.keys = doc.keys
        self.starts = doc.starts
        self.ends = doc.ends
        self.inner_starts = doc.inner_starts
        self.inner_ends = doc.inner_ends
        self.links = bool(links)
        self.images = bool(images)
        self.page_url = None
        self.page_uri = None
        self.page_read = False
        self.page_site = None  # "https://example.com": what a link that starts with "/" is put after
        self.page_folder = None  # "https://example.com/dir/": the same for a link that starts with a name

        # the result
        self.out = []
        self.len = 0

        # the open elements: [end, inner end, kind, a, b, c]
        self.frames = []
        self.list_frame = -1  # the innermost open list, or -1
        self.last_list_end = -1  # the length of the result when the last list ended
        self.last_list_depth = 0  # the prefixes around that list
        self.last_list_ordered = False
        self.last_list_other = False  # it had the other marker

        # what is written before the next content
        self.brk = NONE
        self.break_depth = INT_MAX  # how many of the prefixes the blank line keeps
        self.pending_space = False  # whitespace seen: one space before the next text
        self.line_empty = True  # nothing is written on the line (in the table cell) yet: no space goes there
        self.block_start = True  # the next char is where Markdown looks for "#", "-", "1." and the like
        self.heading_pending = 0  # the level of a heading whose "## " is not written yet
        self.heading_start = 0  # where the text of the heading starts in the result
        self.in_heading = False

        # the prefixes of the lines: lists and quotes
        self.prefixes = []
        self.prefix_width = 0  # the chars they put before every line
        self.marker_pending = 0  # markers not written yet
        self.cell_prefix_base = 0  # the prefixes from here on are of lists inside the open table cell

        # the open inline pairs, outermost first: [kind, opened]
        self.wraps = []
        self.wraps_opened = 0
        self.wraps_to_open = 0
        self.active = 0  # a bit per kind: <b><b>x</b></b> is one pair
        self.last_close = INLINE  # the "**", "*" or "~~" written last, to join it with the same one right after
        self.last_close_position = 0
        self.link_depth = 0  # inside the text of a link or of an image: brackets are escaped
        self.bracket = -2  # where the last plain ']' is in the result
        self.close_risk = 0  # 1: the "**", "*" or "~~" written last comes after a punctuation char
        self.close_position = 0  # where that marker ends in the result
        self.close_marker = "\0"  # its char
        self.link_url = ""  # of the open link
        self.link_prefix = None  # what its address is put after, see _resolve_url
        self.title_start = 0  # its title in the source
        self.title_length = 0

        # one table at a time: a table with a table inside is not written as a table
        self.table = _Table()
        self.in_table = False
        self.gap = False  # in a table, outside its cells: nothing there is text of the table
        self.cell_depth = 0  # 1 inside a cell
        self.covered = []  # per column, the rows below the current one that a cell with a rowspan covers
        self.covered_count = 0

        # The cells that may still be written without content, to make the rows of a table even.
        self.pad_budget = 4 * length + 4096

    # ----- the result -----

    def w(self, s):
        self.out.append(s)
        self.len += len(s)

    def last(self):
        return self.out[-1][-1]

    def replace_last(self, s):
        """Replaces the last char of the result with s."""
        p = self.out[-1]
        if len(p) == 1:
            self.out[-1] = s
        else:
            self.out[-1] = p[:-1]
            self.out.append(s)
        self.len += len(s) - 1

    def truncate(self, length):
        out = self.out
        while self.len > length:
            p = out.pop()
            self.len -= len(p)
            if self.len < length:
                out.append(p[:length - self.len])
                self.len = length

    def tail(self, count):
        """The last count chars of the result."""
        parts = []
        n = 0
        k = len(self.out) - 1
        while n < count and k >= 0:
            parts.append(self.out[k])
            n += len(self.out[k])
            k -= 1
        s = "".join(reversed(parts))
        return s[len(s) - count:] if count > 0 else ""

    # ----- the open elements -----

    def push(self, i, kind, a=0, b=0, c=0):
        self.frames.append([self.ends[i], self.inner_ends[i], kind, a, b, c])

    def run(self, first, root, start, end):
        keys = self.keys
        starts = self.starts
        ends = self.ends
        inner_starts = self.inner_starts
        inner_ends = self.inner_ends
        frames = self.frames
        count = len(keys)
        pos = start  # the source is written up to here

        i = first
        while i < count:
            tag_start = starts[i]
            if tag_start > end:
                break

            while frames and frames[-1][0] < tag_start:
                pos = self.close_frame(pos)
            if tag_start > pos and not self.gap:
                self.text(pos, tag_start)

            # a tag without an end (<br>, <img>, a comment) has no content
            container = inner_starts[i] > 0 and inner_ends[i] > 0
            pos = inner_starts[i] if container else ends[i] + 1

            key = keys[i]
            if key < 0:  # a custom tag: only its content counts
                i += 1
                continue
            kind = KIND[key]
            if kind == INLINE:
                i += 1
                continue

            if self.in_table and self.table.row_open and self.cell_depth == 0 and tag_start > self.table.row_end:
                self.end_row()

            if self.open_tag(i, kind, container, i == root):
                # written as a whole, or left out: the tags inside it are passed over
                node_end = ends[i]
                pos = node_end + 1
                i = bisect_right(starts, node_end, i + 1) - 1
            i += 1

        while frames:
            pos = self.close_frame(pos)
        self.text(pos, end + 1)

    def open_tag(self, i, kind, container, is_root):
        """Returns True when the element is done with: its content is not to be read as tags and text."""
        if self.gap:
            # Between the cells of a table only the parts of the table count, and what is wrapped around them.
            if kind in (SKIP, CODE, PRE):
                return True
            if kind not in (TABLE, TABLE_ROW, TABLE_CELL, TABLE_PART, CAPTION, STRONG, EM, DEL, SUB, SUP, QUOTE, LINK):
                return False

        if kind == SKIP:
            return not is_root  # asked for directly (title.markdown()), it still gives its text

        if kind == BLOCK:
            self.break_(BLANK)
            if container:
                self.push(i, BLOCK)
            return False

        if kind == HEADING:
            self.break_(BLANK)
            if not container:
                return False
            if self.in_heading or self.cell_depth > 0:
                self.push(i, BLOCK)
                return False
            self.in_heading = True
            self.heading_pending = self.keys[i] - H1 + 1
            self.push(i, HEADING)
            return False

        if STRONG <= kind <= QUOTE:
            if container and self.activate(kind):
                self.push(i, kind)
            return False

        if kind == LINK:
            # a link inside a link is its text
            if (container and self.links and (self.active & (1 << (LINK - STRONG))) == 0 and self.read_link(i)
                    and self.activate(LINK)):
                self.push(i, LINK)
            return False

        if kind == IMAGE:
            if self.images:
                self.write_image(i)
            return False

        if kind == CODE:
            if not container:
                return False
            self.write_code(i)
            return True

        if kind == PRE:
            if not container:
                return False
            if self.in_heading or self.cell_depth > 0:
                # one line there: a code span, set apart as a block is
                self.break_(BLANK)
                self.write_code(i)
                self.break_(BLANK)
            else:
                self.write_pre(i)
            return True

        if kind == BR:
            self.break_(HARD)
            return False

        if kind == HR:
            self.break_(BLANK)
            if self.in_heading or self.cell_depth > 0:
                return False  # no rule in one line: what it separates is set apart
            self.start_line()
            self.w("---")
            self.line_empty = False
            self.block_start = False
            self.break_(BLANK)
            return False

        if kind == LIST or kind == ORDERED_LIST:
            # a list in a list item follows its text on the next line; any other list is a block of its own
            self.break_(LINE if self.prefixes and self.prefixes[-1].width != 0 else BLANK)
            if not container:
                return False
            # Two lists of one kind with nothing between them would be read as one list:
            # the second one gets the other marker ("*" for "-", "1)" for "1.").
            ordered = kind == ORDERED_LIST
            other = (self.last_list_end == self.len and self.last_list_ordered == ordered
                     and self.last_list_depth == len(self.prefixes) and not self.last_list_other)
            self.push(i, LIST, self.read_start(i) if ordered else -1, self.list_frame, 1 if other else 0)
            self.list_frame = len(self.frames) - 1
            return False

        if kind == LIST_ITEM:
            self.break_(LINE)
            self.last_list_end = -1
            if not container:
                return False
            marker = MARKER_BULLET
            width = 2
            other = False
            if self.list_frame >= 0:
                lst = self.frames[self.list_frame]
                other = lst[5] != 0
                if lst[3] >= 0:
                    marker = MARKER_NUMBER + lst[3]
                    width = _digits(lst[3]) + 2
                    if lst[3] < MAX_LIST_NUMBER:
                        lst[3] += 1
            if not self.can_indent(width):
                self.push(i, LIST_ITEM)
                return False
            self.push_prefix(width, marker, other)
            self.push(i, LIST_ITEM, 1)
            return False

        if kind == BLOCKQUOTE:
            self.break_(BLANK)
            if not container:
                return False
            if not self.can_indent(2) or self.in_heading or self.cell_depth > 0:
                self.push(i, BLOCK)
                return False
            self.push_prefix(0, 0, False)
            self.push(i, BLOCKQUOTE)
            return False

        if kind == TERM:
            self.break_(BLANK)
            if container:
                self.push(i, TERM)
            return False

        if kind == DEFINITION:
            self.break_(LINE)
            if not container:
                return False
            if not self.can_indent(2):
                self.push(i, LIST_ITEM)
                return False
            self.push_prefix(2, MARKER_DEFINITION, False)
            self.push(i, LIST_ITEM, 1)
            return False

        if kind == INPUT:
            self.write_checkbox(i)
            return False

        if kind == TABLE:
            self.open_table(i, container)
            return False

        if kind == TABLE_ROW:
            self.open_row(i, container)
            return False

        if kind == TABLE_CELL:
            self.open_cell(i, container)
            return False

        if kind == CAPTION:
            return self.open_caption(i, container)

        return False  # thead, tbody, tfoot

    def close_frame(self, pos):
        """Ends the innermost open element; returns the position after it."""
        frame = self.frames.pop()
        self.text(pos, frame[1] + 1)
        kind = frame[2]

        if kind == BLOCK:
            self.break_(BLANK)
        elif kind == HEADING:
            written = self.heading_pending == 0
            self.in_heading = False
            self.heading_pending = 0
            self.pending_space = False
            self.break_(BLANK)
            if written:
                self.escape_heading_end()
        elif STRONG <= kind <= LINK:
            self.deactivate(kind)
        elif kind == LIST:
            self.list_frame = frame[4]
            self.last_list_end = self.len
            self.last_list_ordered = frame[3] >= 0
            self.last_list_other = frame[5] != 0
            self.last_list_depth = len(self.prefixes)
            self.break_(BLANK)
        elif kind == LIST_ITEM:
            # A blank line asked for at the end of an item (</p></li>, </ul></li>) is not one between the items.
            if frame[3] != 0 and self.pop_prefix() and self.brk > LINE:
                self.brk = LINE
            self.last_list_end = -1  # a list in the next item is not a neighbour of the one that ended in this item
            self.break_(LINE)
        elif kind == BLOCKQUOTE:
            self.pop_prefix()
            self.break_(BLANK)
        elif kind == TERM:
            self.break_(LINE)
        elif kind == TABLE:
            self.close_table()
        elif kind == TABLE_CELL:
            self.close_cell(frame[3], frame[4])
        elif kind == CAPTION:
            self.break_(BLANK)
            self.gap = True

        return frame[0] + 1

    # ----- text -----

    def text(self, frm, to):
        """Writes the source text [frm, to): what is between two tags."""
        if to <= frm or self.gap:
            return
        text = self.src[frm:to]
        if "<" in text or "&" in text:
            text = self.clean(text)
        self.write_text(text)

    @staticmethod
    def clean(text):
        """The text without what is left of the markup in it (end tags, a tag cut off by the next one) and with its
        character references decoded."""
        out = []
        pos = 0
        n = len(text)
        search = REF_OR_MARKUP.search
        m = search(text)
        while m is not None:
            i = m.start()
            if text[i] == "<":
                if is_markup_start(text, i, n):
                    out.append(text[pos:i])
                    close = text.find(">", i + 1)
                    if close < 0:
                        return "".join(out)  # an unfinished tag: the rest is markup
                    pos = close + 1
                    m = search(text, pos)
                    continue
            else:
                decoded, consumed = dec.decode_reference(text, i + 1)
                if consumed > 0:
                    out.append(text[pos:i])
                    out.append(decoded)
                    pos = i + 1 + consumed
                    m = search(text, pos)
                    continue
            m = search(text, i + 1)
        out.append(text[pos:])
        return "".join(out)

    def collect_text(self, frm, to, preserve, raw=False):
        """The text of src[frm:to): tags, comments and invisible content removed, character references decoded.
        Whitespace is collapsed and trimmed, or with preserve kept as written (line breaks as LF, <br> as a line
        break). raw: the content is text only, nothing in it is a tag or a character reference."""
        if to <= frm:
            return ""
        text = self.src[frm:to]
        n = len(text)
        out = []
        space = False
        if preserve:
            plain = COLLECT_PRESERVE_RAW if raw else COLLECT_PRESERVE
        else:
            plain = COLLECT_PLAIN
        i = 0
        while i < n:
            m = plain.match(text, i)
            if m is not None:
                if space:
                    out.append(" ")
                    space = False
                out.append(m.group())
                i = m.end()
                if i >= n:
                    break

            c = text[i]
            if c == "<" and not raw and is_markup_start(text, i, n):
                if preserve and _is_line_break_tag(text, i):
                    out.append("\n")
                last = skip_markup(text, i)
                if last < 0:
                    break
                i = last + 1
                continue

            second = ""
            if c == "&" and not raw:
                decoded, consumed = dec.decode_reference(text, i + 1)
                if consumed > 0:
                    c = decoded[0]
                    second = decoded[1:]
                    i += consumed

            if preserve:
                if c == "\r":
                    # CR LF and a lone CR are line breaks, as a browser reads the page
                    if i + 1 < n and text[i + 1] == "\n":
                        i += 1
                        continue
                    c = "\n"
                out.append(c)
            elif is_space(c):
                space = len(out) > 0
                i += 1
                continue
            else:
                if space:
                    out.append(" ")
                    space = False
                out.append(c)

            if second:
                out.append(second)
            i += 1
        return "".join(out)

    # ----- attributes -----

    def attribute(self, i, name):
        """The value of the first attribute with that name as written, or ""."""
        s = AttrScanner(self.doc, i)
        src = self.src
        while s.next():
            if s.name_length == len(name) and equals_ignore_case(src[s.name_start:s.name_start + s.name_length], name):
                if s.value_start < 0:
                    return ""
                return src[s.value_start:s.value_start + s.value_length]
        return ""

    def read_start(self, i):
        """The number an ordered list starts with."""
        value = _trim(self.attribute(i, "start"))
        if not value or utf16_length(value) > 9:
            return 1
        start = 0
        for c in value:
            if not ("0" <= c <= "9"):
                return 1
            start = start * 10 + ord(c) - 48
        return start

    # ----- links and images -----

    def read_link(self, i):
        """Reads href and title of an <a>; False when it is not a link to write (no address, a script)."""
        href = ""
        has_href = has_title = False
        title_start = title_length = 0
        src = self.src
        s = AttrScanner(self.doc, i)
        while s.next():
            length = s.name_length
            if length == 4:
                if has_href or not equals_ignore_case(src[s.name_start:s.name_start + 4], "href"):
                    continue
                has_href = True
                if s.value_start >= 0:
                    href = src[s.value_start:s.value_start + s.value_length]
            elif length == 5:
                if has_title or not equals_ignore_case(src[s.name_start:s.name_start + 5], "title"):
                    continue
                has_title = True
                if s.value_start >= 0:
                    title_start = s.value_start
                    title_length = s.value_length

        if not has_href:
            return False
        url, prefix = self.resolve_url(href)
        if not _is_usable_url(url):
            return False
        self.link_url = url
        self.link_prefix = prefix
        self.title_start = title_start
        self.title_length = title_length
        return True

    def resolve_url(self, raw):
        """The address as href gives it: character references decoded and, when the page has a URL, made absolute:
        (url, prefix): prefix, if there is one, followed by url. Nothing for an empty address and for "#"."""
        raw = _trim(raw)
        if not raw or raw == "#":
            return "", None

        decode = "&" in raw or "\r" in raw
        if not decode:
            head = ascii_lower(raw[:8])
            if head[:7] == "http://" or head == "https://":
                return raw, None  # already what it would be resolved to

        if not self.page_read:
            self.read_page()
        if self.page_uri is None:
            return (dec.decode(raw, True) if decode else raw), None

        # Most links of a page are plain paths: resolved, they are the address of the site or of the folder of the
        # page followed by the link as it is written. Any other link is resolved as href resolves it.
        if not decode and _is_plain_path(raw):
            prefix = self.page_site if raw[0] == "/" else self.page_folder
            if prefix is not None:
                return raw, prefix

        return correct_link(raw, self.page_url, self.page_uri), None

    def read_page(self):
        self.page_read = True
        doc = self.doc
        self.page_url = doc.url
        self.page_uri = doc.base()
        if self.page_uri is not None:
            self.page_site = self._prefix("/x")
            self.page_folder = self._prefix("x")

    def _prefix(self, link):
        resolved = correct_link(link, self.page_url, self.page_uri)
        return resolved[:len(resolved) - len(link)] if resolved.endswith(link) else None

    def write_image(self, i):
        src_value = lazy = alt = title = ""
        lazy_rank = 0
        src = self.src
        s = AttrScanner(self.doc, i)
        while s.next():
            if s.value_start < 0 or s.value_length == 0:
                continue
            name = src[s.name_start:s.name_start + s.name_length]
            value = src[s.value_start:s.value_start + s.value_length]
            length = len(name)
            if length == 3:
                if not src_value and equals_ignore_case(name, "src"):
                    src_value = value
                elif not alt and equals_ignore_case(name, "alt"):
                    alt = value
            elif length == 5:
                if not title and equals_ignore_case(name, "title"):
                    title = value
            # Images loaded by a script when they scroll into view: the real address is in one of these, and src,
            # if there is one, is a placeholder.
            elif length == 8:
                if lazy_rank < 3 and equals_ignore_case(name, "data-src"):
                    lazy = value
                    lazy_rank = 3
            elif length == 13:
                if lazy_rank < 2 and equals_ignore_case(name, "data-lazy-src"):
                    lazy = value
                    lazy_rank = 2
                elif lazy_rank < 1 and equals_ignore_case(name, "data-original"):
                    lazy = value
                    lazy_rank = 1

        url, prefix = self.resolve_url(lazy)
        if not _is_usable_url(url):
            url, prefix = self.resolve_url(src_value)
            if not _is_usable_url(url):
                return

        self.begin_content("!")
        self.w("![")
        self.line_empty = False
        self.block_start = False

        text = _trim(_decoded(alt))
        if text:
            self.link_depth += 1
            self.write_text(text)
            self.link_depth -= 1
            self.pending_space = False

        self.w("](")
        self.write_url(prefix, url)
        if title:
            self.write_title(title)
        self.w(")")

    def write_checkbox(self, i):
        """A checkbox that starts a list item makes it a task: "- [x] done"."""
        if not self.prefixes or self.prefixes[-1].marker in (0, MARKER_DEFINITION):
            return
        is_checkbox = is_checked = False
        src = self.src
        s = AttrScanner(self.doc, i)
        while s.next():
            name = src[s.name_start:s.name_start + s.name_length]
            if s.name_length == 4 and s.value_start >= 0 and equals_ignore_case(name, "type"):
                is_checkbox = equals_ignore_case(_trim(src[s.value_start:s.value_start + s.value_length]), "checkbox")
            elif s.name_length == 7 and equals_ignore_case(name, "checked"):
                is_checked = True
        if not is_checkbox:
            return

        self.begin_content("[")  # the marker of the item
        self.w("[x]" if is_checked else "[ ]")
        self.line_empty = False
        self.block_start = False
        self.pending_space = True

    # ----- code -----

    def write_code(self, i):
        """<code>, <kbd>, <samp>, <tt>: a code span."""
        code = self.collect_text(self.inner_starts[i], self.inner_ends[i] + 1, False)
        if not code:
            return
        # the fence is one backtick longer than the longest run of them in the code
        fence = "`" * (_longest_run(code) + 1)
        pad = code[0] == "`" or code[-1] == "`"

        self.begin_content("`")
        self.w(fence)
        if pad:
            self.w(" ")
        if self.cell_depth > 0 and "|" in code:
            code = code.replace("|", "\\|")  # a table is split into cells before its code spans are read
        self.w(code)
        if pad:
            self.w(" ")
        self.w(fence)
        self.line_empty = False
        self.block_start = False

    def write_pre(self, i):
        """<pre>: a fenced code block, with the language of class="language-..."."""
        # the content of <xmp> is text as written, with its tags and character references
        code = self.collect_text(self.inner_starts[i], self.inner_ends[i] + 1, True, is_raw_text(self.keys[i]))
        # a line break right after <pre> is not part of its text
        if code.startswith("\n"):
            code = code[1:]
        code = code.rstrip(SPACE)
        if not code:
            return

        language = self.read_language(i)

        self.break_(BLANK)
        self.start_line()

        fence = "`" * max(3, _longest_run(code) + 1)
        self.w(fence)
        if language:
            self.w(language)
        for line in code.split("\n"):
            self.new_line(not line)
            if line:
                self.w(line)
        self.new_line(False)
        self.w(fence)
        self.line_empty = False
        self.block_start = False
        self.break_(BLANK)

    def read_language(self, i):
        """The language of a code block: class="language-x" or "lang-x" on the <pre> or on its <code>."""
        language = _language_of(self.attribute(i, "class"))
        if language or i + 1 >= len(self.keys):
            return language
        child = i + 1
        if self.starts[child] < self.ends[i] and self.keys[child] == CODE_KEY:
            return _language_of(self.attribute(child, "class"))
        return ""

    # ----- breaks -----

    def break_(self, level):
        """Asks for a break before the next content. Nothing is written until that content comes."""
        # Not between the cells of a table, and not before the first content of a list item.
        if self.gap or self.marker_pending > 0:
            return
        if self.in_heading:
            # a heading is one line
            if self.heading_pending == 0:
                self.pending_space = True
            return
        # "**" and "[...](...)" do not reach over blocks: they end here and start again with the next text
        if level >= LINE and self.wraps_opened > 0:
            self.close_wrappers()
        # <br><br> is a paragraph; where a block starts or ends anyway, a <br> adds nothing
        if level == HARD and self.brk != NONE:
            level = BLANK if self.brk == HARD else self.brk
        if level > self.brk:
            self.brk = level
        if len(self.prefixes) < self.break_depth:
            self.break_depth = len(self.prefixes)
        self.pending_space = False

    def begin_content(self, nxt):
        """Before any content that is not text; nxt is its first char."""
        if (self.brk or self.marker_pending or self.heading_pending or self.wraps_to_open or self.close_risk
                or self.pending_space):
            self.begin_content_slow(nxt)

    def begin_content_slow(self, nxt):
        """Writes what was put off until some content comes: the break, the prefixes, a space, the inline pairs."""
        if self.brk or self.marker_pending or self.heading_pending:
            self.flush_block_start()
        elif self.pending_space:
            if not self.line_empty:
                self.w(" ")
            self.pending_space = False

        if self.close_risk:
            # "**" after a punctuation char ends the emphasis only before whitespace or punctuation: in
            # "**Note:**text" it would stay two asterisks. An empty comment after it is such punctuation.
            if self.close_position == self.len and not is_space(nxt) and not is_punctuation(nxt):
                self.w(EMPTY_COMMENT)
            self.close_risk = 0

        if self.wraps_to_open:
            self.open_wrappers(nxt)

    def start_line(self):
        """The same for what is not inline: a rule, a code block, a table row."""
        if self.brk or self.marker_pending or self.heading_pending:
            self.flush_block_start()
        self.pending_space = False

    def flush_block_start(self):
        level = self.brk
        self.brk = NONE
        self.pending_space = False

        if self.cell_depth > 0:
            # A table cell is one line: a break in it is <br>, and of a list only the markers are left.
            if level != NONE and not self.line_empty:
                self.w("<br>")
            self.write_markers(self.cell_prefix_base)
            self.line_empty = True
            self.break_depth = INT_MAX
            return

        if self.len > 0:
            if level == HARD:
                self.w("  \n")
            elif level == LINE:
                self.w("\n")
            elif level == BLANK:
                self.w("\n")
                self.write_blank_line()
                self.w("\n")

        if self.len == 0 or level != NONE:
            self.write_prefix()
            self.line_empty = True
            self.block_start = True
        else:
            self.write_markers(0)  # no new line (a list in a heading)

        if self.heading_pending:
            self.w("#" * self.heading_pending + " ")
            self.heading_pending = 0
            self.heading_start = self.len
            self.block_start = False

        self.break_depth = INT_MAX

    def new_line(self, blank):
        """A line break inside a block that is written as a whole (a code block, a table)."""
        self.w("\n")
        prefix = self.prefix_text()
        if blank:
            prefix = prefix.rstrip(" ")
        if prefix:
            self.w(prefix)

    def escape_heading_end(self):
        """"## C #" would lose its "#": a run of '#' at the end, after a space, closes the heading."""
        if self.len - 1 < self.heading_start or self.last() != "#":
            return
        t = self.tail(self.len - self.heading_start)
        run = len(t) - 1
        while run > 0 and t[run - 1] == "#":
            run -= 1
        if run > 0 and t[run - 1] != " ":
            return
        hashes = len(t) - run
        self.truncate(self.len - hashes)
        self.w("\\" + "#" * hashes)

    # ----- prefixes: what every line of a list item or of a quote starts with -----

    def can_indent(self, width):
        """Whether one more prefix of that width (2 for a quote) may be put before the lines."""
        return len(self.prefixes) < MAX_PREFIX_DEPTH and self.prefix_width + width <= MAX_PREFIX_WIDTH

    def push_prefix(self, width, marker, other):
        self.prefixes.append(_Prefix(width, marker, other))
        self.prefix_width += 2 if width == 0 else width
        if marker:
            self.marker_pending += 1

    def pop_prefix(self):
        """Returns False when the marker was never written: the item had no content."""
        prefix = self.prefixes.pop()
        self.prefix_width -= 2 if prefix.width == 0 else prefix.width
        if prefix.marker == 0:
            return True
        self.marker_pending -= 1
        return False

    def prefix_text(self):
        """What write_prefix writes, as a string (the markers are written by it)."""
        if not self.prefixes:
            return ""
        parts = []
        for prefix in self.prefixes:
            if prefix.marker:
                parts.append(self.marker_text(prefix))
            elif prefix.width == 0:
                parts.append("> ")
            else:
                parts.append(" " * prefix.width)
        return "".join(parts)

    def write_prefix(self):
        p = self.prefix_text()
        if p:
            self.w(p)

    def write_markers(self, frm):
        prefixes = self.prefixes
        for p in range(frm, len(prefixes)):
            if prefixes[p].marker:
                self.w(self.marker_text(prefixes[p]))

    def marker_text(self, prefix):
        marker = prefix.marker
        if marker == MARKER_BULLET:
            s = "* " if prefix.other else "- "
        elif marker == MARKER_DEFINITION:
            s = ": "
        else:
            s = str(marker - MARKER_NUMBER) + (") " if prefix.other else ". ")
        prefix.marker = 0
        self.marker_pending -= 1
        return s

    def write_blank_line(self):
        """The blank line between two blocks: a quote goes on over it (">"), an indent is not needed."""
        depth = min(self.break_depth, len(self.prefixes))
        if depth <= 0:
            return
        parts = []
        for p in range(depth):
            width = self.prefixes[p].width
            parts.append("> " if width == 0 else " " * width)
        s = "".join(parts).rstrip(" ")
        if s:
            self.w(s)

    # ----- inline pairs: ** * ~~ <sub> <sup> " and links -----

    def activate(self, kind):
        bit = 1 << (kind - STRONG)
        if self.active & bit:
            return False
        self.active |= bit
        self.wraps.append([kind, False])
        self.wraps_to_open += 1
        return True

    def deactivate(self, kind):
        opened = self.wraps.pop()[1]
        self.active &= ~(1 << (kind - STRONG))
        if opened:
            self.wraps_opened -= 1
            self.write_close(kind)  # right after the last text: a space seen since then goes after it
        else:
            self.wraps_to_open -= 1

    def open_wrappers(self, nxt):
        """Starts the pairs that are not written yet; nxt is the first char of the content after them."""
        in_run = False  # the last thing written is "*" or "**" of this call: the next one goes on the same run
        wraps = self.wraps
        count = len(wraps)
        for w in range(count):
            wrapper = wraps[w]
            if wrapper[1]:
                continue
            wrapper[1] = True
            self.wraps_opened += 1

            kind = wrapper[0]
            marker = PAIR_MARKERS.get(kind)
            if marker is None:
                self.write_open(kind)
                in_run = False
                continue

            star = kind != DEL
            if star and in_run:
                self.w(marker)
                continue

            # the char after the run of markers that starts here: "**" and "*" in a row are one run
            after = w + 1
            if star:
                while after < count and wraps[after][0] in (STRONG, EM):
                    after += 1
            first = FIRST_CHAR.get(wraps[after][0], "<") if after < count else nxt
            in_run = self.open_pair(kind, marker, first) and star

        self.wraps_to_open = 0

    def close_wrappers(self):
        wraps = self.wraps
        for w in range(len(wraps) - 1, -1, -1):
            wrapper = wraps[w]
            if not wrapper[1]:
                continue
            wrapper[1] = False
            self.wraps_to_open += 1
            self.write_close(wrapper[0])
        self.wraps_opened = 0

    def write_open(self, kind):
        if kind == SUB:
            self.w("<sub>")
        elif kind == SUP:
            self.w("<sup>")
        elif kind == QUOTE:
            self.w('"')
        else:  # a link
            # "Look!" right before a link would make an image of it
            if self.len > 0 and self.last() == "!":
                self.replace_last("\\!")
            self.w("[")
            self.link_depth += 1

    def write_close(self, kind):
        if kind == STRONG:
            self.close_pair(kind, "**")
        elif kind == EM:
            self.close_pair(kind, "*")
        elif kind == DEL:
            self.close_pair(kind, "~~")
        elif kind == SUB:
            self.w("</sub>")
        elif kind == SUP:
            self.w("</sup>")
        elif kind == QUOTE:
            self.w('"')
        else:  # a link
            self.link_depth -= 1
            self.w("](")
            self.write_url(self.link_prefix, self.link_url)
            if self.title_length > 0:
                self.write_title(self.src[self.title_start:self.title_start + self.title_length])
            self.w(")")

    def open_pair(self, kind, marker, after):
        """Starts "**", "*" or "~~"; after is the char that follows the run of markers it starts. Returns False when
        nothing is written: the pair goes on from the same one that has just ended."""
        # <b>a</b><b>b</b>: "**a****b**" is not read as two bold words; the two are written as one, "**ab**"
        if self.last_close == kind and self.last_close_position == self.len - len(marker):
            self.truncate(self.len - len(marker))
            self.last_close = INLINE
            return False

        # "**" before a punctuation char starts emphasis only after whitespace or punctuation ("left-flanking"):
        # in "text**(x)**" it would stay two asterisks. An empty comment before it is such punctuation.
        if not self.line_empty and self.len > 0 and is_punctuation(after):
            before = self.last()
            if not is_space(before) and not is_punct_or_symbol(before):
                self.w(EMPTY_COMMENT)

        self.w(marker)
        return True

    def close_pair(self, kind, marker):
        # What decides whether the run of markers this one is part of ends the emphasis is the char before the run.
        same_run = self.close_position == self.len and self.close_marker == marker[0]
        if same_run:
            risk = self.close_risk != 0
        else:
            risk = self.len > 0 and is_punctuation(self.last())

        self.last_close = kind
        self.last_close_position = self.len
        self.w(marker)

        self.close_position = self.len
        self.close_marker = marker[0]
        self.close_risk = 1 if risk else 0

    def write_url(self, prefix, url):
        """The address of a link, prefix and url in a row: without spaces, and with parentheses only when they
        pair up."""
        open_ = 0
        if prefix is not None and ("(" in prefix or ")" in prefix):
            open_ = _count_parentheses(prefix, open_)
        if open_ >= 0:
            open_ = _count_parentheses(url, open_)
        table = URL_PAIRED if open_ == 0 else URL_UNPAIRED

        if prefix is not None:
            part = prefix.translate(table)
            if part:
                self.w(part)
        part = url.translate(table)
        if part:
            self.w(part)

    def write_title(self, raw):
        """The title of a link or of an image: ' "title"' after its address."""
        title = _trim(_decoded(raw))
        if not title:
            return
        self.w(' "' + title.translate(TITLE_TABLE) + '"')

    # ----- text -----

    def write_text(self, text):
        """Writes text (no markup, references decoded): whitespace collapsed to single spaces, and a backslash before
        every char that Markdown would read as its own where it stands. Chars that are safe there are left alone:
        "snake_case", "a * b", "2 < 3", "AT&T", "[1]"."""
        n = len(text)
        i = 0
        space_run = WHITESPACE_RUN.match
        plain_run = PLAIN_RUN.match
        while i < n:
            c = text[i]
            if c <= " " or (c >= "\x80" and c in SPACE_SET):
                self.pending_space = True
                i = space_run(text, i).end()
                continue

            if self.brk or self.marker_pending or self.heading_pending or self.wraps_to_open or self.close_risk:
                self.begin_content_slow(c)
            elif self.pending_space:
                if not self.line_empty:
                    self.w(" ")
                self.pending_space = False

            if c < "\x80":
                if self.block_start:
                    last = self.block_start_escape(text, i)
                    if last >= 0:
                        i = last + 1
                        self.line_empty = False
                        self.block_start = False
                        continue

                # "[text]" is plain text until "(", "[" or ":" comes right after it
                if self.bracket == self.len - 1 and (c == "(" or c == "[" or c == ":"):
                    self.replace_last("\\]")

                if c in SPECIAL:
                    self.escape(text, i, c)
                    self.line_empty = False
                    self.block_start = False
                    i += 1
                    continue

            # the char, and the chars after it that are written as they are
            j = i + 1
            if not (self.brk or self.marker_pending or self.heading_pending or self.wraps_to_open or self.close_risk):
                m = plain_run(text, j)
                if m is not None:
                    j = m.end()
            self.w(text[i:j])
            self.line_empty = False
            self.block_start = False
            i = j

    def escape(self, text, i, c):
        """Writes one of the SPECIAL chars, with a backslash where it would not be plain text."""
        nxt = text[i + 1] if i + 1 < len(text) else "\0"  # '\0': not known, the text goes on in another tag
        previous = self.last() if self.len > 0 else "\n"

        if c == "\\":
            # a backslash is plain text unless it stands before something it could escape
            escape = nxt == "\0" or nxt in ASCII_PUNCTUATION
        elif c == "*":
            # emphasis needs a "*" that touches a word: "2 * 3" is plain text
            escape = self.line_empty or previous != " " or nxt == "\0" or not is_space(nxt)
        elif c == "_":
            # inside a word "_" is plain text: snake_case
            escape = not is_letter_or_digit(previous) or not is_letter_or_digit(nxt)
        elif c == "[":
            # in a list item "[ ]" and "[x]" would be read as the checkbox of a task
            escape = self.link_depth > 0 or (len(self.prefixes) > 0 and _is_task_box(text, i))
        elif c == "]":
            escape = self.link_depth > 0
            if not escape:
                self.bracket = self.len
        elif c == "<":
            # a tag or an autolink: "2 < 3" is plain text
            escape = nxt == "\0" or nxt in ASCII_LETTERS or nxt in "/!?"
        elif c == "&":
            escape = _is_reference(text, i)
        elif c == "|":
            escape = self.cell_depth > 0
        elif c == "~":
            # strikethrough is "~~": "~5 minutes" is plain text
            escape = nxt == "~" or previous == "~"
        else:  # '`'
            escape = True

        self.w("\\" + c if escape else c)

    def block_start_escape(self, text, i):
        """The first char of a block: what would start a heading, a list, a quote, a rule or a table there gets a
        backslash. Returns the index of the last char written when more than the backslash was written, else -1."""
        c = text[i]
        n = len(text)
        nxt = text[i + 1] if i + 1 < n else "\0"

        if c == "#":
            # "# heading": up to six '#' and a space
            end = i + 1
            while end < n and text[end] == "#":
                end += 1
            if end - i <= 6 and (end == n or is_space(text[end])):
                self.w("\\")
        elif c == ">":
            self.w("\\")
        elif c == "+":
            if nxt == "\0" or is_space(nxt):
                self.w("\\")
        elif c == "-":
            if nxt == "\0" or is_space(nxt) or _is_rule_line(text, i):
                self.w("\\")
        elif c == "=" or c == "|" or c == ":":
            if _is_rule_line(text, i):
                self.w("\\")
        elif "0" <= c <= "9":
            # "1. item", "1) item": up to nine digits
            end = i + 1
            while end < n and end - i < 9 and "0" <= text[end] <= "9":
                end += 1
            if end < n and text[end] in ".)" and (end + 1 == n or is_space(text[end + 1])):
                self.w(text[i:end] + "\\" + text[end])
                return end
        return -1

    # ----- tables: a table of data is written as a GitHub table, any other one as the blocks in its cells -----

    def open_table(self, i, container):
        if self.in_table:
            return
        self.break_(BLANK)
        if not container:
            return
        if self.in_heading or self.cell_depth > 0 or not self.scan_table(i):
            self.push(i, BLOCK)
            return
        self.in_table = True
        self.gap = True
        self.push(i, TABLE)

    def close_table(self):
        if self.table.row_open:
            self.end_row()
        self.in_table = False
        self.gap = False
        self.clear_covered()
        self.break_(BLANK)

    def open_row(self, i, container):
        if not self.in_table:
            self.break_(BLANK)
            if container:
                self.push(i, BLOCK)
            return
        if self.cell_depth > 0:
            return
        if self.table.row_open:
            self.end_row()
        self.begin_row(self.ends[i] if container else self.table.end)

    def open_cell(self, i, container):
        if not self.in_table:
            self.break_(BLANK)
            if container:
                self.push(i, BLOCK)
            return
        if self.cell_depth > 0:
            self.pending_space = True
            return

        table = self.table
        if not table.row_open:
            self.begin_row(table.end)  # a cell outside any <tr>

        colspan = rowspan = 1
        if table.spans:
            colspan, rowspan = self.read_spans(i)

        # the columns a cell of a row above reaches down to
        free = self.first_free(table.column)
        if table.column < free:
            self.w("  |" * (free - table.column))
            table.column = free

        self.w(" ")
        self.cell_depth = 1
        self.gap = False
        self.cell_prefix_base = len(self.prefixes)
        self.line_empty = True
        self.block_start = False
        self.pending_space = False
        self.brk = NONE

        if container:
            self.push(i, TABLE_CELL, colspan, rowspan)
        else:
            self.close_cell(colspan, rowspan)

    def close_cell(self, colspan, rowspan):
        if self.wraps_opened > 0:
            self.close_wrappers()
        self.pending_space = False
        self.brk = NONE
        self.break_depth = INT_MAX

        self.w(" |" + "  |" * (colspan - 1))
        if rowspan > 1:
            self.cover(self.table.column, colspan, rowspan)
        self.table.column += colspan

        self.cell_depth = 0
        self.gap = True
        self.line_empty = False

    def open_caption(self, i, container):
        """<caption>: a paragraph before the table."""
        if not self.in_table:
            self.break_(BLANK)
            if container:
                self.push(i, BLOCK)
            return False
        if not container:
            return False
        if self.cell_depth > 0 or self.table.row_open or self.table.rows > 0:
            return True  # no place for it after the rows
        self.gap = False
        self.push(i, CAPTION)
        return False

    def begin_row(self, row_end):
        table = self.table
        if table.rows == 0 and not table.header_row:
            # a Markdown table starts with a heading row: an empty one when the table has none
            self.start_line()
            self.w("|" + "  |" * table.columns)
            self.new_line(False)
            self.w("|" + " --- |" * table.columns)
            self.brk = LINE

        self.start_line()
        self.w("|")
        table.row_open = True
        table.row_end = row_end
        table.column = 0
        self.line_empty = False
        self.block_start = False

    def end_row(self):
        table = self.table
        # every row has all the columns
        if table.column < table.columns:
            self.w("  |" * (table.columns - table.column))
            table.column = table.columns

        table.row_open = False
        self.uncover_row(0)

        if table.rows == 0 and table.header_row:
            self.new_line(False)
            self.w("|" + " --- |" * table.columns)

        table.rows += 1
        self.brk = LINE

    # ----- rowspan -----

    def first_free(self, column):
        """The first column from column on that no cell of a row above covers."""
        covered = self.covered
        count = self.covered_count
        while column < count and covered[column] > 0:
            column += 1
        return column

    def cover(self, column, colspan, rowspan):
        """A cell at column also takes the place of cells in the rows below."""
        end = column + colspan
        covered = self.covered
        if end > len(covered):
            covered.extend([0] * (end - len(covered)))
        if end > self.covered_count:
            for c in range(self.covered_count, end):
                covered[c] = 0
            self.covered_count = end
        for c in range(column, end):
            covered[c] = rowspan

    def uncover_row(self, width):
        """Ends a row for the cells that reach down from it and from the rows above. Returns the width of the row:
        width, or more if a cell from above covers a column further to the right."""
        covered = self.covered
        for c in range(self.covered_count):
            if covered[c] <= 0:
                continue
            if c >= width:
                width = c + 1
            covered[c] -= 1
        return width

    def clear_covered(self):
        covered = self.covered
        for c in range(self.covered_count):
            covered[c] = 0
        self.covered_count = 0

    def read_spans(self, i):
        colspan = rowspan = 1
        src = self.src
        s = AttrScanner(self.doc, i)
        while s.next():
            if s.name_length != 7 or s.value_start < 0:
                continue
            name = src[s.name_start:s.name_start + 7]
            value = src[s.value_start:s.value_start + s.value_length]
            # the limits of the HTML standard
            if equals_ignore_case(name, "colspan"):
                colspan = _parse_span(value, 1000)
            elif equals_ignore_case(name, "rowspan"):
                rowspan = _parse_span(value, 65534)
        return colspan, rowspan

    # ----- what kind of table -----

    def scan_table(self, index):
        """Reads the table once before it is written: how many columns it has, whether its first row is a heading
        row, and whether it is a table of data at all. Returns False for a table that is written as plain blocks: one
        with a table inside or with a single column (a page layout), one row of blocks, role="presentation". The rows
        and cells are counted exactly as they are written afterwards."""
        keys = self.keys
        starts = self.starts
        ends = self.ends
        inner_starts = self.inner_starts
        inner_ends = self.inner_ends
        parents = self.doc.parents
        src = self.src
        count = len(keys)
        end = ends[index]
        cell_end = -1
        scan = _Scan()

        j = index + 1
        while j < count:
            node_start = starts[j]
            if node_start > end:
                break
            key = keys[j]
            if key < 0:
                j += 1
                continue
            kind = KIND[key]
            if kind == INLINE:
                j += 1
                continue

            if scan.row_open and node_start > scan.row_end and node_start > cell_end and not self.end_scan_row(scan):
                self.clear_covered()
                return False

            if kind == TABLE:
                self.clear_covered()
                return False

            if kind == SKIP:
                j = bisect_right(starts, ends[j], j + 1) - 1
            elif kind == TABLE_ROW:
                if node_start >= cell_end:
                    if scan.row_open and not self.end_scan_row(scan):
                        self.clear_covered()
                        return False
                    self.begin_scan_row(scan, ends[j] if inner_starts[j] > 0 and inner_ends[j] > 0 else end)
                    parent = parents[j]
                    scan.row_in_head = parent >= 0 and keys[parent] == THEAD
            elif kind == TABLE_CELL:
                if node_start >= cell_end:
                    if not scan.row_open:
                        self.begin_scan_row(scan, end)
                    colspan = rowspan = 1
                    tag = src[node_start:open_tag_end(self.doc, j)]
                    if "SPAN" in _upper_simple(tag):
                        colspan, rowspan = self.read_spans(j)
                        if colspan > 1 or rowspan > 1:
                            scan.spans = True
                    scan.column = self.first_free(scan.column)
                    if rowspan > 1:
                        self.cover(scan.column, colspan, rowspan)
                    scan.column += colspan

                    scan.cells += 1
                    scan.row_cells += 1
                    if key != TH:
                        scan.row_all_headings = False
                    cell_end = ends[j]
            elif kind in (BLOCK, HEADING, PRE, HR, LIST, ORDERED_LIST, LIST_ITEM, BLOCKQUOTE, TERM, DEFINITION):
                if node_start < cell_end:
                    scan.blocks = True
            j += 1

        fits = not scan.row_open or self.end_scan_row(scan)
        self.clear_covered()

        if not fits or scan.columns < 2 or (scan.rows == 1 and not scan.header_row and scan.blocks):
            return False

        role = _trim(self.attribute(index, "role"))
        if equals_ignore_case(role, "presentation") or equals_ignore_case(role, "none"):
            return False

        self.pad_budget -= self._padding_cost(scan)
        self.table = _Table(end, scan.columns, scan.header_row, scan.spans)
        return True

    @staticmethod
    def begin_scan_row(scan, row_end):
        scan.row_open = True
        scan.row_end = row_end
        scan.column = 0
        scan.row_cells = 0
        scan.row_in_head = False
        scan.row_all_headings = True

    def end_scan_row(self, scan):
        """Ends a row of the scan. False when the table already needs more padding than the page may get: the empty
        cells only grow from row to row, so it is written as blocks, and the scan stops here."""
        width = self.uncover_row(scan.column)
        if width > scan.columns:
            scan.columns = width
        # the heading row: the row of a <thead>, or a first row of <th> only
        if scan.rows == 0:
            scan.header_row = scan.row_in_head or (scan.row_cells > 0 and scan.row_all_headings)
        scan.rows += 1
        scan.row_open = False
        return self._padding_cost(scan) <= self.pad_budget

    @staticmethod
    def _padding_cost(scan):
        """The chars the empty cells of the table and its delimiter row add to the Markdown."""
        empty = scan.rows * scan.columns - scan.cells
        return empty * 3 + scan.columns * 12
