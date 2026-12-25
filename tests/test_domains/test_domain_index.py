"""Tests the index domain."""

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
def test_index_directive(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, '.. index:: pair: a; b\n           ! c, d\n')
    assert_node(doctree, (addnodes.index, nodes.target))
    assert_node(
        doctree[0],
        entries=[
            ('pair', 'a; b', 'index-0', '', None),
            ('single', 'c', 'index-0', 'main', None),
            ('single', 'd', 'index-0', '', None),
        ],
    )


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    ('text', 'title', 'entries'),
    [
        ('term', 'term', [('single', 'term', 'index-0', '', None)]),
        ('!term', 'term', [('single', 'term', 'index-0', 'main', None)]),
        # without an explicit title, the text is a single entry and never split
        ('a, b', 'a, b', [('single', 'a, b', 'index-0', '', None)]),
        ('text <pair: a; b>', 'text', [('pair', 'a; b', 'index-0', '', None)]),
        ('text <!a>', 'text', [('single', 'a', 'index-0', 'main', None)]),
        (
            'text <a, b>',
            'text',
            [
                ('single', 'a', 'index-0', '', None),
                ('single', 'b', 'index-0', '', None),
            ],
        ),
    ],
)
def test_index_role(
    app: SphinxTestApp,
    text: str,
    title: str,
    entries: list[tuple[str, str, str, str, None]],
) -> None:
    doctree = restructuredtext.parse(app, f':index:`{text}`')
    assert_node(doctree[0], ([addnodes.index, ()], nodes.target, title))
    (index,) = doctree.findall(addnodes.index)
    assert_node(index, entries=entries)
    (target,) = doctree.findall(nodes.target)
    assert_node(target, ids=['index-0'])
    assert app.env.domains.index_domain.entries['index'] == entries
