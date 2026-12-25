"""Test the option handling and helper objects of the autodoc extension."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from sphinx.ext.autodoc._directive_options import (
    Options,
    _AutoDocumenterOptions,
    _process_documenter_options,
)
from sphinx.ext.autodoc._documenters import ClassDocumenter, ModuleDocumenter
from sphinx.ext.autodoc._sentinels import (
    ALL,
    EMPTY,
    INSTANCE_ATTR,
    SUPPRESS,
    _Sentinel,
)

if TYPE_CHECKING:
    from typing import Any


def process(
    options: dict[str, Any], defaults: dict[str, Any], *, module: bool = False
) -> Options:
    documenter = ModuleDocumenter if module else ClassDocumenter
    return _process_documenter_options(
        option_spec=documenter.option_spec,
        default_options=defaults,
        options=options,
    )


def test_sentinel_repr() -> None:
    assert repr(_Sentinel('spam')) == 'spam'
    assert repr(ALL) == 'ALL'
    assert repr(EMPTY) == 'EMPTY'
    assert repr(INSTANCE_ATTR) == 'INSTANCE_ATTR'
    assert f'{SUPPRESS}' == 'SUPPRESS'


def test_options_repr() -> None:
    assert repr(Options()) == 'Options({})'
    opts = Options({'members': True, 'undoc-members': False})
    assert repr(opts) == "Options({'members': True, 'undoc-members': False})"
    assert repr(opts.copy()) == repr(opts)


def test_auto_documenter_options() -> None:
    opts = _AutoDocumenterOptions(members=['eat'], no_index=True)
    assert opts.members == ['eat']
    assert opts.no_index is True
    assert opts.undoc_members is None
    assert opts.unknown_option is None
    assert repr(opts) == "_AutoDocumenterOptions(members=['eat'], no_index=True)"

    # copies must not share state with the original
    copied = opts.copy()
    copied.no_index = None
    assert opts.no_index is True


def test_auto_documenter_options_from_directive_options() -> None:
    directive_options = Options({'undoc-members': True, 'member-order': 'bysource'})
    opts = _AutoDocumenterOptions.from_directive_options(directive_options)
    assert vars(opts) == {'undoc_members': True, 'member_order': 'bysource'}


def test_directive_option_overrides_string_default() -> None:
    opts = process({'members': 'eat'}, {'members': 'boil,slurp'})
    assert opts == {'members': ['eat']}


@pytest.mark.parametrize('default', [None, True])
def test_directive_option_overrides_flag_default(default: bool | None) -> None:
    assert process({'members': 'eat'}, {'members': default}) == {'members': ['eat']}
    # there is nothing to add to when every member is already included
    assert process({'members': '+eat'}, {'members': default}) == {'members': ALL}


@pytest.mark.parametrize('default', [None, True])
def test_extend_exclude_members_flag_default(default: bool | None) -> None:
    # nothing is excluded by default, in contrast to the other options
    opts = process({'exclude-members': '+eat'}, {'exclude-members': default})
    assert opts == {'exclude-members': {'eat'}}


def test_extend_default_option() -> None:
    opts = process({'members': '+eat, slurp'}, {'members': 'boil'})
    assert opts == {'members': ['boil', 'eat', 'slurp']}
    # the marker is removed if there is no default to be extended
    assert process({'members': '+eat'}, {}) == {'members': ['eat']}


def test_negated_option_disables_default() -> None:
    defaults = {'members': None, 'undoc-members': True}
    opts = process({'no-undoc-members': None}, defaults)
    assert opts == {'members': ALL}
    # ``:no-index:`` is an option of its own, and not a negated ``:index:``
    assert process({'no-index': None}, {}) == {'no-index': True}
    assert process({'no-no-index': None}, {'no-index': True}) == {}


def test_default_option_not_supported_by_directive_is_ignored() -> None:
    defaults = {'ignore-module-all': True}
    assert process({}, defaults) == {}
    assert process({}, defaults, module=True) == {'ignore-module-all': True}


def test_process_documenter_options_does_not_modify_arguments() -> None:
    options = {'members': '+eat', 'no-undoc-members': None}
    defaults = {'members': 'boil', 'undoc-members': True}
    process(options, defaults)
    assert options == {'members': '+eat', 'no-undoc-members': None}
    assert defaults == {'members': 'boil', 'undoc-members': True}


def test_invalid_options() -> None:
    with pytest.raises(KeyError):
        process({'unknown': None}, {})
    with pytest.raises(ValueError, match='member-order'):
        process({'member-order': 'random'}, {})
