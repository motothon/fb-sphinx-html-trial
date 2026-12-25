"""Tests the citation domain."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sphinx.addnodes import pending_xref
from sphinx.testing import restructuredtext
from sphinx.testing.util import assert_node

if TYPE_CHECKING:
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_citation_is_registered(app: SphinxTestApp) -> None:
    doctree = restructuredtext.parse(app, 'See [ref]_.\n\n.. [ref] text\n')
    domain = app.env.domains.citation_domain
    assert domain.citations == {'ref': ('index', 'ref', 3)}
    assert domain.citation_refs == {'ref': {'index'}}

    (xref,) = doctree.findall(pending_xref)
    assert_node(xref, refdomain='citation', reftype='ref', reftarget='ref')
    assert xref.line == 1


@pytest.mark.sphinx('dummy', testroot='_blank')
def test_duplicate_citation(app: SphinxTestApp) -> None:
    restructuredtext.parse(app, '.. [ref] text\n', docname='other')
    restructuredtext.parse(app, '\n.. [ref] text\n')
    warnings = app.warning.getvalue()
    assert 'index.rst:2: WARNING: duplicate citation ref, other instance in' in warnings
    assert 'other' in warnings.rpartition('other instance in')[2]
    # the last definition wins
    assert app.env.domains.citation_domain.citations['ref'][0] == 'index'
