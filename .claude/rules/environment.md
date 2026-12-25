---
paths: ["sphinx/environment/**", "sphinx/application.py", "sphinx/registry.py"]
---
# environment / application / registry
- 仕様の正本は `PROBLEM.md` の Interface Description（collectors の merge_other、application など）。公開メソッドのシグネチャを変えない。
- 実装前に、同じファイルの周辺コードと呼び出し元を読み、環境データの持ち方（辞書のキー、集合・リストの型）と既存の規約を確かめる。
- 並列読み込み（`sphinx/util/parallel.py`）で環境をマージする経路があるので、マージ対象の取りこぼし・重複・上書き順を自分で洗い出してテストする。
- 増分ビルドや環境の pickle 保存との互換（保存される属性の形）を壊さないこと。
