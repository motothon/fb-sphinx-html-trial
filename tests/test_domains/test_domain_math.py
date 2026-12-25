"""Tests the math domain."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_equation_numbers(app: SphinxTestApp) -> None:
    app.env.prepare_settings('index')
    domain = app.env.domains.math_domain
    domain.note_equation('index', 'first')
    domain.note_equation('index', 'second')

    assert domain.get_equation_number_for('first') == 1
    assert domain.get_equation_number_for('second') == 2
    assert domain.get_equation_number_for('unknown') is None
    assert app.warning.getvalue() == ''


@pytest.mark.sphinx(
    'dummy', testroot='_blank', confoverrides={'show_warning_types': True}
)
def test_duplicate_equation_label(app: SphinxTestApp) -> None:
    app.env.prepare_settings('index')
    domain = app.env.domains.math_domain
    domain.note_equation('other', 'label')
    domain.note_equation('index', 'label', location=('index', 3))

    warnings = app.warning.getvalue()
    assert (
        'index.rst:3: WARNING: duplicate label of equation label, '
        'other instance in other [ref.equation]'
    ) in warnings
    # the last definition wins
    assert domain.equations['label'][0] == 'index'
