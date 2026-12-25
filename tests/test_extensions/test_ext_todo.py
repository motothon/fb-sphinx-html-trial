"""Test sphinx.ext.todo extension."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from docutils import nodes

from sphinx.ext.todo import TodoListProcessor, todo_node, todolist
from sphinx.util.docutils import new_document

if TYPE_CHECKING:
    from sphinx.application import Sphinx
    from sphinx.testing.util import SphinxTestApp


@pytest.mark.sphinx(
    'html',
    testroot='ext-todo',
    freshenv=True,
    confoverrides={'todo_include_todos': True, 'todo_emit_warnings': True},
)
def test_todo(app: SphinxTestApp) -> None:
    todos = []

    def on_todo_defined(app: Sphinx, node: todo_node) -> None:
        todos.append(node)

    app.connect('todo-defined', on_todo_defined)
    app.build(force_all=True)

    # check todolist
    content = (app.outdir / 'index.html').read_text(encoding='utf8')
    assert '<p class="admonition-title">Todo</p>\n<p>todo in foo</p>' in content

    assert '<p class="admonition-title">Todo</p>\n<p>todo in bar</p>' in content

    # check todo
    content = (app.outdir / 'foo.html').read_text(encoding='utf8')
    assert '<p class="admonition-title">Todo</p>\n<p>todo in foo</p>' in content

    assert (
        '<p class="admonition-title">Todo</p>\n<p>todo in param field</p>'
    ) in content

    # check emitted warnings
    assert 'WARNING: TODO entry found: todo in foo' in app.warning.getvalue()
    assert 'WARNING: TODO entry found: todo in bar' in app.warning.getvalue()

    # check handled event
    assert len(todos) == 3
    assert {todo[1].astext() for todo in todos} == {
        'todo in foo',
        'todo in bar',
        'todo in param field',
    }


@pytest.mark.sphinx(
    'html',
    testroot='ext-todo',
    freshenv=True,
    confoverrides={'todo_include_todos': False, 'todo_emit_warnings': True},
)
def test_todo_not_included(app: SphinxTestApp) -> None:
    todos = []

    def on_todo_defined(app: Sphinx, node: todo_node) -> None:
        todos.append(node)

    app.connect('todo-defined', on_todo_defined)
    app.build(force_all=True)

    # check todolist
    content = (app.outdir / 'index.html').read_text(encoding='utf8')
    assert '<p class="admonition-title">Todo</p>\n<p>todo in foo</p>' not in content

    assert '<p class="admonition-title">Todo</p>\n<p>todo in bar</p>' not in content

    # check todo
    content = (app.outdir / 'foo.html').read_text(encoding='utf8')
    assert '<p class="admonition-title">Todo</p>\n<p>todo in foo</p>' not in content

    # check emitted warnings
    assert 'WARNING: TODO entry found: todo in foo' in app.warning.getvalue()
    assert 'WARNING: TODO entry found: todo in bar' in app.warning.getvalue()

    # check handled event
    assert len(todos) == 3
    assert {todo[1].astext() for todo in todos} == {
        'todo in foo',
        'todo in bar',
        'todo in param field',
    }


@pytest.mark.sphinx(
    'latex',
    testroot='ext-todo',
    freshenv=True,
    confoverrides={'todo_include_todos': True},
)
def test_todo_valid_link(app: SphinxTestApp) -> None:
    """Test that the inserted "original entry" links for todo items have a target
    that exists in the LaTeX output. The target was previously incorrectly omitted.
    https://github.com/sphinx-doc/sphinx/issues/1020
    """
    # Ensure the LaTeX output is built.
    app.build(force_all=True)

    content = (app.outdir / 'projectnamenotset.tex').read_text(encoding='utf8')

    # Look for the link to foo. Note that there are two of them because the
    # source document uses todolist twice. We could equally well look for links
    # to bar.
    link = (
        r'{\\hyperref\[\\detokenize{(.*?foo.*?)}]{\\sphinxcrossref{'
        r'\\sphinxstyleemphasis{original entry}}}}'
    )
    m = re.findall(link, content)
    assert len(m) == 4
    target = m[0]

    # Look for the targets of this link.
    labels = re.findall(r'\\label{\\detokenize{([^}]*)}}', content)
    matched = [l for l in labels if l == target]

    # If everything is correct we should have exactly one target.
    assert len(matched) == 1


def _make_todo(docname: str, text: str) -> todo_node:
    todo = todo_node('', nodes.title('', 'Todo'), nodes.paragraph('', text))
    todo['ids'] = [f'id-{text}']
    todo['docname'] = docname
    todo.source, todo.line = f'{docname}.rst', 1
    return todo


def _make_doctree(*attributes: dict[str, list[str]]) -> nodes.document:
    doctree = new_document('index')
    for attrs in attributes:
        doctree += todolist('', **attrs)
    return doctree


@pytest.mark.sphinx(
    'html',
    testroot='ext-todo',
    confoverrides={'todo_include_todos': True},
)
def test_todolist_processor(app: SphinxTestApp) -> None:
    original = _make_todo('foo', 'spam')
    app.env.domains['todo'].data['todos'] = {'foo': [original]}
    doctree = _make_doctree({}, {'ids': ['label']})

    processor = TodoListProcessor(app, doctree, 'index')

    assert processor.builder is app.builder
    assert processor.config is app.config
    assert processor.env is app.env
    assert processor.domain is app.env.domains['todo']
    assert not list(doctree.findall(todolist))
    # the placeholder's ID is kept, but those of the todo must not be repeated
    todos = list(doctree.findall(todo_node))
    assert len(todos) == 2
    assert [todo['ids'] for todo in todos] == [[], []]
    assert [node['ids'] for node in doctree.findall(nodes.target)] == [['label']]
    # the collected node itself is left alone
    assert original['ids'] == ['id-spam']
    assert original not in todos
    refs = list(doctree.findall(nodes.reference))
    assert [ref['refuri'] for ref in refs] == ['foo.html#id-spam'] * 2


@pytest.mark.sphinx(
    'html',
    testroot='ext-todo',
    confoverrides={'todo_include_todos': True},
)
def test_todolist_processor_without_todos(app: SphinxTestApp) -> None:
    app.env.domains['todo'].data['todos'] = {}
    doctree = _make_doctree({}, {'ids': ['label']}, {'classes': ['spam']})
    TodoListProcessor(app, doctree, 'index')
    assert not list(doctree.findall(todolist))
    assert [node['ids'] for node in doctree.findall(nodes.target)] == [['label']]


@pytest.mark.sphinx(
    'html',
    testroot='ext-todo',
    confoverrides={'todo_include_todos': False},
)
def test_todolist_processor_not_included(app: SphinxTestApp) -> None:
    app.env.domains['todo'].data['todos'] = {'foo': [_make_todo('foo', 'spam')]}
    doctree = _make_doctree({}, {'ids': ['label']})
    TodoListProcessor(app, doctree, 'index')
    assert len(doctree) == 0


@pytest.mark.sphinx('html', testroot='ext-todo')
def test_todo_domain_clear_and_merge(app: SphinxTestApp) -> None:
    domain = app.env.domains['todo']
    domain.data['todos'] = {'foo': [_make_todo('foo', 'spam')]}
    other: dict[str, dict[str, list[todo_node]]] = {'todos': {'bar': [], 'baz': []}}
    domain.merge_domaindata({'bar'}, other)
    assert set(domain.data['todos']) == {'foo', 'bar'}

    domain.clear_doc('foo')
    domain.clear_doc('unknown')
    assert set(domain.data['todos']) == {'bar'}
