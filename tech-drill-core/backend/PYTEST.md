# Pytest ガイド

## 最初に読むもの
1. repo ルートの `PROJECT.md`
2. このファイル
3. `pytest.ini`
4. 変更対象コードの近くにある既存テスト

## 基本実行方針
- pytest は原則として `backend` コンテナ内で実行する
- 実行時は、現在起動中のスタックと同じ compose ファイル構成を使う
- `docker-compose.local-ports.yml` を使って起動している場合は、`exec` でも同じファイル構成を維持する

## 推奨コマンド
```bash
cd tech-drill/tech-drill-core
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest drill/tests/ -v
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest accounts/tests/ -v
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest path/to/test_file.py -v
```

## coverage 付きの app 単位実行
- `pytest.ini` の `addopts` には複数 app への `--cov` が入っている
- そのため、一部パスだけを直接指定すると、未実行 app を含む全体 coverage 判定（85%）で fail する
- app 単位で見たいときは `--no-cov` を付けるか、`--cov` を上書きして実行する

```bash
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend \
  python -m pytest drill/tests/ -v --no-cov
```

## 設定メモ
- 主設定ファイルは `backend/pytest.ini`
- このファイルのコマンドは例なので、実行前に既存テストの配置を確認すること

## テスト作成ルール
- 対象コードに対応するパス構造でテストを追加する
- まず既存テストファイルを拡張し、ファイルが大きくなりすぎる場合に限って分割を検討する
- パス規約を壊す場当たり的な top-level テストファイルは作らない
- テストクラスは原則として 1 関数 / 1 メソッドにつき 1 つに分ける
- テストクラス名は `Test<ClassName><MethodName>` 形式にそろえる
- module-level 関数や endpoint 関数を対象にする場合は、module 名を class 名相当として `Test<ModuleName><FunctionName>` 形式にする

## 追加ポリシー
- helper, builder, transformer, queryset 関数を新設したら、API テストだけで済ませず、その関数に対する直テストも追加する
- 「API から間接的に通っている」は helper テストの代替にしない
- queryset を返す関数では、少なくとも以下を個別に確認する
  - 期間の両端
  - timezone 境界
  - `start_date` のみ / `end_date` のみ
  - 除外されるべきレコード
  - 並び順
- endpoint が長くなったら、先に責務分割してから pytest を足す
  - 文面生成
  - subject 生成
  - recipient 解決
  - 送信 orchestration
- 複数 PJ に同型 module がある場合は、1 PJ だけ直して終わりにしない
  - 同型実装の有無を横断検索する
  - helper 境界と test 観点をできるだけ揃える
- `test-results/`, `playwright-report/`, `.last-run.json` などの生成物は commit しない
  - 必要なら同じ変更で `.gitignore` も更新する
- test が DB, Redis, Docker stack 前提で完走しない場合でも、純粋 helper テストは単体で成立する形に寄せる
  - import 時の重い依存を避ける
  - 必要最小限の stub で切り離す
