"""Tests sphinx.util._files."""

from __future__ import annotations

import hashlib
import pickle
from pathlib import Path

from sphinx.util._files import DownloadFiles
from sphinx.util._pathlib import _StrPath


def _digest(filename: str) -> str:
    return hashlib.md5(filename.encode(), usedforsecurity=False).hexdigest()


def test_DownloadFiles_add_file() -> None:
    files = DownloadFiles()
    dest = files.add_file('index', 'sub/data.zip')
    assert isinstance(dest, _StrPath)
    assert dest.as_posix() == f'{_digest("sub/data.zip")}/data.zip'

    # the same file always has the same destination
    assert files.add_file('other', Path('sub', 'data.zip')) == dest
    assert files == {Path('sub/data.zip'): ({'index', 'other'}, dest)}

    # files sharing a name do not collide
    assert files.add_file('index', 'data.zip') != dest


def test_DownloadFiles_merge_other() -> None:
    files = DownloadFiles()
    files.add_file('a', 'shared.zip')

    other = DownloadFiles()
    other.add_file('b', 'shared.zip')
    other.add_file('b', 'b.zip')
    other.add_file('unselected', 'b.zip')
    other.add_file('unselected', 'unselected.zip')
    files.merge_other({'b', 'without-downloads'}, other)

    assert {k: v[0] for k, v in files.items()} == {
        Path('shared.zip'): {'a', 'b'},
        Path('b.zip'): {'b'},
    }
    assert files[Path('b.zip')][1] == other[Path('b.zip')][1]

    # the sets of docnames are not shared between environments
    files.purge_doc('b')
    assert list(files) == [Path('shared.zip')]
    assert other[Path('b.zip')][0] == {'b', 'unselected'}


def test_DownloadFiles_pickle() -> None:
    files = DownloadFiles()
    files.add_file('index', 'data.zip')
    assert pickle.loads(pickle.dumps(files)) == files
