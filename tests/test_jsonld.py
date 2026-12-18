"""json_ld() and the item model: the cases of JsonLdTests.cs (blocks as shops write them, the mistakes put right, the
getters, hostile blocks within a time limit) and the JSON reader against what System.Text.Json accepts."""

import time
from decimal import Decimal
from pathlib import Path

import pytest

import fasthtmlparser_pure as fh
from fasthtmlparser_pure import _json


def read(html, url=None):
    return fh.parse(html, url).json_ld()


def page(*blocks):
    return ("<html><head>" + "".join(f'<script type="application/ld+json">{b}</script>' for b in blocks)
            + "</head><body></body></html>")


# ----- what the shops write -----

def test_product_with_an_offer():
    data = read(page('{"@context":"https://schema.org","@type":"Product","name":"X","offers":{"@type":"Offer",'
                     '"price":"21699","priceCurrency":"RUB"}}'))
    assert len(data.items) == 1
    assert data.errors == []
    product = data.items[0]
    assert product.source is fh.StructuredDataSource.JSON_LD
    assert product.types == ["Product"]
    assert product.is_type("Product")
    assert product.is_type("product")
    assert product.is_type("https://schema.org/Product")
    assert not product.is_type("Offer")
    assert product.get_string("name") == "X"

    offer = product.get_item("offers")
    assert offer.is_type("Offer")
    assert offer.get_decimal("price") == Decimal(21699)
    assert offer.get_string("price") == "21699"
    assert offer.get_string("priceCurrency") == "RUB"
    assert data.find("Product") is product
    assert data.find("Offer").get_decimal("price") == Decimal(21699)


def test_graph_is_opened_m_video():
    data = read(page("""
        {"@context":"https://schema.org/","@graph":[{"@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"Главная","item":"https://www.mvideo.ru/"}]},
        {"@type":"Product","name":"Смартфон Apple iPhone 16 128GB Black (без RuStore)","sku":"30074323","brand":{"@type":"Brand","name":"Apple"},
        "offers":{"@type":"Offer","url":"https://www.mvideo.ru/products/30074323","price":69999,"priceCurrency":"RUB","availability":"https://schema.org/InStock"}}]}
        """))
    assert [i.types[0] for i in data.items] == ["BreadcrumbList", "Product"]
    product = data.find("Product")
    assert product.get_item("brand").get_string("name") == "Apple"
    assert product.get_string("sku") == "30074323"
    assert product.get_item("offers").get_decimal("price") == Decimal(69999)
    assert product.get_item("offers").get_string("price") == "69999"
    assert product.get_item("offers").get_string("availability") == "https://schema.org/InStock"
    assert data.find("ListItem").get_string("name") == "Главная"


def test_array_at_the_top_and_variants_nike():
    data = read(page("""
        [{"@context":"https://schema.org","@type":"ProductGroup","@id":"https://www.nike.com/t/air-force-1#group","name":"Air Force 1 Low Men's Shoes","productGroupID":"XVPIszaq",
        "hasVariant":[{"@type":"Product","name":"Size 6","size":"6","offers":{"@type":"Offer","price":73.97,"priceCurrency":"USD"}},
        {"@type":"Product","name":"Size 6.5","size":"6.5","offers":{"@type":"Offer","price":"73.97","priceCurrency":"USD","availability":"https://schema.org/OutOfStock"}}]}]
        """))
    assert len(data.items) == 1
    assert data.items[0].id == "https://www.nike.com/t/air-force-1#group"
    assert not data.items[0].is_type("Product")

    variants = data.find_all("Product")
    assert len(variants) == 2
    assert [v.get_string("size") for v in variants] == ["6", "6.5"]
    assert variants[0].get_item("offers").get_decimal("price") == Decimal("73.97")
    assert variants[1].get_item("offers").get_decimal("price") == Decimal("73.97")
    assert len(data.items[0].get_items("hasVariant")) == 2
    assert data.find_by_id("https://www.nike.com/t/air-force-1#group") is data.items[0]


def test_trailing_comma_after_the_block_kaspi():
    data = read("""
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[
        {"@type":"ListItem","position":1,"item":{"@id":"https://kaspi.kz/shop/","name":"Kaspi Магазин"}},
        {"@type":"ListItem","position":2,"item":{"@id":"https://kaspi.kz/shop/c/smartphones%20and%20gadgets","name":"Телефоны и гаджеты"}},
        {"@type":"ListItem","position":3,"item":{"@id":"https://kaspi.kz/shop/c/smartphones","name":"Смартфоны"}}]},
        </script>
        """)
    assert data.errors == []
    crumbs = data.find("BreadcrumbList").get_items("itemListElement")
    # "item" has a name of its own: a crumb, not a reference to follow
    assert [c.get_item("item").get_string("name") for c in crumbs] == ["Kaspi Магазин", "Телефоны и гаджеты",
                                                                       "Смартфоны"]
    assert [c.get_string("position") for c in crumbs] == ["1", "2", "3"]
    assert crumbs[2].get_url("item") == "https://kaspi.kz/shop/c/smartphones"


def test_relative_addresses_are_made_absolute():
    block = """
        {"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[
        {"@type":"ListItem","position":1,"name":"Главная","item":"/"},
        {"@type":"ListItem","position":2,"name":"Электроника","item":"/c/el"},
        {"@type":"ListItem","position":3,"item":{"@id":"/c/phones","name":"Смартфоны"}}]}
        """
    crumbs = read(page(block), "https://shop.example.com/p/iphone-16").find("BreadcrumbList").get_items(
        "itemListElement")
    assert [c.get_url("item") for c in crumbs] == ["https://shop.example.com/", "https://shop.example.com/c/el",
                                                   "https://shop.example.com/c/phones"]
    # without the address of the page they stay as written
    crumbs = read(page(block)).find("BreadcrumbList").get_items("itemListElement")
    assert crumbs[1].get_url("item") == "/c/el"


def test_images_as_strings_arrays_and_objects():
    product = read(page("""
        {"@type":"Product","name":"x",
         "image":["/i/1.jpg",{"@type":"ImageObject","url":"https://cdn.example.com/2.jpg"},{"@type":"ImageObject","contentUrl":"3.jpg"}],
         "logo":{"@type":"ImageObject","url":"/logo.png"}}
        """), "https://example.com/p/1").items[0]
    assert product.get_url("image") == "https://example.com/i/1.jpg"
    assert product.get_urls("image") == ["https://example.com/i/1.jpg", "https://cdn.example.com/2.jpg",
                                         "https://example.com/p/3.jpg"]
    assert product.get_url("logo") == "https://example.com/logo.png"
    assert product.get_url("video") is None
    assert product.get_urls("video") == []


def test_html_entities_in_strings_are_decoded():
    product = read(page('{"@type":"Product","name":"Сметана 15%, 250&nbsp;г","brand":"Tom &amp; Jerry",'
                        '"description":"AT&T  "}')).items[0]
    assert product.get_string("name") == "Сметана 15%, 250 г"
    assert product.get_string("brand") == "Tom & Jerry"
    assert product.get_string("description") == "AT&T"
    # the value itself is as the page wrote it
    assert product.value["brand"] == "Tom &amp; Jerry"


def test_references_by_id_are_followed_yoast():
    data = read(page("""
        {"@context":"https://schema.org","@graph":[
         {"@type":"WebPage","@id":"https://example.com/p/#webpage","name":"Page","breadcrumb":{"@id":"https://example.com/p/#breadcrumb"},"isPartOf":{"@id":"https://example.com/#website"}},
         {"@type":"BreadcrumbList","@id":"https://example.com/p/#breadcrumb","itemListElement":[{"@type":"ListItem","position":1,"name":"Home"}]},
         {"@type":"WebSite","@id":"https://example.com/#website","name":"Example","publisher":{"@id":"https://example.com/#org"}},
         {"@type":"Organization","@id":"https://example.com/#org","name":"Example Inc.","logo":{"@type":"ImageObject","@id":"https://example.com/#logo","url":"https://example.com/logo.png"}}]}
        """))
    web_page = data.find("WebPage")
    assert web_page.get_item("breadcrumb") is data.find("BreadcrumbList")
    assert web_page.get_item("isPartOf").get_item("publisher").get_string("name") == "Example Inc."
    # an id that is nowhere on the page: the reference itself
    missing = read(page('{"@type":"WebPage","breadcrumb":{"@id":"#none"}}')).items[0].get_item("breadcrumb")
    assert missing.id == "#none"
    assert missing.types == []
    # nested items are found by id too; references are not items
    assert data.find_by_id("https://example.com/#logo").get_url("url") == "https://example.com/logo.png"
    assert data.find_by_id("https://example.com/p/#breadcrumb").is_type("BreadcrumbList")
    assert data.find_by_id("#none") is None


def test_get_url_of_a_reference_is_the_address_of_the_item():
    data = read(page("""
        {"@context":"https://schema.org","@graph":[
         {"@type":"Article","@id":"https://example.com/p/#article","image":{"@id":"https://example.com/p/#primaryimage"},"thumbnailUrl":"https://example.com/t.jpg"},
         {"@type":"ImageObject","@id":"https://example.com/p/#primaryimage","url":"https://example.com/photo.jpg","contentUrl":"https://example.com/photo.jpg"}]}
        """))
    article = data.find("Article")
    assert article.get_url("image") == "https://example.com/photo.jpg"
    assert article.get_urls("image") == ["https://example.com/photo.jpg"]
    # an id that is nowhere on the page: the id itself, as before
    data = read(page('{"@type":"Article","image":{"@id":"https://example.com/#none"}}'))
    assert data.items[0].get_url("image") == "https://example.com/#none"


def test_blocks_of_the_page_in_order_with_positions():
    first = '<script type="application/ld+json">{"@type":"Organization","name":"A"}</script>'
    second = '<script type="application/ld+json">[{"@type":"WebSite"},{"@type":"Product","name":"B"}]</script>'
    html = ("<html><head><title>tё</title>" + first + '<script>var x = {"@type":"Product"};</script>'
            + '<script type="application/json">{"@type":"Product"}</script></head><body><p>text</p>' + second
            + "</body></html>")
    data = read(html)
    assert [i.types[0] for i in data.items] == ["Organization", "WebSite", "Product"]
    # UTF-8 byte offsets, as Node.pos
    source = html.encode("utf-8")
    assert data.items[0].position == source.index(first.encode())
    assert data.items[1].position == source.index(second.encode())
    assert data.items[1].position == data.items[2].position


@pytest.mark.parametrize("type_", ["application/ld+json", "APPLICATION/LD+JSON", " application/ld+json ",
                                   "application/ld+json; charset=utf-8"])
def test_type_attribute_is_json_ld(type_):
    assert len(read(f'<script type="{type_}">{{"@type":"Thing"}}</script>').items) == 1


@pytest.mark.parametrize("type_", ["application/json", "text/javascript", "application/ld+json2", "",
                                   "application/ld+jſon"])
def test_type_attribute_is_not_json_ld(type_):
    assert read(f'<script type="{type_}">{{"@type":"Thing"}}</script>').items == []


def test_script_without_type():
    assert read('<script>{"@type":"Thing"}</script>').items == []


def test_types():
    item = read(page('{"@type":["http://schema.org/Product","schema:Thing","https://example.com/vocab/Widget",""," "]}'
                     )).items[0]
    assert item.types == ["Product", "Thing", "https://example.com/vocab/Widget"]
    assert item.is_type("thing")
    assert repr(item) == "<StructuredItem Product, Thing, https://example.com/vocab/Widget>"

    untyped = read(page('{"name":"no type"}')).items[0]
    assert untyped.types == []
    assert untyped.get_string("name") == "no type"

    # find_all compares the whole type
    data = read(page('{"@type":"NewsArticle","author":{"@type":"Person","name":"A"}}'))
    assert data.find("Article") is None
    assert data.find("person").get_string("name") == "A"


def test_context_only_is_no_item():
    data = read(page('{"@context":"https://schema.org"}', '{"@context":"https://schema.org","@graph":[]}', "[]", "{}",
                     "42", '"text"'))
    assert data.items == []
    assert data.errors == []
    assert read('<script type="application/ld+json"></script><script type="application/ld+json">  </script>'
                ).items == []


def test_graph_root_with_a_type_of_its_own_is_an_item_too():
    data = read(page('{"@type":"WebPage","name":"page","@graph":[{"@type":"Product","name":"p"}]}'))
    assert [i.types[0] for i in data.items] == ["WebPage", "Product"]
    assert len(data.find_all("Product")) == 1, "the graph is not walked twice"


# ----- mistakes put right -----

def test_raw_line_breaks_and_tabs_in_strings():
    data = read(page('{"@type":"Product","name":"Line one\nline two","description":"a\tb\r\nc\u0001"}'))
    assert data.errors == []
    assert data.items[0].get_string("name") == "Line one\nline two"
    assert data.items[0].get_string("description") == "a\tb\r\nc\u0001"


def test_bad_escapes_in_strings():
    item = read(page(r'{"@type":"Product","name":"Men\'s shoes","sku":"A\B\x","ok":"A\"\\\/","half":"\u12"}')).items[0]
    assert item.get_string("name") == "Men's shoes"
    assert item.get_string("sku") == r"A\B\x"
    assert item.get_string("ok") == 'A"\\/'
    assert item.get_string("half") == r"\u12"


@pytest.mark.parametrize("block", [
    '<![CDATA[{"@type":"Thing","name":"a"}]]>',
    '//<![CDATA[\n{"@type":"Thing","name":"a"}\n//]]>',
    '<!--{"@type":"Thing","name":"a"}-->',
    '{"@type":"Thing","name":"a"};',
    ' {"@type":"Thing","name":"a",} ; ',
    '/* made by a plugin */ {"@type":"Thing", // a comment\n  "name":"a"}',
    '[{"@type":"Thing","name":"a"},]',
])
def test_wrappers_comments_and_trailing_commas(block):
    data = read(page(block))
    assert data.errors == []
    assert [i.get_string("name") for i in data.items] == ["a"]


@pytest.mark.parametrize("block", [
    '{"@type":"Organization"}{"@type":"Product"}',
    '{"@type":"Organization"} {"@type":"Product"}',
    '{"@type":"Organization"},{"@type":"Product"}',
    '{"@type":"Organization","name":"a\nb"},\n{"@type":"Product"}',
])
def test_several_objects_in_one_block(block):
    data = read(page(block))
    assert data.errors == []
    assert [i.types[0] for i in data.items] == ["Organization", "Product"]


def test_block_escaped_as_html():
    data = read(page("{&quot;@type&quot;:&quot;Product&quot;,&quot;name&quot;:&quot;Tom &amp;amp; Jerry&quot;}",
                     "{&#34;@type&#34;:&#34;Thing&#34;}"))
    assert data.errors == []
    assert data.find("Product").get_string("name") == "Tom & Jerry"
    assert data.find("Thing") is not None

    # mangled beyond that (seen on a page of the Telegraph): an error
    assert len(read(page("{ & #34;@type&# 34;: & #34;Thing&# 34;}")).errors) == 1


def test_broken_block_is_an_error_and_the_others_are_read():
    html = page('{"@type":"Organization","name":"A"}', '{"@type":"Product","name":"B" "price":1}', "undefined",
                '{"@type":"Thing"}')
    data = read(html)
    assert [i.types[0] for i in data.items] == ["Organization", "Thing"]
    assert len(data.errors) == 2
    assert all(e.source is fh.StructuredDataSource.JSON_LD and e.message for e in data.errors)
    scripts = []
    i = html.find("<script")
    while i >= 0:
        scripts.append(i)
        i = html.find("<script", i + 1)
    assert [e.position for e in data.errors] == [scripts[1], scripts[2]]
    assert str(data.errors[0]).startswith("JsonLd at ")

    # what was read before the mistake is kept
    data = read(page('{"@type":"Organization"}{"@type":"Product" "name":"x"}'))
    assert [i.types[0] for i in data.items] == ["Organization"]
    assert len(data.errors) == 1


def test_hostile_blocks_do_not_raise_or_hang():
    started = time.perf_counter()
    blocks = [
        "[" * 100_000,
        '{"a":' * 70 + "1" + "}" * 70,
        '{"a":"' + "\\" * 99_999 + '"}',
        '"' + "x" * 1_000_000,
        "{" * 50_000 + "}" * 50_000,
        "[" * 7 + '{"@type":"Deep"}' + "]" * 7,
    ]
    data = read(page(*blocks))
    assert time.perf_counter() - started < 10
    assert [i.types[0] for i in data.items] == ["Deep"]
    assert len(data.errors) == 5

    # deep but legal: found within the limits, not walked past them
    deep = read(page('{"a":' * 60 + '{"@type":"Thing"}' + "}" * 60))
    assert deep.errors == []
    assert len(deep.find_all("Thing")) == 1


def test_arrays_are_opened_eight_deep():
    assert [i.types[0] for i in read(page("[" * 8 + '{"@type":"T"}' + "]" * 8)).items] == ["T"]
    assert read(page("[" * 9 + '{"@type":"T"}' + "]" * 9)).items == []


# ----- values -----

def test_strings_from_any_value():
    item = read(page("""
        {"@type":"Thing","s":"  a  ","n":1.50,"t":true,"f":false,"z":null,"e":"","w":"   ","arr":["", "first", "second"],
         "nums":[1, "2", null, {"@value":"3"}, {"x":1}, [4]],"v":{"@value":"value","@language":"ru"},"o":{"name":"x"}}
        """)).items[0]
    assert item.get_string("s") == "a"
    assert item.get_string("n") == "1.50"
    assert item.get_string("t") == "true"
    assert item.get_string("f") == "false"
    assert item.get_string("z") is None
    assert item.get_string("e") is None
    assert item.get_string("w") is None
    assert item.get_string("arr") == "first"
    assert item.get_strings("arr") == ["first", "second"]
    assert item.get_strings("nums") == ["1", "2", "3", "4"]
    assert item.get_strings("s") == ["a"]
    assert item.get_strings("missing") == []
    assert item.get_string("v") == "value"
    assert item.get_string("o") is None
    assert item.get_string("missing") is None
    assert item.has("z")
    assert not item.has("missing")
    assert item.get_items("s") == []
    assert len(item.get_items("o")) == 1
    assert len(item.get_items("nums")) == 2
    assert item.get_item("missing") is None


def test_numbers():
    item = read(page("""
        {"@type":"Offer","a":2599000,"b":"86.99","c":"1 990","d":"1 990,50","e":"1,990.50","f":"1.990,50","g":"1,990","h":"12,5",
         "i":"1,000,000","j":"1.000.000","k":"-5","l":"$86.99","m":"","n":"abc","o":["", "7"],"p":{"@value":"8.5"},"q":true,"r":"1'990","s":"+3","t":1e3,"u":"0.0"}
        """)).items[0]
    expected = {"a": "2599000", "b": "86.99", "c": "1990", "d": "1990.50", "e": "1990.50", "f": "1990.50",
                "g": "1990", "h": "12.5", "i": "1000000", "j": "1000000", "k": "-5", "l": None, "m": None, "n": None,
                "o": "7", "p": "8.5", "q": None, "r": "1990", "s": "3", "t": "1000", "u": "0.0", "missing": None}
    for name, want in expected.items():
        got = item.get_decimal(name)
        assert (None if got is None else format(got, "f")) == want, name


@pytest.mark.parametrize(("number", "text"), [
    ("1.50", "1.50"), ("1.50e1", "15.0"), ("100e-2", "1.00"), ("1E2", "100"), ("-0", "0"), ("-0.0", "0.0"),
    ("1e-30", "0.0000000000000000000000000000"), ("0.1234567890123456789012345678901",
                                                  "0.1234567890123456789012345679"),
    ("79228162514264337593543950335", "79228162514264337593543950335"), ("79228162514264337593543950335.5", None),
    ("123456789012345678901234567890", None), ("1e400", None),
])
def test_json_numbers_as_dotnet_decimal(number, text):
    """What .NET's decimal makes of a JSON number (JsonElement.TryGetDecimal), checked against .NET."""
    got = read(page('{"n":' + number + "}")).items[0].get_decimal("n")
    assert (None if got is None else format(got, "f")) == text


def test_value_and_to_json():
    item = read(page('{"@type":"T","n":1.50,"i":7,"e":1e3,"s":"a&amp;b","d":1,"d":2,"x":[null,true]}')).items[0]
    assert item.value == {"@type": "T", "n": Decimal("1.50"), "i": 7, "e": Decimal("1e3"), "s": "a&amp;b", "d": 2,
                          "x": [None, True]}
    assert item.to_json() == '{"@type":"T","n":1.50,"i":7,"e":1e3,"s":"a&amp;b","d":1,"d":2,"x":[null,true]}'
    # a repeated name: the getters read the last one
    assert item.get_string("d") == "2"


# ----- the document and the package -----

def test_empty_pages():
    data = fh.json_ld("")
    assert data.items == []
    assert data.errors == []
    assert data.find("Product") is None
    assert data.find_by_id("x") is None
    assert read("").items == []
    assert read("<p>no data</p>").items == []


def test_json_ld_function_is_json_ld_of_the_parsed_page():
    url = "https://example.com/p/1"
    html = page('{"@type":"Product","name":"X","image":"/1.jpg","offers":{"@type":"Offer","price":"10"}}')
    data = fh.json_ld(html, url)
    assert data.items[0].to_json() == read(html, url).items[0].to_json()
    assert data.find("Product").get_url("image") == "https://example.com/1.jpg"
    assert data.find("Offer").get_decimal("price") == Decimal(10)
    assert fh.json_ld(html.encode(), url).find("Product").get_string("name") == "X"
    with pytest.raises(TypeError):
        fh.json_ld(None)
    with pytest.raises(TypeError):
        data.find(None)


def test_items_outlive_the_document():
    data = read(page('{"@type":"Product","name":"kept"}'))
    import gc
    gc.collect()
    assert data.items[0].get_string("name") == "kept"
    assert isinstance(data.items[0].value, dict)


def test_non_ascii_and_surrogates():
    item = read(page('{"@type":"Thing","name":"Ёлка 🎄 \\ud83c\\udf84","bad":"\ud800x","esc":"\\udc00y"}')).items[0]
    assert item.get_string("name") == "Ёлка 🎄 🎄"
    assert item.get_string("bad") == "�x"
    # .NET refuses to give a lone surrogate written as an escape as text (InvalidOperationException); here it is U+FFFD
    assert item.get_string("esc") == "�y"


def test_fixtures_do_not_raise():
    root = Path(__file__).parent.parent / "testdata"
    pages = sorted(root.glob("*/*.html")) + sorted(root.glob("features/input/*.html"))
    assert pages
    for p in pages:
        data = fh.parse(p.read_bytes(), "https://example.com/").json_ld()
        for item in data.items:
            assert isinstance(item.value, dict), p


# ----- the JSON reader: what System.Text.Json's Utf8JsonReader accepts with the options of JsonLd() -----
# (checked against .NET: the reader went through 32,000 random and mutated blocks, json_ld() through 14,000 random
# pages, with the same results)

@pytest.mark.parametrize(("text", "count", "ok"), [
    ("[1,2,]", 1, True),
    ('{"a": /*c*/ 1 /*d*/ , /*e*/ }', 1, True),
    ('{"a" /*c*/ : 1}', 0, False),  # no comment between a name and its ':'
    ("1 2 3", 3, True),
    ("1x", 0, False),
    ("truefalse", 2, True),
    ("{}{} x", 2, False),
    ("// a  b\n1", 0, False),
    ('{"a":1,"a":2}', 1, True),
    ("1/*x*/2", 2, True),
    ("[,]", 0, False),
    ("{,}", 0, False),
    ("[1,,]", 0, False),
    ("01", 0, False),
    ("-", 0, False),
    ("1.", 0, False),
    ("1e", 0, False),
    ('"a""b"', 2, True),
    ("nul", 0, False),
    ("[1]//x", 1, True),
    ("/", 0, False),
    ("/* x", 0, False),
    ("NaN", 0, False),
    ("[Infinity]", 0, False),
    ("1{}", 0, False),
    ('"a"{}', 2, True),
    ("", 0, True),
    ("/**/", 0, True),
    ("[" * 64 + "]" * 64, 1, True),
    ("[" * 65 + "]" * 65, 0, False),
    ('"\x01"', 0, False),
    ('"\\x"', 0, False),
])
def test_json_reader_accepts_what_system_text_json_accepts(text, count, ok):
    values, error = _json.read(text)
    assert (len(values), error is None) == (count, ok)
    exact, exact_error = _json._Reader(text).read_all()
    assert (len(exact), exact_error is None) == (count, ok)
