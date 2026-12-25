"""Test the patched directives."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx.testing import restructuredtext
from sphinx.testing.util import assert_node

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('html', testroot='_blank')
def test_code_directive(app: SphinxTestApp) -> None:
    # normal case
    text = '.. code::\n\n   print("hello world")\n'

    doctree = restructuredtext.parse(app, text)
    assert_node(doctree, [nodes.document, nodes.literal_block, 'print("hello world")'])
    assert_node(doctree[0], language='default', highlight_args={})

    # with language
    text = '.. code:: python\n\n   print("hello world")\n'

    doctree = restructuredtext.parse(app, text)
    assert_node(doctree, [nodes.document, nodes.literal_block, 'print("hello world")'])
    assert_node(doctree[0], language='python', highlight_args={})

    # :number-lines: option
    text = '.. code:: python\n   :number-lines:\n\n   print("hello world")\n'

    doctree = restructuredtext.parse(app, text)
    assert_node(doctree, [nodes.document, nodes.literal_block, 'print("hello world")'])
    assert_node(doctree[0], language='python', linenos=True, highlight_args={})

    # :number-lines: option
    text = '.. code:: python\n   :number-lines: 5\n\n   print("hello world")\n'

    doctree = restructuredtext.parse(app, text)
    assert_node(doctree, [nodes.document, nodes.literal_block, 'print("hello world")'])
    assert_node(
        doctree[0], language='python', linenos=True, highlight_args={'linenostart': 5}
    )


@pytest.mark.sphinx('html', testroot='directive-csv-table')
def test_csv_table_directive(app):
    # relative path from current document
    text = '.. csv-table::\n   :file: example.csv\n'
    doctree = restructuredtext.parse(app, text, docname='subdir/index')
    assert_node(
        doctree,
        (
            [
                nodes.table,
                nodes.tgroup,
                (nodes.colspec, nodes.colspec, nodes.colspec, [nodes.tbody, nodes.row]),
            ],
        ),
    )
    assert_node(
        doctree[0][0][3][0],
        (
            [nodes.entry, nodes.paragraph, 'FOO'],
            [nodes.entry, nodes.paragraph, 'BAR'],
            [nodes.entry, nodes.paragraph, 'BAZ'],
        ),
    )

    # absolute path from source directory
    text = '.. csv-table::\n   :file: /example.csv\n'
    doctree = restructuredtext.parse(app, text, docname='subdir/index')
    assert_node(
        doctree,
        (
            [
                nodes.table,
                nodes.tgroup,
                (nodes.colspec, nodes.colspec, nodes.colspec, [nodes.tbody, nodes.row]),
            ],
        ),
    )
    assert_node(
        doctree[0][0][3][0],
        (
            [nodes.entry, nodes.paragraph, 'foo'],
            [nodes.entry, nodes.paragraph, 'bar'],
            [nodes.entry, nodes.paragraph, 'baz'],
        ),
    )


@pytest.mark.sphinx('html', testroot='_blank')
def test_math_directive(app: SphinxTestApp) -> None:
    # normal case
    text = '.. math:: E = mc^2'
    doctree = restructuredtext.parse(app, text)
    assert_node(doctree, [nodes.document, nodes.math_block, 'E = mc^2\n\n'])

    # :name: option
    text = '.. math:: E = mc^2\n   :name: eq1\n'
    doctree = restructuredtext.parse(app, text)
    assert_node(
        doctree, [nodes.document, (nodes.target, [nodes.math_block, 'E = mc^2\n\n'])]
    )
    assert_node(doctree[1], nodes.math_block, docname='index', label='eq1', number=1)

    # :label: option
    text = '.. math:: E = mc^2\n   :label: eq2\n'
    doctree = restructuredtext.parse(app, text)
    assert_node(
        doctree, [nodes.document, (nodes.target, [nodes.math_block, 'E = mc^2\n\n'])]
    )
    assert_node(doctree[1], nodes.math_block, docname='index', label='eq2', number=2)

    # :label: option without value
    text = '.. math:: E = mc^2\n   :label:\n'
    doctree = restructuredtext.parse(app, text)
    assert_node(
        doctree, [nodes.document, (nodes.target, [nodes.math_block, 'E = mc^2\n\n'])]
    )
    assert_node(
        doctree[1],
        nodes.math_block,
        ids=['equation-index-0'],
        docname='index',
        label='index:0',
        number=3,
    )


@pytest.mark.sphinx('html', testroot='_blank')
def test_math_directive_without_label(app: SphinxTestApp) -> None:
    # no target and no number are needed
    text = '.. math::\n   :no-wrap:\n\n   E = mc^2\n'
    doctree = restructuredtext.parse(app, text)
    assert_node(doctree, [nodes.document, nodes.math_block, 'E = mc^2'])
    assert_node(doctree[0], label=None, number=None, ids=[], nowrap=True)


@pytest.mark.sphinx('html', testroot='_blank')
def test_rubric_directive(app: SphinxTestApp) -> None:
    text = """\
.. rubric:: The *title*
   :class: extra
   :name: my-rubric
   :heading-level: 3
"""
    doctree = restructuredtext.parse(app, text)
    assert_node(
        doctree, [nodes.document, nodes.rubric, ('The ', [nodes.emphasis, 'title'])]
    )
    # the writers compare the level to integers
    rubric = next(doctree.findall(nodes.rubric))
    assert_node(rubric, classes=['extra'], names=['my-rubric'], ids=['my-rubric'])
    assert rubric['heading-level'] == 3

    doctree = restructuredtext.parse(app, '.. rubric:: Title\n')
    assert 'heading-level' not in next(doctree.findall(nodes.rubric))

    # problems in the title are reported
    restructuredtext.parse(app, '.. rubric:: *Title\n')
    assert 'Inline emphasis start-string without' in app.warning.getvalue()


@pytest.mark.sphinx('html', testroot='_blank')
def test_collapsible_admonition(app: SphinxTestApp) -> None:
    text = """\
.. note:: plain

.. note::
   :collapsible:
   :class: extra

   default

.. admonition:: Title
   :collapsible: closed
   :name: my-note

   closed
"""
    doctree = restructuredtext.parse(app, text)
    plain, default = doctree.findall(nodes.note)
    (closed,) = doctree.findall(nodes.admonition)
    assert 'collapsible' not in plain
    assert_node(default, nodes.note, collapsible='open', classes=['extra'])
    assert_node(closed, nodes.admonition, collapsible='closed', names=['my-note'])
    assert closed['classes'] == ['admonition-title']
