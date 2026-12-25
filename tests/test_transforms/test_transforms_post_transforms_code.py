from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx import addnodes
from sphinx.transforms.post_transforms.code import (
    HighlightLanguageVisitor,
    TrimDoctestFlagsTransform,
)
from sphinx.util.docutils import new_document

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('html', testroot='trim_doctest_flags')
def test_trim_doctest_flags_html(app: SphinxTestApp) -> None:
    app.build()

    result = (app.outdir / 'index.html').read_text(encoding='utf8')
    assert 'FOO' not in result
    assert 'BAR' in result
    assert 'BAZ' not in result
    assert 'QUX' not in result
    assert 'QUUX' not in result
    assert 'CORGE' not in result
    assert 'GRAULT' in result
    assert '<span class="n">now</span><span class="p">()</span>   \n' not in result
    assert '<span class="n">now</span><span class="p">()</span>\n' in result


@pytest.mark.sphinx(
    'html',
    testroot='trim_doctest_flags',
    confoverrides={'trim_doctest_flags': False},
)
def test_trim_doctest_flags_disabled(app: SphinxTestApp) -> None:
    app.build()

    result = (app.outdir / 'index.html').read_text(encoding='utf8')
    assert 'FOO' in result
    assert 'BAR' in result
    assert 'BAZ' in result
    assert 'QUX' in result
    assert 'QUUX' not in result
    assert 'CORGE' not in result
    assert 'GRAULT' in result


@pytest.mark.sphinx('latex', testroot='trim_doctest_flags')
def test_trim_doctest_flags_latex(app: SphinxTestApp) -> None:
    app.build()

    result = (app.outdir / 'projectnamenotset.tex').read_text(encoding='utf8')
    assert 'FOO' not in result
    assert 'BAR' in result
    assert 'BAZ' not in result
    assert 'QUX' not in result
    assert 'QUUX' not in result
    assert 'CORGE' not in result
    assert 'GRAULT' in result


@pytest.mark.parametrize(
    ('language', 'source', 'expected'),
    [
        ('pycon', 'text', True),
        ('pycon3', 'text', True),
        ('python', '>>> 1', True),
        ('py3', '>>> 1', True),
        ('default', '>>> 1', True),
        ('default', '1', False),
        ('none', '>>> 1', False),
        ('ruby', '>>> 1', False),
        (None, '>>> 1', False),
        ('guess', 'plain text', False),
    ],
)
def test_is_pyconsole(language: str | None, source: str, expected: bool) -> None:
    transform = TrimDoctestFlagsTransform(new_document('<source>'))
    node = nodes.literal_block(source, source)
    if language is not None:
        node['language'] = language
    assert transform.is_pyconsole(node) is expected

    # parsed-literal
    node.rawsource = f'*{source}*'
    assert transform.is_pyconsole(node) is False


def _highlight_settings(*children: nodes.Node) -> list[tuple[str, bool, bool]]:
    document = new_document('<source>')
    document += children
    document.walkabout(HighlightLanguageVisitor(document, 'default'))
    return [
        (node['language'], node['force'], node['linenos'])
        for node in document.findall(nodes.literal_block)
    ]


def _literal(line_count: int, *, final_newline: bool = False) -> nodes.literal_block:
    text = '\n'.join(['line'] * line_count) + '\n' * final_newline
    return nodes.literal_block(text, text)


def test_highlight_language_visitor() -> None:
    explicit = _literal(1)
    explicit.attributes |= {'language': 'ruby', 'force': True, 'linenos': True}
    inner_file = addnodes.start_of_file('', _literal(1))
    assert _highlight_settings(
        _literal(1),
        addnodes.highlightlang(lang='c', force=True, linenothreshold=1),
        _literal(2),
        explicit,
        # settings of an inlined document do not leak, in either direction
        inner_file,
        _literal(2),
    ) == [
        ('default', False, False),
        ('c', True, True),
        ('ruby', True, True),
        ('default', False, False),
        ('c', True, True),
    ]


def test_highlight_language_visitor_keeps_force() -> None:
    # ``literalinclude`` with :force: and without :language:
    literal = _literal(1)
    literal['force'] = True
    assert _highlight_settings(literal) == [('default', True, False)]


@pytest.mark.parametrize('final_newline', [False, True])
def test_linenothreshold_boundary(final_newline: bool) -> None:
    # only for the code blocks longer than N lines
    highlight = addnodes.highlightlang(lang='c', force=False, linenothreshold=5)
    five = _literal(5, final_newline=final_newline)
    six = _literal(6, final_newline=final_newline)
    settings = _highlight_settings(highlight, five, six)
    assert [linenos for _, _, linenos in settings] == [False, True]
