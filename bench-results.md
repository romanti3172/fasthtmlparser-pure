Results of `python bench/bench.py` (2026-11-18, AMD Ryzen 7 3800X, Windows 10, fasthtmlparser 0.1.0, selectolax 1.0.2, lxml 6.1.3, parsel 1.12.1, beautifulsoup4 4.15.0).

Python 3.14.10, Windows, AMD64 Family 23 Model 113 Stepping 0, AuthenticAMD

| page | fasthtmlparser_pure | BeautifulSoup (html.parser) | fasthtmlparser (Rust) | selectolax (lexbor) | lxml | parsel (lxml) | BeautifulSoup (lxml) |
|---|---:|---:|---:|---:|---:|---:|---:|
| quotes, 11 KB | 577 μs | 5,488 μs | 21 μs | 96 μs | 486 μs | 508 μs | 4,317 μs |
| laptops, 38 KB | 1,724 μs | 15,287 μs | 67 μs | 349 μs | 1,554 μs | 1,618 μs | 11,934 μs |
| books, 51 KB | 2,081 μs | 18,907 μs | 70 μs | 309 μs | 1,563 μs | 1,631 μs | 14,747 μs |
| books x10, 510 KB | 19,792 μs | 188,407 μs | 727 μs | 3,417 μs | 15,169 μs | 15,567 μs | 15,133 μs |
| books without </li> </p> | 2,839 μs | 17,465 μs | 70 μs | 231 μs | 1,511 μs | 1,627 μs | 13,869 μs |

| scrape 20 books | time |
|---|---:|
| fasthtmlparser_pure find | 2,610 μs |
| fasthtmlparser_pure CSS | 2,827 μs |
| fasthtmlparser_pure XPath | 3,906 μs |
| BeautifulSoup (html.parser) CSS | 22,535 μs |
| fasthtmlparser (Rust) find | 138 μs |
| selectolax CSS | 579 μs |
| lxml XPath | 2,778 μs |
| parsel CSS | 2,552 μs |
| BeautifulSoup (lxml) CSS | 19,188 μs |

| scrape 10 quotes | time |
|---|---:|
| fasthtmlparser_pure find | 949 μs |
| BeautifulSoup (html.parser) CSS | 6,770 μs |
| fasthtmlparser (Rust) find | 66 μs |
| selectolax CSS | 282 μs |
| parsel CSS | 1,057 μs |
| BeautifulSoup (lxml) CSS | 5,852 μs |

## HTML -> Markdown

Results of `python bench/bench_markdown.py` (2026-12-18, AMD Ryzen 7 3800X, Windows 10, Python 3.14.10, markdownify
1.2.4, html2text 2025.4.15, beautifulsoup4 4.15.0, lxml 6.2.1; the machine was busy with other work: the best of seven
rounds). Time includes parsing; memory is the peak of one conversion as tracemalloc sees it (lxml's own C memory is
not counted).

| HTML -> Markdown | fasthtmlparser_pure | markdownify (BeautifulSoup, html.parser) | markdownify (BeautifulSoup, lxml) | html2text |
|---|---:|---:|---:|---:|
| quotes, 11 KB | 2,769 μs | 9,744 μs (3.5x) | 8,583 μs (3.1x) | 5,502 μs (2.0x) |
| laptops, 38 KB | 5,296 μs | 24,115 μs (4.6x) | 21,860 μs (4.1x) | 13,457 μs (2.5x) |
| books, 51 KB | 8,145 μs | 32,309 μs (4.0x) | 25,882 μs (3.2x) | 19,419 μs (2.4x) |
| books x10, 510 KB | 72,659 μs | 319,892 μs (4.4x) | — (1) | 193,846 μs (2.7x) |

| peak memory | fasthtmlparser_pure | markdownify (BeautifulSoup, html.parser) | markdownify (BeautifulSoup, lxml) | html2text |
|---|---:|---:|---:|---:|
| quotes, 11 KB | 64 KB | 223 KB (3.5x) | 216 KB (3.4x) | 28 KB (0.4x) |
| laptops, 38 KB | 121 KB | 578 KB (4.8x) | 547 KB (4.5x) | 41 KB (0.3x) |
| books, 51 KB | 183 KB | 684 KB (3.7x) | 617 KB (3.4x) | 62 KB (0.3x) |
| books x10, 510 KB | 1,856 KB | 6,503 KB (3.5x) | — (1) | 578 KB (0.3x) |

(1) lxml stops at the first </html>: of the ten pages it converts the first one only.

## Sanitize

Results of `python bench/bench_sanitize.py` (2026-12-18, AMD Ryzen 7 3800X, Windows 10, Python 3.14.10, nh3 0.3.8,
bleach 6.4.0 with tinycss2; CPU idle when started, the best of seven rounds). From the HTML string to the safe HTML
string, parsing included; the same allowed tags, attributes, schemes and CSS properties for all three. nh3 is native
code (Rust ammonia on html5ever): tracemalloc sees only the strings it hands back, not its Rust heap, so its memory
column is not comparable.

| Sanitize | fasthtmlparser_pure | nh3 (Rust ammonia) | bleach (html5lib) |
|---|---:|---:|---:|
| comment, 1 KB | 269 μs | 122 μs (0.45x) | 2,054 μs (7.6x) |
| quotes, 11 KB | 2,483 μs | 621 μs (0.25x) | 11,881 μs (4.8x) |
| laptops, 38 KB | 6,401 μs | 1,437 μs (0.22x) | 26,088 μs (4.1x) |
| books, 51 KB | 7,193 μs | 1,690 μs (0.23x) | 34,691 μs (4.8x) |
| books x10, 510 KB | 82,440 μs | 30,576 μs (0.37x) | 351,278 μs (4.3x) |

| peak memory (tracemalloc) | fasthtmlparser_pure | nh3 (Rust ammonia) | bleach (html5lib) |
|---|---:|---:|---:|
| comment, 1 KB | 9 KB | 1 KB (0.09x) | 33 KB (3.7x) |
| quotes, 11 KB | 91 KB | 32 KB (0.36x) | 214 KB (2.4x) |
| laptops, 38 KB | 215 KB | 39 KB (0.18x) | 500 KB (2.3x) |
| books, 51 KB | 312 KB | 100 KB (0.32x) | 746 KB (2.4x) |
| books x10, 510 KB | 3,126 KB | 1,001 KB (0.32x) | 7,694 KB (2.5x) |

## JSON-LD

Results of `python bench/bench_jsonld.py --pages <dir>` (2026-12-18, AMD Ryzen 7 3800X, Windows 10, Python 3.14.10,
extruct 0.18.0, beautifulsoup4 4.15.0, lxml 6.2.1; the pages of the .NET JsonLdBenchmarks, not in the repository).

| JSON-LD of a page | fasthtmlparser_pure | extruct (JSON-LD) | BeautifulSoup + json |
|---|---:|---:|---:|
| books product + JSON-LD, 10 KB | 609 μs | 514 μs (0.84x) | 3,710 μs (6.1x) |
| bbc, 374 KB | 9,263 μs | 11,208 μs (1.2x) | 43,411 μs (4.7x) |
| engadget, 341 KB | 10,676 μs | 11,161 μs (1.0x) | 66,922 μs (6.3x) |
| nike, 797 KB | 15,947 μs | 21,464 μs (1.3x) | 76,199 μs (4.8x) |
| wikipedia-jsonld, 172 KB | 10,501 μs | 8,131 μs (0.77x) | 55,361 μs (5.3x) |

| peak memory (tracemalloc) | fasthtmlparser_pure | extruct (JSON-LD) | BeautifulSoup + json |
|---|---:|---:|---:|
| books product + JSON-LD, 10 KB | 29 KB | 8 KB (0.29x) | 116 KB (4.0x) |
| bbc, 374 KB | 396 KB | 12 KB (0.03x) | 2,468 KB (6.2x) |
| engadget, 341 KB | 1,672 KB | 41 KB (0.02x) | 2,287 KB (1.4x) |
| nike, 797 KB | 2,333 KB | 85 KB (0.04x) | 3,890 KB (1.7x) |
| wikipedia-jsonld, 172 KB | 1,247 KB | 8 KB (0.01x) | 2,142 KB (1.7x) |

extruct's lxml heap is not visible to tracemalloc. guardian-1, nytimes-5, schema-org-context-object, theverge and
wikipedia-2 are left out: their blocks are in CDATA, which extruct (JSONDecodeError) and json.loads cannot read;
json_ld() reads them all without errors.

## Article (Readability)

Results of `python bench/bench_article.py <mozilla/readability>/test/test-pages` (2026-12-18, AMD Ryzen 7 3800X, Windows 10, readability-lxml 0.9, trafilatura 2.4.0, readabilipy 0.3.0 in its pure-Python mode, lxml 6.2.1). From the HTML string to the article; the best of three rounds per page. tracemalloc does not see the C heap of lxml.

Python 3.14.10 (CPython), Windows, AMD64 Family 23 Model 113 Stepping 0, AuthenticAMD; 130 pages, 24.5 MB

| Mozilla's 130 test pages | fasthtmlparser_pure | readability-lxml | trafilatura | readabilipy (pure Python) |
|---|---:|---:|---:|---:|
| all pages, total | 3.10 s | 11.53 s (3.7x) | 6.52 s (2.1x) | 48.38 s (16x) |
| median page | 17.5 ms | 49.3 ms (2.8x) | 31.9 ms (1.8x) | 254.5 ms (15x) |
| largest page (yahoo-2, 1,592 KB) | 46 ms | 296 ms (6.4x) | 275 ms (5.9x) | 2,224 ms (48x) |
| Ars Technica, 54 KB | 8.8 ms | 38.3 ms (4.4x) | 20.4 ms (2.3x) | 168.0 ms (19x) |
| Medium, 116 KB | 19.9 ms | 58.0 ms (2.9x) | 27.8 ms (1.4x) | 332.2 ms (17x) |
| Wikipedia, 238 KB | 109.7 ms | 289.8 ms (2.6x) | 181.5 ms (1.7x) | 929.7 ms (8.5x) |
| New York Times, 301 KB | 31.0 ms | 81.9 ms (2.6x) | 77.3 ms (2.5x) | 718.6 ms (23x) |
| The Guardian, 1,133 KB | 30.3 ms | 216.8 ms (7.2x) | 59.1 ms (2.0x) | 498.5 ms (16x) |

| peak memory (tracemalloc) | fasthtmlparser_pure | readability-lxml | trafilatura | readabilipy (pure Python) |
|---|---:|---:|---:|---:|
| median page | 518 KB | 319 KB (0.62x) | 517 KB (1.00x) | 1,474 KB (2.8x) |
| largest page (yahoo-2) | 1,563 KB | 4,777 KB (3.1x) | 7,975 KB (5.1x) | 13,473 KB (8.6x) |
| Ars Technica | 322 KB | 164 KB (0.51x) | 285 KB (0.89x) | 783 KB (2.4x) |
| Medium | 647 KB | 349 KB (0.54x) | 598 KB (0.92x) | 1,460 KB (2.3x) |
| Wikipedia | 2,475 KB | 764 KB (0.31x) | 1,205 KB (0.49x) | 4,010 KB (1.6x) |
| New York Times | 1,250 KB | 906 KB (0.72x) | 1,520 KB (1.2x) | 3,977 KB (3.2x) |
| The Guardian | 844 KB | 3,401 KB (4.0x) | 5,684 KB (6.7x) | 7,669 KB (9.1x) |
