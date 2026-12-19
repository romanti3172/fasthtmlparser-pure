# Changelog

## 1.10.0 (2026-12-19)

- `Node.attributes()`: every attribute of a tag in source order as `Attribute` objects, as a browser reads them:
  `name` in lower case, `value` decoded, `body` as written, `has_value`; of a repeated name only the first one;
  `name, value = attribute` unpacks one. Empty for a comment, a doctype or an XML declaration.
- Forms: `Node.form()` (the form a tag is or belongs to, `form="id"` first), `Document.forms()` and `Node.forms()`;
  `Form` has `node`, `action` (absolute), `method`, `enctype`, `controls()` and `fields(submitter=None)`: the
  `(name, value)` pairs a browser sends, ready for `urllib.parse.urlencode` or `requests`.
- `Document.markdown()`, `Node.markdown()` and `html_to_markdown(html)`: HTML to Markdown (CommonMark with the GitHub
  tables, strikethrough and task lists), the output of z3l.FastHtmlParser's `Markdown()` char for char. Headings,
  lists (nested, numbered from `start`, task lists), definition lists, quotes, code spans and fenced code blocks with
  their language, links and images (absolute when the document has a URL, lazy images from `data-src`), GitHub tables
  with `colspan` / `rowspan` (layout tables as blocks); text is escaped only where Markdown would read it as its own.
  Keyword options `links=True`, `images=True`. One pass over the tags, linear time on any markup.
- `Document.sanitize()`, `Node.sanitize()` and `sanitize_html(html)`: an allowlist HTML sanitizer, the output of
  z3l.FastHtmlParser's `Sanitize()` char for char. Only the allowed tags, attributes, URL schemes and plain CSS
  properties are kept; event handlers, `srcdoc`, `script`, `style`, `template`, `svg`, `math` and the other tags whose
  content a browser does not read as HTML never are; the result is written anew (lower-case tags, quoted and escaped
  values, every element closed). Keyword options `allowed_tags`, `allowed_attributes`, `url_attributes`,
  `allowed_schemes`, `allowed_css_properties`, `removed_with_content` (sets that replace the defaults, exported as the
  `SANITIZE_*` frozensets), `allow_data_attributes`, `allow_data_images`, `absolute_urls`, `link_rel`. Linear time on
  any markup.
- `Document.json_ld()` and `json_ld(html, url=None)`: schema.org structured data from the
  `<script type="application/ld+json">` blocks, the results of z3l.FastHtmlParser's `JsonLd()`. `StructuredData` has
  `items` (arrays and `"@graph"` opened), `errors`, `find(type)`, `find_all(type)` (at any depth; the type compared
  without the schema.org prefix and the case) and `find_by_id(id)`; `StructuredItem` has `types` (prefix stripped),
  `id`, `source` (`StructuredDataSource.JSON_LD`), `position` (UTF-8 byte offset of the block), `value` (a dict with
  `int` / `Decimal` numbers), `to_json()` (numbers as written), `is_type()`, `has()` and the getters `get_string`,
  `get_strings`, `get_decimal` (a `Decimal` as .NET's decimal holds it, also from `"1 990,50"`), `get_url`,
  `get_urls` (absolute against the page), `get_item`, `get_items` (`{"@id"}` references followed). Broken blocks are
  read again with the usual mistakes put right (raw line breaks and bad escapes in strings, trailing commas,
  comments, CDATA, several objects in a block, a block escaped as HTML). The JSON reader accepts exactly what
  System.Text.Json accepts with the options of the .NET version (checked against it on 32,000 random blocks, and
  the whole of `json_ld()` on 14,000 random pages); plain JSON goes through the stdlib `json` (C), the rest through
  a reader of its own. No new dependency.
- `Document.article()` and `article(html, url=None)`: the main content of a page by the method of Mozilla's
  Readability, the results of z3l.FastHtmlParser's `Article()` char for char. `ReadableArticle` has `title`,
  `byline`, `excerpt`, `site_name`, `published_time`, `image` (JSON-LD first, then Open Graph, Twitter and Dublin Core
  meta tags, then the page), `language`, `content` (clean HTML written by the sanitizer, links and lazy images
  absolute), `text_content`, `markdown` and `length`. `Document.is_probably_readable()` and
  `is_probably_readable(html)` (keyword options `min_content_length=140`, `min_score=20.0`): Readability's quick test.
  The page is not changed and the text is counted in one pass: linear time on any markup. Checked against the .NET
  data on 613 pages and on the 130 test pages of Mozilla Readability.
- Links resolved as System.Uri shows them (`href`, `src`, `action`, Markdown, Sanitize, JSON-LD and Article): an
  escaped reserved char in a relative path stays escaped (`/wiki/New_Zealand%27s` keeps `%27`; it became `'`);
  non-ASCII chars that may not stand in an IRI (U+0080..U+009F, U+FFFD and the other specials, noncharacters,
  private use outside the query) stay percent-escaped, an IPv6 host keeps its brackets, and a control char in the
  fragment is kept as it is (it was `%0A`).
- A relative link that ends with an empty fragment (`#`, `page#`) keeps its `#` when it is resolved, as System.Uri
  does (it got the page's own fragment, or none).
- `href`, `src` and the form `action` resolve relative links that net/url refused as System.Uri does: with control
  chars, with a ':' in the first segment that ends no scheme (`java script:x`), with a lone `%` (`50%` -> `50%25`); and
  a path with a space keeps its parentheses (`/a b/c(d)`, not `c%28d%29`).
- Checked against z3l.FastHtmlParser (.NET) 1.9.2: `tools/conformance` (a copy of the tool of the .NET repository)
  writes `testdata/features`; `tests/test_conformance_features.py` compares the attributes, forms, `form()`, the
  Markdown, the sanitized HTML and the JSON-LD (every field) of 613 pages; `tests/test_jsonld.py` has the JSON-LD
  tests of the .NET version. `tests/test_markdown.py` has the Markdown unit and hardening tests of the .NET version
  and the saved Markdown of the test pages; `tests/test_sanitize.py` the sanitizer's (XSS vectors, hostile markup in
  linear time, random markup that must stay safe and give the same result when sanitized again). The data is not in
  the wheel or the sdist.
