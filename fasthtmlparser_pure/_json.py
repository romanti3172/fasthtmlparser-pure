"""A JSON reader that accepts and rejects what System.Text.Json's Utf8JsonReader does with the options of JsonLd():
trailing commas allowed, comments skipped, a depth of at most 64, several values one after another, no NaN or
Infinity. The values keep what the page wrote: the text of numbers, the order of properties and repeated ones.

A value is a dict (an object; JsonObject when a name is repeated, which also keeps every pair), a list, a str, a
Number (the text of a JSON number, a str subclass), True, False or None.

The stdlib json module (C) reads the blocks that are plain JSON; a block it refuses, or one that may be deeper than
64, is read again here, which also gives the values read before the mistake and a message.
"""

import json
import re
from decimal import Decimal
from json.decoder import scanstring

MAX_DEPTH = 64
_WS = " \t\n\r"
# what may follow a number (Utf8JsonReader's JsonConstants.Delimiters)
_DELIMITERS = frozenset(",}] \n\r\t/")
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?")
_SKIP_WS = re.compile(r"[ \t\n\r]*")


class Number(str):
    """A JSON number as the page wrote it ("1.50", "1e3", "-0")."""

    __slots__ = ()


class JsonObject(dict):
    """An object with a repeated name: as a dict the last value wins (as System.Text.Json's TryGetProperty), and
    `pairs` keeps every (name, value) in order (as EnumerateObject)."""

    __slots__ = ("pairs",)


def _object(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        d = JsonObject(d)
        d.pairs = pairs
    return d


def pairs_of(obj):
    """The properties of an object in order, repeated names included."""
    return obj.pairs if type(obj) is JsonObject else obj.items()


def _constant(name):
    raise ValueError(name)


_DECODER = json.JSONDecoder(object_pairs_hook=_object, parse_float=Number, parse_int=Number,
                            parse_constant=_constant, strict=True)
_raw_decode = _DECODER.raw_decode


class JsonError(ValueError):
    pass


def read(text):
    """The values of the text, and None; or, when it is not JSON, those read before the mistake and a message."""
    fast = _read_fast(text)
    if fast is not None:
        return fast, None
    return _Reader(text).read_all()


def _read_fast(text):
    """The values when the stdlib reads the whole text and the result is within the depth; otherwise None."""
    values = []
    i = 0
    n = len(text)
    ws = _WS
    try:
        while True:
            while i < n and text[i] in ws:
                i += 1
            if i == n:
                break
            if text[i] == "/":
                return None  # a comment
            value, i = _raw_decode(text, i)
            if type(value) is Number and i < n and text[i] not in _DELIMITERS:
                return None  # "01", "1x": Utf8JsonReader wants a delimiter after a number
            values.append(value)
    except (ValueError, RecursionError):
        return None
    if text.count("{") + text.count("[") > MAX_DEPTH:
        for value in values:
            if not _within_depth(value):
                return None
    return values


def _within_depth(value):
    stack = [(value, 1)]
    while stack:
        v, depth = stack.pop()
        if type(v) is list:
            if depth > MAX_DEPTH:
                return False
            stack.extend((x, depth + 1) for x in v if type(x) is list or isinstance(x, dict))
        elif isinstance(v, dict):
            if depth > MAX_DEPTH:
                return False
            stack.extend((x, depth + 1) for _, x in pairs_of(v) if type(x) is list or isinstance(x, dict))
    return True


class _Reader:
    """Utf8JsonReader with AllowTrailingCommas, CommentHandling.Skip, MaxDepth 64 and AllowMultipleValues, followed
    as JsonElement.ParseValue reads: one whole value at a time."""

    __slots__ = ("s", "n", "i")

    def __init__(self, text):
        self.s = text
        self.n = len(text)
        self.i = 0

    def read_all(self):
        values = []
        try:
            while True:
                self._trivia()
                if self.i >= self.n:
                    return values, None
                values.append(self._value(0))
        except JsonError as e:
            return values, str(e)

    def _fail(self, what):
        s = self.s
        line = s.count("\n", 0, self.i)
        column = self.i - (s.rfind("\n", 0, self.i) + 1)
        raise JsonError(f"{what} LineNumber: {line} | BytePositionInLine: {column}.")

    def _trivia(self):
        """Skips whitespace and comments."""
        s, n = self.s, self.n
        i = self.i
        while True:
            i = _SKIP_WS.match(s, i).end()
            if i >= n or s[i] != "/":
                break
            self.i = i
            nxt = s[i + 1] if i + 1 < n else ""
            if nxt == "*":
                end = s.find("*/", i + 2)
                if end < 0:
                    self.i = n
                    self._fail("Expected end of comment, but instead reached end of data.")
                i = end + 2
            elif nxt == "/":
                j = i + 2
                while j < n and s[j] not in "\n\r":
                    if s[j] in "  ":
                        self.i = j
                        self._fail("'\\u2028' and '\\u2029' are not allowed in a single-line comment.")
                    j += 1
                i = j
            else:
                self.i = i + 1
                self._fail("Cannot read the comment: '/' is not followed by '*' or '/'.")
        self.i = i

    def _value(self, depth):
        s, n = self.s, self.n
        i = self.i
        c = s[i]
        if c == "{":
            return self._object(depth)
        if c == "[":
            return self._array(depth)
        if c == '"':
            try:
                text, self.i = scanstring(s, i + 1, True)
            except ValueError as e:
                self._fail(f"Invalid string: {e.msg}.")
            return text
        if c == "-" or "0" <= c <= "9":
            m = _NUMBER.match(s, i)
            if m is None:
                self._fail("Invalid number.")
            end = m.end()
            if end < n and s[end] not in _DELIMITERS:
                self.i = end
                self._fail(f"'{s[end]}' is invalid within a number, immediately after a sign character, decimal "
                           "point, 'e', or 'E'. Expected a digit ('0'-'9').")
            self.i = end
            return Number(m.group())
        for literal, value in (("true", True), ("false", False), ("null", None)):
            if c == literal[0]:
                if s.startswith(literal, i):
                    self.i = i + len(literal)
                    return value
                self._fail(f"'{literal}' is invalid.")
        self._fail(f"'{c}' is an invalid start of a value.")

    def _open(self, depth):
        if depth >= MAX_DEPTH:
            self._fail(f"The maximum configured depth of {MAX_DEPTH} has been exceeded.")
        self.i += 1
        self._trivia()
        if self.i >= self.n:
            self._fail("Expected a value or the end of the container, but reached end of data.")

    def _object(self, depth):
        self._open(depth)
        s = self.s
        pairs = []
        if s[self.i] == "}":
            self.i += 1
            return {}
        while True:
            if s[self.i] != '"':
                self._fail(f"'{s[self.i]}' is an invalid start of a property name. Expected a '\"'.")
            try:
                name, i = scanstring(s, self.i + 1, True)
            except ValueError as e:
                self._fail(f"Invalid property name: {e.msg}.")
            i = _SKIP_WS.match(s, i).end()  # no comment between a name and its ':'
            if i >= self.n or s[i] != ":":
                self.i = i
                self._fail("Expected ':' after a property name.")
            self.i = i + 1
            self._trivia()
            if self.i >= self.n:
                self._fail("Expected a value, but reached end of data.")
            pairs.append((name, self._value(depth + 1)))
            self._trivia()
            if self.i >= self.n:
                self._fail("Expected ',' or '}', but reached end of data.")
            c = s[self.i]
            if c == "}":
                self.i += 1
                return _object(pairs)
            if c != ",":
                self._fail(f"'{c}' is invalid after a value. Expected either ',', '}}', or ']'.")
            self.i += 1
            self._trivia()
            if self.i >= self.n:
                self._fail("Expected a property name or '}', but reached end of data.")
            if s[self.i] == "}":  # a trailing comma
                self.i += 1
                return _object(pairs)

    def _array(self, depth):
        self._open(depth)
        s = self.s
        items = []
        if s[self.i] == "]":
            self.i += 1
            return items
        while True:
            items.append(self._value(depth + 1))
            self._trivia()
            if self.i >= self.n:
                self._fail("Expected ',' or ']', but reached end of data.")
            c = s[self.i]
            if c == "]":
                self.i += 1
                return items
            if c != ",":
                self._fail(f"'{c}' is invalid after a value. Expected either ',', '}}', or ']'.")
            self.i += 1
            self._trivia()
            if self.i >= self.n:
                self._fail("Expected a value or ']', but reached end of data.")
            if s[self.i] == "]":  # a trailing comma
                self.i += 1
                return items


# ----- writing -----

def write(value):
    """The value as compact JSON: numbers as they were written, repeated names kept."""
    out = []
    _write(value, out)
    return "".join(out)


def _write(v, out):
    t = type(v)
    if t is Number:
        out.append(v)
    elif t is str:
        out.append(json.dumps(v, ensure_ascii=False))
    elif t is list:
        out.append("[")
        for k, x in enumerate(v):
            if k:
                out.append(",")
            _write(x, out)
        out.append("]")
    elif isinstance(v, dict):
        out.append("{")
        for k, (name, x) in enumerate(pairs_of(v)):
            if k:
                out.append(",")
            out.append(json.dumps(name, ensure_ascii=False))
            out.append(":")
            _write(x, out)
        out.append("}")
    elif v is True:
        out.append("true")
    elif v is False:
        out.append("false")
    else:
        out.append("null")


def to_python(v):
    """The value as plain Python, as json.loads(text, parse_float=Decimal) gives it: dict (the last of a repeated
    name wins), list, str, int, Decimal, bool, None."""
    t = type(v)
    if t is Number:
        if "." in v or "e" in v or "E" in v or len(v) > 4000:
            return Decimal(v)
        return int(v)
    if t is list:
        return [to_python(x) for x in v]
    if isinstance(v, dict):
        return {name: to_python(x) for name, x in v.items()}
    return v
