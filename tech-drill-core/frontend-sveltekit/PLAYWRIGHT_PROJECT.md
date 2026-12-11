# Playwright ガイド

## 最初に読むもの
1. `/mnt/d/projects/my_projects/tech-drill/PLAYWRIGHT_POLICY.md`
2. このファイル
3. `tests/TESTING_GUIDE.md`

## 基本実行方針
- Playwright は原則として `frontend` コンテナ内で実行する
- Docker 内で実行するときは `IN_DOCKER=1` を設定する
- ローカルのポート競合がある場合は `docker-compose.local-ports.yml` を優先する
- ホスト側で `npx playwright test` を実行して `libnspr4.so` など Chromium 依存エラーが出た場合でも、原因調査より先に `frontend` コンテナ内実行へ切り替える
- このリポジトリでは Playwright の標準実行場所をホストではなく `frontend` コンテナとする
- 実行入口は repo ルートの `scripts/playwright.sh` に統一する
- 以後、ホストでの `npx playwright test` 直打ちは禁止とする

## 標準コマンド
最初の選択肢は常にこれ:

```bash
cd /mnt/d/projects/my_projects/svelte5-django-ninja/tech-drill
./scripts/playwright.sh tests/e2e/<spec>.spec.js
```

## 推奨コマンド

### DEV 既定ポート
```bash
cd /mnt/d/projects/my_projects/tech-drill/tech-drill-core
docker compose -f docker-compose.dev.yml up -d frontend
docker compose -f docker-compose.dev.yml exec frontend sh -lc 'IN_DOCKER=1 npm run test:e2e -- tests/e2e/<spec>.spec.js'
```

### ローカル非既定ポート
```bash
cd /mnt/d/projects/my_projects/tech-drill/tech-drill-core
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml up -d frontend
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec frontend sh -lc 'IN_DOCKER=1 npm run test:e2e -- tests/e2e/<spec>.spec.js'
```

### 単体テストを 1 本だけ流すとき
```bash
cd /mnt/d/projects/my_projects/tech-drill/tech-drill-core
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec frontend sh -lc 'IN_DOCKER=1 npx playwright test tests/e2e/<spec>.spec.js -g "<test name>"'
```

## トラブルシュート
- `error while loading shared libraries: libnspr4.so` など、ホスト側 Chromium の依存不足エラーはホスト実行をやめてコンテナ内で再実行する
- コンテナ内で失敗した場合は、そこで初めてテスト本体やモック不足を疑う
- まず `scripts/playwright.sh` を使っていないなら、原因調査より先にその実行経路へ戻す

## テスト作成ルール
- 集中した回帰防止テストは `*-refactor-guard.spec.js` として追加する
- API は `page.route('**/api/**', ...)` で明示的にモックする
- endpoint のモックを作る前に service 実装を確認する
- 対象ページだけでなく、layout や共有コンポーネントが発火する補助リクエストも必要に応じてモックする
- 優先順位は `getByRole(...)`、次に `getByLabel(...)`、最後に安定セレクタ

## Docker メモ
- `frontend-sveltekit/Dockerfile.dev` には Playwright に必要なブラウザ依存を含めること
- `playwright.config.js` は、Docker 内で system Chromium が使える場合はそれを使う設定にすること
