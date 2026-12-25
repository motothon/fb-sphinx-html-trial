from __future__ import annotations

from typing import TYPE_CHECKING, NewType, TypeVar

from sphinx.errors import PycodeError
from sphinx.ext.autodoc._property_types import _ClassDefProperties
from sphinx.ext.autodoc._sentinels import (
    RUNTIME_INSTANCE_ATTRIBUTE,
    SLOTS_ATTR,
    UNINITIALIZED_ATTR,
)
from sphinx.pycode import ModuleAnalyzer
from sphinx.util import inspect, logging
from sphinx.util.docstrings import prepare_docstring
from sphinx.util.inspect import getdoc

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence
    from typing import Any, Literal

    from sphinx.events import EventManager
    from sphinx.ext.autodoc._directive_options import _AutoDocumenterOptions
    from sphinx.ext.autodoc._property_types import _ItemProperties
    from sphinx.ext.autodoc.importer import _AttrGetter

logger = logging.getLogger('sphinx.ext.autodoc')

_OBJECT_INIT_DOCSTRING = (tuple(prepare_docstring(object.__init__.__doc__ or '')),)
_OBJECT_NEW_DOCSTRING = (tuple(prepare_docstring(object.__new__.__doc__ or '')),)


def _prepare_docstrings(
    *,
    props: _ItemProperties,
    attr_docs: Mapping[tuple[str, str], list[str]],
) -> list[list[str]] | None:
    """Add content from docstrings, attribute documentation and user."""
    if props._docstrings is not None:
        if props._docstrings:
            docstrings = [list(doc) for doc in props._docstrings]
        else:
            # append at least a dummy docstring, so that the event
            # autodoc-process-docstring is fired and can add some
            # content if desired
            docstrings = [[]]
    else:
        docstrings = None

    if props.obj_type in {'data', 'attribute'}:
        return docstrings

    if props.obj_type in {'class', 'exception'}:
        real_module = props._obj___module__ or props.module_name
        if props.module_name != real_module:
            try:
                # override analyzer to obtain doc-comment around its definition.
                ma = ModuleAnalyzer.for_module(props.module_name)
                ma.analyze()
                attr_docs = ma.attr_docs
            except PycodeError:
                pass

    # add content from attribute documentation
    if attr_docs and props.parts:
        key = ('.'.join(props.parent_names), props.name)
        if key in attr_docs:
            # make a copy of docstring for attributes to avoid cache
            # the change of autodoc-process-docstring event.
            return [list(attr_docs[key])]

    return docstrings


def _process_docstrings(
    docstrings: list[list[str]] | None,
    *,
    events: EventManager,
    props: _ItemProperties,
    options: _AutoDocumenterOptions,
) -> Iterator[str]:
    """Let the user process the docstrings before adding them."""
    if docstrings is None:
        return
    for docstring_lines in docstrings:
        # let extensions pre-process docstrings
        events.emit(
            'autodoc-process-docstring',
            props.obj_type,
            props.full_name,
            props._obj,
            options,
            docstring_lines,
        )

        yield from docstring_lines
        if docstring_lines and docstring_lines[-1]:
            # ensure the docstring ends with a blank line
            yield ''


def _get_docstring_lines(
    props: _ItemProperties,
    *,
    class_doc_from: Literal['both', 'class', 'init'],
    get_attr: _AttrGetter,
    inherit_docstrings: bool,
    parent: Any,
    tab_width: int,
    _new_docstrings: Sequence[Sequence[str]] | None = None,
) -> Sequence[Sequence[str]] | None:
    """Return the lines of the docstring(s) for the object described by *props*.

    When it returns None, autodoc-process-docstring will not be called for this
    object.
    """
    if props.obj_type in {'class', 'exception'}:
        assert isinstance(props, _ClassDefProperties)
        return _get_class_docstring_lines(
            props,
            class_doc_from=class_doc_from,
            get_attr=get_attr,
            inherit_docstrings=inherit_docstrings,
            parent=parent,
            tab_width=tab_width,
            _new_docstrings=_new_docstrings,
        )

    if props.obj_type == 'method':
        docstrings = _get_doc(
            props._obj,
            props=props,
            inherit_docstrings=inherit_docstrings,
            _new_docstrings=_new_docstrings,
            parent=parent,
            tab_width=tab_width,
        )
        # Ignore the docstrings of the default constructors
        if props.name == '__init__' and docstrings == _OBJECT_INIT_DOCSTRING:
            return ()
        if props.name == '__new__' and docstrings == _OBJECT_NEW_DOCSTRING:
            return ()
        return docstrings

    if props.obj_type in {'data', 'type'}:
        # Check the variable has a docstring-comment
        comment = _get_variable_comment(props)
        if comment is not None:
            return (comment,)

    if props.obj_type == 'type':
        # Type aliases don't have a docstring of their own.
        # Don't show the documentation of ``TypeAliasType`` instead.
        return ()

    if props.obj_type == 'attribute':
        return _get_attribute_docstring_lines(
            props,
            parent=parent,
            tab_width=tab_width,
            _new_docstrings=_new_docstrings,
        )

    return _get_doc(
        props._obj,
        props=props,
        inherit_docstrings=inherit_docstrings,
        _new_docstrings=_new_docstrings,
        parent=parent,
        tab_width=tab_width,
    )


def _get_class_docstring_lines(
    props: _ClassDefProperties,
    *,
    class_doc_from: Literal['both', 'class', 'init'],
    get_attr: _AttrGetter,
    inherit_docstrings: bool,
    parent: Any,
    tab_width: int,
    _new_docstrings: Sequence[Sequence[str]] | None,
) -> Sequence[Sequence[str]] | None:
    obj = props._obj
    if isinstance(obj, (NewType, TypeVar)) and obj.__doc__ == type(obj).__doc__:
        # Don't show the documentation of ``NewType`` or ``TypeVar`` itself.
        return ()

    if props.doc_as_attr:
        # Don't show the docstring of the class when it is an alias.
        if _class_variable_comment(props):
            return ()
        return None

    if _new_docstrings is not None:
        return _new_docstrings

    docstrings: list[Sequence[str]] = []
    # The docstring of the class itself is never inherited.
    if class_docstring := getdoc(obj):
        docstrings.append(tuple(prepare_docstring(class_docstring, tab_width)))

    # for classes, what the "docstring" is can be controlled via a
    # config value; the default is only the class docstring
    if class_doc_from not in {'both', 'init'}:
        return tuple(docstrings)

    # Use ``__new__()`` if ``__init__()`` is not documented.
    for name, default_docstring in (
        ('__init__', _OBJECT_INIT_DOCSTRING),
        ('__new__', _OBJECT_NEW_DOCSTRING),
    ):
        docstring = getdoc(
            get_attr(obj, name, None),
            allow_inherited=inherit_docstrings,
            cls=obj,
            name=name,
        )
        if not docstring:
            continue
        doclines = tuple(prepare_docstring(docstring, tab_width))
        if not doclines or (doclines,) == default_docstring:
            continue
        if class_doc_from == 'init':
            return (doclines,)
        docstrings.append(doclines)
        break
    return tuple(docstrings)


def _get_attribute_docstring_lines(
    props: _ItemProperties,
    *,
    parent: Any,
    tab_width: int,
    _new_docstrings: Sequence[Sequence[str]] | None,
) -> Sequence[Sequence[str]] | None:
    from sphinx.ext.autodoc.importer import (
        _get_attribute_comment,
        _is_runtime_instance_attribute_not_commented,
    )

    # Check the attribute has a docstring-comment
    comment = _get_attribute_comment(
        parent=parent, obj_path=props.parts, attrname=props.name
    )
    if comment is not None:
        return (comment,)

    obj = props._obj
    if obj is SLOTS_ATTR:
        # Support for __slots__
        docstring = (inspect.getslots(parent) or {}).get(props.name)
        if docstring and isinstance(docstring, str):
            return (tuple(prepare_docstring(docstring, tab_width)),)
        return ()

    if (
        obj is RUNTIME_INSTANCE_ATTRIBUTE
        and _is_runtime_instance_attribute_not_commented(
            parent=parent, obj_path=props.parts
        )
    ):
        return None

    if obj is UNINITIALIZED_ATTR:
        return None

    if not inspect.isattributedescriptor(obj):
        # the docstring of non-data descriptor is very probably
        # the wrong thing to display
        return None

    # Do not inherit docstrings, to avoid obtaining a docstring from the value
    # which the descriptor returns unexpectedly.
    # See: https://github.com/sphinx-doc/sphinx/issues/7805
    return _get_doc(
        obj,
        props=props,
        inherit_docstrings=False,
        _new_docstrings=_new_docstrings,
        parent=parent,
        tab_width=tab_width,
    )


def _get_variable_comment(props: _ItemProperties) -> Sequence[str] | None:
    """Get the doc-comment of a module level variable or type alias."""
    try:
        analyzer = ModuleAnalyzer.for_module(props.module_name)
        analyzer.analyze()
    except PycodeError:
        return None
    comment = analyzer.attr_docs.get(('.'.join(props.parent_names), props.name))
    return tuple(comment) if comment else None


def _get_doc(
    obj: Any,
    *,
    props: _ItemProperties,
    inherit_docstrings: bool,
    _new_docstrings: Sequence[Sequence[str]] | None,
    parent: Any,
    tab_width: int,
) -> Sequence[Sequence[str]] | None:
    """Decode and return lines of the docstring(s) for the object.

    When it returns None, autodoc-process-docstring will not be called for this
    object.
    """
    if obj is UNINITIALIZED_ATTR:
        return ()

    if props.obj_type not in {'module', 'data'} and _new_docstrings is not None:
        # docstring already returned previously, then modified due to
        # ``Documenter._find_signature()``. Just return the
        # previously-computed result, so that we don't lose the processing.
        return _new_docstrings

    docstring = getdoc(
        obj,
        allow_inherited=inherit_docstrings,
        cls=parent,
        name=props.object_name,
    )
    if docstring:
        return (tuple(prepare_docstring(docstring, tab_width)),)
    return ()


def _class_variable_comment(props: _ItemProperties) -> bool:
    try:
        analyzer = ModuleAnalyzer.for_module(props.module_name)
        analyzer.analyze()
        key = ('', props.dotted_parts)
        return bool(analyzer.attr_docs.get(key, False))
    except PycodeError:
        return False
