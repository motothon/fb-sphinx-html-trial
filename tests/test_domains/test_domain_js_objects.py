"""Tests object descriptions in the JavaScript domain."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sphinx import addnodes
from sphinx.testing import restructuredtext
from sphinx.testing.util import assert_node

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_js_prefix_and_attributes(app: SphinxTestApp) -> None:
    text = '.. js:module:: mod.sub\n.. js:function:: a.b.func(x)\n.. js:data:: value\n'
    doctree = restructuredtext.parse(app, text)
    func, value = doctree.findall(addnodes.desc_signature)

    # the object name takes precedence over the module name
    assert func.astext() == 'a.b.func(x)'
    assert_node(func, module='mod.sub', object='a.b', fullname='a.b.func')
    assert_node(func, ids=['mod.sub.a.b.func'])
    assert value.astext() == 'mod.sub.value'
    assert_node(value, module='mod.sub', object=None, fullname='value')


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_js_index_text(app: SphinxTestApp) -> None:
    text = (
        '.. js:function:: f()\n'
        '.. js:function:: obj.f()\n'
        '.. js:method:: Cls.m()\n'
        '.. js:class:: Cls()\n'
        '.. js:data:: d\n'
        '.. js:attribute:: Cls.a\n'
        '.. js:attribute:: a\n'
    )
    doctree = restructuredtext.parse(app, text)
    entries = [
        e[1] for node in doctree.findall(addnodes.index) for e in node['entries']
    ]
    assert entries == [
        'f() (built-in function)',
        'obj.f() (obj method)',
        'Cls.m() (Cls method)',
        'Cls() (class)',
        'd (global variable or constant)',
        'Cls.a (Cls attribute)',
        'a (global variable or constant)',
    ]


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_js_optional_and_annotated_arguments(app: SphinxTestApp) -> None:
    text = '.. js:function:: f(a, b=1[, c[, d]])\n.. js:function:: g(...args)\n'
    doctree = restructuredtext.parse(app, text)
    f, g = doctree.findall(addnodes.desc_parameterlist)
    assert f.astext() == '(a, b=1, [c, [d]])'
    assert len(list(f.findall(addnodes.desc_optional))) == 2
    assert g.astext() == '(...args)'


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_js_nesting(app: SphinxTestApp) -> None:
    text = (
        '.. js:class:: A()\n\n'
        '   .. js:class:: B()\n\n'
        '      .. js:method:: inner()\n\n'
        '   .. js:method:: outer()\n\n'
        '.. js:function:: top()\n'
    )
    restructuredtext.parse(app, text)
    objects = app.env.domains.javascript_domain.objects
    assert list(objects) == ['A', 'A.B', 'A.B.inner', 'A.outer', 'top']


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_js_reference_context(app: SphinxTestApp) -> None:
    text = (
        '.. js:class:: A()\n\n'
        '   :js:func:`x`\n\n'
        '   .. js:method:: meth()\n\n'
        '      :js:func:`x`\n\n'
        '.. js:function:: b.func()\n\n'
        '   :js:func:`x`\n\n'
        ':js:func:`x`\n'
    )
    doctree = restructuredtext.parse(app, text)
    # functions and methods are not namespaces, the enclosing object is used
    xrefs = doctree.findall(addnodes.pending_xref)
    assert [xref['js:object'] for xref in xrefs] == ['A', 'A', 'b', None]


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_js_duplicate_object(app: SphinxTestApp) -> None:
    restructuredtext.parse(app, '.. js:function:: f()\n', docname='other')
    restructuredtext.parse(app, '.. js:data:: f\n')
    assert (
        'index.rst:1: WARNING: duplicate data description of f, other data in other'
    ) in app.warning.getvalue()
    # the last definition wins
    assert app.env.domains.javascript_domain.objects['f'] == ('index', 'f', 'data')


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    ('show_parents', 'expected'),
    [('domain', 'A.m()'), ('hide', 'm()'), ('all', 'mod.A.m()')],
)
def test_js_toc_entry_name(
    app: SphinxTestApp, show_parents: str, expected: str
) -> None:
    app.config.toc_object_entries_show_parents = show_parents
    doctree = restructuredtext.parse(app, '.. js:module:: mod\n.. js:method:: A.m()\n')
    (signode,) = doctree.findall(addnodes.desc_signature)
    assert signode['_toc_parts'] == ('mod', 'A', 'm')
    assert signode['_toc_name'] == expected
