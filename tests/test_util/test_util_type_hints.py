"""Tests sphinx.util.typing.get_type_hints()."""

from __future__ import annotations

from typing import Annotated

from sphinx.util.typing import get_type_hints


def test_get_type_hints() -> None:
    def func(a: int, b: str) -> None: ...

    assert get_type_hints(func) == {'a': int, 'b': str, 'return': type(None)}


def test_get_type_hints_unresolvable() -> None:
    def func(a: Alias) -> None: ...  # type: ignore[name-defined]  # NoQA: F821

    # fall back to the raw annotations
    assert get_type_hints(func) == {'a': 'Alias', 'return': 'None'}
    # names can be provided by the caller
    assert get_type_hints(func, None, {'Alias': int})['a'] is int


def test_get_type_hints_include_extras() -> None:
    def func(a: Annotated[int, 'meta']) -> None: ...

    assert get_type_hints(func)['a'] is int
    hints = get_type_hints(func, include_extras=True)
    assert hints['a'] == Annotated[int, 'meta']


def test_get_type_hints_unsupported_objects() -> None:
    assert get_type_hints(1) == {}

    class Meta(type):
        @property
        def __mro__(cls) -> tuple[type, ...]:  # NoQA: PLW3201
            raise KeyError

    class Broken(metaclass=Meta):
        pass

    assert get_type_hints(Broken) == {}


def test_get_type_hints_invalid_syntax() -> None:
    def func(a) -> None: ...  # type: ignore[no-untyped-def]

    func.__annotations__ = {'a': 'array of int'}
    assert get_type_hints(func) == {'a': 'array of int'}
