---
paths: ["sphinx/util/**", "sphinx/highlighting.py", "tests/**"]
---
# util / highlighting とテスト
- 仕様の正本は `PROBLEM.md` の Interface Description（`matching.py`, `docutils.py`, `inventory.py` など）。関数名・戻り値の型を変えない。
- 実装前に、同じファイルの周辺コードと呼び出し元を読み、戻り値の形式・例外の種類・キャッシュの扱いなど、問題文に書かれていない暗黙の規約を確かめる。
- util は多くの層から使われる。シグネチャや戻り値を変えると広範囲に影響するので、`Grep` で呼び出し元を確認し、既存の回帰テストを回す。
- テストはこのリポジトリ内に新しく書く（TDD：先に失敗を確認してから実装）。生成 HTML を比べるテストは、比較する文字列の細部まで既存の出力と合わせる。
- 既存テストを消したり緩めたりしない。
