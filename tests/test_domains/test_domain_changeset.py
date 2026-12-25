"""Tests the changeset domain."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx import addnodes
from sphinx.testing import restructuredtext
from sphinx.testing.util import assert_node

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_versionadded_without_content(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, '.. versionadded:: 1.0')
    assert_node(
        doctree[0],
        [
            addnodes.versionmodified,
            nodes.paragraph,
            nodes.inline,
            'Added in version 1.0.',
        ],
    )
    assert_node(
        doctree[0], addnodes.versionmodified, type='versionadded', version='1.0'
    )
    (para,) = doctree.findall(nodes.paragraph)
    assert_node(para, translatable=False)
    (label,) = para.findall(nodes.inline)
    assert_node(label, classes=['versionmodified', 'added'])


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_new_name_is_normalised(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, '.. version-deprecated:: 1.0')
    assert_node(doctree[0], addnodes.versionmodified, type='deprecated')
    assert doctree.astext() == 'Deprecated since version 1.0.'


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_explanation_and_content(app: SphinxTestApp) -> None:
    text = '.. versionchanged:: 1.0 Some *text*.\n\n   More.\n'
    doctree = restructuredtext.parse(app, text)
    assert_node(
        doctree[0],
        (
            [
                nodes.paragraph,
                (
                    [nodes.inline, 'Changed in version 1.0: '],
                    'Some ',
                    [nodes.emphasis, 'text'],
                    '.',
                ),
            ],
            [nodes.paragraph, 'More.'],
        ),
    )
    # the generated label must not become part of a translatable message
    assert_node(next(doctree.findall(nodes.paragraph)), translatable=False)


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_content_not_starting_with_paragraph(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, '.. versionremoved:: 1.0\n\n   * item\n')
    assert_node(
        doctree[0],
        (
            [nodes.paragraph, nodes.inline, 'Removed in version 1.0: '],
            nodes.bullet_list,
        ),
    )


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_changesets_are_registered(app: SphinxTestApp) -> None:
    text = (
        '.. py:module:: mod\n\n'
        '.. py:function:: func()\n\n'
        '   .. versionadded:: 1.0 Text\n\n'
        '.. versionadded:: 1.0\n'
        '.. deprecated:: 2.0\n'
    )
    restructuredtext.parse(app, text)
    domain = app.env.domains.changeset_domain
    in_func, toplevel = domain.get_changesets_for('1.0')
    assert in_func == (
        'versionadded',
        'index',
        5,
        'mod',
        'func',
        'Added in version 1.0: Text',
    )
    assert (toplevel.module, toplevel.descname) == ('mod', '')
    assert [c.type for c in domain.get_changesets_for('2.0')] == ['deprecated']
