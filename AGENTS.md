# Codex Instructions

**まず `PROJECT.md` を読み込み、その内容に従うこと。**

## Frontend Restart Rule
- `tech-drill-core/frontend-sveltekit/` を変更したら、報告前に `cd tech-drill-core && ./scripts/restart-frontend.sh` を実行すること。
- `docker-compose.local-ports.yml` がある環境では、それを含まない再起動は不可。

## Playwright Rule
- Playwright を触る前に、必ず `PLAYWRIGHT_POLICY.md` と `tech-drill-core/frontend-sveltekit/PLAYWRIGHT_PROJECT.md` を読むこと。
- Playwright の標準実行場所はホストではなく `frontend` コンテナ内とする。
- ホストで `npx playwright test` を直接実行してはならない。実行は必ず repo ルートの `scripts/playwright.sh` を使うこと。

## Product Policy
- このプロジェクトは現時点で単独利用のため、**後方互換性は不要**。
- 設計改善時は互換レイヤーを残さず、不要コードを削除してシンプルに保つこと。
