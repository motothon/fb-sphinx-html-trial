from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from sphinx.errors import PycodeError
from sphinx.ext.autodoc._property_types import _ClassDefProperties
from sphinx.ext.autodoc._sentinels import (
    RUNTIME_INSTANCE_ATTRIBUTE,
    SLOTS_ATTR,
    UNINITIALIZED_ATTR,
)
from sphinx.locale import __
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