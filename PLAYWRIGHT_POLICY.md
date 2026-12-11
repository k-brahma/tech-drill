# Playwright Test Policy

このドキュメントは `tech-drill` / `langtrail` / `medical-receipt-ai` の3リポジトリで共通運用する Playwright E2E テスト方針です。

プロジェクト固有の実行手順や補足は各リポジトリの `frontend-sveltekit/PLAYWRIGHT_PROJECT.md` を参照すること。

## 1. 目的
- UI リファクタや機能追加での回帰を早期に検知する
- 仕様をテストとして明文化し、変更時の安全性を上げる
- フレークしにくい E2E テストを維持する

## 2. 必須フロー
1. 変更前に対象テストを実行してベースラインを取る
2. 必要な新規テスト（ガードテスト）を先に作る
3. 実装変更を行う
4. 変更後に同じテストを再実行する

## 3. テスト作成ルール
- 1 spec = 1責務を原則にする（認証、MFA、画面遷移など）
- 既存 spec が肥大化している場合は `*-guard.spec.js` を分離追加する
- セレクタは以下の優先順で使う
  - `getByRole(...)`
  - `getByLabel(...)`
  - `locator('data-testid=...')`
  - 最後に CSS セレクタ
- テキスト一致は曖昧一致より `exact` や正規表現を意図的に使う
- 1テストで複数責務を検証しない（失敗原因を分離する）

## 4. モック方針
- API は `page.route('**/api/**', ...)` でテストごとに明示モックする
- 認証テストは JWT 形式トークン（`exp` を含む）を使う
- 401 / 403 / 202(MFA必須) など状態遷移を明示的に分けて検証する
- 外部依存（Google OAuth、Web Speech、LLM）を直接叩かない

## 5. Docker 実行方針
- ローカル開発では原則コンテナ内で Playwright を実行する
- 事前に対象リポジトリの `frontend` コンテナを起動しておく
- 実行時は `IN_DOCKER=1` を付与し、コンテナ内ブラウザ設定を利用する
- ホスト環境で `libnspr4.so` など Chromium 依存ライブラリエラーが出ても、まずホスト側を直そうとせず `frontend` コンテナ内実行へ切り替える
- `docker-compose.local-ports.yml` があるプロジェクトでは、Playwright 実行時も必ず `dev.yml` と重ねて使う
- 以後の標準手順は「まずコンテナ内で実行」であり、ホストでの `npx playwright test` は例外対応として扱う
- 実行コマンドは repo ルートの `scripts/playwright.sh` に統一し、自由入力でのホスト実行を避ける
- エージェントは Playwright 着手前に、このファイルと各PJの `frontend-sveltekit/PLAYWRIGHT_PROJECT.md` を読む

## 6. 安定性ルール
- `waitForTimeout` の固定待ちは原則禁止
- 画面状態の到達は URL / role / visible 要素で待つ
- フレークしたらテストを直す（リトライ増加で隠さない）

## 7. PR / コミット前チェック
- 追加・変更した spec がローカルで再現可能に pass している
- 変更前/変更後の実行結果を記録している
- `test-results/` など生成物はコミットしない
- テスト名が仕様文として読めること

## 8. 命名規約
- ファイル: `feature-name.spec.js`
- 回帰防止: `feature-refactor-guard.spec.js`
- describe: ドメイン単位（`Authentication`, `MFA`, `Task Board` など）
- test: 振る舞いを英語で具体的に記述

## 9. 禁止事項
- 実APIを叩くE2Eを通常フローに混ぜる
- 不安定なUI実装詳細（CSS class 依存）だけに基づく検証
- 失敗テストの無条件 skip

## 10. 運用メモ
- 既存の失敗がある場合は、今回変更の影響範囲テストを分離して先に通す
- ただし「既存失敗の放置」は避け、可能な限り同じ作業で解消する
