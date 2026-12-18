# Changelog

## Unreleased

- `Node.attributes()`: every attribute of a tag in source order as `Attribute` objects, as a browser reads them:
  `name` in lower case, `value` decoded, `body` as written, `has_value`; of a repeated name only the first one;
  `name, value = attribute` unpacks one. Empty for a comment, a doctype or an XML declaration.
- Forms: `Node.form()` (the form a tag is or belongs to, `form="id"` first), `Document.forms()` and `Node.forms()`;
  `Form` has `node`, `action` (absolute), `method`, `enctype`, `controls()` and `fields(submitter=None)`: the
  `(name, value)` pairs a browser sends, ready for `urllib.parse.urlencode` or `requests`.
- Checked against z3l.FastHtmlParser (.NET) 1.9.2: `tools/conformance` (a copy of the tool of the .NET repository)
  writes `testdata/features`; `tests/test_conformance_features.py` compares the attributes, forms and `form()` of 613
  pages. The data is not in the wheel or the sdist.
