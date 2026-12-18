"""HTML -> Markdown: fasthtmlparser_pure (parse + markdown(), pure Python) against markdownify (on BeautifulSoup with
html.parser, pure Python too, and with lxml) and html2text (pure Python). Same pages as bench.py; the time includes
parsing, and the memory is the peak of what one conversion allocates (tracemalloc). Libraries that are not installed
are left out. Bench-only dependencies:

    pip install markdownify beautifulsoup4 lxml html2text
    python bench/bench_markdown.py            # the table
    python bench/bench_markdown.py --check    # every converter keeps the 20 book titles
"""

import platform
import sys
import timeit
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import fasthtmlparser_pure as fh  # noqa: E402

try:
    from bs4 import BeautifulSoup
    from markdownify import MarkdownConverter
except ImportError:
    BeautifulSoup = MarkdownConverter = None
try:
    import lxml  # noqa: F401
except ImportError:
    lxml = None
try:
    import html2text
except ImportError:
    html2text = None

DATA = Path(__file__).parent.parent / "testdata"
quotes = (DATA / "quotes" / "page1.html").read_text(encoding="utf-8")
laptops = (DATA / "webscraper" / "laptops.html").read_text(encoding="utf-8")
books = (DATA / "books" / "index.html").read_text(encoding="utf-8")
PAGES = [
    ("quotes, 11 KB", quotes, "https://quotes.toscrape.com/"),
    ("laptops, 38 KB", laptops, "https://webscraper.io/test-sites/e-commerce/static/computers/laptops"),
    ("books, 51 KB", books, "https://books.toscrape.com/"),
    ("books x10, 510 KB", books * 10, "https://books.toscrape.com/"),
]


def fh_markdown(page, url):
    return fh.parse(page, url=url).markdown()


def markdownify_with(parser):
    def convert(page, url):
        # markdownify's own markdownify() parses with html.parser; the same converter on a soup of the other parser
        return MarkdownConverter(heading_style="ATX").convert_soup(BeautifulSoup(page, parser))
    return convert


def html2text_markdown(page, url):
    h = html2text.HTML2Text(baseurl=url)
    h.body_width = 0  # no line wrapping, as the others
    return h.handle(page)


CONVERTERS = [
    (name, f) for name, f, needs in [
        ("fasthtmlparser_pure", fh_markdown, fh),
        ("markdownify (BeautifulSoup, html.parser)", markdownify_with("html.parser"), MarkdownConverter),
        ("markdownify (BeautifulSoup, lxml)", markdownify_with("lxml"), lxml and MarkdownConverter),
        ("html2text", html2text_markdown, html2text),
    ] if needs is not None
]


# lxml stops at the first </html>: of ten pages in a row it converts the first one only
NOT_COMPARABLE = {("markdownify (BeautifulSoup, lxml)", "books x10, 510 KB")}


def cells(page_name, values, unit):
    out = []
    for k, ((name, _), v) in enumerate(zip(CONVERTERS, values)):
        if (name, page_name) in NOT_COMPARABLE:
            out.append("— (1)")
        else:
            out.append(f"{v:,.0f} {unit}" + ("" if k == 0 else ratio(v, values[0])))
    return " | ".join(out)


def check():
    titles = [n.attr("title") for n in fh.parse(books).css("article.product_pod h3 a")]
    assert len(titles) == 20, titles
    for name, f in CONVERTERS:
        markdown = f(books, "https://books.toscrape.com/")
        missing = [t for t in titles if t not in markdown and t[:20] not in markdown]
        assert not missing, f"{name}: {missing}"
    print(fh_markdown(books, "https://books.toscrape.com/")[:200])


def measure(f, page, url):
    """The time per call of the best of seven rounds, in microseconds (the best: other work on the machine only ever
    makes a round slower)."""
    timer = timeit.Timer(lambda: f(page, url))
    number, _ = timer.autorange()
    return min(timer.repeat(7, number)) / number * 1e6


def ratio(value, first):
    r = value / first
    return f" ({r:.1f}x)" if r < 10 else f" ({r:.0f}x)"


def peak_memory(f, page, url):
    """The peak of what one conversion allocates, in KB."""
    f(page, url)  # caches, imports
    tracemalloc.start()
    try:
        f(page, url)
        return tracemalloc.get_traced_memory()[1] / 1024
    finally:
        tracemalloc.stop()


def main():
    check()
    if "--check" in sys.argv:
        return
    print(f"\nPython {platform.python_version()}, {platform.system()}, {platform.processor()}\n")
    print("| HTML -> Markdown | " + " | ".join(n for n, _ in CONVERTERS) + " |")
    print("|---|" + "---:|" * len(CONVERTERS))
    for page_name, page, url in PAGES:
        times = [0 if (n, page_name) in NOT_COMPARABLE else measure(f, page, url) for n, f in CONVERTERS]
        print(f"| {page_name} | {cells(page_name, times, 'μs')} |")
    print("\n| peak memory | " + " | ".join(n for n, _ in CONVERTERS) + " |")
    print("|---|" + "---:|" * len(CONVERTERS))
    for page_name, page, url in PAGES:
        sizes = [0 if (n, page_name) in NOT_COMPARABLE else peak_memory(f, page, url) for n, f in CONVERTERS]
        print(f"| {page_name} | {cells(page_name, sizes, 'KB')} |")
    print("\n(1) lxml stops at the first </html>: of the ten pages it converts the first one only.")


if __name__ == "__main__":
    main()
