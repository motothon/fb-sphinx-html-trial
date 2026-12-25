"""Tests object registration and nesting in the Python domain."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sphinx import addnodes
from sphinx.testing import restructuredtext

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    ('signature', 'fullname', 'text'),
    [
        ('meth()', 'A.B.meth', 'meth()'),
        ('A.B.meth()', 'A.B.meth', 'meth()'),
        # the name only shares its first characters with the current class
        ('A.Bc.meth()', 'A.B.A.Bc.meth', 'A.Bc.meth()'),
        ('A.B.C.meth()', 'A.B.C.meth', 'C.meth()'),
    ],
)
def test_class_prefix(
    app: SphinxTestApp, signature: str, fullname: str, text: str
) -> None:
    doctree = restructuredtext.parse(
        app, f'.. py:class:: A.B\n\n   .. py:method:: {signature}\n'
    )
    _cls, meth = doctree.findall(addnodes.desc_signature)
    assert meth['class'] == 'A.B'
    assert meth['fullname'] == fullname
    assert meth['module'] is None
    assert meth.astext() == text
    assert list(app.env.domains.python_domain.objects) == ['A.B', fullname]


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_nesting_with_invalid_class_signature(app: SphinxTestApp) -> None:
    """The enclosing class is kept after a nested class that cannot be parsed."""
    text = (
        '.. py:class:: A\n\n'
        '   .. py:class:: not valid\n\n'
        '      text\n\n'
        '   .. py:method:: meth()\n\n'
        '.. py:function:: func()\n'
    )
    restructuredtext.parse(app, text)
    objects = app.env.domains.python_domain.objects
    assert list(objects) == ['A', 'A.meth', 'func']


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_module_option_is_restored(app: SphinxTestApp) -> None:
    text = (
        '.. py:module:: outer\n\n'
        '.. py:class:: A\n'
        '   :module: inner\n\n'
        '   .. py:method:: meth()\n\n'
        '.. py:function:: func()\n'
    )
    restructuredtext.parse(app, text)
    objects = app.env.domains.python_domain.objects
    assert list(objects) == ['outer', 'inner.A', 'inner.A.meth', 'outer.func']


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_canonical_of_type_is_not_registered(app: SphinxTestApp) -> None:
    """``:canonical:`` is the aliased type for py:type, not another name."""
    text = (
        '.. py:class:: A\n   :canonical: _impl.A\n\n'
        '.. py:type:: T\n   :canonical: int | str\n'
    )
    restructuredtext.parse(app, text)
    objects = app.env.domains.python_domain.objects
    assert list(objects) == ['A', '_impl.A', 'T']
    assert objects['_impl.A'].aliased


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_annotation_option(app: SphinxTestApp) -> None:
    text = '.. py:attribute:: x\n   :annotation: = 1\n'
    doctree = restructuredtext.parse(app, text)
    (signode,) = doctree.findall(addnodes.desc_signature)
    assert signode.astext() == 'x = 1'


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    ('show_parents', 'expected'),
    [
        ('domain', ['A', 'A.m()', 'A.a']),
        ('hide', ['A', 'm()', 'a']),
        ('all', ['mod.A', 'mod.A.m()', 'mod.A.a']),
    ],
)
def test_toc_entry_name(
    app: SphinxTestApp, show_parents: str, expected: list[str]
) -> None:
    app.config.toc_object_entries_show_parents = show_parents
    text = (
        '.. py:module:: mod\n\n'
        '.. py:class:: A\n\n'
        '   .. py:classmethod:: m()\n'
        '   .. py:attribute:: a\n'
    )
    doctree = restructuredtext.parse(app, text)
    signodes = list(doctree.findall(addnodes.desc_signature))
    assert [signode['_toc_name'] for signode in signodes] == expected
    assert signodes[1]['_toc_parts'] == ('mod', 'A', 'm')
