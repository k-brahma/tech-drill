# TechDrill

一問一答のフラッシュカードで、技術面接の準備をするための学習アプリです。
<https://tech.konesite.com/> で動かしています。

Markdown で書いたカード集を取り込み、ランダムに出題します。学習者は、ヒントと答えを見て、○△×で自己評価を付けます。出題と自己評価の履歴から、苦手なカードを重点的に出すこともできます。

カードの中身（問題文と解説）は、このリポジトリには含めていません。カードは、利用者ごとのデータベースと、リポジトリの外にあるカード集にだけ置いています。

## AI の機能

AI には Anthropic の API を使っています。

| 機能 | 中身 |
|---|---|
| 相談チャット | 問題ごとに AI と相談できます。答えはストリーミング（SSE）で返します |
| 回答の採点 | 学習者が書いた回答を AI が採点します。tool use で `record_grade` を呼ばせ、判定・点数・講評を決まった形で受け取ります。受け取った値は、コードでもう一度検証します |
| ライブラリ司書 | 既存のカードを探すか、新しいカードの下書きを作るかを、AI が依頼の内容から判断します。AI が存在しないカード番号を返した場合は、その番号を捨てます |
| 会話からカード生成 | 相談の会話をもとに、新しいカードの下書きを作ります。会話の送信とは別の操作です |

AI の出力は、そのまま採用しません。

- 採点の判定は、AI からの推奨として扱います。成績として残すのは、学習者が自分で選んだ○△×です。
- AI が作ったカードは下書きです。学習者が確認してから、カードとして保存します。
- AI が作った参照 URL は、実際に到達できるかを確かめ、その結果を下書きに表示します。確かめるためにサーバーから接続する先は、公開アドレスだけです（ループバック、プライベート、リンクローカルなどのアドレスへは接続しません）。

## 課金

AI の機能はクレジット制です。月額プランで毎月クレジットを付与し、足りない分はクレジットパックで追加購入できます。決済には Stripe（Checkout、Customer Portal、Webhook）を使っています。

- AI を呼ぶ前に残高を確かめ、応答のあとに、実際のトークン数から消費を記帳します。
- クレジットの台帳は追記だけです。同じ応答を二重に記帳しないようにしています。
- Webhook は Stripe の署名を検証し、同じイベントを一度だけ処理します。

## 構成

- バックエンド: Django 5 + Django Ninja、PostgreSQL、Redis（Celery は開発用の compose にだけ残っています。本番の定期処理は cron です）
- フロントエンド: SvelteKit（Svelte 5）
- 認証: メールアドレスとパスワード（メール確認つき）、Google OAuth、MFA（TOTP）、JWT
- 実行環境: Docker Compose

```
tech-drill-core/
├── backend/             Django + Django Ninja（accounts / drill / billing / core）
├── frontend-sveltekit/  SvelteKit（Svelte 5）
└── docker-compose*.yml  開発用 / 本番用
```

## 開発の進め方

実装とテストコードの多くは、AI のコーディングエージェント（Claude Code、Codex）が書いています。エージェントに守らせるルールは、文書にしてこのリポジトリに置いています。

- `PROJECT.md`: 開発環境と本番環境の見分け方、Docker の操作、データを消さないための決まり、ドメインモデル
- `tech-drill-core/backend/CODING_POLICY.md`、`tech-drill-core/frontend-sveltekit/CODING_POLICY.md`: コーディング規約
- `PLAYWRIGHT_POLICY.md`、`tech-drill-core/backend/PYTEST.md`: テストの方針

テストは、バックエンドの pytest が643件（テスト関数は624個）、Playwright の E2E が25ファイルあります。

## 動かし方（開発環境）

```bash
cd tech-drill-core
cp .env.example .env     # ANTHROPIC_API_KEY などを設定する
docker compose -f docker-compose.dev.yml up -d --build
docker compose -f docker-compose.dev.yml exec backend python manage.py migrate
docker compose -f docker-compose.dev.yml exec backend python manage.py createsuperuser
```

カード集の取り込み方は、`PROJECT.md` の「Card Import」にあります。本番への配備は、`tech-drill-core/PRODUCTION_DEPLOYMENT.md` にあります。
