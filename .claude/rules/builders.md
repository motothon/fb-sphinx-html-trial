---
paths: ["sphinx/builders/**", "sphinx/writers/**", "sphinx/directives/**", "sphinx/transforms/**"]
---
# builders / writers / directives / transforms
- 仕様の正本は `PROBLEM.md`。マスクで空になった関数・クラスは、呼び出し元が期待する名前・シグネチャ・戻り値の形に合わせる。
- 実装前に、同じファイルに残っている周辺コードと呼び出し元（`Grep` で参照箇所を探す）を読み、既存の書き方・出力の形式・命名の規約を確かめる。問題文に書かれていない暗黙の形式はここで拾う。
- HTML など出力文字列を作る箇所は、属性・クラス名・空白・エスケープの扱いを既存の出力例やテンプレートと突き合わせる。
- 他のビルダー（latex, man, texinfo, linkcheck など）の既存動作を壊さないこと。既存の回帰テストで確認する。
