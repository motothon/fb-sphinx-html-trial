"""Tests sphinx.util.docfields."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from docutils import nodes

from sphinx import addnodes
from sphinx.util.docfields import DocFieldTransformer, Field, GroupedField

if TYPE_CHECKING:
    from typing import Any


def _field(name: str, body: str) -> nodes.field:
    return nodes.field(
        '',
        nodes.field_name('', name),
        nodes.field_body('', nodes.paragraph('', body)),
    )


def test_transform_all() -> None:
    raises = GroupedField('exceptions', label='Raises', names=('raises',))
    returns = Field('returnvalue', label='Returns', has_arg=False, names=('returns',))
    directive: Any = SimpleNamespace(
        domain='',
        env=SimpleNamespace(),
        state=SimpleNamespace(inliner=object()),
        get_field_type_map=lambda: {
            'raises': (raises, False),
            'returns': (returns, False),
        },
    )
    nested = nodes.field_list('', _field('raises Nested', 'untouched'))
    content = addnodes.desc_content(
        '',
        nodes.paragraph('', 'text'),
        nodes.field_list(
            '',
            _field('raises A', 'first'),
            _field('returns', 'value'),
            _field('custom', 'kept'),
            _field('raises B', 'second'),
        ),
        nodes.block_quote('', nested),
    )
    DocFieldTransformer(directive).transform_all(content)

    # grouped fields are merged at the position of the first field
    field_list = content[1]
    assert isinstance(field_list, nodes.field_list)
    assert [field.children[0].astext() for field in field_list] == [
        'Raises',
        'Returns',
        'Custom',
    ]
    assert len(list(field_list[0].findall(nodes.list_item))) == 2
    # only immediate children are transformed
    assert content[2].children[0] is nested
    assert nested[0].children[0].astext() == 'raises Nested'
