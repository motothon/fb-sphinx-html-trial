"""Importer utilities for autodoc"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib
import itertools
import os
import re
import sys
import traceback
import typing
from importlib.abc import FileLoader
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import decode_source, find_spec, module_from_spec, spec_from_loader
from inspect import Parameter, Signature
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, NewType, TypeVar
from weakref import WeakSet

from sphinx.errors import PycodeError
from sphinx.ext.autodoc._directive_options import Options
from sphinx.ext.autodoc._docstrings import _get_docstring_lines
from sphinx.ext.autodoc._property_types import (
    _AssignStatementProperties,
    _ClassDefProperties,
    _FunctionDefProperties,
    _ModuleProperties,
    _TypeStatementProperties,
)
from sphinx.ext.autodoc._sentinels import (
    RUNTIME_INSTANCE_ATTRIBUTE,
    SLOTS_ATTR,
    UNINITIALIZED_ATTR,
)
from sphinx.ext.autodoc.mock import ismock, mock, undecorate
from sphinx.locale import __
from sphinx.pycode import ModuleAnalyzer
from sphinx.util import inspect, logging
from sphinx.util.docstrings import prepare_docstring
from sphinx.util.inspect import (
    _stringify_signature_to_parts,
    evaluate_signature,
    isclass,
    safe_getattr,
)
from sphinx.util.typing import get_type_hints, restify, stringify_annotation

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from importlib.machinery import ModuleSpec
    from typing import Any, Literal, Protocol, TypeAlias

    from sphinx.config import Config
    from sphinx.environment import BuildEnvironment, _CurrentDocument
    from sphinx.events import EventManager
    from sphinx.ext.autodoc._directive_options import _AutoDocumenterOptions
    from sphinx.ext.autodoc._property_types import (
        _AutodocFuncProperty,
        _AutodocObjType,
        _ItemProperties,
    )

    _FormattedSignature: TypeAlias = tuple[str, str]

    class _AttrGetter(Protocol):
        def __call__(self, obj: Any, name: str, default: Any = ..., /) -> Any: ...


_NATIVE_SUFFIXES: frozenset[str] = frozenset({'.pyx', *EXTENSION_SUFFIXES})
logger = logging.getLogger(__name__)

_hide_value_re = re.compile(r'^:meta \s*hide-value:( +|$)')

#: extended signature RE: with explicit module name separated by ::
py_ext_sig_re = re.compile(
    r"""^ ([\w.]+::)?            # explicit module name
          ([\w.]+\.)?            # module and/or class name(s)
          (\w+)  \s*             # thing name
          (?: \[\s*(.*?)\s*])?   # optional: type parameters list
          (?: \((.*)\)           # optional: arguments
           (?:\s* -> \s* (.*))?  #           return annotation
          )? $                   # and nothing more
    """,
    re.VERBOSE,
)


class _ImportedObject:
    #: module containing the object to document
    module: ModuleType | None

    #: parent/owner of the object to document
    parent: Any

    #: name of the object to document
    object_name: str

    #: object to document
    obj: Any

    def __init__(
        self,
        *,
        module: ModuleType | None = None,
        parent: Any,
        object_name: str = '',
        obj: Any,
    ) -> None:
        self.module = module
        self.parent = parent
        self.object_name = object_name
        self.obj = obj

    def __repr__(self) -> str:
        return f'<{self.__class__.__name__} {self.__dict__}>'


def mangle(subject: Any, name: str) -> str:
    """Mangle the given name."""
    try:
        if isclass(subject) and name.startswith('__') and not name.endswith('__'):
            return f'_{subject.__name__}{name}'
    except AttributeError:
        pass

    return name


def import_module(modname: str, try_reload: bool = False) -> Any:
    if modname in sys.modules:
        return sys.modules[modname]

    skip_pyi = bool(os.getenv('SPHINX_AUTODOC_IGNORE_NATIVE_MODULE_TYPE_STUBS', ''))
    original_module_names = frozenset(sys.modules)
    try:
        spec = find_spec(modname)
        if spec is None:
            msg = f'No module named {modname!r}'
            raise ModuleNotFoundError(msg, name=modname)  # NoQA: TRY301
        spec, pyi_path = _find_type_stub_spec(spec, modname)
        if skip_pyi or pyi_path is None:
            module = importlib.import_module(modname)
        else:
            if spec.loader is None:
                msg = 'missing loader'
                raise ImportError(msg, name=spec.name)  # NoQA: TRY301
            sys.modules[modname] = module = module_from_spec(spec)
            spec.loader.exec_module(module)
    except ImportError:
        raise
    except BaseException as exc:
        # Importing modules may cause any side effects, including
        # SystemExit, so we need to catch all errors.
        raise ImportError(exc, traceback.format_exc()) from exc
    if try_reload and os.environ.get('SPHINX_AUTODOC_RELOAD_MODULES'):
        new_modules = [m for m in sys.modules if m not in original_module_names]
        # Try reloading modules with ``typing.TYPE_CHECKING == True``.
        try:
            typing.TYPE_CHECKING = True  # type: ignore[misc]
            # Ignore failures; we've already successfully loaded these modules
            with contextlib.suppress(ImportError, KeyError):
                for m in new_modules:
                    mod_path = getattr(sys.modules[m], '__file__', '')
                    if mod_path and mod_path.endswith('.pyi'):
                        continue
                    _reload_module(sys.modules[m])
        finally:
            typing.TYPE_CHECKING = False  # type: ignore[misc]
        module = sys.modules[modname]
    return module


def _find_type_stub_spec(
    spec: ModuleSpec, modname: str
) -> tuple[ModuleSpec, Path | None]:
    """Try finding a spec for a PEP 561 '.pyi' stub file for native modules."""
    if spec.origin is None:
        return spec, None

    for suffix in _NATIVE_SUFFIXES:
        if not spec.origin.endswith(suffix):
            continue
        pyi_path = Path(spec.origin.removesuffix(suffix) + '.pyi')
        if not pyi_path.is_file():
            continue
        pyi_loader = _StubFileLoader(modname, path=str(pyi_path))
        pyi_spec = spec_from_loader(modname, loader=pyi_loader)
        if pyi_spec is not None:
            return pyi_spec, pyi_path
    return spec, None


class _StubFileLoader(FileLoader):
    """Load modules from ``.pyi`` stub files."""

    def get_source(self, fullname: str) -> str:
        path = self.get_filename(fullname)
        for suffix in _NATIVE_SUFFIXES:
            if not path.endswith(suffix):
                continue
            path = path.removesuffix(suffix) + '.pyi'
        try:
            source_bytes = self.get_data(path)
        except OSError as exc:
            raise ImportError from exc
        return decode_source(source_bytes)


def _reload_module(module: ModuleType) -> Any:
    """Call importlib.reload(module), convert exceptions to ImportError"""
    try:
        return importlib.reload(module)
    except BaseException as exc:
        # Importing modules may cause any side effects, including
        # SystemExit, so we need to catch all errors.
        raise ImportError(exc, traceback.format_exc()) from exc


def import_object(
    modname: str,
    objpath: list[str],
    objtype: str = '',
    attrgetter: _AttrGetter = safe_getattr,
) -> Any:
    ret = _import_from_module_and_path(
        module_name=modname, obj_path=objpath, get_attr=attrgetter
    )
    if isinstance(ret, _ImportedObject):
        return [ret.module, ret.parent, ret.object_name, ret.obj]
    return None


def _import_from_module_and_path(
    *,
    module_name: str,
    obj_path: Sequence[str],
    get_attr: _AttrGetter = safe_getattr,
) -> _ImportedObject:
    obj_path = list(obj_path)
    if obj_path:
        logger.debug('[autodoc] from %s import %s', module_name, '.'.join(obj_path))
    else:
        logger.debug('[autodoc] import %s', module_name)

    module = None
    exc_on_importing = None
    try:
        while module is None:
            try:
                module = import_module(module_name, try_reload=True)
                logger.debug('[autodoc] import %s => %r', module_name, module)
            except ImportError as exc:
                logger.debug('[autodoc] import %s => failed', module_name)
                exc_on_importing = exc
                if '.' not in module_name:
                    raise

                # retry with parent module
                module_name, _, name = module_name.rpartition('.')
                obj_path.insert(0, name)

        obj = module
        parent = None
        object_name = ''
        for attr_name in obj_path:
            parent = obj
            logger.debug('[autodoc] getattr(_, %r)', attr_name)
            mangled_name = mangle(obj, attr_name)
            obj = get_attr(obj, mangled_name)

            try:
                logger.debug('[autodoc] => %r', obj)
            except TypeError:
                # fallback of failure on logging for broken object
                # See: https://github.com/sphinx-doc/sphinx/issues/9095
                logger.debug('[autodoc] => %r', (obj,))

            object_name = attr_name
        return _ImportedObject(
            module=module,
            parent=parent,
            object_name=object_name,
            obj=obj,
        )
    except (AttributeError, ImportError) as exc:
        if isinstance(exc, AttributeError) and exc_on_importing:
            # restore ImportError
            exc = exc_on_importing

        if obj_path:
            dotted_objpath = '.'.join(obj_path)
            err_parts = [
                f'autodoc: failed to import {dotted_objpath!r} '
                f'from module {module_name!r}'
            ]
        else:
            err_parts = [f'autodoc: failed to import {module_name!r}']

        if isinstance(exc, ImportError):
            # import_module() raises ImportError having real exception obj and
            # traceback
            real_exc = exc.args[0]
            traceback_msg = traceback.format_exception(exc)
            if isinstance(real_exc, SystemExit):
                err_parts.append(
                    'the module executes module level statement '
                    'and it might call sys.exit().'
                )
            elif isinstance(real_exc, ImportError) and real_exc.args:
                err_parts.append(
                    f'the following exception was raised:\n{real_exc.args[0]}'
                )
            else:
                err_parts.append(
                    f'the following exception was raised:\n{traceback_msg}'
                )
        else:
            err_parts.append(
                f'the following exception was raised:\n{traceback.format_exc()}'
            )

        errmsg = '; '.join(err_parts)
        logger.debug(errmsg)
        raise ImportError(errmsg) from exc


def _import_object(
    *,
    module_name: str,
    obj_path: Sequence[str],
    mock_imports: Sequence[str],
    get_attr: _AttrGetter = safe_getattr,
) -> _ImportedObject:
    """Import the object, with the modules named by *mock_imports* being mocked.

    :raises ImportError: if the object could not be imported
    """
    with mock(list(mock_imports)):
        im = _import_from_module_and_path(
            module_name=module_name, obj_path=obj_path, get_attr=get_attr
        )
        if ismock(im.obj):
            im.obj = undecorate(im.obj)
        return im


def _import_data_declaration(
    *,
    module_name: str,
    obj_path: Sequence[str],
    mock_imports: Sequence[str],
    type_aliases: dict[str, Any] | None,
) -> _ImportedObject | None:
    # annotation only instance variable (PEP-526)
    try:
        with mock(list(mock_imports)):
            parent = import_module(module_name)
        annotations = get_type_hints(parent, None, type_aliases, include_extras=True)
        if obj_path[-1] in annotations:
            im = _ImportedObject(
                parent=parent,
                obj=UNINITIALIZED_ATTR,
            )
            return im
    except ImportError:
        pass
    return None


def _import_attribute_declaration(
    *,
    module_name: str,
    obj_path: Sequence[str],
    mock_imports: Sequence[str],
    type_aliases: dict[str, Any] | None,
    get_attr: _AttrGetter = safe_getattr,
) -> _ImportedObject | None:
    """Find attributes that are not available from the class object."""
    try:
        parent = _import_object(
            module_name=module_name,
            obj_path=obj_path[:-1],
            mock_imports=mock_imports,
            get_attr=get_attr,
        ).obj
    except ImportError:
        return None

    # annotation only instance variable (PEP-526)
    if _is_uninitialized_instance_attribute(
        parent=parent, obj_path=obj_path, type_aliases=type_aliases
    ):
        return _ImportedObject(
            parent=parent, object_name=obj_path[-1], obj=UNINITIALIZED_ATTR
        )

    # instance variable defined in __init__()
    if _is_runtime_instance_attribute(parent=parent, obj_path=obj_path):
        return _ImportedObject(
            parent=parent, object_name=obj_path[-1], obj=RUNTIME_INSTANCE_ATTRIBUTE
        )

    return None


def _is_slots_attribute(*, parent: Any, obj_path: Sequence[str]) -> bool:
    """Check the subject is an attribute in ``__slots__``."""
    try:
        return obj_path[-1] in (inspect.getslots(parent) or ())
    except (ValueError, TypeError):
        return False


def _is_runtime_instance_attribute(*, parent: Any, obj_path: Sequence[str]) -> bool:
    """Check the subject is an attribute defined in __init__()."""
    # An instance variable defined in __init__().
    if _get_attribute_comment(parent, obj_path, obj_path[-1]):
        return True
    return _is_runtime_instance_attribute_not_commented(
        parent=parent, obj_path=obj_path
    )


def _is_runtime_instance_attribute_not_commented(
    *, parent: Any, obj_path: Sequence[str]
) -> bool:
    """Check the subject is an attribute defined in __init__() without comment."""
    for cls in inspect.getmro(parent):
        try:
            module = safe_getattr(cls, '__module__')
            qualname = safe_getattr(cls, '__qualname__')

            analyzer = ModuleAnalyzer.for_module(module)
            analyzer.analyze()
            if qualname and obj_path:
                key = f'{qualname}.{obj_path[-1]}'
                if key in analyzer.tagorder:
                    return True
        except (AttributeError, PycodeError):
            pass

    return False


def _get_attribute_comment(
    parent: Any, obj_path: Sequence[str], attrname: str
) -> tuple[str, ...] | None:
    for cls in inspect.getmro(parent):
        try:
            module = safe_getattr(cls, '__module__')
            qualname = safe_getattr(cls, '__qualname__')

            analyzer = ModuleAnalyzer.for_module(module)
            analyzer.analyze()
            if qualname and obj_path:
                key = (qualname, attrname)
                if key in analyzer.attr_docs:
                    return tuple(analyzer.attr_docs[key])
        except (AttributeError, PycodeError):
            pass

    return None


def _is_uninitialized_instance_attribute(
    *, parent: Any, obj_path: Sequence[str], type_aliases: dict[str, Any] | None
) -> bool:
    """Check the subject is an annotation only attribute."""
    annotations = get_type_hints(parent, None, type_aliases, include_extras=True)
    return obj_path[-1] in annotations


def _load_object_by_name(
    *,
    name: str,
    objtype: _AutodocObjType,
    mock_imports: Sequence[str],
    type_aliases: dict[str, Any] | None,
    current_document: _CurrentDocument,
    config: Config,
    env: BuildEnvironment,
    events: EventManager,
    get_attr: _AttrGetter,
    options: _AutoDocumenterOptions,
) -> _ItemProperties | None:
    """Import and load the object given by *name*.

    Returns the properties needed to document the object, or None (after
    logging a warning) if the object can't be documented.
    """
    if objtype not in _OBJECT_TYPES:
        logger.warning(
            __('auto%s (%r) is not supported by autodoc'),
            objtype,
            name,
            type='autodoc',
        )
        return None

    parsed = _parse_name(
        name=name,
        objtype=objtype,
        current_document=current_document,
        env=env,
    )
    if parsed is None:
        return None
    module_name, parts, args, retann = parsed

    im = _import_object_or_declaration(
        module_name=module_name,
        obj_path=parts,
        objtype=objtype,
        mock_imports=mock_imports,
        type_aliases=type_aliases,
        get_attr=get_attr,
    )
    if isinstance(im, ImportError):
        logger.warning(im.args[0], type='autodoc', subtype='import_object')
        env.note_reread()
        return None

    parent = im.parent
    if (
        objtype in {'data', 'attribute'}
        and config.autodoc_use_type_comments
        and isinstance(parent, (type, ModuleType))
    ):
        _ensure_annotations_from_type_comments(parent)

    props = _make_props(
        im,
        module_name=module_name,
        parts=parts,
        objtype=objtype,
        type_aliases=type_aliases,
        config=config,
        events=events,
        get_attr=get_attr,
        options=options,
    )
    if props is None:
        return None

    props._docstrings = _get_docstring_lines(
        props,
        class_doc_from=options.class_doc_from or config.autoclass_content,
        get_attr=get_attr,
        inherit_docstrings=config.autodoc_inherit_docstrings,
        parent=parent,
        tab_width=options._tab_width,
    )

    # format the object's signature, if any
    try:
        signatures = _format_signatures(
            config=config,
            events=events,
            get_attr=get_attr,
            options=options,
            parent=parent,
            props=props,
            args=args,
            retann=retann,
        )
    except Exception as exc:
        msg = __('error while formatting signature for %s: %s')
        logger.warning(msg, props.full_name, exc, type='autodoc')
        return None
    props.signatures = tuple(
        f'{sig_args} -> {sig_retann}' if sig_retann else sig_args
        for sig_args, sig_retann in signatures
    )

    # The signature lines have been removed from the docstrings at this point.
    props.docstring_lines = tuple(
        itertools.chain.from_iterable(props._docstrings or ())
    )
    props._docstrings_has_hide_value = any(
        map(_hide_value_re.match, props.docstring_lines)
    )
    return props


def _import_object_or_declaration(
    *,
    module_name: str,
    obj_path: Sequence[str],
    objtype: _AutodocObjType,
    mock_imports: Sequence[str],
    type_aliases: dict[str, Any] | None,
    get_attr: _AttrGetter,
) -> _ImportedObject | ImportError:
    """Import the object, or return the ImportError if it can't be found.

    Variables may exist only as a declaration in the source code. These are
    represented by one of the sentinel objects.
    """
    im: _ImportedObject | None
    try:
        im = _import_object(
            module_name=module_name,
            obj_path=obj_path,
            mock_imports=mock_imports,
            get_attr=get_attr,
        )
    except ImportError as exc:
        if objtype == 'data':
            im = _import_data_declaration(
                module_name=module_name,
                obj_path=obj_path,
                mock_imports=mock_imports,
                type_aliases=type_aliases,
            )
        elif objtype == 'attribute':
            im = _import_attribute_declaration(
                module_name=module_name,
                obj_path=obj_path,
                mock_imports=mock_imports,
                type_aliases=type_aliases,
                get_attr=get_attr,
            )
        else:
            im = None
        if im is None:
            return exc

    if objtype == 'attribute':
        if _is_slots_attribute(parent=im.parent, obj_path=obj_path):
            im.obj = SLOTS_ATTR
        elif inspect.isenumattribute(im.obj):
            im.obj = im.obj.value
    return im


def _make_props(
    im: _ImportedObject,
    *,
    module_name: str,
    parts: tuple[str, ...],
    objtype: _AutodocObjType,
    type_aliases: dict[str, Any] | None,
    config: Config,
    events: EventManager,
    get_attr: _AttrGetter,
    options: _AutoDocumenterOptions,
) -> _ItemProperties | None:
    """Collect the properties of the imported object."""
    obj = im.obj
    parent = im.parent
    if objtype == 'module':
        return _make_module_props(obj, module_name=module_name, options=options)

    if objtype in {'class', 'exception'}:
        return _make_class_props(
            obj,
            obj_type=objtype,  # type: ignore[arg-type]
            module_name=module_name,
            parts=parts,
            config=config,
            events=events,
            get_attr=get_attr,
            options=options,
        )

    if objtype in {'function', 'decorator', 'method'}:
        if objtype == 'method':
            properties = _method_properties(
                obj, parent=parent, object_name=im.object_name
            )
        else:
            properties = _function_properties(obj)
        return _FunctionDefProperties(
            obj_type=objtype,  # type: ignore[arg-type]
            module_name=module_name,
            parts=parts,
            docstring_lines=(),
            properties=properties,
            _obj=obj,
            _obj___module__=_get_str_attr(get_attr, obj, '__module__'),
            _obj___name__=_get_str_attr(get_attr, obj, '__name__'),
            _obj___qualname__=_get_str_attr(get_attr, obj, '__qualname__'),
        )

    if objtype == 'property':
        return _make_property_props(
            obj,
            parent=parent,
            module_name=module_name,
            parts=parts,
            type_aliases=type_aliases,
            config=config,
            events=events,
            get_attr=get_attr,
        )

    if objtype in {'data', 'attribute'}:
        return _make_variable_props(
            obj,
            parent=parent,
            obj_type=objtype,  # type: ignore[arg-type]
            module_name=module_name,
            parts=parts,
            type_aliases=type_aliases,
            config=config,
            get_attr=get_attr,
        )

    assert objtype == 'type'
    return _make_type_alias_props(
        obj, module_name=module_name, parts=parts, config=config, get_attr=get_attr
    )


def _get_str_attr(get_attr: _AttrGetter, obj: Any, name: str) -> str | None:
    """Get an attribute of *obj*, ignoring everything but strings (e.g. mocks)."""
    value = get_attr(obj, name, None)
    return value if isinstance(value, str) else None


def _make_module_props(
    obj: Any, *, module_name: str, options: _AutoDocumenterOptions
) -> _ModuleProperties:
    module_all = None
    if not options.ignore_module_all:
        try:
            module_all = inspect.getall(obj)
        except ValueError as exc:
            # invalid __all__ found.
            msg = __(
                '__all__ should be a list of strings, not %r (in module %s) '
                '-- ignoring __all__'
            )
            logger.warning(msg, exc.args[0], module_name, type='autodoc')

    file_path = safe_getattr(obj, '__file__', None)
    return _ModuleProperties(
        module_name=module_name,
        docstring_lines=(),
        file_path=Path(file_path) if isinstance(file_path, str) else None,
        all=module_all,
        _obj=obj,
        _obj___module__=None,
    )


def _make_class_props(
    obj: Any,
    *,
    obj_type: Literal['class', 'exception'],
    module_name: str,
    parts: tuple[str, ...],
    config: Config,
    events: EventManager,
    get_attr: _AttrGetter,
    options: _AutoDocumenterOptions,
) -> _ClassDefProperties:
    obj_module = _get_str_attr(get_attr, obj, '__module__')
    is_new_type = isinstance(obj, NewType)
    is_typevar = isinstance(obj, TypeVar)
    if (is_new_type or is_typevar) and obj_module:
        # The names of NewTypes and TypeVars are not qualified, so for those
        # defined in a class the name of the class is part of *module_name*.
        if module_name.startswith(f'{obj_module}.'):
            outer_names = module_name.removeprefix(f'{obj_module}.').split('.')
            parts = (*outer_names, *parts)
            module_name = obj_module

    full_name = '.'.join((module_name, *parts))
    obj_bases: tuple[str, ...] = ()
    if options.show_inheritance:
        obj_bases = _format_bases(
            obj, full_name=full_name, config=config, events=events, options=options
        )

    bases = safe_getattr(obj, '__bases__', None)
    return _ClassDefProperties(
        obj_type=obj_type,
        module_name=module_name,
        parts=parts,
        docstring_lines=(),
        bases=(
            tuple((base.__module__, *base.__qualname__.split('.')) for base in bases)
            if isinstance(bases, tuple)
            else None
        ),
        _obj=obj,
        _obj___module__=obj_module,
        _obj___name__=_get_str_attr(get_attr, obj, '__name__'),
        _obj___qualname__=_get_str_attr(get_attr, obj, '__qualname__'),
        _obj_bases=obj_bases,
        _obj_is_new_type=is_new_type,
        _obj_is_typevar=is_typevar,
    )


def _format_bases(
    obj: Any,
    *,
    full_name: str,
    config: Config,
    events: EventManager,
    options: _AutoDocumenterOptions,
) -> tuple[str, ...]:
    """Return the base classes of *obj* as reStructuredText."""
    # A subclass of generic types keeps its real bases in ``__orig_bases__``
    # refs: PEP-560 <https://peps.python.org/pep-0560/>
    bases = list(inspect.getorigbases(obj) or safe_getattr(obj, '__bases__', ()))
    # Event handlers receive the options as given to the directive
    directive_options = Options({
        name.replace('_', '-'): value
        for name, value in vars(options).items()
        if not name.startswith('_')
    })
    events.emit('autodoc-process-bases', full_name, obj, directive_options, bases)
    mode = _get_render_mode(config.autodoc_typehints_format)
    return tuple(restify(cls, mode=mode) for cls in bases)


def _get_render_mode(
    typehints_format: Literal['fully-qualified', 'short'],
) -> Literal['fully-qualified-except-typing', 'smart']:
    if typehints_format == 'short':
        return 'smart'
    return 'fully-qualified-except-typing'


def _is_async(obj: Any) -> bool:
    return inspect.iscoroutinefunction(obj) or inspect.isasyncgenfunction(obj)


def _function_properties(obj: Any) -> frozenset[_AutodocFuncProperty]:
    properties: set[_AutodocFuncProperty] = set()
    if _is_async(obj):
        properties.add('async')
    if inspect.is_singledispatch_function(obj):
        properties.add('singledispatch')
    return frozenset(properties)


def _method_properties(
    obj: Any, *, parent: Any, object_name: str
) -> frozenset[_AutodocFuncProperty]:
    # to distinguish classmethod/staticmethod
    obj = safe_getattr(parent, '__dict__', {}).get(object_name, obj)

    properties: set[_AutodocFuncProperty] = set()
    if inspect.isabstractmethod(obj):
        properties.add('abstractmethod')
    if _is_async(obj):
        properties.add('async')
    if safe_getattr(obj, '__final__', False) is True:
        properties.add('final')
    is_singledispatch = inspect.is_singledispatch_method(obj)
    if is_singledispatch:
        properties.add('singledispatch')
    if inspect.is_classmethod_like(obj) or (
        is_singledispatch and inspect.is_classmethod_like(obj.func)
    ):
        properties.add('classmethod')
    if inspect.isstaticmethod(obj, cls=parent, name=object_name):
        properties.add('staticmethod')
    return frozenset(properties)


def _make_property_props(
    obj: Any,
    *,
    parent: Any,
    module_name: str,
    parts: tuple[str, ...],
    type_aliases: dict[str, Any] | None,
    config: Config,
    events: EventManager,
    get_attr: _AttrGetter,
) -> _FunctionDefProperties | None:
    properties: set[_AutodocFuncProperty] = set()
    if not inspect.isproperty(obj):
        # Support for class properties. Note: these only work on Python 3.9.
        class_property = safe_getattr(parent, '__dict__', {}).get(parts[-1])
        if not (
            isinstance(class_property, classmethod)
            and inspect.isproperty(class_property.__func__)
        ):
            return None
        obj = class_property.__func__
        properties.add('classmethod')
    if inspect.isabstractmethod(obj):
        properties.add('abstractmethod')

    # property() and functools.cached_property()
    func = safe_getattr(obj, 'fget', None) or safe_getattr(obj, 'func', None)
    type_annotation = None
    if func is not None:
        # update the annotations of the property getter
        events.emit('autodoc-before-process-signature', func, False)
        full_name = '.'.join((module_name, *parts))
        try:
            signature = inspect.signature(func, type_aliases=type_aliases)
        except TypeError as exc:
            msg = __('Failed to get a function signature for %s: %s')
            logger.warning(msg, full_name, exc)
        except ValueError:
            pass
        else:
            if signature.return_annotation is not Parameter.empty:
                type_annotation = _format_annotation(
                    signature.return_annotation, config=config
                )

    return _FunctionDefProperties(
        obj_type='property',
        module_name=module_name,
        parts=parts,
        docstring_lines=(),
        properties=frozenset(properties),
        _obj=obj,
        # properties do not know the module they are defined in
        _obj___module__=_get_str_attr(get_attr, parent, '__module__'),
        _obj___name__=_get_str_attr(get_attr, func, '__name__'),
        _obj___qualname__=_get_str_attr(get_attr, func, '__qualname__'),
        _obj_property_type_annotation=type_annotation,
    )


def _format_annotation(annotation: Any, *, config: Config) -> str:
    return stringify_annotation(
        annotation,
        _get_render_mode(config.autodoc_typehints_format),
        short_literals=config.python_display_short_literal_types,
    )


def _make_variable_props(
    obj: Any,
    *,
    parent: Any,
    obj_type: Literal['attribute', 'data'],
    module_name: str,
    parts: tuple[str, ...],
    type_aliases: dict[str, Any] | None,
    config: Config,
    get_attr: _AttrGetter,
) -> _AssignStatementProperties:
    annotations = get_type_hints(parent, None, type_aliases, include_extras=True)
    annotation = annotations.get(parts[-1], Parameter.empty)
    type_annotation = None
    if annotation is not Parameter.empty:
        type_annotation = _format_annotation(annotation, config=config)

    is_sentinel = (
        obj is RUNTIME_INSTANCE_ATTRIBUTE
        or obj is SLOTS_ATTR
        or obj is UNINITIALIZED_ATTR
    )
    try:
        value_repr = '' if is_sentinel else inspect.object_description(obj)
    except ValueError:  # failed to get the representation of the value
        value_repr = ''

    is_class_var = (
        annotation is typing.ClassVar
        or typing.get_origin(annotation) is typing.ClassVar
    )
    return _AssignStatementProperties(
        obj_type=obj_type,
        module_name=module_name,
        parts=parts,
        docstring_lines=(),
        value=obj,
        annotation=type_annotation or '',
        class_var=is_class_var,
        instance_var=obj_type == 'attribute' and is_sentinel and not is_class_var,
        _obj=obj,
        # The module of the value is not where the variable is defined.
        _obj___module__=_get_str_attr(get_attr, parent, '__module__'),
        _obj_is_generic_alias=inspect.isgenericalias(obj),
        _obj_is_attribute_descriptor=inspect.isattributedescriptor(obj),
        _obj_is_mock=ismock(obj),
        _obj_is_sentinel=obj if is_sentinel else None,
        _obj_repr_rst=value_repr,
        _obj_type_annotation=type_annotation,
    )


def _make_type_alias_props(
    obj: Any,
    *,
    module_name: str,
    parts: tuple[str, ...],
    config: Config,
    get_attr: _AttrGetter,
) -> _TypeStatementProperties:
    try:
        # The value is evaluated lazily, thus this may raise any exception.
        value = _format_annotation(obj.__value__, config=config)
    except Exception as exc:
        msg = __('Failed to get the value of the type alias %s: %s')
        logger.warning(msg, '.'.join((module_name, *parts)), exc, type='autodoc')
        value = ''

    return _TypeStatementProperties(
        obj_type='type',
        module_name=module_name,
        parts=parts,
        docstring_lines=(),
        _obj=obj,
        _obj___module__=_get_str_attr(get_attr, obj, '__module__'),
        _obj___name__=_get_str_attr(get_attr, obj, '__name__'),
        _obj___qualname__=_get_str_attr(get_attr, obj, '__qualname__'),
        _obj___value__=value,
    )


_objects_with_type_comment_annotations: WeakSet[Any] = WeakSet()
"""Cache of objects with annotations updated from type comments."""


def _ensure_annotations_from_type_comments(obj: Any) -> None:
    """Ensures `obj.__annotations__` includes type comment information.

    Failures to assign to `__annotations__` are silently ignored.

    If `obj` is a class type, this also ensures that type comment
    information is incorporated into the `__annotations__` member of
    all parent classes, if possible.

    This mutates the `__annotations__` of existing imported objects,
    in order to allow the existing `typing.get_type_hints` method to
    take the modified annotations into account.

    Modifying existing imported objects is unfortunate but avoids the
    need to reimplement `typing.get_type_hints` in order to take into
    account type comment information.

    Note that this does not directly include type comment information
    from parent classes, but `typing.get_type_hints` takes that into
    account.
    """
    if obj in _objects_with_type_comment_annotations:
        return
    _objects_with_type_comment_annotations.add(obj)

    if isinstance(obj, type):
        for cls in inspect.getmro(obj):
            modname = safe_getattr(cls, '__module__')
            mod = sys.modules.get(modname)
            if mod is not None:
                _ensure_annotations_from_type_comments(mod)

    elif isinstance(obj, ModuleType):
        _update_module_annotations_from_type_comments(obj)


def _update_module_annotations_from_type_comments(mod: ModuleType) -> None:
    """Adds type comment annotations for a single module.

    Both module-level and class-level annotations are added.
    """
    mod_annotations = dict(inspect.getannotations(mod))
    mod.__annotations__ = mod_annotations

    class_annotations: dict[str, dict[str, Any]] = {}

    try:
        analyzer = ModuleAnalyzer.for_module(mod.__name__)
        analyzer.analyze()
        anns = analyzer.annotations
        for (classname, attrname), annotation in anns.items():
            if not classname:
                annotations = mod_annotations
            else:
                cls_annotations = class_annotations.get(classname)
                if cls_annotations is None:
                    try:
                        cls = mod
                        for part in classname.split('.'):
                            cls = safe_getattr(cls, part)
                        annotations = dict(inspect.getannotations(cls))
                        # Ignore errors setting __annotations__
                        with contextlib.suppress(TypeError, AttributeError):
                            cls.__annotations__ = annotations
                    except AttributeError:
                        annotations = {}
                    class_annotations[classname] = annotations
                else:
                    annotations = cls_annotations
            annotations.setdefault(attrname, annotation)
    except PycodeError:
        pass


_CLASS_LEVEL_TYPES: frozenset[str] = frozenset({'method', 'property', 'attribute'})
_OBJECT_TYPES: frozenset[str] = _CLASS_LEVEL_TYPES | {
    'module',
    'class',
    'exception',
    'function',
    'decorator',
    'data',
    'type',
}


def _parse_name(
    *,
    name: str,
    objtype: _AutodocObjType,
    current_document: _CurrentDocument,
    env: BuildEnvironment,
) -> tuple[str, tuple[str, ...], str | None, str | None] | None:
    """Parse *name* into the module name, the path of the object, and the
    explicit signature and return annotation (both are None if not given).

    Returns None if *name* is not valid, or if its module can't be determined.
    """
    # first, parse the definition -- auto directives for classes and functions
    # can contain a signature which is then used instead of an autogenerated one
    matched = py_ext_sig_re.match(name)
    if matched is None:
        logger.warning(
            __('invalid signature for auto%s (%r)'), objtype, name, type='autodoc'
        )
        return None
    explicit_modname, path, base, _tp_list, args, retann = matched.groups()
    if args is not None:
        args = f'({args})'

    if objtype == 'module':
        if explicit_modname is not None:
            msg = __('"::" in automodule name doesn\'t make sense')
            logger.warning(msg, type='autodoc')
        module_name = (path or '') + base
        if args or retann:
            msg = __('signature arguments or return annotation given for automodule %s')
            logger.warning(msg, module_name, type='autodoc')
            return None
        return module_name, (), None, None

    resolved = _resolve_name(
        # support explicit module and class name separation via ::
        explicit_module_name=(
            None if explicit_modname is None else explicit_modname.removesuffix('::')
        ),
        path=(path or '').rstrip('.'),
        class_level=objtype in _CLASS_LEVEL_TYPES,
        current_document=current_document,
        env=env,
    )
    if resolved is None:
        # need a module to import
        msg = __(
            "don't know which module to import for autodocumenting "
            '%r (try placing a "module" or "currentmodule" directive '
            'in the document, or giving an explicit module name)'
        )
        logger.warning(msg, name, type='autodoc')
        return None
    module_name, parents = resolved
    return module_name, (*parents, base), args, retann


def _resolve_name(
    *,
    explicit_module_name: str | None,
    path: str,
    class_level: bool,
    current_document: _CurrentDocument,
    env: BuildEnvironment,
) -> tuple[str, tuple[str, ...]] | None:
    """Find the module name and the names of the objects containing the object."""
    if explicit_module_name is not None:
        return explicit_module_name, tuple(path.split('.')) if path else ()

    parents: tuple[str, ...] = ()
    if not class_level:
        module_name = path
    else:
        # if documenting a class-level object without path,
        # there must be a current class, either from a parent
        # auto directive or from a class directive
        class_path = (
            path or current_document.autodoc_class or env.ref_context.get('py:class')
        )
        if not class_path:
            # there's no way to know
            return None
        module_name, _, class_name = class_path.rpartition('.')
        parents = (class_name,)

    # if documenting an object without explicit module, it can be contained in
    # another auto directive, or in the scope of a module directive
    module_name = (
        module_name
        or current_document.autodoc_module
        or env.ref_context.get('py:module')
        or ''
    )
    if not module_name:
        return None
    return module_name, parents


def _format_signatures(
    *,
    config: Config,
    events: EventManager,
    get_attr: _AttrGetter,
    options: _AutoDocumenterOptions,
    parent: Any,
    props: _ItemProperties,
    args: str | None = None,
    retann: str | None = '',
) -> list[_FormattedSignature]:
    """Format the signatures (arguments and return annotation) of the object.

    An explicit signature can be given by *args* and *retann*, otherwise it
    is taken from the docstring or from introspection. In the former case,
    the signature is removed from ``props._docstrings``.

    Let the user process the signature via the autodoc-process-signature event.
    """
    is_class = props.obj_type in {'class', 'exception'}
    if is_class:
        assert isinstance(props, _ClassDefProperties)
        if props.doc_as_attr or config.autodoc_class_signature == 'separated':
            # do not show signatures
            return []

    is_explicit = args is not None
    overloads: Sequence[Signature] = ()
    if not is_explicit and config.autodoc_typehints != 'none':
        # Use signatures for overloaded functions and methods
        # instead of the implementation function.
        if props.obj_type in {'function', 'decorator', 'method'}:
            overloads = _get_function_overloads(props)

    signatures: list[_FormattedSignature] = []
    if not overloads:
        docstring_signatures: list[tuple[str, str]] = []
        if not is_explicit and config.autodoc_docstring_signature:
            docstring_signatures = _pop_docstring_signatures(
                props, tab_width=options._tab_width
            )
        if props.obj_type in {'property', 'attribute'}:
            # These don't have arguments. Only the return annotation is of use.
            if docstring_signatures:
                retann = docstring_signatures[0][1]
            docstring_signatures = []
        elif docstring_signatures:
            args, retann = docstring_signatures[0]

        if args is None:
            introspected = _introspect_signature(
                config=config,
                events=events,
                get_attr=get_attr,
                parent=parent,
                props=props,
            )
            if introspected is not None:
                args, retann = introspected

        # let the user process the signature
        result = events.emit_firstresult(
            'autodoc-process-signature',
            props.obj_type,
            props.full_name,
            props._obj,
            options,
            args,
            retann or '',
        )
        if result:
            args, retann = result

        if args or (args is not None and retann):
            signatures.append((args, retann or ''))
        signatures += docstring_signatures[1:]

    if is_explicit:
        return signatures

    if is_class:
        # The method defining the signature is only known after introspection
        assert isinstance(props, _ClassDefProperties)
        if config.autodoc_typehints != 'none':
            constructor_overloads = _format_constructor_overloads(
                config=config, props=props
            )
            if constructor_overloads:
                return constructor_overloads
        return signatures

    if props.obj_type in {'function', 'decorator', 'method'}:
        signatures += _format_dispatched_signatures(
            config=config,
            events=events,
            get_attr=get_attr,
            options=options,
            parent=parent,
            props=props,
        )
        if overloads:
            signatures += _format_function_overloads(
                overloads, config=config, parent=parent, props=props
            )
    return signatures


def _pop_docstring_signatures(
    props: _ItemProperties, *, tab_width: int
) -> list[_FormattedSignature]:
    """Remove the signatures from the first lines of the docstring.

    All leading lines that look like a signature are used.
    This is useful for declaring overloaded function signatures.
    """
    if props.obj_type in {'module', 'data', 'type'} or not props._docstrings:
        return []

    # candidates of the object name
    valid_names = {props.name}
    is_class = props.obj_type in {'class', 'exception'}
    if is_class:
        valid_names.add('__init__')
        valid_names.update(cls.__name__ for cls in inspect.getmro(props._obj))

    for i, doclines in enumerate(props._docstrings):
        signatures: list[_FormattedSignature] = []
        for line in doclines:
            # signatures may be joined by a backslash
            match = py_ext_sig_re.match(line.rstrip('\\').rstrip())
            if match is None:
                break
            _exmod, _path, base, _tp_list, args, retann = match.groups()
            # the base name must match ours
            if base not in valid_names or args is None:
                break
            if is_class and retann == 'None':
                # Strip a return value from signature of constructor
                retann = ''
            signatures.append((f'({args})', retann or ''))

        if signatures:
            # re-prepare docstring to ignore more leading indentation
            remaining = '\n'.join(doclines[len(signatures) :])
            docstrings = list(props._docstrings)
            docstrings[i] = tuple(prepare_docstring(remaining, tab_width))
            props._docstrings = tuple(docstrings)
            if is_class:
                signatures[0] = (signatures[0][0], '')
            return signatures

    return []


def _introspect_signature(
    *,
    config: Config,
    events: EventManager,
    get_attr: _AttrGetter,
    parent: Any,
    props: _ItemProperties,
) -> _FormattedSignature | None:
    """Get the signature from the object, or None on failure."""
    try:
        sig = _get_signature_object(
            events=events,
            get_attr=get_attr,
            parent=parent,
            props=props,
            type_aliases=config.autodoc_type_aliases,
        )
        if sig is None:
            return None
        args, retann = _stringify_signature_to_parts(
            sig,
            show_annotation=config.autodoc_typehints not in {'none', 'description'},
            show_return_annotation=props.obj_type not in {'class', 'exception'},
            unqualified_typehints=config.autodoc_typehints_format == 'short',
            short_literals=config.python_display_short_literal_types,
        )
    except Exception as exc:
        msg = __('error while formatting arguments for %s: %s')
        logger.warning(msg, props.full_name, exc, type='autodoc')
        return None

    if props.obj_type == 'decorator' and len(sig.parameters) < 2:
        # Hide the decorated function from the arguments
        return '', ''
    return args, retann


def _format_overload(overload: Signature, *, config: Config) -> _FormattedSignature:
    # Always show the type hints, as these are what tells the overloads apart.
    return _stringify_signature_to_parts(
        overload,
        unqualified_typehints=config.autodoc_typehints_format == 'short',
        short_literals=config.python_display_short_literal_types,
    )


def _get_function_overloads(props: _ItemProperties) -> Sequence[Signature]:
    try:
        analyzer = ModuleAnalyzer.for_module(props._obj___module__ or props.module_name)
        analyzer.analyze()
    except PycodeError:
        return ()
    return analyzer.overloads.get(props.dotted_parts, ())


def _format_function_overloads(
    overloads: Sequence[Signature],
    *,
    config: Config,
    parent: Any,
    props: _ItemProperties,
) -> list[_FormattedSignature]:
    obj = props._obj
    is_bound_method = props.obj_type == 'method' and not inspect.isstaticmethod(
        obj, cls=parent, name=props.object_name
    )
    actual = inspect.signature(
        obj, bound_method=is_bound_method, type_aliases=config.autodoc_type_aliases
    )
    globalns = safe_getattr(obj, '__globals__', {})
    signatures = []
    for overload in overloads:
        overload = _merge_default_value(actual, overload)
        overload = evaluate_signature(overload, globalns, config.autodoc_type_aliases)
        if is_bound_method:
            parameters = list(overload.parameters.values())
            overload = overload.replace(parameters=parameters[1:])
        signatures.append(_format_overload(overload, config=config))
    return signatures


def _format_constructor_overloads(
    *, config: Config, props: _ClassDefProperties
) -> list[_FormattedSignature]:
    method_name = props._signature_method_name
    if not method_name:
        return []
    signature_class = type(props._obj) if method_name == '__call__' else props._obj

    for cls in inspect.getmro(signature_class):
        try:
            analyzer = ModuleAnalyzer.for_module(cls.__module__)
            analyzer.analyze()
        except PycodeError:
            continue
        qualname = f'{cls.__qualname__}.{method_name}'
        if qualname in analyzer.overloads:
            overloads = analyzer.overloads[qualname]
            break
        if qualname in analyzer.tagorder:
            # the constructor is defined in the class, but not overridden.
            return []
    else:
        return []

    method = safe_getattr(signature_class, method_name, None)
    globalns = safe_getattr(method, '__globals__', {})
    signatures = []
    for overload in overloads:
        overload = evaluate_signature(overload, globalns, config.autodoc_type_aliases)
        parameters = list(overload.parameters.values())
        overload = overload.replace(
            parameters=parameters[1:], return_annotation=Parameter.empty
        )
        signatures.append(_format_overload(overload, config=config))
    return signatures


def _format_dispatched_signatures(
    *,
    config: Config,
    events: EventManager,
    get_attr: _AttrGetter,
    options: _AutoDocumenterOptions,
    parent: Any,
    props: _ItemProperties,
) -> list[_FormattedSignature]:
    """Format the signatures of the functions registered to a singledispatch
    function or method.
    """
    if props.obj_type == 'method':
        meth = safe_getattr(parent, '__dict__', {}).get(props.name)
        if not inspect.is_singledispatch_method(meth):
            return []
        registry = meth.dispatcher.registry
    else:
        if not inspect.is_singledispatch_function(props._obj):
            return []
        registry = props._obj.registry

    signatures: list[_FormattedSignature] = []
    for typ, func in registry.items():
        if typ is object:
            continue  # default implementation. skipped.
        if inspect.isclassmethod(func):
            func = func.__func__
        dispatch_func = _annotate_to_first_argument(
            func, typ, config=config, props=props
        )
        if dispatch_func is None:
            continue
        dispatch_props = dataclasses.replace(
            props,
            parts=('',),
            _docstrings=None,
            _obj=dispatch_func,
        )
        signatures += _format_signatures(
            config=config,
            events=events,
            get_attr=get_attr,
            options=options,
            parent=parent,
            props=dispatch_props,
        )
    return signatures


# Types which have confusing metaclass signatures it would be best not to show.
# These are listed by name, rather than storing the objects themselves, to avoid
# needing to import the modules.
_METACLASS_CALL_BLACKLIST = frozenset({
    'enum.EnumType.__call__',
})


# Types whose __new__ signature is a pass-through.
_CLASS_NEW_BLACKLIST = frozenset({
    'typing.Generic.__new__',
})


def _get_signature_object(
    events: EventManager,
    get_attr: _AttrGetter,
    parent: Any,
    props: _ItemProperties,
    type_aliases: Mapping[str, str] | None,
) -> Signature | None:
    """Return a Signature for *obj*, or None on failure."""
    obj = props._obj
    if props.obj_type in {'function', 'decorator'}:
        events.emit('autodoc-before-process-signature', obj, False)
        try:
            return inspect.signature(obj, type_aliases=type_aliases)
        except TypeError as exc:
            msg = __('Failed to get a function signature for %s: %s')
            logger.warning(msg, props.full_name, exc)
            return None
        except ValueError:
            return None

    if props.obj_type in {'class', 'exception'}:
        if isinstance(obj, (NewType, TypeVar)):
            # Suppress signature
            return None

        try:
            object_sig = obj.__signature__
        except AttributeError:
            pass
        else:
            if isinstance(object_sig, Signature):
                return object_sig
            if sys.version_info[:2] in {(3, 12), (3, 13)} and callable(object_sig):
                # Support for enum.Enum.__signature__ in Python 3.12
                if isinstance(object_sig_str := object_sig(), str):
                    return inspect.signature_from_str(object_sig_str)

        def get_user_defined_function_or_method(obj: Any, attr: str) -> Any:
            """Get the `attr` function or method from `obj`, if it is user-defined."""
            if inspect.is_builtin_class_method(obj, attr):
                return None
            attr = get_attr(obj, attr, None)
            if not (inspect.ismethod(attr) or inspect.isfunction(attr)):
                return None
            return attr

        # This sequence is copied from inspect._signature_from_callable.
        # ValueError means that no signature could be found, so we keep going.

        # Let's see if it has an overloaded __call__ defined in its metaclass,
        # or if the 'obj' class has a '__new__' or '__init__' method
        for obj_, meth_name, blacklist in (
            (type(obj), '__call__', _METACLASS_CALL_BLACKLIST),
            (obj, '__new__', _CLASS_NEW_BLACKLIST),
            (obj, '__init__', frozenset()),
        ):
            meth = get_user_defined_function_or_method(obj_, meth_name)
            if meth is None:
                continue
            if blacklist:
                if f'{meth.__module__}.{meth.__qualname__}' in blacklist:
                    continue

            events.emit('autodoc-before-process-signature', meth, True)
            try:
                object_sig = inspect.signature(
                    meth,
                    bound_method=True,
                    type_aliases=type_aliases,
                )
            except TypeError as exc:
                msg = __('Failed to get a constructor signature for %s: %s')
                logger.warning(msg, props.full_name, exc)
                return None
            except ValueError:
                continue
            else:
                from sphinx.ext.autodoc._property_types import _ClassDefProperties

                assert isinstance(props, _ClassDefProperties)
                props._signature_method_name = meth_name
                return object_sig

        # None of the attributes are user-defined, so fall back to let inspect
        # handle it.
        # We don't know the exact method that inspect.signature will read
        # the signature from, so just pass the object itself to our hook.
        events.emit('autodoc-before-process-signature', obj, False)
        try:
            return inspect.signature(
                obj,
                bound_method=False,
                type_aliases=type_aliases,
            )
        except TypeError as exc:
            msg = __('Failed to get a constructor signature for %s: %s')
            logger.warning(msg, props.full_name, exc)
            return None
        except ValueError:
            pass

        # Still no signature: happens e.g. for old-style classes
        # with __init__ in C and no `__text_signature__`.
        return None

    if props.obj_type == 'method':
        if obj == object.__init__ and parent != object:  # NoQA: E721
            # Classes not having own __init__() method are shown as no arguments.
            #
            # Note: The signature of object.__init__() is (self, /, *args, **kwargs).
            #       But it makes users confused.
            return Signature()

        is_bound_method = not inspect.isstaticmethod(
            obj, cls=parent, name=props.object_name
        )
        events.emit('autodoc-before-process-signature', obj, is_bound_method)
        try:
            return inspect.signature(
                obj, bound_method=is_bound_method, type_aliases=type_aliases
            )
        except TypeError as exc:
            msg = __('Failed to get a method signature for %s: %s')
            logger.warning(msg, props.full_name, exc)
            return None
        except ValueError:
            return None

    return None


def _annotate_to_first_argument(
    func: Callable[..., Any], typ: type, *, config: Config, props: _ItemProperties
) -> Callable[..., Any] | None:
    """Annotate type hint to the first argument of function if needed."""
    try:
        sig = inspect.signature(func, type_aliases=config.autodoc_type_aliases)
    except TypeError as exc:
        msg = __('Failed to get a function signature for %s: %s')
        logger.warning(msg, props.full_name, exc)
        return None
    except ValueError:
        return None

    first_arg_idx = 1 * (props.obj_type == 'method')
    if len(sig.parameters) == first_arg_idx:
        return None

    def dummy():  # type: ignore[no-untyped-def]  # NoQA: ANN202
        pass

    params = list(sig.parameters.values())
    if params[first_arg_idx].annotation is Parameter.empty:
        params[first_arg_idx] = params[first_arg_idx].replace(annotation=typ)
        try:
            dummy.__signature__ = sig.replace(parameters=params)  # type: ignore[attr-defined]
            return dummy
        except (AttributeError, TypeError):
            # failed to update signature (ex. built-in or extension types)
            return None

    return func


def _merge_default_value(actual: Signature, overload: Signature) -> Signature:
    """Merge default values of actual implementation to the overload variants."""
    parameters = list(overload.parameters.values())
    for i, param in enumerate(parameters):
        actual_param = actual.parameters.get(param.name)
        if actual_param and param.default == '...':
            parameters[i] = param.replace(default=actual_param.default)

    return overload.replace(parameters=parameters)
