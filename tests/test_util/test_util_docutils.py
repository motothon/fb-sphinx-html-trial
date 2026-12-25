"""Tests util.utils functions."""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from docutils import nodes
from docutils.statemachine import StringList

from sphinx.util.docutils import (
    SphinxFileOutput,
    SphinxTranslator,
    docutils_namespace,
    is_role_registered,
    new_document,
    register_node,
    register_role,
    switch_source_input,
    unregister_role,
)

if TYPE_CHECKING:
    from pathlib import Path

    from sphinx.builders import Builder
    from sphinx.testing.util import SphinxTestApp


def test_register_node() -> None:
    class custom_node(nodes.Element):
        pass

    with docutils_namespace():
        register_node(custom_node)

        # check registered
        assert hasattr(nodes.GenericNodeVisitor, 'visit_custom_node')
        assert hasattr(nodes.GenericNodeVisitor, 'depart_custom_node')
        assert hasattr(nodes.SparseNodeVisitor, 'visit_custom_node')
        assert hasattr(nodes.SparseNodeVisitor, 'depart_custom_node')

    # check unregistered outside namespace
    assert not hasattr(nodes.GenericNodeVisitor, 'visit_custom_node')
    assert not hasattr(nodes.GenericNodeVisitor, 'depart_custom_node')
    assert not hasattr(nodes.SparseNodeVisitor, 'visit_custom_node')
    assert not hasattr(nodes.SparseNodeVisitor, 'depart_custom_node')


def test_SphinxFileOutput(tmp_path: Path) -> None:
    content = 'Hello Sphinx World'

    # write test.txt at first
    filename = tmp_path / 'test.txt'
    output = SphinxFileOutput(destination_path=str(filename))
    output.write(content)
    os.utime(filename, ns=(0, 0))

    # overwrite it again
    output.write(content)
    assert filename.stat().st_mtime_ns != 0  # updated

    # write test2.txt at first
    filename = tmp_path / 'test2.txt'
    output = SphinxFileOutput(destination_path=str(filename), overwrite_if_changed=True)
    output.write(content)
    os.utime(filename, ns=(0, 0))

    # overwrite it again
    output.write(content)
    assert filename.stat().st_mtime_ns == 0  # not updated

    # overwrite it again (content changed)
    output.write(content + '; content change')
    assert filename.stat().st_mtime_ns != 0  # updated


@pytest.mark.sphinx('html', testroot='root')
def test_SphinxTranslator(app: SphinxTestApp) -> None:
    class CustomNode(nodes.inline):
        pass

    class MyTranslator(SphinxTranslator):
        def __init__(self, document: nodes.document, builder: Builder):
            self.called: list[str] = []
            super().__init__(document, builder)

        def visit_document(self, node: nodes.document) -> None:
            pass

        def depart_document(self, node: nodes.document) -> None:
            pass

        def visit_inline(self, node: nodes.inline) -> None:
            self.called.append('visit_inline')

        def depart_inline(self, node: nodes.inline) -> None:
            self.called.append('depart_inline')

    document = new_document('')
    document += CustomNode()

    translator = MyTranslator(document, app.builder)
    document.walkabout(translator)

    # MyTranslator does not have visit_CustomNode. But it calls visit_inline instead.
    assert translator.called == ['visit_inline', 'depart_inline']


def test_new_document() -> None:
    first = new_document('first.rst')
    second = new_document('second.rst')
    assert first is not second
    assert first['source'] == 'first.rst'
    assert second['source'] == 'second.rst'
    assert second.current_source == 'second.rst'
    assert second.children == []

    # the reporter is shared, but each document has its own settings
    assert first.reporter is second.reporter
    assert first.settings is not second.settings
    first.settings.spam = 'eggs'
    assert not hasattr(second.settings, 'spam')
    assert not hasattr(new_document('third.rst').settings, 'spam')

    # explicit settings are used as-is
    assert new_document('x', first.settings).settings is first.settings


def test_unregister_role() -> None:
    def role(*args, **kwargs):  # type: ignore[no-untyped-def]
        return [], []

    with docutils_namespace():
        register_role('custom-role', role)
        assert is_role_registered('custom-role')
        unregister_role('custom-role')
        assert not is_role_registered('custom-role')
        # roles that are not registered are ignored
        unregister_role('custom-role')


def test_switch_source_input() -> None:
    def original(lineno: int | None = None) -> tuple[str, int]:
        return 'original.rst', 1

    reporter = SimpleNamespace(get_source_and_line=original)
    state = SimpleNamespace(memo=SimpleNamespace(reporter=reporter))
    content = StringList(['spam', 'eggs'], items=[('doc.py', 10), ('doc.py', 20)])

    with switch_source_input(state, content):  # type: ignore[arg-type]
        assert reporter.get_source_and_line(1) == ('doc.py', 11)
        assert reporter.get_source_and_line(2) == ('doc.py', 21)
    assert reporter.get_source_and_line is original

    # the original method is restored when an exception is raised
    with pytest.raises(ZeroDivisionError):  # NoQA: SIM117
        with switch_source_input(state, content):  # type: ignore[arg-type]
            raise ZeroDivisionError
    assert reporter.get_source_and_line is original
