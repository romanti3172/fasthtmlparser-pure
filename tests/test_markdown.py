"""markdown(): what every kind of element gives, what is escaped, the options and the API. Ported from
MarkdownTests.cs, MarkdownHardeningTests.cs and the saved Markdown of the test pages (MarkdownCrossCheckTests.cs) of
z3l.FastHtmlParser; the expected strings are the .NET ones."""

import random
import time
from pathlib import Path

import pytest

import fasthtmlparser_pure as fh

ROOT = Path(__file__).parent.parent / "testdata"

# ----- Converts_* (html, expected): fh.html_to_markdown(html) -----

PARAGRAPHS_AND_LINE_BREAKS = [
    ('  lots   of\n\n spaces \r\n and\tnewlines  ',
     'lots of spaces and newlines'),
    ('<p>First</p><p>Second</p>',
     'First\n\nSecond'),
    ("<P class='a'>Upper</P><p>lower</p>",
     'Upper\n\nlower'),
    ('<p>a</p><p>&nbsp;</p><p>b</p>',
     'a\n\nb'),
    ('<div>One</div><div>Two</div><span>inline</span> <span>spans</span>',
     'One\n\nTwo\n\ninline spans'),
    ("Line one<br>Line two<BR/>Line three<br class='x'>Line four",
     'Line one  \nLine two  \nLine three  \nLine four'),
    ('a<br><br><br>b',
     'a\n\nb'),
    ('<p>a<br></p><p><br>b</p><br>c<br>',
     'a\n\nb\n\nc'),
    ('<div><div><div>deep</div></div></div><p></p><div> </div><section><article><header>H</header><footer>F</footer></article></section>',
     'deep\n\nH\n\nF'),
    ('<p>Text with <span>span</span><span>s</span> and <font>font</font>, <custom-el>custom</custom-el>.</p>',
     'Text with spans and font, custom.'),
    ('one<hr>two<hr/>',
     'one\n\n---\n\ntwo\n\n---'),
    ('<h2>Title</h2>Body text',
     '## Title\n\nBody text'),
]

DECLARATIONS__DO_NOT_HIDE_THE_PAGE = [
    ('<?xml version="1.0"?><!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "x"><html><head><title>t</title></head><body><h1>Head</h1><p>a <b>b</b></p></body></html>',
     '# Head\n\na **b**'),
    ('<?xml version="1.0"?><urlset><url><loc>a</loc></url></urlset>',
     'a'),
    ('<html><head><![if !IE]><link rel="stylesheet" href="a.css"><![endif]><title>x</title></head><body><p>t</p><?php echo 1; ?><p>u</p></body></html>',
     't\n\nu'),
]

HEADINGS = [
    ('<h1>Title</h1><h2>Sub</h2><h6>Six</h6>text',
     '# Title\n\n## Sub\n\n###### Six\n\ntext'),
    ('<h1>a<br>b</h1>',
     '# a b'),
    ('<h2> spaced \n  out </h2>',
     '## spaced out'),
    ('<h2><b>x</b></h2>',
     '## **x**'),
    ('<h2>Heading with <a href="/a">link</a> and <code>code</code></h2><h3></h3><h4>C #</h4>',
     '## Heading with [link](/a) and `code`\n\n#### C \\#'),
    ('<h3>1. Numbered # and - plain</h3>',
     '### 1. Numbered # and - plain'),
    ('<ul><li><h3>in li</h3></li></ul>',
     '- ### in li'),
    ('<a href="/h"><h2>linked</h2></a>',
     '## [linked](/h)'),
    ('<h2><img src="i.png" alt="img"></h2>',
     '## ![img](i.png)'),
    ('<h2><div>block</div><p>inside</p></h2>after',
     '## block inside\n\nafter'),
    ('<h7>seven</h7>',
     'seven'),
]

EMPHASIS = [
    ('Hello <b>bold</b>, <strong>strong</strong>, <i>italic</i>, <em>em</em>',
     'Hello **bold**, **strong**, *italic*, *em*'),
    ('<b>bold <i>both</i></b> <i>a</i><b>b</b> <b>a</b> <b>b</b> <b><b>x</b></b>',
     '**bold *both*** *a***b** **a** **b** **x**'),
    ('<p><b> bold </b>text<b>a</b><b>b</b> <i></i><b><i>both</i></b></p>',
     '**bold** text**ab** ***both***'),
    ('foo<b> bar </b>baz <b>  </b>x<b><br></b>y',
     'foo **bar** baz x  \ny'),
    ('<em>a<p>b</p>c</em>',
     '*a*\n\n*b*\n\n*c*'),
    ('in<b>tra</b>word',
     'in**tra**word'),
    ('<q>q</q> <s>s</s> <strike>strike</strike> <del>del</del> <ins>ins</ins> <u>u</u> <mark>mark</mark> <small>small</small> <var>v</var> <cite>c</cite> <abbr title="t">abbr</abbr>',
     '"q" ~~s~~ ~~strike~~ ~~del~~ ins u mark small *v* *c* abbr'),
    ('H<sub>2</sub>O x<sup>2</sup>',
     'H<sub>2</sub>O x<sup>2</sup>'),
]

EMPHASIS_NEXT_TO_PUNCTUATION = [
    ('<b>Note:</b> text and <b>Note:</b>text',
     '**Note:** text and **Note:**<!---->text'),
    ('foo<b>:</b>bar <b>a</b>b',
     'foo<!---->**:**<!---->bar **a**b'),
    ('text<b>(bold)</b> and x<b><a href="/u">link</a></b>y',
     'text<!---->**(bold)** and x<!---->**[link](/u)**<!---->y'),
    ('这是<b>「重点」</b>内容',
     '这是<!---->**「重点」**<!---->内容'),
    ('<b>foo:</b><i>bar</i> <b><i>x!</i></b>y a<del>(b)</del>c',
     '**foo:**<!---->*bar* ***x!***<!---->y a<!---->~~(b)~~<!---->c'),
    ('<p>start <b>"quoted"</b> end. <b>!</b> <i>(x)</i>.</p><p><b>(at start)</b>z</p>',
     'start **"quoted"** end. **!** *(x)*.\n\n**(at start)**<!---->z'),
    ('x<b><code>c</code></b>y',
     'x<!---->**`c`**<!---->y'),
]

LINKS = [
    ('<a href="https://example.com/a?b=1&amp;c=2" title="The title">link</a>.',
     '[link](https://example.com/a?b=1&c=2 "The title").'),
    ('<a>no href</a> <a href="">empty</a> <a href="#">hash</a> <a href="#frag">frag</a> <a href="javascript:void(0)">js</a> <a href="mailto:a@b.c">mail</a>',
     'no href empty hash [frag](#frag) js [mail](mailto:a@b.c)'),
    ('<a href="/a b/c(d)">spaces</a> <a href="/x)">paren</a>',
     '[spaces](/a%20b/c(d)) [paren](/x%29)'),
    ('<a href="x"><img src="i.png" alt="a"></a> <a href="outer">out <a href="inner">in</a></a> <a href="x"></a>',
     '[![a](i.png)](x) [out in](outer)'),
    ('<a href="/t" title=\'say "hi" \\ there\'>t</a>',
     '[t](/t "say \\"hi\\" \\\\ there")'),
    ('Hello!<a href="/x">link</a>',
     'Hello\\![link](/x)'),
    ('<a href="/u">a ] b [ c</a>',
     '[a \\] b \\[ c](/u)'),
    ('<a href="/u"> spaced </a>text',
     '[spaced](/u) text'),
    ('<a href="/card"><div><h3>Card title</h3><p>Card text</p></div></a>',
     '### [Card title](/card)\n\n[Card text](/card)'),
]

IMAGES = [
    ('<img src="/i.png" alt="An [alt] text" title="T">',
     '![An \\[alt\\] text](/i.png "T")'),
    ('<img src="a.png" alt="line\nbreak"> x <a href="/l"><img src="b.png"></a>',
     '![line break](a.png) x [![](b.png)](/l)'),
    ('<img data-src="lazy.jpg" src="data:image/gif;base64,AAAA"> <img src="data:image/gif;base64,AAAA"><img alt="no src">',
     '![](lazy.jpg)'),
    ('<img src="spacer.gif" data-lazy-src="real.jpg" alt="x"> <img data-original="o.jpg">',
     '![x](real.jpg) ![](o.jpg)'),
    ('<picture><source srcset="a.webp"><img src="a.jpg" alt="pic"></picture>',
     '![pic](a.jpg)'),
    ('<figure><img src="f.png" alt="fig"><figcaption>Caption</figcaption></figure>',
     '![fig](f.png)\n\nCaption'),
]

LISTS = [
    ('<ul><li>one</li><li>two<ul><li>nested a</li><li>nested b</li></ul></li><li><p>para one</p><p>para two</p></li></ul><ol start="3"><li>three</li><li>four</li></ol>',
     '- one\n- two\n  - nested a\n  - nested b\n- para one\n\n  para two\n\n3. three\n4. four'),
    ('<ul><li></li><li>a</li><li><ul><li>only nested</li></ul></li><li><p>p1</p></li><li><p>p2</p></li></ul>',
     '- a\n- - only nested\n- p1\n- p2'),
    ('<ol><li>1</li><li>2</li><li>3</li><li>4</li><li>5</li><li>6</li><li>7</li><li>8</li><li>9</li><li>ten<ul><li>nested</li></ul></li></ol>',
     '1. 1\n2. 2\n3. 3\n4. 4\n5. 5\n6. 6\n7. 7\n8. 8\n9. 9\n10. ten\n    - nested'),
    ('<ol start="0"><li>zero</li></ol>',
     '0. zero'),
    ('<ul><li>item<ul><li>nested</li></ul>text after</li><li>next</li></ul><p>after list</p>',
     '- item\n  - nested\n\n  text after\n- next\n\nafter list'),
    ('<ol><li><p>Loose one</p><p>More</p></li><li>Two<ol><li>Sub<ul><li>Leaf</li></ul></li></ol></li></ol>',
     '1. Loose one\n\n   More\n2. Two\n   1. Sub\n      - Leaf'),
    ('<ul><li>a</li></ul><ul><li>b</li></ul><ul><li>c</li></ul>',
     '- a\n\n* b\n\n- c'),
    ('<ol><li>a</li></ol><ol><li>b</li></ol>',
     '1. a\n\n1) b'),
    ('<ul><li>a</li></ul><ol><li>b</li></ol><ul><li>c</li></ul><p>x</p><ul><li>d</li></ul>',
     '- a\n\n1. b\n\n- c\n\nx\n\n- d'),
    ('<ul><li>a<ul><li>n1</li></ul></li><li><ul><li>n2</li></ul></li></ul>',
     '- a\n  - n1\n- - n2'),
    ('<ul><li><input type="checkbox" checked> done</li><li><input type=checkbox>todo</li><li>plain <input type="checkbox"></li></ul>',
     '- [x] done\n- [ ] todo\n- plain'),
    ('<li>outside</li><menu><li>menu</li></menu>',
     '- outside\n\n- menu'),
    ('<ul><li>1. x</li><li># x</li><li>- x</li></ul>',
     '- 1\\. x\n- \\# x\n- \\- x'),
    ('<ul><li>[ ] not a task</li><li>x [x] y</li></ul><p>[ ] plain</p>',
     '- \\[ ] not a task\n- x \\[x] y\n\n[ ] plain'),
    ('<dl><dt>Term</dt><dd>Definition</dd><dt>Other</dt><dd>One</dd><dd>Two</dd></dl>',
     'Term\n: Definition\n\nOther\n: One\n: Two'),
    ('<ul><li><dl><dt>T</dt><dd>D</dd></dl></li></ul><dl><dt>alone</dt></dl>',
     '- T\n  : D\n\nalone'),
]

QUOTES = [
    ('<blockquote><p>Quote one</p><p>Quote two</p><ul><li>item</li></ul></blockquote>after',
     '> Quote one\n>\n> Quote two\n>\n> - item\n\nafter'),
    ('<blockquote>one<blockquote>two<blockquote>three</blockquote></blockquote><h2>H</h2></blockquote>',
     '> one\n>\n> > two\n> >\n> > > three\n>\n> ## H'),
    ('<ul><li>a<blockquote><ul><li>deep</li></ul><p>para</p></blockquote></li></ul>',
     '- a\n\n  > - deep\n  >\n  > para'),
    ('<blockquote>&gt; x<br>y</blockquote>',
     '> \\> x  \n> y'),
]

CODE = [
    ('Text <code>a `b` c</code> and <kbd>Ctrl</kbd> <samp>out</samp> <tt>tt</tt>',
     'Text ``a `b` c`` and `Ctrl` `out` `tt`'),
    ('x<code></code>y <code> </code> <code>a\nb</code> <a href="/u"><code>in link</code></a>',
     'xy `a b` [`in link`](/u)'),
    ('<code>`tick`</code>',
     '`` `tick` ``'),
    ('<code>&lt;b&gt; *not* _md_ &amp;amp; <i>tags</i> gone</code>',
     '`<b> *not* _md_ &amp; tags gone`'),
    ('<pre><code class="language-csharp">var x = 1;\nif (x &lt; 2) { }\n</code></pre>',
     '```csharp\nvar x = 1;\nif (x < 2) { }\n```'),
    ('<pre>\nfirst\n  second\n\nfourth</pre>',
     '```\nfirst\n  second\n\nfourth\n```'),
    ('<pre>a<br>b ``` c</pre>',
     '````\na\nb ``` c\n````'),
    ('<pre class="lang-js">let x;</pre><pre class="brush language-&quot;x">y</pre>',
     '```js\nlet x;\n```\n\n```\ny\n```'),
    ('<pre><code class="hljs language-python"><span class="kw">def</span> f(): <span>pass</span></code></pre>',
     '```python\ndef f(): pass\n```'),
    ('<blockquote><pre>line1\n\nline3</pre></blockquote><ul><li><pre>in li</pre></li></ul>',
     '> ```\n> line1\n>\n> line3\n> ```\n\n- ```\n  in li\n  ```'),
    ('<pre>one\r\ntwo\rthree</pre>',
     '```\none\ntwo\nthree\n```'),
    ('<pre></pre><pre>  \n </pre>x<xmp><b>raw</b></xmp>',
     'x\n\n```\n<b>raw</b>\n```'),
]

TABLES = [
    ('<table><thead><tr><th>Name</th><th>Price</th></tr></thead><tbody><tr><td>Tea</td><td>1 | 2</td></tr><tr><td colspan="2">wide</td></tr></tbody></table>',
     '| Name | Price |\n| --- | --- |\n| Tea | 1 \\| 2 |\n| wide |  |'),
    ('<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>',
     '| A | B |\n| --- | --- |\n| 1 | 2 |'),
    ('<table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>',
     '|  |  |\n| --- | --- |\n| a | b |\n| c | d |'),
    ('<table><tr><th>UPC</th><td>a897</td></tr><tr><th>Type</th><td>Books</td></tr></table>',
     '|  |  |\n| --- | --- |\n| UPC | a897 |\n| Type | Books |'),
    ('<table><caption>The <b>caption</b></caption><thead><tr><td>h1</td><td>h2</td><td>h3</td></tr></thead><tr><td><b>bold</b> <a href="/l">link</a></td><td><code>a|b</code><br>line2</td><td><ul><li>x</li><li>y</li></ul></td></tr><tr><td></td><td><p>p1</p><p>p2</p></td></tr><tfoot><tr><td>f</td></tr></tfoot></table>',
     'The **caption**\n\n| h1 | h2 | h3 |\n| --- | --- | --- |\n| **bold** [link](/l) | `a\\|b`<br>line2 | - x<br>- y |\n|  | p1<br>p2 |  |\n| f |  |  |'),
    ('<table><tr><td rowspan="2">A</td><td>B</td></tr><tr><td>C</td></tr><tr><td>D</td><td>E</td></tr></table>',
     '|  |  |\n| --- | --- |\n| A | B |\n|  | C |\n| D | E |'),
    ('<table><tr><th rowspan="2">Name</th><th colspan="2">Size</th></tr><tr><th>W</th><th>H</th></tr><tr><td>Box</td><td>1</td><td>2</td></tr></table>',
     '| Name | Size |  |\n| --- | --- | --- |\n|  | W | H |\n| Box | 1 | 2 |'),
    ('<table><td>x</td><td>y</td><tr><td>1</td><td>2</td><td>3</td></tr></table>',
     '|  |  |  |\n| --- | --- | --- |\n| x | y |  |\n| 1 | 2 | 3 |'),
    ('<table><tr><td>A<td>B<tr><td>C<td>D</table>after',
     '|  |  |\n| --- | --- |\n| A | B |\n| C | D |\n\nafter'),
    ('<b><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table></b>text',
     '| **a** | **b** |\n| --- | --- |\n| **1** | **2** |\n\ntext'),
    ('<ol><li>one<pre>code\n  indented</pre></li><li>two<blockquote>quote</blockquote></li><li><table><tr><th>h1</th><th>h2</th></tr><tr><td>1</td><td>2</td></tr></table></li></ol>',
     '1. one\n\n   ```\n   code\n     indented\n   ```\n2. two\n\n   > quote\n3. | h1 | h2 |\n   | --- | --- |\n   | 1 | 2 |'),
    ('<table><tr><th>a</th><th>b</th></tr><tr><td><h3>H</h3><blockquote>q</blockquote><pre>c d</pre><hr>x</td><td>text <div>div</div> more</td></tr></table>',
     '| a | b |\n| --- | --- |\n| H<br>q<br>`c d`<br>x | text<br>div<br>more |'),
]

LAYOUT_TABLES = [
    ('<table><tr><td>only</td></tr><tr><td>column</td></tr></table>',
     'only\n\ncolumn'),
    ('<table><tr><td><p>left block</p></td><td><div>right block</div></td></tr></table>',
     'left block\n\nright block'),
    ('<table role="presentation"><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>',
     'a\n\nb\n\nc\n\nd'),
    ('<table><tr><td><table><tr><td>inner 1</td><td>inner 2</td></tr><tr><td>x</td><td>y</td></tr></table></td><td><h2>Side</h2><p>layout</p></td></tr></table>',
     '|  |  |\n| --- | --- |\n| inner 1 | inner 2 |\n| x | y |\n\n## Side\n\nlayout'),
    ('<td>cell outside</td><tr><td>row outside</td></tr>',
     'cell outside\n\nrow outside'),
    ('<table></table><table><tr></tr></table>x',
     'x'),
]

ESCAPES = [
    ('<p>snake_case and _private and 2 * 3 and *star* and [1] and [x](y) and a < b and AT&amp;T &amp;copy; `code` ~approx ~~strike~~</p>',
     'snake_case and \\_private and 2 * 3 and \\*star\\* and [1] and [x\\](y) and a < b and AT&T \\&copy; \\`code\\` ~approx \\~\\~strike\\~\\~'),
    ('<p>C:\\path\\to and a\\*b and foo_ and _foo_bar_ and __init__ and * and **bold** and a*b*c</p>',
     'C:\\path\\to and a\\\\\\*b and foo\\_ and \\_foo_bar\\_ and \\_\\_init\\_\\_ and * and \\*\\*bold\\*\\* and a\\*b\\*c'),
    ('<p>[link]: http://x</p>',
     '[link\\]: http://x'),
    ('<p>![img](x) and &lt;div&gt; and &amp;amp; and 1) one</p>',
     '![img\\](x) and \\<div> and \\&amp; and 1) one'),
    ('<p>&lt;b&gt; &#42;star&#42; a&nbsp;b &#95;x&#95; &lt;3 &lt;/p&gt;</p>',
     '\\<b> \\*star\\* a b \\_x\\_ <3 \\</p>'),
    ('<p>http://example.com/a_b_c?x=1&y=2</p>',
     'http://example.com/a_b_c?x=1&y=2'),
    ('<p># not heading</p><p>- not list</p><p>1. not ordered</p><p>> not quote</p><p>+ plus</p><p>---</p><p>2024. Year</p>',
     '\\# not heading\n\n\\- not list\n\n1\\. not ordered\n\n\\> not quote\n\n\\+ plus\n\n\\---\n\n2024\\. Year'),
    ('<p>-5</p><p>- 5</p><p>+1</p><p>#hashtag</p><p>####### seven</p><p>12) x</p><p>1234567890. ten digits</p>',
     '-5\n\n\\- 5\n\n+1\n\n#hashtag\n\n####### seven\n\n12\\) x\n\n1234567890. ten digits'),
    ('<p>===</p><p>a | b</p><p>---|---</p><p>~~~</p><p>a ~ b</p>',
     '\\===\n\na | b\n\n\\---|---\n\n\\~\\~\\~\n\na ~ b'),
    ('a<br>- b<br>===<br>1. c<br>| - | - |',
     'a  \n\\- b  \n\\===  \n1\\. c  \n\\| - | - |'),
]

ONLY_WHAT_A_BROWSER_SHOWS = [
    ('<html><head><title>T</title><meta charset="utf-8"><style>p{}</style></head><body><select><option>opt</option></select><textarea>ta</textarea><svg><text>svg</text></svg><button>Button</button> <label>Label</label><template><p>t</p></template><noscript>ns</noscript><iframe>if</iframe>end</body></html>',
     'Button Labelend'),
    ('<div>One</div><script>var a = "<p>no</p>";</script><style>p > b {}</style><!-- <b>c</b> -->Two',
     'One\n\nTwo'),
    ('text <!-- c --> more</span> stray <span>unclosed',
     'text more stray unclosed'),
    ('<!DOCTYPE html><p>after doctype</p>',
     'after doctype'),
    ('<script>var first = 1;</script><style>p{}</style><title>T</title>the first tag of a page is not asked for',
     'the first tag of a page is not asked for'),
]

CASES = [
    *PARAGRAPHS_AND_LINE_BREAKS, *HEADINGS, *EMPHASIS, *EMPHASIS_NEXT_TO_PUNCTUATION, *LINKS, *IMAGES, *LISTS, *QUOTES,
    *CODE, *TABLES, *LAYOUT_TABLES, *ESCAPES, *ONLY_WHAT_A_BROWSER_SHOWS,
]


@pytest.mark.parametrize(("html", "expected"), CASES)
def test_converts(html, expected):
    assert fh.html_to_markdown(html) == expected


# The declaration, doctype, processing instructions and conditionals are leaves: the page is not inside a skipped tag.
@pytest.mark.parametrize(("html", "expected"), DECLARATIONS__DO_NOT_HIDE_THE_PAGE)
def test_declarations_do_not_hide_the_page(html, expected):
    assert fh.html_to_markdown(html) == expected
    assert fh.parse(html).markdown() == expected


# ----- the API -----

def test_markdown_of_a_tag_is_the_tag_with_its_content():
    doc = fh.parse("""<div id="d"><h2>Title</h2><p>Some <a href="/x">link</a> and <img src="i.png" alt="pic"></p>
<ul><li>a</li><li>b</li></ul>
<table><tr><th>k</th><th>v</th></tr><tr><td>1</td><td>2</td></tr></table><br></div>""")

    assert doc.find("h2").markdown() == "## Title"
    assert doc.find("a").markdown() == "[link](/x)"
    assert doc.find("img").markdown() == "![pic](i.png)"
    assert doc.find("p").markdown() == "Some [link](/x) and ![pic](i.png)"
    assert doc.find("ul").markdown() == "- a\n- b"
    assert doc.find_all("li")[-1].markdown() == "- b"
    assert doc.find("table").markdown() == "| k | v |\n| --- | --- |\n| 1 | 2 |"
    assert doc.find_all("td")[-1].markdown() == "2"
    assert doc.find("br").markdown() == ""

    # the document is the sum of its parts
    assert doc.markdown() == doc.find("div").markdown()
    assert doc.markdown().startswith("## Title\n\nSome [link](/x)")


def test_markdown_of_nothing():
    assert fh.html_to_markdown("") == ""
    assert fh.html_to_markdown("<br/>") == ""
    assert fh.html_to_markdown(" \n ") == ""
    assert fh.html_to_markdown("<!-- only a comment -->") == ""
    assert fh.parse("").markdown() == ""
    assert fh.parse("<p><!-- c --></p>").find("!--").markdown() == ""
    with pytest.raises(TypeError):
        fh.html_to_markdown(None)
    with pytest.raises(TypeError):
        fh.html_to_markdown(b"<p>x</p>")


def test_links_and_images_are_absolute_when_the_page_has_a_url():
    html = ("<a href='/a?x=1&amp;y=2'>root</a> <a href='b.html'>relative</a> <img src='i.png'> "
            "<a href='https://other.example/x'>other</a> <a href='#top'>top</a> <a href='#'>none</a>")

    doc = fh.parse(html, url="https://example.com/dir/page.html")
    markdown = doc.markdown()
    assert markdown == (
        "[root](https://example.com/a?x=1&y=2) [relative](https://example.com/dir/b.html) "
        "![](https://example.com/dir/i.png) [other](https://other.example/x) "
        "[top](https://example.com/dir/page.html#top) none")

    # the same addresses as href / src
    for link in doc.find_all("a")[:4]:
        assert f"]({link.href})" in markdown
    assert f"![]({doc.find('img').src})" in markdown

    # without a page URL the addresses stay as written
    assert fh.html_to_markdown(html) == (
        "[root](/a?x=1&y=2) [relative](b.html) ![](i.png) [other](https://other.example/x) [top](#top) none")


PAGES = [
    "https://example.com", "https://example.com/", "https://example.com/dir/page.html", "https://example.com/dir/",
    "https://example.com/a/b/c?q=1#frag", "http://EXAMPLE.com:8080/Dir/Page", "https://example.com/caf%C3%A9/my%20page.html",
    "https://example.com/dir/(x)/page", "https://user@example.com/a/", "file:///C:/dir/page.html", "about:blank",
    "not a url", "",
]
LINKS_TO_RESOLVE = [
    "b.html", "/a/b", "a/b/c.html?x=1&y=2#top", "/", "/a/", "a", "a.b.c/d-e_f~g", "/search?q=a+b,c;d", "x#f", "/a?b#c",
    "page-2.html", "catalogue/category/books_1/index.html", "media/cache/2c/da/2cdad67c44b002e7ead0cc35693c0e8b.jpg",
    # not plain paths: these are resolved as href resolves them
    "../up.html", "./here.html", "a/../b", "a/./b", "/a/.hidden", "a//b", "//other.example/x", "?q=1", "#top", "a.",
    "a./b", "a?", "a#", "a%20b", "a b", "a:b", "mailto:x@y.z", "tel:+1-234", "HTTPS://Other.example/X", "ftp://f.example/a",
    "/a\\b", "\u00e9", "a(b)c", "a.?b", "a.#b", "/a/b/", "A/B", "0", "~user/x", "a=b", "a&b", "-a", "_a", ".a", "..a",
]


@pytest.mark.parametrize("page", PAGES)
def test_links_are_the_addresses_of_href(page):
    """A link that is a plain path is made absolute by putting it after the address of the site or of the folder of
    the page, any other one as href resolves it: both ways have to give the same address."""
    html = "".join(f'<a href="{link}">x</a> <img src="{link}">\n' for link in LINKS_TO_RESOLVE)
    doc = fh.parse(html, url=page)
    words = doc.markdown().replace("\n", " ").split(" ")
    anchors = doc.find_all("a")
    images = doc.find_all("img")
    assert len(words) == 2 * len(LINKS_TO_RESOLVE)
    for i, link in enumerate(LINKS_TO_RESOLVE):
        # an address is written with "%20" for a space and without unpaired parentheses; none of these has them
        href = anchors[i].href.replace(" ", "%20").replace("\\", "%5C")
        src = images[i].src.replace(" ", "%20").replace("\\", "%5C")
        assert words[2 * i] == f"[x]({href})", f"{link} on {page}"
        assert words[2 * i + 1] == f"![]({src})", f"{link} on {page}"


def test_options():
    doc = fh.parse('<p>See <a href="/a" title="t">the <b>link</b></a> and <img src="i.png" alt="pic">.</p>'
                   '<a href="/c"><img src="c.png"></a>')

    assert doc.markdown() == 'See [the **link**](/a "t") and ![pic](i.png).\n\n[![](c.png)](/c)'
    assert doc.markdown(links=False) == "See the **link** and ![pic](i.png).\n\n![](c.png)"
    assert doc.markdown(images=False) == 'See [the **link**](/a "t") and .'
    assert doc.markdown(links=False, images=False) == "See the **link** and ."
    assert doc.find("p").markdown(links=False, images=False) == "See the **link** and ."
    assert fh.html_to_markdown(doc.source, links=False, images=False) == "See the **link** and ."
    with pytest.raises(TypeError):
        doc.markdown(False)  # keyword arguments only


def test_markdown_of_the_head_is_empty_but_a_title_asked_for_gives_its_text():
    doc = fh.parse("<html><head><title>The &amp; title</title><script>var x;</script></head>"
                   "<body><p>body</p></body></html>")
    assert doc.markdown() == "body"
    assert doc.find("head").markdown() == ""
    assert doc.find("title").markdown() == "The & title"


def test_markdown_of_a_document_parsed_from_bytes():
    doc = fh.parse("<h1>Title</h1><p>text &amp; more \u00e9</p>".encode("utf-8"))
    assert doc.markdown() == "# Title\n\ntext & more \u00e9"


def test_chars_outside_the_bmp_count_as_net_counts_them():
    # an emoji is two surrogates in .NET: punctuation for the rules of emphasis, and not a letter next to '_'
    assert fh.html_to_markdown("x<b>\U0001F600</b>y") == "x<!---->**\U0001F600**<!---->y"
    assert fh.html_to_markdown("\U0001D400_x") == "\U0001D400\\_x"


# ----- the saved Markdown of the test pages (MarkdownCrossCheckTests.Page_GivesTheSavedMarkdown) -----

FIXTURES = [
    ("quotes/page1.html", "https://quotes.toscrape.com/"),
    ("quotes/page2.html", "https://quotes.toscrape.com/page/2/"),
    ("quotes/author-einstein.html", "https://quotes.toscrape.com/author/Albert-Einstein/"),
    ("quotes/tag-love.html", "https://quotes.toscrape.com/tag/love/"),
    ("quotes/tableful.html", "https://quotes.toscrape.com/tableful/"),
    ("quotes/login.html", "https://quotes.toscrape.com/login"),
    ("books/index.html", "https://books.toscrape.com/"),
    ("books/category-mystery.html", "https://books.toscrape.com/catalogue/category/books/mystery_3/index.html"),
    ("books/product-light-in-the-attic.html", "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"),
    ("webscraper/allinone.html", "https://webscraper.io/test-sites/e-commerce/allinone"),
    ("webscraper/laptops.html", "https://webscraper.io/test-sites/e-commerce/static/computers/laptops"),
    ("webscraper/product-31.html", "https://webscraper.io/test-sites/e-commerce/static/product/31"),
    ("webscraper/tables.html", "https://webscraper.io/test-sites/tables"),
    ("webscraper/pagination.html", "https://webscraper.io/test-sites/pagination"),
]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


@pytest.mark.parametrize(("path", "url"), FIXTURES)
def test_page_gives_the_saved_markdown(path, url):
    saved = (ROOT / path).with_suffix(".md").read_bytes().decode("utf-8")
    saved = saved.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    assert fh.parse(read(path), url=url).markdown() == saved


# ----- hostile, broken and random markup (MarkdownHardeningTests) -----

HOSTILE = {
    "deep quotes": lambda n: "<blockquote>" * n + "x" + "</blockquote>" * n,
    "deep lists": lambda n: "<ul><li>" * n + "x",
    "deep lists with text": lambda n: "<ol start=999999999><li>a" * n,
    "deep definitions": lambda n: "<dl><dd>a" * n,
    "deep bold": lambda n: "<b>" * n + "x" + "</b>" * n,
    "deep divs": lambda n: "<div>" * n + "x" + "</div>" * n,
    "headings in headings": lambda n: "<h1>" * n + "x",
    "pairs over many blocks": lambda n: "<b><i><del><q><sub><sup><a href=x>" + "<p>a</p>" * n,
    "unclosed links": lambda n: "<a href=x>y" * n,
    "line breaks": lambda n: "<br>" * n + "x" + "<p><br>a<br></p>" * n,
    "stray end tags": lambda n: "</div></p></b>" * n,
    "special chars": lambda n: "&amp;*_[]`<~|\\#-+>1." * n,
    "special chars at block starts": lambda n: "<p># - + > 1. ===</p><li>---</li>" * n,
    "code spans": lambda n: "<code>`</code><code>a|b</code>" * n,
    "long runs of backticks": lambda n: "<code>" + "`" * n + "</code><pre>" + "`" * n + "\n" + "`\n" * n + "</pre>",
    "pre in pre": lambda n: "<pre>" * n + "x",
    "a table per cell": lambda n: "<table><tr><td>" * (n // 4) + "x",
    "many rows": lambda n: "<table>" + "<tr><td>a<td>b" * n + "</table>",
    "wide cells": lambda n: "<table><tr><td colspan=1000>a<td>b</table>" * (n // 10),
    "wide and tall cells": lambda n: "<table><tr>" + "<td rowspan=65534 colspan=1000>a" * 50 + "<tr><td>c" * n + "</table>",
    "a tall cell in every row": lambda n: "<table>" + "<tr><td rowspan=65534>a<td>b" * (n // 10) + "</table>",
    "rows of growing width": lambda n: "<table>" + "".join("<tr>" + "<td>a" * k for k in range(1, n // 250 + 1)) + "</table>",
    "lists in cells": lambda n: "<table><tr><td>a<td>" + "<ul><li>x" * (n // 10) + "</table>",
    "captions": lambda n: "<table>" + "<caption>c</caption>" * n + "<tr><td>a<td>b</table>",
    "images": lambda n: "<img src='a b(c' alt='[x]' title='\"t\"'>" * n,
    "long attribute values": lambda n: '<a href="' + "a(" * n + '" title="' + '"\\' * n + '">x</a>',
}


def best_time(f, runs):
    best = float("inf")
    for _ in range(runs):
        t = time.perf_counter()
        f()
        best = min(best, time.perf_counter() - t)
    return best


@pytest.mark.parametrize("name", list(HOSTILE))
def test_hostile_markup_is_converted_in_linear_time(name):
    small = fh.parse(HOSTILE[name](2_500))
    html = HOSTILE[name](20_000)
    doc = fh.parse(html)

    markdown = doc.markdown()
    assert len(markdown) <= 40 * len(html) + 4096, f"{len(html)} chars of HTML gave {len(markdown)} of Markdown"
    assert doc.markdown() == markdown

    # 8 times the markup: some 8 times the time when linear, 64 times when quadratic
    t_small = best_time(small.markdown, 3)
    t_big = best_time(doc.markdown, 2)
    assert t_big < 24 * t_small + 0.05, f"{t_small:.4f} s, 8x the markup {t_big:.4f} s"


def test_deep_nesting_is_indented_up_to_a_limit():
    # 40 lists in each other: the first 32 are indented by two chars each, the rest stay at that depth
    lines = fh.html_to_markdown("<ul><li>level" * 40).split("\n")
    assert len(lines) == 40
    assert lines[0] == "- level"
    assert lines[31] == " " * 62 + "- level"
    assert lines[32] == " " * 64 + "level"
    assert lines[39] == " " * 64 + "level"

    # lists numbered from 999,999,999: eleven chars each, so five of them fit
    wide = fh.html_to_markdown("<ol start=999999999><li>n" * 8 + "<br>line" * 3)
    assert all(len(line) <= 64 + 16 for line in wide.split("\n")), wide
    assert " " * 44 + "999999999. n" in wide


def test_hostile_markup_keeps_its_text():
    # what is too deep to be indented or too wide to be a table is still there
    assert "the text" in fh.html_to_markdown("<blockquote><ul><li>" * 5000 + "the text")
    assert "the text" in fh.html_to_markdown("<table><tr><td colspan=1000>a<td>b</table>" * 5000 + "the text")

    wide = fh.html_to_markdown("<table><tr>" + "<td rowspan=65534 colspan=1000>a" * 50 + "<tr><td>cell" * 1000
                               + "</table>")
    assert wide.count("cell") == 1000


@pytest.mark.parametrize(("path", "url"), FIXTURES)
def test_page_cut_anywhere_is_converted(path, url):
    # a page that was not loaded to its end, cut inside a tag, an attribute, an entity, a table
    html = read(path)
    rnd = random.Random(len(html))
    for _ in range(30):
        cut = html[:rnd.randrange(len(html))]
        markdown = fh.html_to_markdown(cut)
        assert not (markdown.startswith("\n") or markdown.endswith("\n") or markdown.endswith(" ")), \
            f"{path} cut at {len(cut)}"


PIECES = [
    "<div>", "</div>", "<p>", "</p>", "<h1>", "</h1>", "<h3>", "</h3>", "<blockquote>", "</blockquote>",
    "<ul>", "</ul>", "<ol>", "</ol>", "<li>", "</li>", "<dl>", "<dt>", "<dd>", "</dl>", "<pre>", "</pre>", "<hr>", "<br>",
    "<b>", "</b>", "<i>", "</i>", "<del>", "</del>", '<a href="/u">', "<a href='x y(z'>", "</a>", "<code>", "</code>",
    "<span>", "</span>", "<q>", "</q>", "<sub>", "</sub>", '<img src="i.png" alt="a]b">', "<input type=checkbox>",
    "<table>", "</table>", "<tr>", "</tr>", "<td>", "</td>", "<th>", "<td colspan=3 rowspan=2>", "<caption>", "<thead>",
    "</thead>", "<script>", "</script>", "<!-- c -->", "<svg>", "</svg>", "<x-y>", "</x-y>", "<", ">", "</", "<a href=",
    "text", " ", "\n", "word ", "1. ", "- ", "# ", "> ", "*", "_", "`", "[x]", "(y)", "|", "~~", "\\", "&amp;",
    "&lt;b&gt;", "&#42;", "&nbsp;", "---", "\u00e9", "\u65e5\u672c", "\U0001F600",
]


def test_random_markup_is_converted():
    rnd = random.Random(20261120)
    for _ in range(2000):
        source = "".join(rnd.choice(PIECES) for _ in range(rnd.randrange(1, 80)))
        doc = fh.parse(source)
        markdown = doc.markdown()

        # no line break at the ends, no line that ends with a space other than the two of a line break
        assert not (markdown.startswith("\n") or markdown.endswith("\n") or markdown.endswith(" ")), source
        if "```" not in markdown:  # the lines of a code block are as they are written in the page
            for line in markdown.split("\n"):
                assert not (line.endswith(" ") and not line.endswith("  ")), f"a line ends with a space: {line!r}"
                assert not line.endswith("   "), f"a line ends with three spaces: {line!r}"

        # every tag gives the same Markdown again (nothing is left over from one conversion to the next)
        for node in list(doc)[:5]:
            assert node.markdown() == node.markdown(), source
