# fasthtmlparser-pure

[![CI](https://github.com/romanti3172/fasthtmlparser-pure/actions/workflows/ci.yml/badge.svg)](https://github.com/romanti3172/fasthtmlparser-pure/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/fasthtmlparser-pure.svg)](https://pypi.org/project/fasthtmlparser-pure/)

A fast HTML / XML parser for scraping, with **XPath 1.0** and **CSS selectors**, in **pure Python**: a port of
[z3l.FastHtmlParser](https://github.com/romanti3172/z3l.FastHtmlParser) with no compiled code and no dependencies. It
is built for extracting data, not for building a DOM: a page becomes a flat list of tags that hold only positions in
the source; text, attributes and entities are read when you ask for them.

It is **9x faster than BeautifulSoup with html.parser** (the other pure-Python option) and scrapes about as fast as
lxml, which is C. Where you can install compiled wheels, the Rust-backed
[`fasthtmlparser`](https://github.com/romanti3172/fasthtmlparser-py) is another 20x faster with **the same API**; this
package is for the places where you cannot: PyPy, Pyodide / the browser, restricted or embedded interpreters,
platforms without wheels, vendoring a single folder.

**[fasthtmlparser.com](https://fasthtmlparser.com)** · [Documentation](https://fasthtmlparser.com/docs) · [Benchmarks](#benchmarks) · [License](#license)

## Features

- **CSS selectors and XPath 1.0**: `doc.css(...)`, `doc.xpath(...)`, compiled and cached.
- **Text as a reader sees it**, attributes decoded, links made absolute.
- **Forms** as a browser submits them: `form.fields(None)`.
- **HTML to Markdown** with tables, lists and code blocks: `doc.markdown()`.
- **Article extraction** by the method of Mozilla's Readability: `doc.article()`.
- **HTML sanitizer** for untrusted markup: `doc.sanitize()`.
- **JSON-LD**: the schema.org products, prices and articles of a page: `doc.json_ld()`.
- **The same results** as the .NET original and the ports to [other languages](https://fasthtmlparser.com/#languages), checked on the same test pages.

## Install

```
pip install fasthtmlparser-pure
```

Python 3.10 or later, CPython or PyPy; no dependencies.

## Quick start

```python
import fasthtmlparser_pure as fh

html = '<article class="book"><h3><a href="b/1">A Light in the Attic</a></h3><p class="price">£51.77</p></article>'
doc = fh.parse(html, url="https://example.com/")

for book in doc.css("article.book"):
    link = book.css_first("h3 a")
    print(link.text, link.href, book.css_first("p.price").text)
print(doc.markdown())
```

## Documentation

- [Documentation](https://fasthtmlparser.com/docs) and [guides](https://fasthtmlparser.com/guides): HTML to Markdown, article
  extraction, JSON-LD.
- Try it without installing: [the tag tree, CSS and XPath of any page](https://fasthtmlparser.com/#try), [a page as Markdown for RAG](https://fasthtmlparser.com/html-to-markdown-for-rag).
- Below: [the API in one page](#the-api-in-one-page), [forms](#forms), [markdown](#markdown), [sanitize](#sanitize), [structured data (JSON-LD)](#structured-data-json-ld), [article extraction (Readability)](#article-extraction-readability),
  [benchmarks](#benchmarks).

## The API in one page

```python
import fasthtmlparser_pure as fh

doc = fh.parse(html, url="https://books.toscrape.com/")  # str or bytes; url resolves relative links

# CSS selectors, as querySelectorAll / querySelector
for pod in doc.css("article.product_pod"):
    title = pod.css_first("h3 a").attr("title")
    price = pod.css_first("p.price_color").text
    link = pod.css_first("h3 a").href          # absolute URL
ul.css("> li")                                 # the children of ul

# XPath 1.0
doc.xpath("//div[@class='card']//span[@class='price']")   # tags
doc.xpath_values("//a[contains(@href, '/product/')]/@href")
doc.xpath_value("//dt[.='Price']/following-sibling::dd[1]")
doc.xpath_value("count(//table//tr)")          # "12"

# compile once, reuse on any number of pages and threads
TITLES = fh.XPathQuery("//article//h3/a/@title")
TITLES.values(doc)
PRICES = fh.CssQuery("p.price_color")
PRICES.all(doc)

# search by name (any name, case-insensitive) and criteria, as in BeautifulSoup
pod = doc.find("article", class_="product_pod")
pod.find("p", class_="price_color").text
doc.find_all("a", attr=("rel", "next"))
doc.find("dt", text="Price").find_next_sibling("dd").text
doc.find("my-widget", id_starts_with="w-")
# criteria: class_, id, attr=(name, value), text, id_starts_with, text_starts_with, body, body_starts_with, source

# reading a tag
tag.name, tag.depth, tag.index, tag.pos   # pos: byte offsets in the UTF-8 source
tag.text              # visible text, entities decoded, whitespace collapsed
tag.text_line_breaks  # <br> and block elements -> new lines, <p> and headings -> paragraphs
tag.attr("data-src")  # decoded value, "" when missing; attr_raw(): as written
tag.attrs             # {"href": "...", "class": "..."}
tag.attributes()      # [Attribute], in source order: .name (lower case), .value (decoded), .body (as written),
                      #   .has_value; for name, value in tag.attributes(): ...
tag.href, tag.src     # absolute URLs; href_from(base) / src_from(base)
tag.mailto, tag.tel   # the address of a mailto: link, the number of a tel: link
tag.body, tag.outer_html, tag.source   # inner HTML, the whole element, the opening tag

# navigation
tag.parent, tag.children, tag.next_sibling, tag.previous_sibling, tag.next, tag.previous
tag.find_parent("table"), tag.find_next("h2"), tag.text_after_until("br")

# the whole document
len(doc), doc[0], doc[-1], list(doc)    # every tag, comments included
```

### Forms

A form and what a browser would send when it is submitted:

```python
form = doc.find("input", attr=("name", "username")).form()   # or doc.forms()[0], or form_tag.form()
form.action      # absolute URL: the action attribute, or the page URL
form.method      # "get" (the default), "post" or "dialog"
form.enctype     # "application/x-www-form-urlencoded" (the default), "multipart/form-data" or "text/plain"
form.controls()  # the input, select, textarea and button tags of the form, also outside it with form="id"
form.node        # the <form> tag

fields = form.fields()          # [(name, value), ...] in document order
fields = form.fields(button)    # with the submit button that is "clicked" (an ASP.NET postback often needs it)
requests.post(form.action, data=fields)              # or urllib.parse.urlencode(fields)
```

`fields()` follows the HTML standard: controls without a name and disabled ones (also inside `<fieldset disabled>`)
are left out; a checkbox or radio button is sent only when checked, with its value or `on` (of the radio buttons with
one name only the last checked one); a `select` sends its selected options (one without `multiple`: the last selected,
or the first enabled option when none is); an option without `value` sends its text; a `textarea` sends its text; line
breaks are sent as CR LF; text fields drop line breaks, `url` and `email` are trimmed; submit and image buttons are sent
only as the submitter (`name.x=0`, `name.y=0` for an image); file inputs are left out.

### Markdown

A page, or any part of it, as Markdown (CommonMark with the GitHub tables, strikethrough and task lists): for a
language model, a search index, a note to keep.

```python
doc = fh.parse(html, url="https://example.com/blog/post")

page = doc.markdown()                                  # the whole page
article = doc.find("article").markdown()               # one part of it
specs = doc.css_first("table.specs").markdown()        # "| Name | Value |\n| --- | --- |\n| ..."
text = doc.find("main").markdown(links=False, images=False)   # only the text and its structure

fh.html_to_markdown("<h2>Title</h2><p>Some <b>bold</b> text</p>")   # "## Title\n\nSome **bold** text"
```

- Headings, paragraphs, line breaks, emphasis, strikethrough, quotes, rules, nested lists (numbered from their `start`,
  task lists with checkboxes), definition lists, code spans, code blocks with their language (`class="language-…"`),
  links and images with their titles.
- A table of data becomes a GitHub table: `colspan` and `rowspan` keep the columns in place, and a table without a
  heading row gets an empty one. A table that only lays out a page (a table inside it, a single column,
  `role="presentation"`) is written as the blocks in its cells.
- Only what a browser shows: `head`, `script`, `style`, `noscript`, `template`, comments, `svg` and form controls are
  left out.
- Links and images are absolute when the document has a URL, the same addresses as `href` / `src` give. An image that
  a script loads on scroll is taken from `data-src`; a link without an address or with a script is written as its text.
- Text gets a backslash only where Markdown would read it as its own: `snake_case`, `2 * 3`, `[1]` and `AT&T` stay as
  they are; `*text*`, or a line that starts with `#`, `-` or `1.`, is escaped. Emphasis that Markdown would not take
  for emphasis (`**Note:**text`) gets an empty comment next to it, two lists in a row get different markers, a link
  around several blocks becomes a link in each of them.
- One pass over the parsed tags, linear time on any markup. Lines end with LF; the result has no line break at its
  start or end. `html_to_markdown("")` is `""`; `markdown()` of a tag with nothing to show is `""`.

The output is the one of z3l.FastHtmlParser (.NET), char for char (see below).

### Sanitize

Untrusted HTML (comments, posts, e-mails, scraped pages) made safe to put in a page: an allowlist sanitizer.

```python
fh.sanitize_html('<p onclick="steal()">Hi <script>alert(1)</script></p>')   # "<p>Hi </p>"

doc = fh.parse(html, url="https://example.com/post/1")    # relative links are made absolute
safe = doc.sanitize()                                     # the whole page
comment = doc.css_first("div.comment").sanitize(          # one part of it, with other options
    link_rel="nofollow noopener",                         # every kept link gets this rel
    allowed_tags=fh.SANITIZE_ALLOWED_TAGS | {"iframe"},   # video embeds
    removed_with_content=fh.SANITIZE_REMOVED_WITH_CONTENT - {"iframe"},
    allowed_attributes=fh.SANITIZE_ALLOWED_ATTRIBUTES - {"style"},
)
```

- Only the allowed tags, attributes, URL schemes (`http`, `https`, `mailto`, `tel`, relative) and CSS properties with
  plain values are kept. A tag that is not allowed is left out and its text stays; `script`, `style`, form controls,
  frames and media go with their content.
- Keyword options (all of `Document.sanitize()`, `Node.sanitize()` and `sanitize_html()`): `allowed_tags`,
  `allowed_attributes`, `url_attributes` (checked as URLs), `allowed_schemes`, `allowed_css_properties`,
  `removed_with_content`: sets of names that replace the defaults, the frozensets `fh.SANITIZE_ALLOWED_TAGS`,
  `SANITIZE_ALLOWED_ATTRIBUTES`, `SANITIZE_URL_ATTRIBUTES`, `SANITIZE_ALLOWED_SCHEMES`,
  `SANITIZE_ALLOWED_CSS_PROPERTIES`, `SANITIZE_REMOVED_WITH_CONTENT` (case is ignored); `allow_data_attributes=False`
  (`data-*`), `allow_data_images=False` (`data:image/png;...` in `img src`, never svg), `absolute_urls=True`,
  `link_rel=None` (the link's own `rel`, if allowed).
- Never kept, whatever the options say: event handlers (`on*`), `srcdoc`, `script`, `style`, `template`, `noscript`,
  `svg`, `math`, `base`, `meta`, `link` and the other tags whose content a browser does not read as HTML. Hidden schemes
  (`JaVaScRiPt:`, `jav&#x09;ascript:`, entities, control chars) are found; CSS with `url(`, `expression`, comments or
  escapes is dropped.
- The result is written anew: lower-case tags, attributes in double quotes, every text and value escaped, every
  element closed and the end tags a browser would imply written where it would imply them. On random broken markup a
  tokenizer finds only allowed tags and attributes in the result, and sanitizing it again changes nothing
  (`tests/test_sanitize.py`).
- One pass over the parsed tags, linear time on any markup (100,000 nested `<div>` included). `sanitize_html("")` is
  `""`; `Node.sanitize()` keeps the tag itself only when it is allowed.

The output is the one of z3l.FastHtmlParser's `Sanitize()` (.NET), char for char.

### Structured data (JSON-LD)

The `<script type="application/ld+json">` blocks of a page: the products, offers, breadcrumbs, articles and
organizations it describes for search engines (schema.org).

```python
data = fh.parse(html, url="https://shop.example.com/p/1").json_ld()   # or fh.json_ld(html, url)

product = data.find("Product")                     # at the top, in "@graph" or inside another item
if product is not None:
    offer = product.get_item("offers")
    print(product.get_string("name"), offer.get_decimal("price"), offer.get_string("priceCurrency"))
    print(product.get_url("image"))               # absolute with the page URL, from a string or an ImageObject

crumbs = data.find("BreadcrumbList")
for crumb in crumbs.get_items("itemListElement") if crumbs else []:
    print(crumb.get_string("name") or crumb.get_item("item").get_string("name"))
```

- `StructuredData`: `items` (the items at the top of the blocks, arrays and `"@graph"` opened), `errors`,
  `find(type)`, `find_all(type)` (at any depth, in the order of the page; the type is compared without the schema.org
  prefix and the case: `"product"` finds `"https://schema.org/Product"`, not `"ProductGroup"`), `find_by_id(id)`.
- `StructuredItem`: `types` (without the schema.org prefix), `id`, `source` (`StructuredDataSource.JSON_LD`),
  `position` (the UTF-8 byte offset of its `<script`, as `Node.pos`), `value` (the item as a dict, numbers as `int` or
  `Decimal`, as `json.loads(..., parse_float=Decimal)` gives it), `to_json()` (numbers as written, repeated names
  kept), `is_type(type)`, `has(property)` and the getters `get_string`, `get_strings`, `get_decimal`, `get_url`,
  `get_urls`, `get_item`, `get_items`.
- The getters take the different ways sites write one thing: `1990`, `"1990"` and `"1 990,50"` give the same
  `get_decimal()` (a `Decimal`, as .NET's decimal holds it), one value or an array of them, `{"@value": ...}`;
  `&amp;` in strings is decoded and strings are trimmed; `get_items()` and `get_url()` follow `{"@id": ...}`
  references to the item with that id. Read through them rather than through `value`.
- A block that is not JSON is read again with the usual mistakes put right: raw line breaks and bad escapes (`\'`)
  in strings, trailing commas and semicolons, comments, `<!-- -->` and CDATA, several objects in one block, the whole
  block escaped as HTML. What still fails is in `errors` (`source`, `position`, `message`); nothing is raised. The
  JSON reader accepts what System.Text.Json accepts with these options (no `NaN`, at most 64 deep), and a hostile
  block (100,000 `[`, a 1 MB string) is read in linear time.
- The items have the form of JSON-LD whatever the source: microdata and Open Graph will come as calls of their own.

The results are those of z3l.FastHtmlParser's `JsonLd()` (.NET): the items, every getter of every property,
`find_all()` and `find_by_id()`.

### Article extraction (Readability)

`article()` finds the main content of a page by the method of Mozilla's Readability (the reader view of Firefox): the
article without the menus, sidebars, comments, ads and footers around it, with its metadata.

```python
doc = fh.parse(html, url="https://example.com/news/2026/11/foxes")   # or fh.article(html, url)

if doc.is_probably_readable():                  # the quick test passes over lists and search pages
    article = doc.article()                     # None when no text was found
    if article is not None:
        print(article.title, article.byline, article.published_time)
        markdown = article.markdown             # for a language model
        clean = article.content                 # clean HTML, safe to show
```

- `ReadableArticle`: `title`, `byline`, `excerpt`, `site_name`, `published_time`, `image` from JSON-LD, Open Graph,
  Twitter and Dublin Core metadata, or from the page itself (`<title>` without the site name, a byline, the first
  paragraph); `language` from `<html lang>`. A field the page does not give is `None`.
- `content` is the article as clean HTML, written by the sanitizer: paragraphs, headings, lists, tables of data,
  links, images (lazy ones from `data-src`) and code, absolute with the page URL; `markdown` and `text_content` are
  made from it (once, when first read), `length` is `len(text_content)`.
- `is_probably_readable(*, min_content_length=140, min_score=20.0)` (Readability's `isProbablyReaderable`): enough
  paragraphs of shown text outside the parts that look like sidebars; much faster than `article()`.
  `fh.is_probably_readable(html)` takes a string.
- The page is not changed: what Readability removes is marked in the tag list and the text is counted in one pass;
  linear time on any markup. JSON-LD is read by `json_ld()`, but `{"@id"}` references are not followed for the
  metadata, as in Readability: the publisher they lead to is often the company rather than the site.

The results are those of z3l.FastHtmlParser's `Article()` (.NET), every field char for char; on the 130 test pages of
Mozilla Readability the text of the article matches Mozilla's expected one at 0.99 (mean F1 by words), and 498 of 502
metadata fields are the same, as in .NET.

To use the Rust package where it is installed and this one elsewhere:

```python
try:
    import fasthtmlparser as fh
except ImportError:
    import fasthtmlparser_pure as fh
```

A missing tag is `None`, a missing value is `""`. An invalid selector raises `fh.CssSelectorError`, an invalid XPath
expression `fh.XPathError` (both are `ValueError`s); `xpath()` on an expression that gives a number or string raises
`XPathError` too (use `xpath_value`). The string methods compile and cache queries. A `Node` keeps its document alive,
nodes compare equal when they are the same tag, and are hashable. Documents and compiled queries are read-only and can
be shared between threads. Type stubs are included.

CSS: type, `*`, `#id`, `.class`, attribute selectors with all operators and the `i` / `s` flags, the four combinators,
selector lists, `:first-child`, `:last-child`, `:only-child`, `:*-of-type`, `:nth-child(An+B [of S])` and its relatives,
`:not()`, `:is()`, `:where()`, `:has()`, `:empty`, `:root`, `:scope`, `:link`, `:checked`, `:disabled`, `:enabled`,
`:required`, `:optional`, `:contains("text")`. XPath: all axes except namespace, predicates, `|`, the operators and all
XPath 1.0 functions, plus `ends-with()`, `lower-case()`, `upper-case()`. HTML rules apply: names are case-insensitive,
the string-value of an element is its visible text, attribute values and text are decoded. HTML5 optional end tags
(`<li>`, `<p>`, `<td>`, `<option>` without end tags) give the same elements as in a browser; there is no full HTML5
tree construction (no implied `<tbody>` or `<html>`), and documents are read-only.

## Same results as the .NET version

`tests/test_conformance.py` runs the conformance data of the other ports: on 121 pages (fixtures, broken markup,
cut-off pages, CR LF, 600-deep nesting, ...) every tag's name, position, text, text with line breaks, attributes,
navigation and links, and 569 XPath / CSS queries on the document and from three tags of each page, must give exactly
what z3l.FastHtmlParser (.NET) gives. `tests/test_conformance_features.py` does the same for `attributes()`, the
forms, `form()`, `markdown()` (of the page, with and without links and images, of `html_to_markdown()` and of the
first six blocks of each page), `sanitize()` (with the default options and two other sets, of `sanitize_html()` and
of the same blocks), `json_ld()` (the items, every getter of every property, the errors, `find_all()` and
`find_by_id()`), `article()` (every field) and `is_probably_readable()` on those pages and on 492 more (the HTML snippets of the .NET feature tests): the data in
`testdata/features` is written by `tools/conformance` (see its README). `article()` is also checked on the 130 test
pages of Mozilla Readability, which are not in the repository: clone github.com/mozilla/readability and set
`FHP_READABILITY_PAGES` to its `test/test-pages` (CI does). `tests/test_api.py` is the test suite of the Rust-backed package, unchanged.

## Benchmarks

`python bench/bench.py` (Python 3.14, AMD Ryzen 7 3800X, Windows; [`bench-results.md`](https://github.com/romanti3172/fasthtmlparser-pure/blob/main/bench-results.md)). Every
library must extract the same records before anything is timed. The first two columns are pure Python; the others are
C or Rust, for reference.

Parse a page:

| Page | fasthtmlparser-pure | BeautifulSoup (html.parser) | lxml | selectolax (lexbor) | fasthtmlparser (Rust) |
|---|---:|---:|---:|---:|---:|
| quotes, 11 KB | 577 μs | 5,488 μs | 486 μs | 96 μs | 21 μs |
| laptops, 38 KB | 1,724 μs | 15,287 μs | 1,554 μs | 349 μs | 67 μs |
| books, 51 KB | 2,081 μs | 18,907 μs | 1,563 μs | 309 μs | 70 μs |
| books x10, 510 KB | 19,792 μs | 188,407 μs | 15,169 μs | 3,417 μs | 727 μs |
| books without `</li>` `</p>` | 2,839 μs | 17,465 μs | 1,511 μs | 231 μs | 70 μs |

Scrape a page: parse and extract the records (books: 20 × title, price, rating; quotes: 10 × text, author, tags).

| Task | fasthtmlparser-pure | BeautifulSoup (html.parser) | lxml / parsel | selectolax | fasthtmlparser (Rust) |
|---|---:|---:|---:|---:|---:|
| 20 books, `find` | 2,610 μs | | | | 138 μs |
| 20 books, CSS | 2,827 μs | 22,535 μs | parsel 2,552 μs | 579 μs | |
| 20 books, XPath | 3,906 μs | | lxml 2,778 μs | | |
| 10 quotes | 949 μs | 6,770 μs | parsel 1,057 μs | 282 μs | 66 μs |

HTML to Markdown (`python bench/bench_markdown.py`): parse the page and convert it, against the pure-Python
converters markdownify (on BeautifulSoup) and html2text; peak memory of one conversion as tracemalloc sees it.

| Page | fasthtmlparser-pure | markdownify (BeautifulSoup, html.parser) | markdownify (BeautifulSoup, lxml) | html2text |
|---|---:|---:|---:|---:|
| quotes, 11 KB | 2.8 ms, 64 KB | 9.7 ms (3.5x), 223 KB | 8.6 ms (3.1x), 216 KB | 5.5 ms (2.0x), 28 KB |
| laptops, 38 KB | 5.3 ms, 121 KB | 24.1 ms (4.6x), 578 KB | 21.9 ms (4.1x), 547 KB | 13.5 ms (2.5x), 41 KB |
| books, 51 KB | 8.1 ms, 183 KB | 32.3 ms (4.0x), 684 KB | 25.9 ms (3.2x), 617 KB | 19.4 ms (2.4x), 62 KB |
| books x10, 510 KB | 72.7 ms, 1.8 MB | 320 ms (4.4x), 6.4 MB | (lxml stops at the first `</html>`) | 194 ms (2.7x), 0.6 MB |

html2text streams the page through `html.parser` and keeps only its output, so it needs less memory.

Sanitize (`python bench/bench_sanitize.py`): from the HTML string to the safe HTML string, parsing included, with the
same allowlist for all, against bleach (pure Python, on html5lib) and nh3 (native: the Rust crate ammonia).

| Page | fasthtmlparser-pure | bleach (html5lib) | nh3 (Rust ammonia) |
|---|---:|---:|---:|
| a comment, 1 KB | 0.27 ms, 9 KB | 2.1 ms (7.6x), 33 KB | 0.12 ms (0.45x) |
| quotes, 11 KB | 2.5 ms, 91 KB | 11.9 ms (4.8x), 214 KB | 0.62 ms (0.25x) |
| laptops, 38 KB | 6.4 ms, 215 KB | 26.1 ms (4.1x), 500 KB | 1.4 ms (0.22x) |
| books, 51 KB | 7.2 ms, 312 KB | 34.7 ms (4.8x), 746 KB | 1.7 ms (0.23x) |
| books x10, 510 KB | 82 ms, 3.1 MB | 351 ms (4.3x), 7.5 MB | 31 ms (0.37x) |

Peak memory of one call as tracemalloc sees it; nh3's own (Rust) memory is not visible to it, so it is left out.
bleach keeps the text of scripts as text; nh3 and this package drop it.

JSON-LD (`python bench/bench_jsonld.py`): from the HTML string to the data, against extruct (its JSON-LD extractor
only) and BeautifulSoup + `json.loads`; `json_ld()` also repairs blocks, opens `"@graph"` and makes the items.

| Page | fasthtmlparser-pure | extruct (JSON-LD, lxml) | BeautifulSoup (lxml) + json |
|---|---:|---:|---:|
| books product + a shop's JSON-LD, 10 KB | 0.61 ms, 29 KB | 0.51 ms (0.84x) | 3.7 ms (6.1x), 116 KB |
| BBC News front page, 374 KB | 9.3 ms, 396 KB | 11.2 ms (1.2x) | 43.4 ms (4.7x), 2.5 MB |
| Engadget article, 341 KB | 10.7 ms, 1.7 MB | 11.2 ms (1.0x) | 66.9 ms (6.3x), 2.3 MB |
| Nike product page, 797 KB | 15.9 ms, 2.3 MB | 21.5 ms (1.3x) | 76.2 ms (4.8x), 3.9 MB |
| Wikipedia article, 172 KB | 10.5 ms, 1.2 MB | 8.1 ms (0.77x) | 55.4 ms (5.3x), 2.1 MB |

extruct parses the page with lxml (C), whose memory tracemalloc does not see, so its memory is left out. On five
more pages (The Guardian, The New York Times, The Verge, Wikipedia, a schema.org test page: blocks wrapped in CDATA,
as Mozilla Readability's test pages have them) only `json_ld()` reads the data: extruct raises `JSONDecodeError` and
`json.loads` finds nothing. The third-party pages are not in the repository (`--pages <dir>`).

Article (`python bench/bench_article.py <mozilla/readability>/test/test-pages`): from the HTML string to the article,
on the 130 test pages of Mozilla Readability, against readability-lxml and trafilatura (both on lxml, C) and
readabilipy in its pure-Python mode (the other one runs Readability.js in Node).

| Mozilla's test pages | fasthtmlparser-pure | readability-lxml | trafilatura | readabilipy (pure Python) |
|---|---:|---:|---:|---:|
| all 130 pages, 24.5 MB | 3.10 s | 11.5 s (3.7x) | 6.52 s (2.1x) | 48.4 s (16x) |
| median page | 17.5 ms, 518 KB | 49.3 ms (2.8x) | 31.9 ms (1.8x) | 255 ms (15x), 1.5 MB |
| Ars Technica, 54 KB | 8.8 ms, 322 KB | 38.3 ms (4.4x) | 20.4 ms (2.3x) | 168 ms (19x), 783 KB |
| Wikipedia, 238 KB | 110 ms, 2.4 MB | 290 ms (2.6x) | 182 ms (1.7x) | 930 ms (8.5x), 3.9 MB |
| New York Times, 301 KB | 31.0 ms, 1.2 MB | 81.9 ms (2.6x) | 77.3 ms (2.5x) | 719 ms (23x), 3.9 MB |
| The Guardian, 1.1 MB | 30.3 ms, 844 KB | 217 ms (7.2x) | 59.1 ms (2.0x) | 499 ms (16x), 7.5 MB |
| yahoo-2, 1.6 MB (the largest) | 46 ms, 1.5 MB | 296 ms (6.4x) | 275 ms (5.9x) | 2,224 ms (48x), 13.2 MB |

Peak memory of one call as tracemalloc sees it; the lxml-based libraries keep most of theirs in the C heap of lxml,
which it does not see, so it is left out (see [`bench-results.md`](https://github.com/romanti3172/fasthtmlparser-pure/blob/main/bench-results.md)).

## Development

```
python -m venv .venv && .venv/Scripts/activate   # or . .venv/bin/activate
pip install -e . pytest
python -m pytest
```

`tools/gen.py` rebuilds the tag list and the HTML5 entity table (`fasthtmlparser_pure/_tables.py`) from the C# sources.

## License

**Source-available.** Free for individuals and for companies with fewer than 100 people and under about USD 1 million
annual revenue, commercial use included. Larger organizations pay once: USD 1,000 for every z3l library, all versions
([commercial license](https://github.com/romanti3172/z3l.FastHtmlParser/blob/main/COMMERCIAL-LICENSE.md),
[pricing](https://fasthtmlparser.com/#pricing)).

The free part is the [PolyForm Small Business License 1.0.0](https://polyformproject.org/licenses/small-business/1.0.0)
(SPDX `PolyForm-Small-Business-1.0.0`) with additional permissions: see [LICENSE.md](LICENSE.md). It is not an
OSI open-source license.
