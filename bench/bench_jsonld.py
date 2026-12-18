"""JSON-LD of a page: fasthtmlparser_pure (json_ld(): parse + read the blocks + make the items, pure Python) against
extruct (its JSON-LD extractor only: lxml finds the blocks, json reads them) and BeautifulSoup + json (the lxml
parser, find_all the script blocks, json.loads each). From the HTML string to the data. The others do less: no
repairs of broken JSON, no items out of "@graph", no getters. Memory is the peak of what one call allocates as
tracemalloc sees it: the C heap of lxml is not counted. Libraries that are not installed are left out.
Bench-only dependencies:

    pip install extruct beautifulsoup4 lxml
    python bench/bench_jsonld.py                     # books.toscrape.com with a JSON-LD block of a shop
    python bench/bench_jsonld.py --pages <dir>       # and the jsonld-*.html pages saved in <dir>

The pages of the .NET benchmark (the BBC News front page, a Nike product page, test pages of Mozilla Readability)
are third-party content and not in the repository; save them as <dir>/jsonld-*.html to measure on them.
"""

import json
import platform
import sys
import timeit
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import fasthtmlparser_pure as fh  # noqa: E402

try:
    from extruct.jsonld import JsonLdExtractor
except ImportError:
    JsonLdExtractor = None
try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

URL = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"

# What a shop puts in the head of a product page: the product with its offer, the breadcrumbs, the organization.
SHOP_BLOCK = """<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
 {"@type":"Organization","@id":"https://books.toscrape.com/#org","name":"Books to Scrape","url":"https://books.toscrape.com/",
  "logo":{"@type":"ImageObject","url":"https://books.toscrape.com/static/oscar/favicon.ico"}},
 {"@type":"BreadcrumbList","itemListElement":[
  {"@type":"ListItem","position":1,"name":"Home","item":"https://books.toscrape.com/index.html"},
  {"@type":"ListItem","position":2,"name":"Books","item":"https://books.toscrape.com/catalogue/category/books_1/index.html"},
  {"@type":"ListItem","position":3,"name":"Poetry","item":"https://books.toscrape.com/catalogue/category/books/poetry_23/index.html"}]},
 {"@type":"Product","@id":"#product","name":"A Light in the Attic","sku":"a897fe39b1053632","image":["../../media/cache/fe/72/fe72f0532301ec28892ae79a629a293c.jpg"],
  "description":"It's hard to imagine a world without A Light in the Attic. This now-classic collection of poetry and drawings from Shel Silverstein celebrates its 20th anniversary with this special edition.",
  "brand":{"@type":"Brand","name":"Books to Scrape"},"aggregateRating":{"@type":"AggregateRating","ratingValue":3,"reviewCount":22},
  "offers":{"@type":"Offer","price":"51.77","priceCurrency":"GBP","availability":"https://schema.org/InStock","seller":{"@id":"https://books.toscrape.com/#org"}}}]}
</script>"""

DATA = Path(__file__).parent.parent / "testdata"
book = (DATA / "books" / "product-light-in-the-attic.html").read_text(encoding="utf-8")
book = book.replace("</head>", SHOP_BLOCK + "</head>", 1)
PAGES = [(f"books product + JSON-LD, {len(book.encode()) // 1024} KB", book)]

if "--pages" in sys.argv:
    for p in sorted(Path(sys.argv[sys.argv.index("--pages") + 1]).glob("jsonld-*.html")):
        text = p.read_bytes().decode("utf-8", "replace")
        PAGES.append((f"{p.stem[7:]}, {len(text.encode()) // 1024:,} KB", text))


def fh_json_ld(page):
    return fh.json_ld(page, URL).items


def extruct_json_ld(page):
    return JsonLdExtractor().extract(page, base_url=URL)


def bs4_json_ld(page):
    soup = BeautifulSoup(page, "lxml")
    out = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            out.append(json.loads(script.get_text()))
        except ValueError:
            pass
    return out


READERS = [
    (name, f) for name, f, needs in [
        ("fasthtmlparser_pure", fh_json_ld, fh),
        ("extruct (JSON-LD)", extruct_json_ld, JsonLdExtractor),
        ("BeautifulSoup + json", bs4_json_ld, BeautifulSoup),
    ] if needs is not None
]


def check():
    """json_ld() reads every block of every page without errors; the pages that a reader cannot read (a block in
    CDATA or in an HTML comment, as the Mozilla Readability pages have them, is no JSON for json.loads) are left out
    of the tables, and named."""
    readable = []
    for page_name, page in PAGES:
        data = fh.json_ld(page, URL)
        assert data.items and not data.errors, page_name
        failed = []
        for name, f in READERS[1:]:
            try:
                if not f(page):
                    failed.append(f"{name}: nothing")
            except ValueError as e:
                failed.append(f"{name}: {type(e).__name__}")
        types = ", ".join(t for i in data.items for t in i.types[:1])
        print(f"{page_name}: {len(data.items)} items ({types})" + (f"; left out: {'; '.join(failed)}" if failed else ""))
        if not failed:
            readable.append((page_name, page))
    return readable


def measure(f, page):
    """The time per call of the best of seven rounds, in microseconds (the best: other work on the machine only ever
    makes a round slower)."""
    timer = timeit.Timer(lambda: f(page))
    number, _ = timer.autorange()
    return min(timer.repeat(7, number)) / number * 1e6


def ratio(value, first):
    r = value / first
    return f" ({r:.2f}x)" if r < 1 else f" ({r:.1f}x)" if r < 10 else f" ({r:.0f}x)"


def peak_memory(f, page):
    """The peak of what one call allocates, in KB."""
    f(page)  # caches, imports
    tracemalloc.start()
    try:
        f(page)
        return tracemalloc.get_traced_memory()[1] / 1024
    finally:
        tracemalloc.stop()


def cells(values, unit):
    return " | ".join(f"{v:,.0f} {unit}" + ("" if k == 0 else ratio(v, values[0])) for k, v in enumerate(values))


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # "μs" on a Windows console
    pages = check()
    if "--check" in sys.argv:
        return
    print(f"\nPython {platform.python_version()}, {platform.system()}, {platform.processor()}\n")
    print("| JSON-LD of a page | " + " | ".join(n for n, _ in READERS) + " |")
    print("|---|" + "---:|" * len(READERS))
    for page_name, page in pages:
        print(f"| {page_name} | {cells([measure(f, page) for _, f in READERS], 'μs')} |")
    print("\n| peak memory (tracemalloc) | " + " | ".join(n for n, _ in READERS) + " |")
    print("|---|" + "---:|" * len(READERS))
    for page_name, page in pages:
        print(f"| {page_name} | {cells([peak_memory(f, page) for _, f in READERS], 'KB')} |")


if __name__ == "__main__":
    main()
