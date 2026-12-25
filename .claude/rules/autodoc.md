---
paths: ["sphinx/ext/autodoc/**", "sphinx/ext/todo.py", "sphinx/ext/extlinks.py"]
---
# autodoc と拡張（todo / extlinks）
- 仕様の正本は `PROBLEM.md` の Interface Description（`_directive_options.py`, `_sentinels.py`, `todo.py`）。名前・入出力の形を変えない。
- 実装前に、autodoc 内の周辺モジュールと呼び出し元を読み、オプションの表現・番兵オブジェクトの比較方法・docstring の扱いなど既存の規約を確かめる。
- autodoc は多数の既存テスト（`tests/test_extensions/`）に支えられている。マスク外の呼び出し元との整合を既存テストで確認する。
- todo / extlinks は設定値（`todo_include_todos` など）による分岐と、生成ノードの形を既存コードと突き合わせる。
