"""Tests sphinx.util.cfamily."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx.util.cfamily import (
    ASTAttributeList,
    ASTCPPAttribute,
    ASTGnuAttribute,
    ASTGnuAttributeList,
    ASTIdAttribute,
    ASTParenAttribute,
)

if TYPE_CHECKING:
    from sphinx.util.cfamily import ASTAttribute


@pytest.mark.parametrize(
    ('attrs', 'expected'),
    [
        ([], ''),
        ([ASTIdAttribute('id')], 'id'),
        (
            [
                ASTCPPAttribute('nodiscard'),
                ASTGnuAttributeList([ASTGnuAttribute('a', None)]),
                ASTParenAttribute('paren', 'arg'),
            ],
            '[[nodiscard]] __attribute__((a)) paren(arg)',
        ),
    ],
)
def test_ASTAttributeList_stringify(attrs: list[ASTAttribute], expected: str) -> None:
    attr_list = ASTAttributeList(attrs)
    assert str(attr_list) == expected
    assert attr_list.get_display_string() == expected

    # the text is consistent with the rendered signature
    signode = nodes.TextElement()
    attr_list.describe_signature(signode)
    assert signode.astext() == expected
