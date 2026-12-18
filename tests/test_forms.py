"""attributes() and the forms, as in the tests of z3l.FastHtmlParser (CoreApiTests, FormTests). The cross-checks with
AngleSharp there are covered by the conformance data (test_conformance_features.py)."""

from pathlib import Path
from urllib.parse import parse_qsl, urlencode

import pytest

import fasthtmlparser_pure as fh

TESTDATA = Path(__file__).parent.parent / "testdata"


def show(fields):
    return " ".join(f"{name}={value}" for name, value in fields)


def fields_of(html):
    return fh.parse(html).find("form").form().fields()


# ----- attributes() -----


def test_attributes_all_in_source_order():
    doc = fh.parse("""<A HREF="/x?a=1&amp;b=2" Data-Id=5 title='It&#39;s' disabled ID=1 id=2 empty="">x</A>""")
    attributes = doc.find("a").attributes()

    assert [a.name for a in attributes] == ["href", "data-id", "title", "disabled", "id", "empty"]
    assert [a.value for a in attributes] == ["/x?a=1&b=2", "5", "It's", "", "1", ""]

    assert attributes[0].body == "/x?a=1&amp;b=2"
    assert not attributes[3].has_value
    assert attributes[5].has_value

    name, value = attributes[1]
    assert f"{name}={value}" == "data-id=5"
    assert dict(attributes) == doc.find("a").attrs
    assert str(attributes[0]) == 'href="/x?a=1&b=2"' and str(attributes[3]) == "disabled"


def test_attributes_empty_for_non_elements():
    doc = fh.parse("<!DOCTYPE html><!-- <b id=1> --><p>x</p>")

    assert doc.find("!doctype").attributes() == []
    assert doc.find("!--").attributes() == []
    assert doc.find("p").attributes() == []
    assert fh.parse('<?xml version="1.0"?><r a="1"/>')[0].attributes() == []


# ----- forms -----


def test_form_action_method_enctype():
    doc = fh.parse("""<div><form id="f" action="/login?next=%2F&amp;x=1" method="POST"><input name="a" value="1"></form>
<form><input name="b"></form></div><p>x</p>""", url="https://example.com/account/page")

    forms = doc.forms()
    assert len(forms) == 2

    assert forms[0].action == "https://example.com/login?next=%2F&x=1"
    assert forms[0].method == "post"
    assert forms[0].enctype == "application/x-www-form-urlencoded"
    assert str(forms[0]) == "POST https://example.com/login?next=%2F&x=1"

    assert forms[1].action == "https://example.com/account/page"
    assert forms[1].method == "get"

    # a control gives its form; a form is its own form
    assert doc.find("input").form() == forms[0]
    assert doc.find("input").form().node == forms[0].node == doc.find("form")
    assert forms[0].node.form() == forms[0]
    assert doc.find("p").form() is None
    assert doc.find("div").forms() == forms
    assert forms[0].node.forms() == []


def test_fields_aspnet_postback():
    doc = fh.parse("""<form method="post" action="./Default.aspx" id="form1">
  <input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="/wEPDwUK&#43;LTk=" />
  <input type="hidden" name="__EVENTVALIDATION" value="abc" />
  <input type="text" name="txtSearch" value="phone" />
  <input type="submit" name="btnSearch" value="Search" />
  <input type="submit" name="btnClear" value="Clear" />
</form>""", url="https://example.com/app/Default.aspx")

    form = doc.find("form").form()
    assert form.action == "https://example.com/app/Default.aspx"
    assert show(form.fields()) == "__VIEWSTATE=/wEPDwUK+LTk= __EVENTVALIDATION=abc txtSearch=phone"

    button = doc.find("input", attr=("name", "btnSearch"))
    assert show(form.fields(button)) == \
        "__VIEWSTATE=/wEPDwUK+LTk= __EVENTVALIDATION=abc txtSearch=phone btnSearch=Search"

    # the pairs are ready for urlencode (and requests' data=)
    body = urlencode(form.fields(button))
    assert body == "__VIEWSTATE=%2FwEPDwUK%2BLTk%3D&__EVENTVALIDATION=abc&txtSearch=phone&btnSearch=Search"
    assert parse_qsl(body) == form.fields(button)


def test_fields_rules():
    doc = fh.parse("""<form id="f">
  <input name="noValue"><input value="no name"><input name="off" disabled value="x">
  <input type="checkbox" name="c1" checked><input type="checkbox" name="c2" value="yes" checked>
  <input type="checkbox" name="c3" value="no">
  <input type="radio" name="r" value="1" checked><input type="radio" name="r" value="2" checked>
  <select name="s1"><option disabled>a<option value="b">B</select>
  <select name="s2"><option>a<option selected>  b  c  <option selected>d</select>
  <select name="s3" multiple><option selected>a<option>b<option selected value="c">C</select>
  <select name="s4" size="3"><option>a</select>
  <select name="s5"><optgroup disabled><option selected>a</optgroup></select>
  <textarea name="t">
line1
line2 &amp; more</textarea>
  <fieldset disabled><legend><input name="inLegend" value="1"></legend><input name="inFieldset" value="2"></fieldset>
  <input type="file" name="file"><input type="reset" name="reset"><button name="b">B</button>
</form>
<input name="outside" value="o" form="f"><input name="other" value="x" form="missing">""")

    assert show(doc.find("form").form().fields()) == \
        "noValue= c1=on c2=yes r=2 s1=b s2=d s3=a s3=c t=line1\r\nline2 & more inLegend=1 outside=o"


def test_fields_as_the_standard_says():
    # value sanitization: text fields drop line breaks; email and url also trim whitespace
    assert show(fields_of(
        """<form><input type="email" name="e" value="  a@b.c  "><input type="url" name="u" value=" http://x/ ">"""
        """<input name="t" value="a&#10;b"></form>""")) == "e=a@b.c u=http://x/ t=ab"

    # line breaks are sent as CR LF in every value, not only in a textarea
    assert show(fields_of("""<form><input type="hidden" name="h" value="l1&#10;l2"></form>""")) == "h=l1\r\nl2"

    # a control outside the form with form="id" belongs to it
    assert show(fields_of(
        """<form id="f"><input name="in" value="1"></form><input name="out" value="2" form="f">"""
        """<textarea name="ta" form="f">x</textarea>""")) == "in=1 out=2 ta=x"

    # an empty name is left out; so is an <input type=button>, which is never a submitter
    assert show(fields_of(
        """<form><input name="" value="nameless"><input type="button" name="x" value="X">"""
        """<input name="n" value="5"></form>""")) == "n=5"


def test_fields_submitters():
    doc = fh.parse("""<form method="post"><input type="submit" name="s" value="Go"><input type="image" name="i">"""
                   """<input type="image"><input type="file" name="f"><button name="b" value="v">B</button>"""
                   """<button type="button" name="nb" value="v">B</button><input type="reset" name="r" value="R"></form>""")
    form = doc.find("form").form()
    s, i, anonymous, f, b, nb, r = form.controls()

    assert form.fields() == []
    assert form.fields(s) == [("s", "Go")]
    assert form.fields(i) == [("i.x", "0"), ("i.y", "0")]
    assert form.fields(anonymous) == [("x", "0"), ("y", "0")]
    assert form.fields(b) == [("b", "v")]
    for control in (f, nb, r, form.node):
        assert form.fields(control) == []
    # a submitter from another document is no submitter
    assert form.fields(fh.parse(doc.source).find("input")) == []
    with pytest.raises(TypeError):
        form.fields("s")


def test_fields_login_page():
    doc = fh.parse((TESTDATA / "quotes" / "login.html").read_bytes(), url="https://quotes.toscrape.com/login")

    form = doc.find("form").form()
    fields = form.fields()
    assert any(name == "csrf_token" and len(value) > 10 for name, value in fields)
    assert [name for name, _ in fields] == ["csrf_token", "username", "password"]
    assert form.action == "https://quotes.toscrape.com/login" and form.method == "post"


def test_form_needs_a_form_node():
    doc = fh.parse("<form></form><p>")
    assert fh.Form(doc[0]) == doc.forms()[0]
    with pytest.raises(TypeError):
        fh.Form(doc[1])
    assert len({doc.forms()[0], doc.find("form").form()}) == 1
