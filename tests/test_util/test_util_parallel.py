"""Tests sphinx.util.parallel."""

from __future__ import annotations

import logging
import multiprocessing
import time

import pytest

from sphinx.errors import SphinxParallelError
from sphinx.util import logging as sphinx_logging
from sphinx.util.parallel import ParallelTasks, parallel_available

pytestmark = pytest.mark.skipif(
    not parallel_available, reason='Parallel mode is not available'
)


def _square(x: int) -> int:
    return x * x


@pytest.mark.parametrize('nproc', [1, 3])
def test_all_results_are_collected(nproc: int) -> None:
    results: dict[int, int] = {}
    tasks = ParallelTasks(nproc)
    for i in range(7):
        tasks.add_task(_square, i, results.__setitem__)
        assert tasks._pworking <= nproc
    tasks.join()
    assert results == {i: i * i for i in range(7)}
    assert tasks._pworking == 0
    assert not tasks._precvs
    assert not tasks._precvs_waiting


def test_join_without_tasks() -> None:
    ParallelTasks(2).join()


def test_failure() -> None:
    def fail(_arg: str) -> None:
        msg = 'spam'
        raise RuntimeError(msg)

    def sleep(_arg: str) -> None:
        time.sleep(60)

    tasks = ParallelTasks(2)
    tasks.add_task(sleep, 'slow')
    tasks.add_task(fail, 'bad')
    start = time.monotonic()
    with pytest.raises(SphinxParallelError, match='RuntimeError: spam') as excinfo:
        tasks.join()
    assert 'Traceback' in excinfo.value.traceback

    # the remaining child processes are terminated
    for proc in multiprocessing.active_children():
        proc.join(10)
    assert time.monotonic() - start < 30
    assert not multiprocessing.active_children()


def test_child_logs_are_forwarded(caplog: pytest.LogCaptureFixture) -> None:
    def child() -> None:
        sphinx_logging.getLogger('test_parallel').warning('from %s', 'child')

    logger = logging.getLogger('sphinx')
    logger.addHandler(caplog.handler)
    try:
        tasks = ParallelTasks(1)
        tasks.add_task(child)
        tasks.join()
    finally:
        logger.removeHandler(caplog.handler)
    assert 'from child' in caplog.text
