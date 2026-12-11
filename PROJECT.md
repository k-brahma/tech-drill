# TechDrill (tech-drill) Guide

一問一答フラッシュカードで技術面接対策をするための個人用学習アプリ。
Markdown カード集（外部の Obsidian vault）を import し、ランダム出題 → ○△× 自己評価 → 履歴記録 → 問題ごとの AI 相談（ストリーミング）を提供する。

**このリポジトリのコード・ドキュメント・commit メッセージには、学習対象の具体的な技術名/企業名を書かないこと。**
カードの内容は DB と外部 vault にのみ存在させる（公開リポジトリのため）。

## CRITICAL ENVIRONMENT RULES - 必ず守れ！

### 1. 会話開始時の義務
**必ず最初に.envファイルを確認し、以下のフォーマットで明示的に宣言すること:**

**環境確認の手順:**
1. 「.envを確認します」と明示的に発言
2. **このリポジトリの `tech-drill-core/.env` を読み取る**
3. **重要**: .envファイルが見つからない場合:
   - 「.envが見つからない」と表示
   - **作業を中止し、ユーザーに報告**
   - 勝手に環境を推測しない
4. ENV値を確認して以下のように宣言（`dev/DEV` は開発、`prod/PROD` は本番として扱う）:

**本番環境の場合:**
```
.envを確認します
確認しました。値がPRODなので、ここは本番環境ですね
**ここは本番環境（ENV=PROD）だと理解しています。**
```

**開発環境の場合:**
```
.envを確認します
確認しました。値がDEV（またはdev）なので、ここは開発環境ですね
**ここは開発環境（ENV=DEV）だと理解しています。**
```

### 2. コマンド実行時の義務
**すべてのDockerコマンド実行前に環境を再確認し、以下のように明示すること:**
- 本番環境: 「本番環境なので docker compose を使用します」
- 開発環境: 「開発環境なので docker compose -f docker-compose.dev.yml を使用します」

**`docker-compose.local-ports.yml` が存在する場合は、常に `dev.yml` と重ねて使うこと。**
ポート競合の有無を自分で判断せず、local-ports がある限り必ず付与する。
- `docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml ...`

このマシンでは複数PJが同時に起動するため、local-ports なしだとポートが衝突する。
`npm run dev -- --host ... --port ...` で host 側に仮サーバを立てるのは禁止。

### 3. 環境の識別方法
1. **必ず.envファイルを確認**: `ENV` の値が `PROD/prod` か `DEV/dev` かを確認する
2. **本番環境 (ENV=PROD)**:
   - コマンド: `docker compose` (※-fフラグなし)
   - Email: AWS SES使用 (anymail backend)
   - Debug: False

3. **開発環境 (ENV=DEV)**:
   - コマンド: `docker compose -f docker-compose.dev.yml`
   - Email: コンソール出力 (console backend)
   - Debug: True

**この規則は必ず守ること。**

## Ports (local-ports stack)

このPJの local-ports 割当は **17xxx 帯**:

| Service | Host port |
|---|---|
| frontend | 17173 |
| backend | 17800 |
| postgres | 17432 |
| redis | 17379 |

- Swagger UI: http://localhost:17800/api/docs
- Frontend: http://localhost:17173

## CRITICAL DATA PROTECTION RULE

**NEVER USE THE -v FLAG WITH docker compose down**

The -v flag permanently deletes ALL volumes including:
- PostgreSQL database (all tables, users, data)
- Uploaded media files
- Redis data
- Node modules

This action is IRREVERSIBLE. There is no undo.

If you encounter database errors, investigate the actual cause first.
Do NOT assume volume deletion is the solution.

## Docker Prune Rule

**本番環境では `docker system prune` に `--volumes` オプションを付けないこと。**

```bash
# 正しい（ボリュームを保持）
docker system prune -af

# 禁止（未使用ボリュームも削除される）
docker system prune -af --volumes
```

## Git Safety Rule

**ユーザーの明示的な許可がない限り、`git checkout -- ...` を実行してはいけない。**

これは未コミット変更を破壊しうる操作として扱うこと。
「自分が増やした差分を戻すつもりだった」は理由にならない。

同様に、未コミット変更を消しうる git 操作は、対象が完全に自分の変更だけだと確信していても独断で実行しないこと。
差分整理や巻き戻しが必要な場合は、先に状況を報告し、ユーザーの明示的な許可を得ること。

**`git add` / `git commit` / `git push` は、ユーザーが明示的に依頼したときだけ実行すること。**

`go ahead` や `implement` のような実装着手の指示は、コード変更と検証の許可を意味するだけであり、commit/push の許可を含まない。

## Nginx Restart Rule (Production)

**本番環境で `backend` または `frontend` コンテナを再起動・リビルドした場合は、必ず `nginx` も再起動すること。**

Nginxは起動時にupstreamのホスト名をIPアドレスに解決してキャッシュする。
backend/frontendを再起動するとコンテナのIPが変わるが、nginxは古いIPを参照し続けて502エラーになる。

```bash
docker compose restart nginx
```

## Frontend Restart Rule

**ローカル開発環境（ENV=DEV）で `frontend-sveltekit/` を更新した場合のみ、`frontend` コンテナを再起動すること。**

これは任意ではない。frontend を更新したのに再起動していない状態で、作業完了扱いにしてはいけない。

必須手順:
1. `frontend-sveltekit/` 配下を変更する
2. `frontend` コンテナを再起動する
3. 再起動が完了したことを確認してから報告する

```bash
cd tech-drill-core
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml restart frontend
```

不要なケース:
- backend のみ変更したとき
- ドキュメントのみ変更したとき

## Playwright Execution Rule

Playwright を実行する前に、必ず `PLAYWRIGHT_POLICY.md` と `tech-drill-core/frontend-sveltekit/PLAYWRIGHT_PROJECT.md` を読むこと。

- Playwright の標準実行場所はホストではなく `frontend` コンテナ内とする
- ホストで `npx playwright test` を直接実行してはならない
- 実行は repo ルートの `scripts/playwright.sh` を使うこと
- `docker-compose.local-ports.yml` が存在する環境では、Playwright 実行時も必ず `-f docker-compose.local-ports.yml` を付けること

```bash
./scripts/playwright.sh tests/e2e/<spec>.spec.js
./scripts/playwright.sh tests/e2e/<spec>.spec.js -g "test name"
```

## Docker Commands
This project uses `docker compose` (not `docker-compose`):

### For PRODUCTION:
```bash
docker compose up -d
docker compose down

# IMPORTANT: After code changes, you MUST rebuild the container!
# NEVER use 'restart' - it does NOT apply code changes!
docker compose build frontend && docker compose up -d frontend
docker compose build backend && docker compose up -d backend

docker compose logs -f backend
```

### For DEVELOPMENT (local environment):
```bash
# Start all services with local non-default ports（このマシンでは常にこれ）
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml up -d

# Stop
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml down

# Restart specific service
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml restart frontend

# View logs
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml logs -f backend
```

## Project Structure
```
tech-drill/
├── CLAUDE.md                        # Claude Code instructions (points here)
├── AGENTS.md                        # OpenAI Codex instructions (points here)
├── PROJECT.md                       # This file - shared project guide
├── PLAYWRIGHT_POLICY.md             # Playwright E2E 共通方針
├── scripts/playwright.sh
├── tech-drill-core/
│   ├── .env / .env.example
│   ├── docker-compose{.yml,.dev.yml,.proxy.yml}  # .local-ports.yml は各マシンで作る（git 管理外）
│   ├── PRODUCTION_DEPLOYMENT.md     # 本番デプロイ・課金の本番反映
│   ├── nginx.{dev,prod}.conf
│   ├── backend/
│   │   ├── CODING_POLICY.md         # バックエンド規約
│   │   ├── PYTEST.md                # pytest 運用ガイド
│   │   ├── accounts/                # 認証（email+検証 / Google OAuth / MFA / JWT / 削除フロー）
│   │   ├── drill/                   # ドリル本体（下記 Domain Model）
│   │   ├── billing/                 # 課金（月額プラン + クレジット、Stripe。下記 Billing）
│   │   └── core/                    # settings / urls / celery / ai_prompts
│   └── frontend-sveltekit/
│       ├── CODING_POLICY.md
│       ├── PLAYWRIGHT_PROJECT.md
│       └── src/routes/{login,drill,history,settings,...}
```

## Domain Model (drill app)

- `Tag` — 出題カテゴリ。owner スコープ。import 時にカード集の親ディレクトリ名から作成
- `Question` — 1問1カード。owner スコープ、`(owner, number)` 一意。新規カードは vault から import。**アプリ内編集も可能**（PUT）で、編集すると `locally_edited_at` が付き再 import で上書きされない（`--overwrite-edited` で vault 優先に戻せる）
- `QuestionLink` — 参照URL（1問に複数、注釈つき）
- `DrillSession` — 出題セッション（endless / set、tag絞り込み、weak_only）
- `ScoreRecord` — ○△×（correct/partial/wrong）の**追記型**履歴。上書きしない
- `QuestionEncounter` — カードが**出題された**記録（追記型）。`ScoreRecord` は ○△× を押した時しか増えないため、「見ただけ」のカードも追えるようにするもの
- `AnswerReview` — AI 採点の記録（学習者の記述回答・verdict・score 0-100・講評）。verdict は AI の**推奨**で、成績の正は学習者が選ぶ ○△×
- `ChatThread` / `ChatMessage` — 問題ごとの AI 相談スレッド（1ユーザー×1問題で1本）

### ID と URL の使い分け

- `Question.id` は **UUID**（内部識別子。API のパスパラメータはこちら）
- `Question.number` は **整数の通し番号**（vault の frontmatter 由来。人が見る URL はこちら）
- ユーザー向け URL は番号ベース: 出題 `/drill/{number}`、解説 `/questions/{number}`、編集 `/questions/{number}/edit`
- 番号からの取得は `GET /api/drill/questions/by-number/{number}/`。**出題画面から呼ぶときだけ** `?mark_seen=true` を付けて `QuestionEncounter` を残す（解説を読むだけなら付けない）

### 画面構成

- `/drill` — セッション設定のみ（カテゴリ・モード・苦手のみ）
- `/drill/{number}` — 1問を出題する画面。`?session={uuid}` でセッション継続、無ければ単発練習。「前へ／次へ」は `GET questions/adjacent/`（セッション中は `sessions/{id}/adjacent/`）で番号順に移動
- `/questions` — 全問題リスト（タグ・○△× 集計・苦手度、タグ絞り込み／タイトル検索／並び替え。状態は URL クエリに反映）
- `/questions/{number}` — 解説の読み物ページ + AI 採点履歴 + AI 相談ログ
- `/history` — 最近の出題（`GET /encounters/`、未評価も含む）と 最近の自己評価（`GET /answers/`、○△× を押した記録のみ）
- `/library` — 問題ライブラリの AI 司書（既存カードの検索 / 新規カードの生成）

### カードの出どころ（source）

- `source='vault'` — markdown カード集からの import。番号は frontmatter 由来で、`Question.APP_NUMBER_START` 未満（〜999）に限る。それ以上の番号のカードは import がエラーとしてスキップする
- `source='app'` — アプリ内で作成（AI 生成の採用を含む）。番号は `Question.APP_NUMBER_START`（1000）以降を採番するため、**vault 側の採番と衝突しない**。import は `source='app'` の行を番号に関係なく上書きせず、消すこともない

### AI 機能の一覧

| 機能 | エンドポイント | 備考 |
|---|---|---|
| 相談チャット | `POST questions/{id}/chat/` | SSE ストリーミング。読むだけ（副作用なし） |
| 回答の採点 | `POST questions/{id}/grade/` | tool use で構造化。`AnswerReview` に保存 |
| ライブラリ司書 | `POST library/ask/` | intent=search（既存を探す）/ generate（下書きを作る）を AI が判断 |
| 会話からカード生成 | `POST questions/{id}/draft-from-chat/` | 相談の会話を文脈に下書きを作る。**「送信」とは別ボタン**から呼ぶ |
| 下書きの採用 | `POST questions/` | 生成された下書きを新規カードとして保存（`source='app'`） |

**AI が生成した参照 URL は信用しない**: `check_link_reachable()` で到達確認し、
下書きの各 link に `reachable` を付けて返す。UI は false を警告表示し、保存対象から外せるようにする。
URL はモデルの出力（利用者が誘導できる値）なので、到達確認でサーバーから接続するのは公開アドレスだけに限る:
http/https のみ、名前解決の結果がすべてグローバルユニキャストのときだけその IP へ直接接続し、
リダイレクトは各ホップで同じ検証をして最大 3 回まで追う。拒否した URL は `reachable=false` になる。

AI の回答・解説に含まれる ```` ```mermaid ```` ブロックは `MarkdownContent` が図に描画する（`src/lib/utils/mermaid.js`）。
mermaid は図があるときだけ動的 import し、`securityLevel: 'strict'` で使う。ストリーミング中（`deferDiagrams`）は描画せず、
描画に失敗したら元のコードブロックを残す。

出題画面（`/drill/{number}`）の AI 応答（採点・相談の履歴読込とストリーミング・会話からの下書き）は、
返ってきた時点で別の問題へ移っていれば捨てる（`loadSequence` で照合し、相談のストリームは問題を離れると中断する）。

「苦手度」は `drill/services.py` に隔離した暫定式:
**`weakness_rate = (○×0.0 + △×0.5 + ××1.0) ÷ 練習回数`**（0.0〜1.0 に正規化、未回答は None）。
`WEAK_THRESHOLD`（0.25）を超えたカードが「苦手」で、苦手のみ出題は苦手度を重みにした抽選。
**将来 pieria-anki のレガシー忘却曲線（F_Boukyaku）解読後にこのモジュールだけ差し替える**設計なので、呼び出し側に式を漏らさないこと。

## Card Import

カード集は repo 外（ホスト側ディレクトリ）にあり、`.env` の `DRILL_IMPORT_HOST_DIR` で
compose がコンテナの `/import/cards` に read-only マウントする。

```bash
# dry-run（解析のみ）
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend \
  python manage.py import_cards --owner <email> --dry-run

# 取り込み（number キーの upsert。再実行可能）
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend \
  python manage.py import_cards --owner <email>
```

カード形式（1問1ファイル）: frontmatter（`number` 必須。999 以下）+ `# Q.` / `## ヒント` / `## A.` / `## 解説`（`## 補足解説*` は連結）/ `## 参照`（`- URL （注釈）`）。ファイル名に「インデックス」を含むものは無視。

## Billing（月額プラン + クレジット）

AI 機能はクレジット制。月額プランで毎月クレジットが付与され、足りなければクレジットパックを追加購入する
（プラン未加入でもパックは買える）。Stripe の本番設定・env・デプロイ手順は `tech-drill-core/PRODUCTION_DEPLOYMENT.md`。

- **バケット**: 月次付与分（monthly）と購入分（purchased）。初期付与・管理者付与・パック購入は購入分に入る
- **既定の方針**（すべて env で変更可）: 月次付与分は請求期間ごとに付与し直して繰り越さない（`BILLING_MONTHLY_CREDITS_ROLLOVER`）。
  購入分は失効しない。消費は月次付与分から先。支払い失敗（past_due）後も `BILLING_PAST_DUE_GRACE_DAYS` 日は月次付与分を使える
- **消費**: AI を呼ぶ 4 endpoint（相談チャット・採点・ライブラリ司書・会話からカード生成）は呼び出し前に
  `billing.services.require_credits` で残高を確認し、足りなければ 402（`code: insufficient_credits`）。
  応答後に `charge_anthropic_usage` が usage のトークン数から消費を記帳する
  （1,000 token 単位で切り上げ × `BILLING_AI_INPUT/OUTPUT_CREDITS_PER_1K`、最低 1。応答 ID で冪等）
- **台帳**: `CreditLedgerEntry` は追記専用（更新・削除は例外）。`(kind, source_type, source_id)` 一意で二重記帳しない
- **webhook**: `POST /api/billing/stripe/webhook`（NinjaAPI の外。CSRF・origin_guard の対象外で、Stripe 署名で検証）。
  event id で冪等化し、イベント行と更新対象行を `select_for_update` でロックして 1 トランザクションで反映する
- **金額・付与量・Price ID** は settings / env（`BILLING_PLANS` / `BILLING_CREDIT_PACKS`）が唯一の出どころ。コードに金額を書かない
- **フロント**: `/billing`（プラン・残高・利用履歴・購入）、`/billing/success`・`/billing/cancel`、
  402 で開く購入ダイアログ（`api.js` / `apiFetch` が開く）、公開ページ `/terms`・`/privacy`・`/tokutei`（本文は `src/lib/content/*.md`。価格を変えたら env と一緒に更新する）
- **初期残高**: 既存ユーザーは最初の残高参照時に `BILLING_INITIAL_CREDITS` を 1 回だけ受け取る。追加付与は
  `python manage.py grant_credits <email> <amount> --reference <key>`

## API Documentation
Once Django is running, access the Swagger UI at:
- http://localhost:17800/api/docs （local-ports 起動時）

## Key Features
1. **Authentication**: Email/password with email verification + Google OAuth + MFA (TOTP)
2. **Drill**: ランダム出題（endless / set / 苦手のみ / タグ絞り込み）→ ヒント → 答え → ○△× 記録
3. **History**: 回答履歴・サマリ・苦手カード数
4. **AI Tutor**: 問題ごとの相談チャット（Anthropic API、SSE ストリーミング）
5. **Billing**: 月額プラン + AI クレジット（Stripe Checkout / Customer Portal / webhook）
6. **Account deletion**: 登録メールアドレスの再入力 → 確認メールのリンク → 最終確認で**即時に物理削除**（猶予期間・取り消しは無い）。
   更新が続くサブスクリプションがある間は 400 で断る。処理と移行用 cron は `tech-drill-core/PRODUCTION_DEPLOYMENT.md` の「アカウント削除」

## Development Commands
```bash
# Run Django migrations
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python manage.py migrate

# Django shell
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python manage.py shell
```

## Environment Variables
`tech-drill-core/.env` に置く（`.env.example` 参照）。最低限:
```
ENV=DEV
CLAUDE_API_KEY=...            # または ANTHROPIC_API_KEY（後者優先）
FIELD_ENCRYPTION_KEY=...      # Fernet key（MFA secret 暗号化）
DRILL_IMPORT_HOST_DIR=...     # カード集のホスト側パス
```

## Frontend Coding Rules
- frontend を変更する前に `tech-drill-core/frontend-sveltekit/CODING_POLICY.md` を確認すること。
- API 呼び出し、認証 Cookie、CSRF、OAuth の実装詳細を route / component に散らさず、`CODING_POLICY.md` の責務分離ルールに従うこと。

## Backend Coding Rules
- backend を変更する前に `tech-drill-core/backend/CODING_POLICY.md` を確認すること。
- import は module level に置くことを原則とし、関数内 import は明確な技術的理由がある場合に限る。
- backend を変更したら、少なくとも `ruff check .` と `python manage.py check` を通すこと。
- backend の機能追加や分岐変更を行った場合は、関連する pytest も実行すること。

### Pytest Reference Order
pytest / backend テストを触る場合は、作業前に以下を確認すること:
1. `PROJECT.md` の Testing
2. `tech-drill-core/backend/CODING_POLICY.md`
3. `tech-drill-core/backend/PYTEST.md`
4. `tech-drill-core/backend/pytest.ini`
5. 対象アプリ配下の既存テストファイル

`PROJECT.md` のコマンド例だけで pytest の運用を判断しないこと。

### Playwright Reference Order
Playwright / E2E を触る場合は、作業前に以下をこの順で確認すること:
1. ルートの `PLAYWRIGHT_POLICY.md`
2. `tech-drill-core/frontend-sveltekit/PLAYWRIGHT_PROJECT.md`
3. `tech-drill-core/frontend-sveltekit/tests/TESTING_GUIDE.md` （存在する場合）

### Frontend Playwright Rule
フロントエンドの大きな更新を行う場合は、関連箇所の Playwright テストを変更前に確認すること。

必須手順:
1. 変更対象に対応する Playwright テストが既にあるか確認する
2. ない場合は、変更前にその変更をカバーする Playwright テストを追加する
3. 変更前の状態で、関連する Playwright テストを実行して現状確認する
4. その後にフロントエンドの変更を行う
5. 変更後に同じ Playwright テストを再実行して回帰がないことを確認する

### Test File Placement
テストファイルは対応するソースファイルのパス構造に合わせて配置する:
- `drill/tests/test_api.py` — 既存ファイルにテストを追加
- `drill/tests/test_api/test_quiz.py` — ファイルが大きくなったらサブディレクトリに分割

トップレベルに独立したアドホックなテストファイルを作らないこと。

### Backend Unit Tests

**Quick Test Status:**（テスト関数の数。parametrize の展開後は全体で 643 件）
- Accounts: 305（zen-mentor から移植。課金・他アプリ依存のテストは除去済み）
- Drill: 233（`drill/tests/`: import_cards / services / api / ai_service / data_transfer）
- Billing: 72、Core: 14
- 全体の coverage gate は 85%（`pytest.ini`）

**Quick Test Commands:**
```bash
# Run all backend tests
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest

# Run specific module tests
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest drill/tests/ -v
docker compose -f docker-compose.dev.yml -f docker-compose.local-ports.yml exec backend python -m pytest accounts/tests/ -v
```
