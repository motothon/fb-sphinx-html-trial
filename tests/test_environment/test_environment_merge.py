"""Test merging build environments and the environment adapters."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx import addnodes
from sphinx.environment.adapters.asset import ImageAdapter
from sphinx.environment.adapters.toctree import _get_toctree_ancestors, note_toctree
from sphinx.environment.collectors.asset import DownloadFileCollector, ImageCollector
from sphinx.environment.collectors.dependencies import DependenciesCollector
from sphinx.environment.collectors.metadata import MetadataCollector
from sphinx.environment.collectors.title import TitleCollector
from sphinx.environment.collectors.toctree import TocTreeCollector
from sphinx.util._files import DownloadFiles
from sphinx.util._pathlib import _StrPath

if TYPE_CHECKING:
    from typing import Any


def _merge(collector: type, env: Any, docnames: set[str], other: Any) -> None:
    # EnvironmentCollector instances are only bound to an application by enable()
    assert collector().merge_other(None, env, docnames, other) is None


def test_merge_titles() -> None:
    env = SimpleNamespace(titles={'a': 'old', 'x': 'x'}, longtitles={})
    new = {name: nodes.title('', name) for name in 'abc'}
    other = SimpleNamespace(titles=new, longtitles=dict(new))
    _merge(TitleCollector, env, {'a', 'b'}, other)
    assert env.titles == {'a': new['a'], 'b': new['b'], 'x': 'x'}
    assert env.longtitles == {'a': new['a'], 'b': new['b']}


def test_merge_metadata() -> None:
    env = SimpleNamespace(metadata=defaultdict(dict, a={'orphan': ''}, x={'k': 'v'}))
    other = SimpleNamespace(
        metadata=defaultdict(dict, a={'tocdepth': 1}, c={'orphan': ''})
    )
    _merge(MetadataCollector, env, {'a', 'b'}, other)
    # entries are replaced, not updated
    assert env.metadata == {'a': {'tocdepth': 1}, 'b': {}, 'x': {'k': 'v'}}


def test_merge_dependencies() -> None:
    env = SimpleNamespace(dependencies=defaultdict(set, a={'old'}, x={'x'}))
    other = SimpleNamespace(dependencies=defaultdict(set, a={'new'}, c={'c'}))
    _merge(DependenciesCollector, env, {'a', 'without-dependencies'}, other)
    assert env.dependencies == {'a': {'new'}, 'x': {'x'}}
    assert env.dependencies['a'] is other.dependencies['a']
    # looking up a missing document must not modify the source
    assert set(other.dependencies) == {'a', 'c'}


def test_merge_downloads() -> None:
    env = SimpleNamespace(dlfiles=DownloadFiles())
    other = SimpleNamespace(dlfiles=DownloadFiles())
    other.dlfiles.add_file('a', 'a.zip')
    other.dlfiles.add_file('c', 'c.zip')
    _merge(DownloadFileCollector, env, {'a', 'b'}, other)
    assert list(env.dlfiles) == [Path('a.zip')]


def _toctree_env(**kwargs: Any) -> SimpleNamespace:
    defaults: dict[str, Any] = {
        'tocs': {},
        'toc_num_entries': {},
        'toctree_includes': {},
        'glob_toctrees': set(),
        'numbered_toctrees': set(),
        'files_to_rebuild': {},
    }
    return SimpleNamespace(**(defaults | kwargs))


def test_merge_toctrees() -> None:
    env = _toctree_env(
        tocs={'x': 'x'},
        glob_toctrees={'x'},
        files_to_rebuild={'shared': {'x'}},
    )
    other = _toctree_env(
        tocs={'a': 'toc-a', 'b': 'toc-b', 'c': 'toc-c'},
        toc_num_entries={'a': 1, 'b': 2, 'c': 3},
        toctree_includes={'a': ['shared', 'b'], 'c': ['only-c']},
        glob_toctrees={'a', 'c'},
        numbered_toctrees={'b', 'c'},
        files_to_rebuild={'shared': {'a', 'c'}, 'b': {'a'}, 'only-c': {'c'}},
    )
    _merge(TocTreeCollector, env, {'a', 'b'}, other)
    assert env == _toctree_env(
        tocs={'x': 'x', 'a': 'toc-a', 'b': 'toc-b'},
        toc_num_entries={'a': 1, 'b': 2},
        toctree_includes={'a': ['shared', 'b']},
        glob_toctrees={'x', 'a'},
        numbered_toctrees={'b'},
        # 'only-c' is not referenced from a merged document. It must be left out,
        # as BuildEnvironment.check_consistency() treats all keys as included.
        files_to_rebuild={'shared': {'x', 'a'}, 'b': {'a'}},
    )
    # sets are not shared between the environments
    env.files_to_rebuild['b'].clear()
    assert other.files_to_rebuild['b'] == {'a'}


def test_note_toctree() -> None:
    env: Any = _toctree_env()
    plain = addnodes.toctree(includefiles=['a', 'b'], glob=False, numbered=0)
    note_toctree(env, 'index', plain)
    assert env == _toctree_env(
        toctree_includes={'index': ['a', 'b']},
        files_to_rebuild={'a': {'index'}, 'b': {'index'}},
    )

    # a document can have several toctrees
    other = addnodes.toctree(includefiles=['c'], glob=True, numbered=999)
    note_toctree(env, 'index', other)
    # created by autosummary, without a 'numbered' attribute
    note_toctree(env, 'c', addnodes.toctree(includefiles=['a'], glob=None))
    assert env == _toctree_env(
        toctree_includes={'index': ['a', 'b', 'c'], 'c': ['a']},
        files_to_rebuild={'a': {'index', 'c'}, 'b': {'index'}, 'c': {'index'}},
        glob_toctrees={'index'},
        numbered_toctrees={'index'},
    )


@pytest.mark.parametrize(
    ('includes', 'docname', 'expected'),
    [
        ({'index': ['a'], 'a': ['b']}, 'b', ['b', 'a']),
        ({'index': ['a'], 'a': ['b']}, 'index', []),
        ({'index': ['a']}, 'unknown', []),
        # circular references
        ({'a': ['b'], 'b': ['a']}, 'a', ['a', 'b']),
        ({'a': ['a']}, 'a', ['a']),
        # the last parent is selected if there is more than one
        ({'p1': ['a'], 'p2': ['a'], 'root': ['p1', 'p2']}, 'a', ['a', 'p2']),
    ],
)
def test_get_toctree_ancestors(
    includes: dict[str, list[str]], docname: str, expected: list[str]
) -> None:
    ancestors = _get_toctree_ancestors(includes, docname)
    assert list(ancestors) == expected
    assert all(name in ancestors for name in expected)


def test_get_original_image_uri() -> None:
    env: Any = SimpleNamespace(
        original_image_uri={
            _StrPath('converted.png'): 'downloaded.svg',
            _StrPath('downloaded.svg'): 'https://example.com/image.svg',
        }
    )
    adapter = ImageAdapter(env)
    # follow chains of transformations
    uri = 'https://example.com/image.svg'
    assert adapter.get_original_image_uri('converted.png') == uri
    assert adapter.get_original_image_uri('plain.png') == 'plain.png'


def test_collect_candidates(tmp_path: Path) -> None:
    for name in ('img.png', 'img.foo.png', 'img.PDF', 'img.xyz', 'other.gif'):
        (tmp_path / 'sub' / name).parent.mkdir(exist_ok=True)
        (tmp_path / 'sub' / name).touch()

    # existing candidates (e.g. translated images) are preferred
    candidates = {'application/pdf': 'sub/img.xx.pdf'}
    imgpath = os.fspath(tmp_path / 'sub' / 'img.*')
    ImageCollector().collect_candidates(
        _StrPath(tmp_path), imgpath, candidates, nodes.image()
    )
    assert candidates == {
        'application/pdf': 'sub/img.xx.pdf',
        # the shortest name is the most similar one
        'image/png': 'sub/img.png',
        'image/x-xyz': 'sub/img.xyz',
    }
