"""Test loading objects for the autodoc extension.

These tests concentrate on uncommon and invalid objects.
"""

from __future__ import annotations

import logging
import sys
from textwrap import dedent
from typing import TYPE_CHECKING

import pytest

from sphinx.ext.autodoc.mock import MockFinder, mock
from sphinx.ext.autodoc.type_comment import get_type_comment

from tests.test_ext_autodoc.autodoc_util import do_autodoc

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from sphinx.testing.util import SphinxTestApp

MODNAME = 'autodoc_loader_target'


@pytest.fixture
def make_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[str], None]]:
    def make(source: str) -> None:
        path = tmp_path / f'{MODNAME}.py'
        path.write_text(dedent(source), encoding='utf-8')

    monkeypatch.syspath_prepend(tmp_path)
    yield make
    sys.modules.pop(MODNAME, None)


def test_mock_is_removed_on_error() -> None:
    meta_path = list(sys.meta_path)
    with pytest.raises(RuntimeError), mock(['spam_missing']):  # NoQA: PT012
        assert isinstance(sys.meta_path[0], MockFinder)
        import spam_missing  # type: ignore[import-not-found]  # NoQA: F401

        raise RuntimeError
    assert sys.meta_path == meta_path
    assert 'spam_missing' not in sys.modules


def test_get_type_comment(make_module: Callable[[str], None]) -> None:
    make_module("""\
        def func(a, b):
            # type: (int, str) -> bool
            pass

        def uncommented(a):
            pass

        def invalid(a):
            # type: (int -> bool
            pass

        def mismatched(a, b):
            # type: (int) -> bool
            pass

        class Cls:
            def meth(self, a):
                # type: (int) -> str
                pass
    """)
    module = __import__(MODNAME)

    sig = get_type_comment(module.func)
    assert sig is not None
    assert list(sig.parameters) == ['a', 'b']
    assert sig.return_annotation == 'bool'

    sig = get_type_comment(module.Cls.meth, bound_method=True)
    assert sig is not None
    assert list(sig.parameters) == ['a']
    assert sig.return_annotation == 'str'

    assert get_type_comment(module.uncommented) is None
    assert get_type_comment(module.invalid) is None
    assert get_type_comment(module.mismatched) is None
    # no source code
    assert get_type_comment(len) is None


@pytest.mark.sphinx('html', testroot='ext-autodoc')
@pytest.mark.parametrize('obj_type', ['data', 'attribute', 'function'])
def test_missing_object(app: SphinxTestApp, obj_type: str) -> None:
    name = 'target.Class.missing' if obj_type == 'attribute' else 'target.missing'
    assert list(do_autodoc(app, obj_type, name)) == []  # type: ignore[arg-type]
    assert "failed to import '" in app.warning.getvalue()
    assert app.env.docname in app.env.reread_always


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_invalid_names(app: SphinxTestApp) -> None:
    assert list(do_autodoc(app, 'function', 'not a name')) == []
    assert "invalid signature for autofunction ('not a name')" in (
        app.warning.getvalue()
    )
    assert list(do_autodoc(app, 'module', 'target::missing')) == []
    assert '"::" in automodule name doesn\'t make sense' in app.warning.getvalue()


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_autoproperty_of_non_property(app: SphinxTestApp) -> None:
    assert list(do_autodoc(app, 'property', 'target.Class.meth')) == []


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_invalid_module_all(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module("""\
        __all__ = 'spam'

        def spam():
            '''docstring'''
    """)
    actual = do_autodoc(app, 'module', MODNAME, {'members': None})
    assert '.. py:function:: spam()' in list(actual)
    assert '__all__ should be a list of strings' in app.warning.getvalue()


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_invalid_module_all_ignored(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module("__all__ = 'spam'\n")
    do_autodoc(app, 'module', MODNAME, {'members': None, 'ignore-module-all': None})
    assert app.warning.getvalue() == ''


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_value_without_repr(
    app: SphinxTestApp,
    make_module: Callable[[str], None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    # pytest does not ignore errors on formatting debug messages
    caplog.set_level(logging.INFO, logger='sphinx')
    make_module("""\
        class Broken:
            def __repr__(self):
                raise TypeError

        #: docstring
        broken = Broken()
    """)
    actual = do_autodoc(app, 'data', f'{MODNAME}.broken')
    # the variable is documented without its value
    assert list(actual) == [
        '',
        '.. py:data:: broken',
        f'   :module: {MODNAME}',
        '   :value: ',
        '',
        '   docstring',
        '',
    ]


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_attribute_of_unhashable_instance(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module("""\
        class Cls:
            __hash__ = None

            def __init__(self):
                self.attr = 1

        instance = Cls()
    """)
    actual = do_autodoc(app, 'attribute', f'{MODNAME}::instance.attr')
    assert '.. py:attribute:: instance.attr' in list(actual)
    assert '   :value: 1' in list(actual)


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_docstring_equal_to_object_name(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    # a line without an argument list is not a signature
    make_module("""\
        def spam(a):
            '''spam

            eggs
            '''
    """)
    actual = do_autodoc(app, 'function', f'{MODNAME}.spam')
    assert list(actual) == [
        '',
        '.. py:function:: spam(a)',
        f'   :module: {MODNAME}',
        '',
        '   spam',
        '',
        '   eggs',
        '',
    ]


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_explicit_signature(app: SphinxTestApp) -> None:
    actual = do_autodoc(app, 'function', 'target.overload.sum(a, b) -> spam')
    assert '.. py:function:: sum(a, b) -> spam' in list(actual)
    assert not any('sum(x: int' in line for line in actual)

    actual = do_autodoc(app, 'function', 'target.overload.sum()')
    assert '.. py:function:: sum()' in list(actual)


@pytest.mark.sphinx(
    'html',
    testroot='ext-autodoc',
    confoverrides={'autodoc_use_type_comments': False},
)
def test_type_comments_disabled(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module('attr = 1  # type: int\n')
    actual = do_autodoc(app, 'data', f'{MODNAME}.attr')
    assert '   :type: int' not in list(actual)


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_process_bases_only_with_show_inheritance(app: SphinxTestApp) -> None:
    names = []

    def on_process_bases(app, name, obj, options, bases):  # type: ignore[no-untyped-def]
        names.append(name)

    app.connect('autodoc-process-bases', on_process_bases)
    do_autodoc(app, 'class', 'target.classes.Quux')
    assert names == []
    do_autodoc(app, 'class', 'target.classes.Quux', {'show-inheritance': None})
    assert names == ['target.classes.Quux']


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_process_bases_receives_directive_options(app: SphinxTestApp) -> None:
    received = []

    def on_process_bases(app, name, obj, options, bases):  # type: ignore[no-untyped-def]
        received.append((options.show_inheritance, options.members, options.no_value))

    app.connect('autodoc-process-bases', on_process_bases)
    options = {'show-inheritance': None, 'members': 'meth'}
    do_autodoc(app, 'class', 'target.classes.Quux', options)
    assert received == [(True, ['meth'], None)]


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_signature_event_result(app: SphinxTestApp) -> None:
    app.connect('autodoc-process-signature', lambda *args: ('(spam)', 'eggs'))
    actual = do_autodoc(app, 'function', 'target.process_docstring.func')
    assert '.. py:function:: func(spam) -> eggs' in list(actual)


@pytest.mark.skipif(sys.version_info < (3, 12), reason='requires PEP 695')
@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_type_alias_with_unresolvable_value(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module("""\
        #: docstring
        type Alias = Missing
    """)
    actual = do_autodoc(app, 'type', f'{MODNAME}.Alias')
    assert '.. py:type:: Alias' in list(actual)
    assert '   docstring' in list(actual)
    assert f'{MODNAME}.Alias' in app.warning.getvalue()


@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_undocumented_new_type(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module("""\
        from typing import NewType

        UserId = NewType('UserId', int)
    """)
    # the documentation of ``typing.NewType`` must not be shown
    actual = do_autodoc(app, 'class', f'{MODNAME}.UserId')
    assert list(actual) == [
        '',
        '.. py:class:: UserId',
        f'   :module: {MODNAME}',
        '',
        '   alias of :py:class:`int`',
        '',
    ]


@pytest.mark.skipif(sys.version_info < (3, 12), reason='requires PEP 695')
@pytest.mark.sphinx('html', testroot='ext-autodoc')
def test_undocumented_type_alias(
    app: SphinxTestApp, make_module: Callable[[str], None]
) -> None:
    make_module('type Alias = int\n')
    # the documentation of ``typing.TypeAliasType`` must not be shown
    actual = do_autodoc(app, 'type', f'{MODNAME}.Alias')
    assert list(actual) == [
        '',
        '.. py:type:: Alias',
        f'   :module: {MODNAME}',
        '   :canonical: int',
        '',
    ]
