"""Tests annotation and signature parsing in the Python domain."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx import addnodes
from sphinx.addnodes import pending_xref
from sphinx.domains.python._annotations import (
    _parse_annotation,
    _parse_arglist,
    _parse_type_list,
    _pseudo_parse_arglist,
)
from sphinx.testing import restructuredtext

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    ('annotation', 'expected', 'targets'),
    [
        ('int | None', 'int | None', ['int', 'None']),
        ('Optional[int]', 'int | None', ['int', 'None']),
        ('Union[int, str]', 'int | str', ['int', 'str']),
        ('Optional[Union[a.B, C]]', 'a.B | C | None', ['a.B', 'C', 'None']),
        ('Literal[-1, b"x", None]', "Literal[-1, b'x', None]", ['Literal']),
        ('Tuple[()]', 'Tuple[()]', ['Tuple']),
        ('A[f(x, *y, k=1, **z)]', 'A[f(x, *y, k=1, **z)]', list('Afxyz')),
        ('A[f()]', 'A[f()]', ['A', 'f']),
        ('~a.b.C[~d.E]', 'C[E]', ['a.b.C', 'd.E']),
        # an empty union must not raise an error
        ('Union[()]', 'Union[()]', ['Union[()]']),
        # unsupported syntax is kept verbatim as a single reference
        ('anything else', 'anything else', ['anything else']),
        ('a + b', 'a + b', ['a + b']),
        ('a[b].c', 'a[b].c', ['a[b].c']),
        ('x[1:2]', 'x[1:2]', ['x[1:2]']),
    ],
)
def test_parse_annotation(
    app: SphinxTestApp, annotation: str, expected: str, targets: list[str]
) -> None:
    result = _parse_annotation(annotation, app.env)
    assert ''.join(node.astext() for node in result) == expected
    xrefs = [node for node in result if isinstance(node, pending_xref)]
    assert [xref['reftarget'] for xref in xrefs] == targets


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    'arglist',
    [
        'a, /',
        'a, /, b',
        'a, /, *, b',
        'a, /, *args, b',
        '*, a',
        'a, *, b=1',
        '*args, a, **kwargs',
        "a: int = 1, *b: str, **c: 'D'",
    ],
)
def test_parse_arglist(app: SphinxTestApp, arglist: str) -> None:
    params = _parse_arglist(arglist, app.env)
    assert params.astext() == f'({arglist})'


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_parse_arglist_default_value(app: SphinxTestApp) -> None:
    params = _parse_arglist('a="--x"', app.env, True, False)
    (default,) = (
        node
        for node in params.findall(nodes.inline)
        if 'default_value' in node['classes']
    )
    assert default['classes'] == ['default_value']
    assert default['support_smartquotes'] is False
    assert params['multi_line_parameter_list'] is True
    assert params['multi_line_trailing_comma'] is False


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    'tp_list',
    [
        'T',
        'T: int',
        'T: (int, str)',
        'T = int',
        'T: int = bool',
        '*Ts, **P',
        '*Ts = *tuple[int, str]',
    ],
)
def test_parse_type_list(app: SphinxTestApp, tp_list: str) -> None:
    assert _parse_type_list(tp_list, app.env).astext() == f'[{tp_list}]'


@pytest.mark.sphinx('dummy', testroot='_blank')
@pytest.mark.parametrize(
    ('arglist', 'expected'),
    [
        ('a[, b]', '(a, [b])'),
        ('[a, b]', '([a, b])'),
        ('a: int = 1[, b=[]]', '(a: int = 1, [b=[]])'),
        ('a=b==c', '(a=b==c)'),
        # brackets which do not match: keep the argument list verbatim
        ('Generic[T]', '(Generic[T])'),
        ('a[, b', '(a[, b)'),
        ('a], b', '(a], b)'),
    ],
)
def test_pseudo_parse_arglist(app: SphinxTestApp, arglist: str, expected: str) -> None:
    signode = addnodes.desc_signature()
    _pseudo_parse_arglist(signode, arglist, env=app.env)
    assert signode.astext() == expected


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_duplicate_argument_name(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, '.. py:function:: f(a, a)\n')
    (signode,) = doctree.findall(addnodes.desc_signature)
    assert signode.astext() == 'f(a, a)'
    # ast.parse() does not reject duplicated names, but inspect.Signature does
    assert "could not parse arglist ('a, a')" in app.warning.getvalue()


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_invalid_type_list(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, '.. py:function:: f[*Ts: int](a)\n')
    (signode,) = doctree.findall(addnodes.desc_signature)
    assert signode.astext() == 'f(a)'
    assert "could not parse tp_list ('*Ts: int')" in app.warning.getvalue()
