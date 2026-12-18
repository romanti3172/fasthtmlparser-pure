"""The article of a page (the main content without menus, sidebars, comments and footers): fasthtmlparser_pure
(article(): parse + find the article + write it as clean HTML + the metadata, pure Python) against readability-lxml
(a port of an old Readability on lxml), trafilatura (its own rules and a Readability fallback, on lxml) and
readabilipy (its pure-Python mode; the other one runs Mozilla's Readability.js in Node). From the HTML string to the
article's HTML. Memory is the peak of what one call allocates as tracemalloc sees it: the C heap of lxml is not
counted, so the lxml-based libraries look smaller than they are. Libraries that are not installed are left out.
Bench-only dependencies:

    pip install readability-lxml trafilatura readabilipy
    git clone --depth 1 https://github.com/mozilla/readability
    python bench/bench_article.py readability/test/test-pages

The 130 test pages of Mozilla Readability (Apache License 2.0) are not in the repository. --check only runs every
library on every page once (CI).
"""

import gc
import platform
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import fasthtmlparser_pure as fh  # noqa: E402

try:
    from readability import Document as LxmlReadability
except ImportError:
    LxmlReadability = None
try:
    import trafilatura
except ImportError:
    trafilatura = None
try:
    from readabilipy import simple_json_from_html_string
except ImportError:
    simple_json_from_html_string = None

URL = "http://fakehost/test/page.html"

# the pages of the table of the .NET README
NAMED = [("ars-1", "Ars Technica"), ("medium-1", "Medium"), ("wikipedia", "Wikipedia"), ("nytimes-1", "New York Times"),
         ("guardian-1", "The Guardian")]


def fh_article(page):
    article = fh.article(page, URL)
    return article.content if article else ""


def lxml_readability(page):
    return LxmlReadability(page, url=URL).summary()


def trafilatura_article(page):
    return trafilatura.extract(page, url=URL, output_format="html", include_links=True, include_images=True) or ""


def readabilipy_article(page):
    return simple_json_from_html_string(page, use_readability=False)["content"] or ""


EXTRACTORS = [
    (name, f) for name, f, needs in [
        ("fasthtmlparser_pure", fh_article, fh),
        ("readability-lxml", lxml_readability, LxmlReadability),
        ("trafilatura", trafilatura_article, trafilatura),
        ("readabilipy (pure Python)", readabilipy_article, simple_json_from_html_string),
    ] if needs is not None
]


def load(folder):
    pages = []
    for d in sorted(Path(folder).iterdir()):
        source = d / "source.html"
        if source.is_file():
            pages.append((d.name, source.read_bytes().decode("utf-8", "replace")))
    return pages


def check(pages):
    """Every library runs on every page; how many articles each finds."""
    for name, f in EXTRACTORS:
        found = 0
        for page_name, page in pages:
            try:
                found += bool(f(page))
            except Exception as e:  # noqa: BLE001 - a library that fails on a page is reported, not fatal
                print(f"{name}: {page_name}: {type(e).__name__}: {e}")
        print(f"{name}: an article on {found} of {len(pages)} pages")


def times(f, pages, rounds):
    """The time of each page: the best of the rounds (other work on the machine only ever makes a round slower)."""
    best = [float("inf")] * len(pages)
    for _ in range(rounds):
        for k, (_, page) in enumerate(pages):
            gc.collect()
            started = time.perf_counter()
            f(page)
            best[k] = min(best[k], time.perf_counter() - started)
    return best


def peak_memory(f, page):
    """The peak of what one call allocates, in KB."""
    f(page)  # caches, imports
    tracemalloc.start()
    try:
        f(page)
        return tracemalloc.get_traced_memory()[1] / 1024
    finally:
        tracemalloc.stop()


def ratio(value, first):
    r = value / first
    return f" ({r:.2f}x)" if r < 1 else f" ({r:.1f}x)" if r < 10 else f" ({r:.0f}x)"


def cells(values, unit, fmt="{:,.0f}"):
    return " | ".join(fmt.format(v) + f" {unit}" + ("" if k == 0 else ratio(v, values[0]))
                      for k, v in enumerate(values))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    pages = load(args[0])
    check(pages)
    if "--check" in sys.argv:
        return

    size = sum(len(p.encode()) for _, p in pages)
    biggest = max(pages, key=lambda p: len(p[1]))
    print(f"\nPython {platform.python_version()} ({platform.python_implementation()}), {platform.system()}, "
          f"{platform.processor()}; {len(pages)} pages, {size / 1024 / 1024:.1f} MB\n")
    results = [times(f, pages, 3) for _, f in EXTRACTORS]
    print("| Mozilla's 130 test pages | " + " | ".join(n for n, _ in EXTRACTORS) + " |")
    print("|---|" + "---:|" * len(EXTRACTORS))
    print(f"| all pages, total | {cells([sum(r) for r in results], 's', '{:.2f}')} |")
    print(f"| median page | {cells([statistics.median(r) * 1000 for r in results], 'ms', '{:.1f}')} |")
    big = pages.index(biggest)
    print(f"| largest page ({biggest[0]}, {len(biggest[1].encode()) // 1024:,} KB) | "
          f"{cells([r[big] * 1000 for r in results], 'ms')} |")
    names = [name for name, _ in pages]
    named = [(names.index(n), title) for n, title in NAMED if n in names]
    for k, title in named:
        print(f"| {title}, {len(pages[k][1].encode()) // 1024:,} KB | {cells([r[k] * 1000 for r in results], 'ms', '{:.1f}')} |")

    print("\n| peak memory (tracemalloc) | " + " | ".join(n for n, _ in EXTRACTORS) + " |")
    print("|---|" + "---:|" * len(EXTRACTORS))
    mem = [[peak_memory(f, p) for _, p in pages] for _, f in EXTRACTORS]
    print(f"| median page | {cells([statistics.median(m) for m in mem], 'KB')} |")
    print(f"| largest page ({biggest[0]}) | {cells([m[big] for m in mem], 'KB')} |")
    for k, title in named:
        print(f"| {title} | {cells([m[k] for m in mem], 'KB')} |")


if __name__ == "__main__":
    main()
