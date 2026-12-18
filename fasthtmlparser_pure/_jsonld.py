"""JSON-LD: the <script type="application/ld+json"> blocks of a page read into items (StructuredData).

A block is read as it is first; when that fails, the mistakes sites make are put right and it is read again (as
z3l.FastHtmlParser's JsonLdReader). The items keep the form of JSON-LD, so that microdata and Open Graph can come
later as calls of their own without changing the model.
"""

import enum
import ipaddress
import re
from decimal import Decimal

from . import _attrs as at
from . import _decode as dec
from . import _json
from . import _links
from ._chars import SPACE, ascii_lower
from ._json import JsonObject, Number, pairs_of
from ._parser import KEYS

_SCRIPT = KEYS["script"]
_MAX_ARRAY_DEPTH = 8
_MAX_DEPTH = 64
_SCHEMA_PREFIXES = ("https://schema.org/", "http://schema.org/", "https://www.schema.org/", "http://www.schema.org/",
                    "schema:")
_SURROGATE = re.compile("[\ud800-\udfff]")
_LONE_SURROGATE_ESCAPE = re.compile(r"\\u[dD][89a-fA-F]")
_HEX = frozenset("0123456789abcdefABCDEF")
_DIGITS = frozenset("0123456789")
_WHITE = frozenset(SPACE)


class StructuredDataSource(enum.Enum):
    """Where on the page a StructuredItem was written. Every source gives its items in the form of JSON-LD; this
    version reads JSON-LD, microdata and Open Graph come later with calls of their own."""

    JSON_LD = "JsonLd"
    MICRODATA = "Microdata"
    OPEN_GRAPH = "OpenGraph"


class StructuredDataError:
    """A block of structured data that could not be read, even after the usual mistakes of sites were put right."""

    __slots__ = ("_source", "_position", "_message")

    def __init__(self, source, position, message):
        self._source = source
        self._position = position
        self._message = message

    @property
    def source(self):
        """The kind of the block."""
        return self._source

    @property
    def position(self):
        """Where the block starts in the page: the UTF-8 byte offset of its '<script'."""
        return self._position

    @property
    def message(self):
        """What is wrong, as the JSON reader said it."""
        return self._message

    def __str__(self):
        return f"{self._source.value} at {self._position}: {self._message}"

    def __repr__(self):
        return f"<StructuredDataError {self}>"


class StructuredData:
    """The structured data of a page (schema.org and the like): the items it describes, such as a product with its
    offers, a breadcrumb list, an article or an organization.

    `items` are the items at the top of the blocks: an array and a "@graph" are opened. The items inside them (the
    offers of a product, its brand) are read with StructuredItem.get_items() or found anywhere with find_all(). A
    block that is not JSON even after the usual mistakes are put right is left out and named in `errors`.
    """

    __slots__ = ("_items", "_errors", "_base", "_ids")

    def __init__(self, items, errors, base):
        self._items = items
        self._errors = errors
        self._base = base
        self._ids = None
        for item in items:
            item._owner = self

    @property
    def items(self):
        """The items at the top of the blocks, in the order of the page."""
        return list(self._items)

    @property
    def errors(self):
        """The blocks that could not be read."""
        return list(self._errors)

    def find_all(self, type):
        """Every item of the type, at the top or inside another one, in the order of the page. The type is compared
        without the schema.org prefix and the case: "product" finds "https://schema.org/Product", not
        "ProductGroup"."""
        if not isinstance(type, str):
            raise TypeError("type must be a str")
        type = _short_type(type)
        found = []
        for item in self._items:
            _walk(item._value, item, 0, found, type)
        return found

    def find(self, type):
        """The first item of the type (see find_all), or None."""
        found = self.find_all(type)
        return found[0] if found else None

    def find_by_id(self, id):
        """The item with this "@id", at the top or inside another one, as it is written (no address is made
        absolute). A reference (an object with only "@id") does not count. None when there is none."""
        if not isinstance(id, str):
            raise TypeError("id must be a str")
        ids = self._ids
        if ids is None:
            ids = {}
            for item in self._items:
                _index(item._value, item, 0, ids)
            self._ids = ids
        return ids.get(id)

    def __repr__(self):
        return f"<StructuredData items={len(self._items)} errors={len(self._errors)}>"


def _skipped(name):
    # "@graph" was opened into items of its own; "@context" holds no items
    return name == "@context" or name == "@graph"


def _walk(element, top, depth, found, type):
    if depth > _MAX_DEPTH:
        return
    if element.__class__ is list:
        for value in element:
            _walk(value, top, depth + 1, found, type)
        return
    if not isinstance(element, dict):
        return
    if _has_type(element, type):
        found.append(top if depth == 0 else top._nested(element))
    for name, value in pairs_of(element):
        if not _skipped(name):
            _walk(value, top, depth + 1, found, type)


def _index(element, top, depth, ids):
    if depth > _MAX_DEPTH:
        return
    if element.__class__ is list:
        for value in element:
            _index(value, top, depth + 1, ids)
        return
    if not isinstance(element, dict):
        return
    id = _id_of(element)
    if id is not None and not _is_reference(element) and id not in ids:
        ids[id] = top if depth == 0 else top._nested(element)
    for name, value in pairs_of(element):
        if not _skipped(name):
            _index(value, top, depth + 1, ids)


class StructuredItem:
    """One item of the structured data of a page: a product, an offer, a breadcrumb list, an article, a person...
    with its properties as the page wrote them.

    `value` is the item in the form of JSON-LD, whatever the source. Sites write the same thing in different ways (a
    price as 1990 or "1990", one image as a string and several as an array, a brand as "Apple" or
    {"@type":"Brand","name":"Apple"}); the get_* methods take each of these. Read through them rather than through
    `value`.
    """

    __slots__ = ("_value", "_source", "_position", "_types", "_id", "_owner", "_python")

    def __init__(self, value, source, position, owner=None):
        self._value = value
        self._source = source
        self._position = position
        self._types = None
        self._id = _id_of(value)
        self._owner = owner
        self._python = None

    @property
    def types(self):
        """The types ("@type") without the schema.org prefix: "https://schema.org/Product" gives "Product". Empty
        when the item has none. A type of another vocabulary is kept whole."""
        t = self._types
        if t is None:
            t = self._types = _types_of(self._value)
        return list(t)

    @property
    def id(self):
        """The "@id" as it is written, trimmed (often an address or "#product"); None when there is none."""
        return self._id

    @property
    def source(self):
        """Where the item was written."""
        return self._source

    @property
    def position(self):
        """Where its block starts in the page: the UTF-8 byte offset of '<script'. An item inside another one has the
        position of that one."""
        return self._position

    @property
    def value(self):
        """The item as a dict, as json.loads(..., parse_float=Decimal) would give it: numbers are int or Decimal, of
        a repeated name the last value. Strings are as the page wrote them (entities not decoded)."""
        p = self._python
        if p is None:
            p = self._python = _json.to_python(self._value)
        return p

    def to_json(self):
        """The item as compact JSON: numbers and strings as the page wrote them, repeated names kept, no comments."""
        return _json.write(self._value)

    def is_type(self, type):
        """Whether the item is of the type, compared without the schema.org prefix and the case. Only the type
        itself: a NewsArticle is not an Article here."""
        if not isinstance(type, str):
            raise TypeError("type must be a str")
        type = _upper(_short_type(type))
        if self._types is None:
            self._types = _types_of(self._value)
        return any(_upper(t) == type for t in self._types)

    def has(self, property):
        """Whether the item has the property, whatever its value."""
        return _check(property) in self._value

    def get_string(self, property):
        """The value of the property as text: a string trimmed and with HTML entities decoded, a number as it is
        written, "true" or "false"; the first one of an array; the "@value" of a value object. None when the property
        is missing, empty or an item."""
        value = self._value.get(_check(property), _MISSING)
        return None if value is _MISSING else _text(value)

    def get_strings(self, property):
        """Every value of the property as text (see get_string): one for a single value, those of an array, none when
        missing."""
        value = self._value.get(_check(property), _MISSING)
        if value is _MISSING:
            return []
        if value.__class__ is not list:
            one = _text(value)
            return [] if one is None else [one]
        return [t for t in map(_text, value) if t is not None]

    def get_decimal(self, property):
        """The value of the property as a Decimal: a JSON number, or a string such as "1990", "1 990,50" or
        "1,990.50" (spaces and the thousands separator are dropped). The first one of an array. None when the
        property is missing or is not a number (or not one that .NET's decimal holds)."""
        value = self._value.get(_check(property), _MISSING)
        if value is _MISSING:
            return None
        text = _number(value)
        return None if text is None else Decimal(text)

    def get_url(self, property):
        """The value of the property as an address, made absolute against the page URL when there is one: a string,
        or the "url", "contentUrl" or "@id" of an item (an ImageObject). The first one of an array. None when
        missing."""
        value = self._value.get(_check(property), _MISSING)
        return None if value is _MISSING else self._url(value)

    def get_urls(self, property):
        """Every address of the property (see get_url), such as all the images of a product."""
        value = self._value.get(_check(property), _MISSING)
        if value is _MISSING:
            return []
        if value.__class__ is not list:
            one = self._url(value)
            return [] if one is None else [one]
        return [u for u in map(self._url, value) if u is not None]

    def get_item(self, property):
        """The first item of the property (see get_items); None when there is none."""
        items = self.get_items(property)
        return items[0] if items else None

    def get_items(self, property):
        """The items of the property: one for an object, those of an array. A reference ({"@id":"#offer"}) gives the
        item with that id on the page when there is one. Strings and numbers are not items: read them with
        get_string()."""
        value = self._value.get(_check(property), _MISSING)
        if isinstance(value, dict):
            return [self._item(value)]
        if value.__class__ is not list:
            return []
        return [self._item(v) for v in value if isinstance(v, dict)]

    def __repr__(self):
        types = self.types
        return ("<StructuredItem " + (", ".join(types) if types else "(no type)")
                + ("" if self._id is None else " " + self._id) + ">")

    # ----- internals -----

    def _nested(self, value):
        return StructuredItem(value, self._source, self._position, self._owner)

    def _target(self, value):
        """The item a reference points to, or None."""
        if self._owner is None or not _is_reference(value):
            return None
        id = _id_of(value)
        return None if id is None else self._owner.find_by_id(id)

    def _item(self, value):
        target = self._target(value)
        return self._nested(value) if target is None else target

    def _url(self, value):
        if value.__class__ is list:
            url = None
            for v in value:
                if isinstance(v, dict):
                    url = self._object_url(v)
                elif v.__class__ is str:
                    url = _text(v)
                if url is not None:
                    break
        elif isinstance(value, dict):
            url = self._object_url(value)
        elif value.__class__ is str:
            url = _text(value)
        else:
            url = None
        return None if url is None else self._resolve(url)

    def _object_url(self, item):
        # {"@id":"#primaryimage"}: the address of the ImageObject with that id, not the id itself
        target = self._target(item)
        if target is not None:
            item = target._value
        for name in ("url", "contentUrl", "@id"):
            inner = item.get(name, _MISSING)
            if inner is not _MISSING:
                found = _text(inner)
                if found is not None:
                    return found
        return None

    def _resolve(self, url):
        base = None if self._owner is None else self._owner._base
        return url if base is None else resolve(url, base)


def resolve(url, base):
    """The address made absolute against the page as System.Uri does in Uri.TryCreate(base, url): an absolute one
    stays as written, a relative one is combined with the page, '\\' in its path is '/', and one that System.Uri
    cannot read stays as written. Windows paths ("C:\\x", "\\\\host\\x") and "file:" addresses become "file:"
    addresses, as they do in .NET on Windows."""
    m = _SCHEME.match(url)
    if m is not None:
        scheme = ascii_lower(m.group(1))
        rest = url[m.end():]
        if len(scheme) == 1:  # a drive letter
            if rest[:1] in ("\\", "/"):
                return "file:///" + url.replace("\\", "/")
            if not rest:
                url = "./" + url  # "x:" is a relative path
        elif scheme == "file":
            return _path_slashes(url)
        elif scheme == base.scheme.decode("ascii", "replace") and rest[:2].replace("\\", "/") != "//":
            url = rest  # "https:x" on an https page is relative (RFC 3986, 5.2.2, the non-strict reading)
        else:
            return url  # absolute, or an address System.Uri does not combine either
    if url.startswith("\\\\"):
        return "file:" + url.replace("\\", "/")
    if url[:2] in ("//", "\\/", "/\\"):
        cut = len(url)
        for c in "/?#":
            k = url.find(c, 2)
            if 0 <= k < cut:
                cut = k
        if not _valid_authority(url[2:cut]):
            return url
    resolved = _links.resolve_link(_path_slashes(url), base)
    return url if resolved is None else resolved


_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):")
_LABELS = re.compile(r"[A-Za-z0-9_\-\u0080-\U0010ffff]+(?:\.[A-Za-z0-9_\-\u0080-\U0010ffff]+)*\.?")


def _valid_authority(authority):
    """Whether System.Uri reads the authority of a "//host/path" address: a host name (letters, digits, '-', '_',
    non-ASCII; no empty label), an IPv4 or bracketed IPv6 address, a port up to 65535, user info before one '@'."""
    if "\\" in authority or authority.count("@") > 1:
        return False
    host = authority.rpartition("@")[2]
    if host.startswith("["):
        end = host.find("]")
        if end < 0:
            return False
        try:
            ipaddress.IPv6Address(host[1:end])
        except ValueError:
            return False
        port = host[end + 1:]
        if port and port[0] != ":":
            return False
        port = port[1:]
    else:
        host, _, port = host.partition(":")
        if _LABELS.fullmatch(host) is None:
            return False
    return not port or port.isascii() and port.isdigit() and int(port) <= 65535


def _path_slashes(url):
    """'\\' in the path (before '?' and '#') made '/'."""
    if "\\" not in url:
        return url
    cut = len(url)
    for c in "?#":
        k = url.find(c)
        if 0 <= k < cut:
            cut = k
    return url[:cut].replace("\\", "/") + url[cut:]


_MISSING = object()


def _check(property):
    if not isinstance(property, str):
        raise TypeError("property must be a str")
    return property


# ----- values -----

def _text(value):
    cls = value.__class__
    if cls is str:
        if not value:
            return None
        if "&" in value:
            value = dec.decode(value, False)
        value = value.strip(SPACE)
        return value or None
    if cls is Number:
        return str(value)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if cls is list:
        for item in value:
            first = _text(item)
            if first is not None:
                return first
        return None
    if isinstance(value, dict):
        inner = value.get("@value", _MISSING)
        return None if inner is _MISSING or isinstance(inner, dict) else _text(inner)
    return None


def _number(value):
    """The value as the text of a .NET decimal, or None."""
    cls = value.__class__
    if cls is Number:
        return net_decimal(value)
    if cls is str:
        return parse_number(_text(value))
    if cls is list:
        for item in value:
            first = _number(item)
            if first is not None:
                return first
        return None
    if isinstance(value, dict):
        inner = value.get("@value", _MISSING)
        return None if inner is _MISSING or isinstance(inner, dict) else _number(inner)
    return None


def parse_number(text):
    """"1990", "1 990,50", "1,990.50", "1.990,50", "-5": the separator that comes last is the decimal one. The text
    of the .NET decimal, or None."""
    if not text:
        return None
    buffer = []
    dots = commas = 0
    last_dot = last_comma = -1
    for c in text:
        if c in _WHITE or c == "'" or c == "’":  # 1 990, 1'990, U+00A0, U+202F
            continue
        if c == ".":
            dots += 1
            last_dot = len(buffer)
        elif c == ",":
            commas += 1
            last_comma = len(buffer)
        elif c not in _DIGITS and not (not buffer and (c == "-" or c == "+")):
            return None
        buffer.append(c)
    length = len(buffer)

    # the decimal separator, or -1 when there is none
    if dots > 0 and commas > 0:
        point = max(last_dot, last_comma)
    elif commas == 1:
        point = -1 if length - last_comma - 1 == 3 else last_comma  # "1,990" is a thousand
    elif dots == 1:
        point = last_dot
    else:
        point = -1  # "1,000,000", "1.000.000"

    out = []
    for i, c in enumerate(buffer):
        if c == "." or c == ",":
            if i != point:
                continue
            c = "."
        out.append(c)
    # decimal.TryParse with AllowLeadingSign | AllowDecimalPoint: a sign, digits, '.', digits; one digit at least
    s = "".join(out)
    negative = s[:1] == "-"
    if s[:1] in ("-", "+"):
        s = s[1:]
    whole, _, fraction = s.partition(".")
    if not whole and not fraction:
        return None
    return _to_decimal(negative, whole + fraction, len(whole))


_NUMBER_PARTS = re.compile(r"(-?)([0-9]+)(?:\.([0-9]+))?(?:[eE]([-+]?[0-9]+))?\Z")
_MAX_MANTISSA = (1 << 96) - 1


def net_decimal(number):
    """A JSON number as JsonElement.TryGetDecimal reads it: the text of the .NET decimal, or None."""
    m = _NUMBER_PARTS.match(number)
    if m is None:
        return None
    whole = m.group(2)
    fraction = m.group(3) or ""
    exponent = m.group(4)
    point = len(whole)
    if exponent is not None:
        if len(exponent.lstrip("+-").lstrip("0")) > 9:
            return None
        point += int(exponent)
    return _to_decimal(m.group(1) == "-", whole + fraction, point)


def _to_decimal(negative, digits, point):
    """Number.NumberToDecimal of .NET: digits with the decimal point after `point` of them, rounded half to even
    to what a decimal holds (96 bits, a scale of at most 28). Its text as decimal.ToString() writes it, or None
    when it is too large."""
    stripped = digits.lstrip("0")
    point -= len(digits) - len(stripped)
    digits = stripped
    if not digits:
        # zero keeps the scale it was written with: "0.00" is 0.00
        return "0" if point >= 0 else "0." + "0" * min(-point, 28)
    e = point
    if e > 29:
        return None
    n = len(digits)
    mantissa = 0
    k = 0
    # take digits (then zeros while the point is still ahead) while they fit in 96 bits and the scale within 28
    while e > 0 or (k < n and e > -28):
        candidate = mantissa * 10 + (ord(digits[k]) - 48 if k < n else 0)
        if candidate > _MAX_MANTISSA:
            break
        mantissa = candidate
        k += 1
        e -= 1
    if k < n:
        # round half to even on what is left
        first = digits[k]
        if first > "5" or first == "5" and (mantissa & 1 or digits[k + 1:].strip("0")):
            mantissa += 1
            if mantissa > _MAX_MANTISSA:
                mantissa = _MAX_MANTISSA // 10 + 1
                e += 1
    if e > 0:
        return None
    if e <= -29:
        return "0." + "0" * 28
    scale = -e
    text = str(mantissa)
    if scale:
        text = text.rjust(scale + 1, "0")
        text = text[:-scale] + "." + text[-scale:]
    return "-" + text if negative and mantissa else text


# ----- types and ids -----

def _upper(s):
    """Upper case char by char, as OrdinalIgnoreCase compares: simple mappings only, and no non-ASCII char becomes
    an ASCII one ("\u017f" is not "S", "\u0131" is not "I")."""
    if s.isascii():
        return s.upper()
    return "".join(c.upper() if c < "\x80" else _upper_char(c) for c in s)


def _upper_char(c):
    u = c.upper()
    return u if len(u) == 1 and u >= "\x80" else c


def _short_type(type):
    type = type.strip(SPACE)
    for prefix in _SCHEMA_PREFIXES:
        if _upper(type[:len(prefix)]) == _upper(prefix):
            return type[len(prefix):]
    return type


def _types_of(value):
    t = value.get("@type", _MISSING) if isinstance(value, dict) else _MISSING
    if t.__class__ is str:
        short = _short_type(t) if t else ""
        return (short,) if short else ()
    if t.__class__ is not list:
        return ()
    out = []
    for item in t:
        if item.__class__ is str and item:
            short = _short_type(item)
            if short:
                out.append(short)
    return tuple(out)


def _has_type(value, type):
    """Whether the object has the type (given short); compared without the prefix and the case."""
    types = value.get("@type", _MISSING)
    upper = _upper(type)
    if types.__class__ is str:
        return _upper(_short_type(types)) == upper
    if types.__class__ is not list:
        return False
    return any(t.__class__ is str and _upper(_short_type(t)) == upper for t in types)


def _id_of(value):
    if not isinstance(value, dict):
        return None
    id = value.get("@id")
    if id.__class__ is not str:
        return None
    id = id.strip(SPACE)
    return id or None


def _is_reference(value):
    """An object that only points to an item: {"@id":"#product"}."""
    if not isinstance(value, dict) or not value:
        return False
    return all(name == "@id" for name, _ in pairs_of(value))


# ----- reading the page -----

def is_json_ld(type):
    """"application/ld+json", in any case, with spaces or with parameters after a ';'."""
    if not type:
        return False
    semicolon = type.find(";")
    if semicolon >= 0:
        type = type[:semicolon]
    type = type.strip(SPACE)
    return len(type) == 19 and _upper(type) == "APPLICATION/LD+JSON"


def clean(text):
    """The block without what wraps the JSON: spaces, <!-- -->, CDATA, a trailing ';' or ','."""
    while True:
        length = len(text)
        text = text.strip(SPACE)
        if text.startswith("<!--"):
            text = text[4:]
        if text.endswith("-->"):
            text = text[:-3]
        if text.startswith("<![CDATA["):
            text = text[9:]
        if text.endswith("]]>"):
            text = text[:-3]
        # "//<![CDATA[" and "//]]>" are comments, which the reader skips
        text = text.rstrip(" \t\r\n;,")
        if len(text) == length:
            return text


def read_values(text, decoded=False):
    """The values of the block and None; when it cannot be read, those read before the mistake and its message."""
    values, error = _json.read(text)
    if error is None:
        return values, None

    # raw line breaks and tabs in strings, \' and other escapes JSON does not have
    partial = values
    repaired = repair(text)
    if repaired is not None:
        second, second_error = _json.read(repaired)
        if second_error is None:
            return second, None
        if len(second) > len(partial):
            partial = second

    # {...},{...}: objects with commas between them, as if in an array
    if text[0] == "{":
        third, third_error = _json.read("[" + (text if repaired is None else repaired) + "]")
        if third_error is None:
            return third, None

    # the whole block escaped as HTML: {&quot;@type&quot;:&quot;Product&quot;}
    if not decoded and not partial and ("&quot;" in text or "&#34;" in text):
        fourth, decoded_error = read_values(clean(dec.decode(text, False)), True)
        if decoded_error is None:
            return fourth, None
        if fourth:
            partial = fourth
    return partial, error


_STRING_RUN = re.compile(r'[^"\\\x00-\x1f]+')
_OUTSIDE_RUN = re.compile(r'[^"]+')
_CONTROL = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


def repair(text):
    """The text with what breaks JSON inside strings put right: control chars (a line break, a tab) escaped, \\'
    made a plain quote, a backslash before a char that is no escape made a backslash of its own. None when there
    was nothing to change."""
    out = []
    in_string = changed = False
    i = 0
    n = len(text)
    while i < n:
        run = (_STRING_RUN if in_string else _OUTSIDE_RUN).match(text, i)
        if run is not None:
            out.append(run.group())
            i = run.end()
            if i >= n:
                break
        c = text[i]
        if not in_string:
            in_string = True  # c is '"'
            out.append(c)
        elif c == '"':
            in_string = False
            out.append(c)
        elif c == "\\":
            nxt = text[i + 1] if i + 1 < n else "\0"
            if nxt in '"\\/bfnrt' and nxt != "\0":
                out.append(c + nxt)
                i += 1
            elif nxt == "u" and i + 5 < n and all(h in _HEX for h in text[i + 2:i + 6]):
                out.append(text[i:i + 6])
                i += 5
            elif nxt == "'":
                out.append("'")
                i += 1
                changed = True
            else:
                out.append("\\\\")
                changed = True
        else:  # a control char
            out.append(_CONTROL.get(c) or f"\\u{ord(c):04x}")
            changed = True
        i += 1
    return "".join(out) if changed else None


def _add(value, position, items, depth):
    """The items of a value: an object (or the items of its "@graph"), the objects of an array."""
    if value.__class__ is list:
        if depth >= _MAX_ARRAY_DEPTH:
            return
        for item in value:
            _add(item, position, items, depth + 1)
        return
    if not isinstance(value, dict):
        return
    graph = value.get("@graph", _MISSING)
    if graph is not _MISSING:
        # the object itself only when it is an item too: {"@context":...,"@graph":[...]} is not
        if "@type" in value:
            items.append(StructuredItem(value, StructuredDataSource.JSON_LD, position))
        if depth < _MAX_ARRAY_DEPTH:
            _add(graph, position, items, depth + 1)
        return
    for name in value:
        if name != "@context":
            items.append(StructuredItem(value, StructuredDataSource.JSON_LD, position))
            return


def _fix_surrogates(value):
    """Lone surrogates written as \\udXXX escapes become U+FFFD (System.Text.Json refuses to give them as text)."""
    cls = value.__class__
    if cls is str:
        return _SURROGATE.sub("�", value) if _SURROGATE.search(value) else value
    if cls is list:
        return [_fix_surrogates(v) for v in value]
    if isinstance(value, dict):
        pairs = [(_fix_surrogates(k), _fix_surrogates(v)) for k, v in pairs_of(value)]
        d = dict(pairs)
        if len(d) != len(pairs):
            d = JsonObject(d)
            d.pairs = pairs
        return d
    return value


def _scripts(keys):
    """The indexes of the script tags."""
    i = -1
    try:
        while True:
            i = keys.index(_SCRIPT, i + 1)
            yield i
    except ValueError:
        return


def read_document(doc):
    """JsonLd() of a parsed page."""
    src = doc.src
    items = []
    errors = []
    inner_starts = doc.inner_starts
    inner_ends = doc.inner_ends
    # byte offsets counted from one block to the next (Document.byte_offset indexes the whole page first)
    ascii_page = src.isascii()
    char_at = byte_at = 0
    for i in _scripts(doc.keys):
        start = inner_starts[i]
        end = inner_ends[i]
        if start <= 0 or end < start:
            continue
        if not is_json_ld(at.attr_value(doc, i, "type")):
            continue
        text = clean(src[start:end + 1])
        if not text:
            continue
        if not text.isascii() and _SURROGATE.search(text):
            text = _SURROGATE.sub("\ufffd", text)  # as Encoding.UTF8 writes them

        values, error = read_values(text)
        tag = doc.starts[i]
        if ascii_page:
            position = tag
        else:
            byte_at += len(src[char_at:tag].encode("utf-8", "surrogatepass"))
            char_at = tag
            position = byte_at
        if error is not None:
            errors.append(StructuredDataError(StructuredDataSource.JSON_LD, position, error))
        if values and (_LONE_SURROGATE_ESCAPE.search(text)
                       or "&" in text and _LONE_SURROGATE_ESCAPE.search(dec.decode(text, False))):
            values = [_fix_surrogates(v) for v in values]
        for value in values:
            _add(value, position, items, 0)
    return StructuredData(items, errors, doc.base())


EMPTY = StructuredData([], [], None)
