"""Test the auto directives as they are used in documents."""

from __future__ import annotations

import gc
from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx import addnodes
from sphinx.ext.autodoc._property_types import _ModuleProperties
from sphinx.ext.autodoc.directive import DummyOptionSpec, _AutodocAttrGetter
from sphinx.testing import restructuredtext

if TYPE_CHECKING:
    from typing import Any

    from sphinx.testing.util import SphinxTestApp


def test_attr_getter() -> None:
    def getter(obj: Any, name: str, *defargs: Any) -> Any:
        return type(obj).__name__, name, defargs

    get_attr = _AutodocAttrGetter({int: getter})
    # registered types, and their subclasses
    assert get_attr(1, 'spam') == ('int', 'spam', ())
    assert get_attr(True, 'spam', None) == ('bool', 'spam', (None,))
    # anything else
    assert get_attr('', 'spam', None) is None
    with pytest.raises(AttributeError):
        get_attr('', 'spam')

    assert repr(get_attr).startswith("_AutodocAttrGetter({<class 'int'>: ")
    with pytest.raises(AttributeError, match='immutable'):
        get_attr._attr_getters = ()


def test_dummy_option_spec() -> None:
    # docutils ignores all options if the option_spec is false
    option_spec = DummyOptionSpec()
    assert option_spec
    assert option_spec['anything']('value') == 'value'


def test_module_properties_name() -> None:
    props = _ModuleProperties(
        module_name='spam.eggs',
        docstring_lines=(),
        file_path=None,
        all=None,
        _obj=gc,
        _obj___module__=None,
    )
    assert props.name == 'eggs'
    assert (*props.parent_names, props.name) == ('spam', 'eggs')


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_directive(app: SphinxTestApp) -> None:
    app.env.current_document.docname = 'index'
    text = '.. autofunction:: target.process_docstring.func\n\n   Additional content.\n'
    doctree = restructuredtext.parse(app, text)

    content = next(doctree.findall(addnodes.desc_content))
    assert content[0].astext().startswith('first line')
    assert content[-1].astext() == 'Additional content.'
    dependencies = doctree.settings.record_dependencies.list
    assert any(path.endswith('process_docstring.py') for path in dependencies)


@pytest.mark.sphinx('html', testroot='ext-autodoc')
@pytest.mark.parametrize('option', [':member-order: random', ':unknown:'])
def test_directive_invalid_option(app: SphinxTestApp, option: str) -> None:
    app.env.current_document.docname = 'index'
    text = f'.. autoclass:: target.Class\n   {option}\n\nparagraph\n'
    doctree = restructuredtext.parse(app, text)

    # only the broken directive is dropped
    assert [node.astext() for node in doctree] == ['paragraph']
    assert 'An option to autoclass is either unknown' in app.warning.getvalue()


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_directive_missing_object(app: SphinxTestApp) -> None:
    app.env.current_document.docname = 'index'
    text = '.. autofunction:: target.does_not_exist\n'
    doctree = restructuredtext.parse(app, text)
    assert len(doctree) == 0
    assert "failed to import 'does_not_exist'" in app.warning.getvalue()
    # the object may become available without any change of the document
    assert 'index' in app.env.reread_always


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_directive_tab_width(app: SphinxTestApp, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import target  # type: ignore[import-not-found]

    def func() -> None:
        pass

    func.__doc__ = 'summary\n\n::\n\n\tcode'
    monkeypatch.setattr(target, 'tabbed_func', func, raising=False)

    app.env.current_document.docname = 'index'
    app.env.settings['tab_width'] = 4
    doctree = restructuredtext.parse(app, '.. autofunction:: target.tabbed_func\n')
    assert next(doctree.findall(nodes.literal_block)).astext() == 'code'
