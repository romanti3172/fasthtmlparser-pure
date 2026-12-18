"""JsonLd() written as tools/conformance/Features.cs writes it, for the conformance test and the cross-checks."""

import json

from fasthtmlparser_pure._json import pairs_of

# numbers as text, objects as lists of pairs (the order of properties counts)
AS_TEXT = dict(parse_float=lambda s: ("n", s), parse_int=lambda s: ("n", s), object_pairs_hook=list)


class Raw(str):
    """JSON text put in as it is."""


def write(x):
    if isinstance(x, Raw):
        return str(x)
    if isinstance(x, str):
        return json.dumps(x, ensure_ascii=False)
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, int):
        return str(x)
    if isinstance(x, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + write(v) for k, v in x.items()) + "}"
    return "[" + ",".join(write(v) for v in x) + "]"


def _decimal(d):
    return None if d is None else format(d, "f")


def _short(item):
    return {"types": item.types, "id": item.id, "value": Raw(item.to_json())}


def _ordinal(s):
    return s.encode("utf-16-be", "surrogatepass")


def _collect(value, types, ids, depth):
    if depth > 64:
        return
    if isinstance(value, list):
        for v in value:
            _collect(v, types, ids, depth + 1)
        return
    if not isinstance(value, dict):
        return
    for name, v in pairs_of(value):
        if name == "@type":
            if type(v) is str:
                types.add(v)
            elif isinstance(v, list):
                types.update(t for t in v if type(t) is str)
        elif name == "@id" and type(v) is str:
            ids.add(v)
        else:
            _collect(v, types, ids, depth + 1)


def dump(data):
    """The jsonLd field of the feature data, as JSON text."""
    items = []
    for item in data.items:
        getters = {}
        for name, _ in pairs_of(item._value):
            if name in getters:
                continue
            getters[name] = {
                "string": item.get_string(name),
                "strings": item.get_strings(name),
                "decimal": _decimal(item.get_decimal(name)),
                "url": item.get_url(name),
                "urls": item.get_urls(name),
                "items": [_short(i) for i in item.get_items(name)],
            }
        items.append({"types": item.types, "id": item.id, "position": item.position, "value": Raw(item.to_json()),
                      "getters": getters})
    types, ids = set(), set()
    for item in data.items:
        _collect(item._value, types, ids, 0)
    find = {t: [_short(i) for i in data.find_all(t)] for t in sorted(types, key=_ordinal)}
    by_id = {}
    for i in sorted(ids, key=_ordinal):
        found = data.find_by_id(i)
        by_id[i] = None if found is None else _short(found)
    return write({"items": items, "errors": [e.position for e in data.errors], "findAll": find, "findById": by_id})
