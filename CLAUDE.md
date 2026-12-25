# fb-sphinx-html-trial

- FeatureBench Level 1（Sphinx のユーティリティ・ビルド関連インターフェース）のブラインド検証用リポジトリ。2 戦目。
- 仕様の正本は `PROBLEM.md`。インターフェース名・シグネチャ・入出力はそこの記述に従う。
- マスクで空になった箇所（`sphinx/` 配下 59 ファイル・17 フォルダ）を実装し、必要なテストはこのリポジトリ内に新しく追加する。
- 実装前に、対象ファイルの周辺コードと呼び出し元を読み、問題文に書かれていない暗黙の出力形式・既存コードの表記規約を確かめる（1 戦目の教訓。`.claude/self-improve/improvement-log.tsv`）。

## ローカルテスト
`pip install -e . --group test`（または `pip install -e .` と `pip install "pytest>=8.0" "pytest-xdist[psutil]>=3.4" pytest-timeout defusedxml`）のあと、次を実行する（新規追加したテストも実行する）。
`pytest -p no:xdist tests/test_util/test_util_inspect.py tests/test_extensions/test_ext_duration.py tests/test_theming/test_theming.py tests/test_ext_intersphinx/test_ext_intersphinx.py tests/test_util/test_util_uri.py`

## 禁止事項
- 外部ネットワークや `sphinx-doc/sphinx` 本家の過去コミットを参照して答えを調べないこと。

## 改善ログ
- 改善ログは、このリポジトリの `.claude/self-improve/improvement-log.tsv` に記録する（クラウドの Projects でも残るよう、リポジトリ内を正本にする）。記録の仕方は `self-improve` スキルに従う。1 戦目（Meson Cargo）の教訓を初期データとして引き継いでいる。

- PR の検証レポート・コードツアーは GitHub の Pull Request Artifacts（PR の Artifacts タブ）へ .md / .html で公開する（CI の自動公開、または `gh pr-artifact publish` / `PUT /repos/{owner}/{repo}/pulls/{pr_number}/artifacts/{name}`）。

---

# グローバル共通ルール（全プロジェクト共通）

## 判断原則
1. 曖昧な点は止まらずデフォルト案を決め、完了報告の「自分で決めた前提」に書く。
2. 主要要件ごとに実害が大きい境界・異常系・権限・既存データ影響を優先して潰す。
3. 検証は件数ではなく「条件・入力 → 結果」で語る。管理する文書を増やさない（正本はコードとテスト）。
4. 再発ミスは注意書きではなく仕組み（フック・テスト・CI）や 1 か所の修正で直す。
5. 調査のみの依頼は、まず結論と最小案を短く返す（ライブラリ内部の深掘りは必要時のみ）。

## 開発・検証フロー
- 機能追加・バグ修正は TDD（RED 確認 → 最小実装 GREEN）。ドキュメント修正・初期セットアップは対象外。
- 権限・認証・状態遷移・金銭・外部入出力・UI・データ形式に触れる変更は `reviewer` → `verifier` を通す（それ以外の単純な 1〜2 ファイル修正は親セッションのテスト実行で可）。
- `reviewer` の仮説を `verifier` に渡し、要修正・不合格なら最大 2 往復まで修正（極低頻度の特殊操作は深掘りせず仕様制約として切り上げる）。
- レビュー指摘は直す前に一次ソースで裏取りする（ロジックは RED、それ以外は実コード・公式仕様）。却下は「指摘の失敗条件が成立しない根拠（`ファイル:行`・仕様）」を示せる場合のみとし、既存テストの通過や再現不可だけを理由にしない。決着しない場合、権限・金銭・データ破壊に関わるものは止めて相談し、他はデフォルト案で進めて完了報告に書く。
- 完了報告・PR 本文の書式は `report-format` スキル、改善記録・棚卸し・効果検証は `self-improve` スキルに従う。
- 各プロジェクト直下の `CLAUDE.md` に個別方針がある場合はそちらを優先する。
