"""Forms: the form a tag belongs to and the name / value pairs a browser sends when it is submitted. The functions
take the document and the index of a tag."""

from . import _attrs as at
from . import _decode as dec
from . import _links
from ._chars import SPACE
from ._parser import NAMES
from ._query import Query

FORM = NAMES.index("form")
INPUT = NAMES.index("input")
SELECT = NAMES.index("select")
TEXTAREA = NAMES.index("textarea")
BUTTON = NAMES.index("button")
OPTION = NAMES.index("option")
OPTGROUP = NAMES.index("optgroup")
FIELDSET = NAMES.index("fieldset")
LEGEND = NAMES.index("legend")
CONTROLS = (INPUT, SELECT, TEXTAREA, BUTTON)

# input types whose value is sent as written; other types are text fields, which drop line breaks
_RAW_VALUE_TYPES = frozenset(("hidden", "checkbox", "radio", "number", "range", "color", "date", "month", "week",
                              "time", "datetime-local"))
_TEXT_TYPES = frozenset(("", "text", "search", "tel", "password"))
_FORM_QUERY = Query.of("form", {})
_OPTION_QUERY = Query.of("option", {})


def _value(d, i, name):
    return at.attr_value(d, i, name)


def _lower_trimmed(d, i, name):
    """The decoded value of the attribute, trimmed (.NET whitespace) and in lower case."""
    return _value(d, i, name).strip(SPACE).lower()


def owner(d, i):
    """The form owner of a tag, as a browser finds it (the form attribute first, then the nearest enclosing form),
    or -1."""
    if d.keys[i] in CONTROLS and at.has_attribute(d, i, "form"):
        form_id = _value(d, i, "form")
        if not form_id:
            return -1
        r = Query.of(None, {"id": form_id}).scan(d, 0, float("inf"), True)
        return r[0] if r and d.keys[r[0]] == FORM else -1
    keys, parents = d.keys, d.parents
    p = parents[i]
    while p >= 0:
        if keys[p] == FORM:
            return p
        p = parents[p]
    return -1


def form_of(d, i):
    """The form of a tag: the tag itself when it is a <form>, else its form owner; -1 when there is none."""
    return i if d.keys[i] == FORM else owner(d, i)


def forms(d, start, end):
    """The <form> tags between the tag indexes start and end (the source position end), in document order."""
    return _FORM_QUERY.scan(d, start, end, False)


def action(d, i):
    return _links.correct_link(at.attr_raw(d, i, "action"), d.url, d.base())


def method(d, i):
    m = _lower_trimmed(d, i, "method")
    return m if m == "post" or m == "dialog" else "get"


def enctype(d, i):
    e = _lower_trimmed(d, i, "enctype")
    return e if e == "multipart/form-data" or e == "text/plain" else "application/x-www-form-urlencoded"


def controls(d, form):
    """The controls of the form in document order: the input, select, textarea and button tags inside it, and those
    outside it that name it with form="id"."""
    keys = d.keys
    return [i for i in range(len(keys)) if keys[i] in CONTROLS and owner(d, i) == form]


def fields(d, form, submitter):
    """The name / value pairs a browser sends when the form is submitted, in document order (see Form.fields)."""
    ctrls = controls(d, form)
    out = []
    keys = d.keys

    # radio buttons with one name: only the last checked one is checked
    checked_radios = {}
    for c in ctrls:
        if keys[c] == INPUT and _input_type(d, c) == "radio" and at.has_attribute(d, c, "checked"):
            checked_radios[_value(d, c, "name")] = c

    for c in ctrls:
        if _is_disabled(d, c):
            continue
        name = _value(d, c, "name")
        key = keys[c]
        if key == INPUT:
            typ = _input_type(d, c)
            if typ == "image":
                if c == submitter:
                    _add(out, name + ".x" if name else "x", "0")
                    _add(out, name + ".y" if name else "y", "0")
            elif typ == "submit":
                if c == submitter and name:
                    _add(out, name, _value(d, c, "value"))
            elif typ in ("reset", "button", "file"):
                pass
            elif typ == "checkbox" or typ == "radio":
                if not name or not at.has_attribute(d, c, "checked"):
                    continue
                if typ == "radio" and checked_radios[name] != c:
                    continue
                _add(out, name, _value(d, c, "value") if at.has_attribute(d, c, "value") else "on")
            elif name:
                _add(out, name, _input_value(d, c, typ))
        elif key == BUTTON:
            if c == submitter and name and _button_type(d, c) == "submit":
                _add(out, name, _value(d, c, "value"))
        elif key == SELECT:
            if name:
                _add_selected(d, out, c, name)
        elif key == TEXTAREA:
            if name:
                _add(out, name, _textarea_value(d, c))
    return out


def _input_type(d, i):
    return _lower_trimmed(d, i, "type")


def _button_type(d, i):
    t = _lower_trimmed(d, i, "type")
    return t if t == "reset" or t == "button" else "submit"


def _input_value(d, i, typ):
    """The value of an input as a browser sanitizes it: text fields drop line breaks, url and email also trim."""
    value = _value(d, i, "value")
    if typ in _TEXT_TYPES:
        return _strip_line_breaks(value)
    if typ == "url" or typ == "email":
        return _strip_line_breaks(value).strip(" \t\n\f\r")
    # an unknown type is a text field
    return value if typ in _RAW_VALUE_TYPES else _strip_line_breaks(value)


def _strip_line_breaks(s):
    if "\r" not in s and "\n" not in s:
        return s
    return s.replace("\r", "").replace("\n", "")


def _textarea_value(d, i):
    """The text of a textarea: character references decoded, a line break right after the start tag dropped."""
    # the content as written (body trims it); the decoder makes line breaks LF
    start = d.inner_starts[i]
    end = d.inner_ends[i]
    if start <= 0 or end <= 0:
        return ""
    text = dec.decode(d.src[start:end + 1], False)
    return text[1:] if text.startswith("\n") else text


def _add_selected(d, out, select, name):
    options = _OPTION_QUERY.scan(d, select + 1, d.ends[select], False)

    def option_value(o):
        return _value(d, o, "value") if at.has_attribute(d, o, "value") else d.text_of(o)

    if at.has_attribute(d, select, "multiple"):
        for o in options:
            if at.has_attribute(d, o, "selected") and not _is_disabled_option(d, o):
                _add(out, name, option_value(o))
        return

    # one option at most: the last selected one; with none, a drop-down (display size 1) selects the first enabled one
    chosen = -1
    for o in options:
        if at.has_attribute(d, o, "selected"):
            chosen = o
    if chosen < 0 and _display_size(d, select) == 1:
        for o in options:
            if not _is_disabled_option(d, o):
                chosen = o
                break
    if chosen >= 0 and not _is_disabled_option(d, chosen):
        _add(out, name, option_value(chosen))


def _display_size(d, select):
    """The size attribute as int.TryParse reads it (optional sign, ASCII digits, 32 bits); 1 when it is not a
    positive number."""
    s = _value(d, select, "size").strip(SPACE)
    digits = s[1:] if s[:1] in ("+", "-") else s
    if not digits or not digits.isascii() or not digits.isdigit():
        return 1
    size = int(s)
    return size if 0 < size <= 0x7FFFFFFF else 1


def _is_disabled_option(d, option):
    if at.has_attribute(d, option, "disabled"):
        return True
    parent = d.parents[option]
    return parent >= 0 and d.keys[parent] == OPTGROUP and at.has_attribute(d, parent, "disabled")


def _is_disabled(d, control):
    """disabled, or inside a <fieldset disabled> but not inside the first <legend> of that fieldset."""
    if at.has_attribute(d, control, "disabled"):
        return True
    keys, parents = d.keys, d.parents
    child = control
    parent = parents[control]
    while parent >= 0:
        if keys[parent] == FIELDSET and at.has_attribute(d, parent, "disabled") and _first_legend(d, parent) != child:
            return True
        child = parent
        parent = parents[parent]
    return False


def _first_legend(d, fieldset):
    """The first child of the fieldset that is a <legend>, or -1."""
    keys, depths, ends = d.keys, d.depths, d.ends
    depth = depths[fieldset] + 1
    end = ends[fieldset]
    i = fieldset + 1
    while i < len(keys) and ends[i] <= end:
        if depths[i] == depth and keys[i] == LEGEND:
            return i
        i += 1
    return -1


def _add(out, name, value):
    """Adds a name / value pair with line breaks as CR LF, as a browser sends them."""
    out.append((_normalize_line_breaks(name), _normalize_line_breaks(value)))


def _normalize_line_breaks(s):
    if "\r" not in s and "\n" not in s:
        return s
    return s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
