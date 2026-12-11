# Local Agent Entry Point

`tech-drill-core/` から作業を始める場合は、最初に `../PROJECT.md` を読むこと。

見落としやすい必須ルール:

- `frontend-sveltekit/` 配下を変更したら、報告前に `./scripts/restart-frontend.sh` を実行して `frontend` コンテナ再起動完了まで確認すること。
- `docker-compose.local-ports.yml` が存在する環境では、再起動時に必ずそれも compose に含めること。`./scripts/restart-frontend.sh` を使えばよい。
- Playwright を触る前に `../PLAYWRIGHT_POLICY.md` と `frontend-sveltekit/PLAYWRIGHT_PROJECT.md` を読むこと。
- Playwright の実行はホスト直打ちではなく、repo ルートの `../scripts/playwright.sh` を使うこと。

このファイルは入口用の短い補助。正本は `../PROJECT.md`。
