# TechDrill 本番デプロイガイド

## 前提条件
1. ドメインが設定済みであること（以下 `<本番ドメイン>`）
2. メール送信用に AWS SES が利用可能であること
3. SSL 証明書は別途用意すること

## 環境設定
`.env` には次の内容を設定済みとして扱う。

- **ドメイン**: `<本番ドメイン>`
- **データベース**: PostgreSQL。DB名・ユーザー名・パスワードは本番の秘密情報管理先で確認し、実際の値を文書やGitに記載しない。
- **メール**: Django-anymail + AWS SES

## デプロイ前に更新が必要な項目
1. `.env` の SES 関連設定（`EMAIL_SERVICE_PROVIDER=amazon_ses`、`AWS_SES_REGION`、必要なら `AWS_SES_ACCESS_KEY_ID` / `AWS_SES_SECRET_ACCESS_KEY`）を本番値に更新する
2. `GOOGLE_CLIENT_ID` と `GOOGLE_CLIENT_SECRET` を本番値に更新する
3. `FIELD_ENCRYPTION_KEY` を本番用 Fernet キーに設定する
4. SSL 設定は別途反映する

## デプロイ手順
本番は共有 nginx-proxy の背後で動かすため、compose には必ず `-f docker-compose.yml -f docker-compose.proxy.yml` を付ける
（proxy override の backend は起動時に `migrate --noinput` と `collectstatic` を実行する）。

1. サービスをビルドして起動する
   ```bash
   cd <本番サーバーの tech-drill-core>
   docker compose -f docker-compose.yml -f docker-compose.proxy.yml up -d --build backend frontend
   ```
2. サービス状態を確認する
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.proxy.yml ps
   ```
3. ログを確認する
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.proxy.yml logs -f backend
   ```
4. スーパーユーザーを作成する
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.proxy.yml exec backend python manage.py createsuperuser
   ```

## サービス構成
- **PostgreSQL**: DB、ポート `5432`
- **Redis**: キャッシュ、ポート `6379`
- **Backend**: Django + Gunicorn、ポート `8000`
- **Frontend**: SvelteKit、ポート `3000`
- **Nginx**: リバースプロキシ、ポート `80/443`（`docker-compose.yml` 単体で動かすときだけ。proxy override では無効にし、共有 nginx-proxy が 80/443 を持つ）

## アカウント削除
アカウント削除に猶予期間は無い。設定画面で登録メールアドレスを入力 → 確認メールのリンク（15 分有効）を開く →
最終確認画面で「アカウントを削除」を押すと、その場で物理削除する（`POST /api/auth/me/delete-confirm`）。
更新が続くサブスクリプション（`cancel_at_period_end=False`）がある間は、確認メールの送信時と最終確認時の
両方で 400 を返して削除させない（削除後に Stripe の請求が続かないようにするため）。

削除処理は `accounts.account_deletion._purge_locked_user` に一本化してある:
監査ログ `purge_started` → DB 削除（関連行は CASCADE、課金の台帳・購入記録は `user` を NULL にして残る）→
`purge_succeeded` → DB commit 後に avatar のストレージファイルを削除。
失敗時は `AccountDeletionAuditLog` に `purge_failed`（DB は巻き戻る）または `file_delete_failed` を記録する。

### 旧方式の予約を消す cron（移行用）
猶予期間方式だった頃に予約された（`deletion_scheduled_for` が入った）アカウントは、ホストの cron から
次の management command が 1 時間に 1 回物理削除する。新しい予約はもう作られないので、通常は 0 件で終わる。

```cron
7 * * * * docker exec tech-drill-backend python manage.py delete_due_accounts >> /var/log/tech-drill-delete-due.log 2>&1
```

`tech-drill-backend` は `docker-compose.proxy.yml` の固定コンテナ名。`docker compose exec` を使う場合は
本番と同じ `-f docker-compose.yml -f docker-compose.proxy.yml` を必ず付けること。

本番で次が 0 を返すことを確かめたら、この cron と `delete_due_accounts` / `accounts.purge_due_accounts`、
`CustomUser.deletion_requested_at` / `deletion_scheduled_for`（migration が要る）はまとめて削除してよい。

```bash
docker exec tech-drill-backend python manage.py shell -c \
  "from accounts.models import CustomUser; print(CustomUser.objects.filter(deletion_scheduled_for__isnull=False).count())"
```

`accounts.purge_due_accounts` という Celery タスクも同じ処理を呼ぶが、本番では使っていない
（開発用の `docker-compose.dev.yml` にだけ celery が残っている）。

## ヘルスチェック
- Backend: コンテナ内の `http://localhost:8000/health/`（compose の healthcheck が使う。`/api/` の下ではない）
- Nginx（自前 nginx を使う構成のみ）: `http://<本番ドメイン>/health`

## 環境変数メモ
機微情報はすべて `.env` に置く。
- Django `SECRET_KEY`
- `FIELD_ENCRYPTION_KEY`
- DB 認証情報
- AWS 認証情報
- AWS SES 設定
- Google OAuth 認証情報

## 課金（Stripe: 月額プラン + クレジット）の本番反映

設計の要約は `PROJECT.md` の「Billing」を参照。ここには本番で必要な作業だけを書く。
値はすべてプレースホルダ。実際の鍵・Price ID・金額は Stripe ダッシュボードと本番 `.env` にだけ置き、repo には書かない。

### 1. Stripe ダッシュボードの設定（最初はテストモードで一通り確認してから本番モードで同じ設定を作る）

1. **商品と価格**
   - 月額プラン: 商品を 1 つ作り、**継続（毎月）**・JPY の価格を作る。価格は税込で扱う（Stripe Tax を使う場合は「税込」を選ぶ）
   - クレジットパック: パックごとに商品を作り、**一括**・JPY の価格を作る（SMALL / MEDIUM / LARGE のうち使うものだけ）
   - 作った価格の ID（`price_...`）を下の env に入れる。env の金額は Stripe の価格と同額にする（画面表示用）
2. **Customer Portal**（設定 → Billing → カスタマーポータル）
   - サブスクリプションのキャンセル: 有効。**請求期間の終了時にキャンセル**を選ぶ（即時キャンセルにしない。利用規約・特商法表示と一致させるため）
   - 支払い方法の更新・請求書履歴: 有効
   - プランの切り替え: プランが 1 つなら無効でよい。複数にする場合は切り替え先の価格を登録し、env の `BILLING_PLANS` にも追加する
   - ビジネス情報に利用規約 `https://<本番ドメイン>/terms` とプライバシーポリシー `https://<本番ドメイン>/privacy` を登録する
   - 既定以外の設定を使う場合だけ、その設定 ID（`bpc_...`）を `STRIPE_PORTAL_CONFIGURATION_ID` に入れる
3. **サブスクリプションと請求の設定**（設定 → Billing → サブスクリプションおよびメール）
   - 支払い失敗時の再試行（Smart Retries）を有効にし、**すべての再試行が失敗したらサブスクリプションをキャンセル**にする
     （`customer.subscription.deleted` が届き、月次付与分が失効する）。再試行期間と `BILLING_PAST_DUE_GRACE_DAYS` の整合を取る
4. **Webhook エンドポイント**（開発者 → Webhook → エンドポイントを追加）
   - URL: `https://<本番ドメイン>/api/billing/stripe/webhook`
   - 送信するイベント:
     - `checkout.session.completed`
     - `checkout.session.async_payment_succeeded`
     - `invoice.paid`
     - `invoice.payment_failed`
     - `customer.subscription.created`
     - `customer.subscription.updated`
     - `customer.subscription.deleted`
   - 署名シークレット（`whsec_...`）を `STRIPE_WEBHOOK_SECRET` に入れる
   - API バージョンは新旧どちらの形（`invoice.parent.subscription_details` / `invoice.subscription`、
     `subscription.items[].current_period_end` / `subscription.current_period_end`）でも処理できる
5. **公開ビジネス情報**（設定 → ビジネス → 公開情報）に特商法の表示内容と同じ事業者情報を入れる

### 2. 本番 `.env` に追加する値

```
STRIPE_SECRET_KEY=<本番のシークレットキー>
STRIPE_WEBHOOK_SECRET=<webhook の署名シークレット>
# STRIPE_PORTAL_CONFIGURATION_ID=<必要な場合のみ>

# 金額・クレジット数は特商法表示・利用規約（frontend-sveltekit/src/lib/content/*.md）と同じ値にする
BILLING_PLAN_STANDARD_NAME=Standard
STRIPE_PRICE_ID_PLAN_STANDARD=<月額プランの price_...>
BILLING_PLAN_STANDARD_AMOUNT=980
BILLING_PLAN_STANDARD_MONTHLY_CREDITS=800

BILLING_PACK_SMALL_NAME=S
STRIPE_PRICE_ID_PACK_SMALL=<price_...>
BILLING_PACK_SMALL_AMOUNT=500
BILLING_PACK_SMALL_CREDITS=400

BILLING_PACK_LARGE_NAME=L
STRIPE_PRICE_ID_PACK_LARGE=<price_...>
BILLING_PACK_LARGE_AMOUNT=2000
BILLING_PACK_LARGE_CREDITS=1800
# MEDIUM は販売しない（price ID を空にしておけば画面に出ない）

BILLING_INITIAL_CREDITS=100
BILLING_AI_INPUT_CREDITS_PER_1K=<入力 1,000 token あたり>
BILLING_AI_OUTPUT_CREDITS_PER_1K=<出力 1,000 token あたり>
BILLING_MONTHLY_CREDITS_ROLLOVER=False
BILLING_PAST_DUE_GRACE_DAYS=<猶予日数>
```

`FRONTEND_URL` が本番 URL になっていること（Checkout の success / cancel と Portal の戻り先はここから作る）。

### 3. デプロイ（本番は必ず proxy override を重ねる）

`docker-compose.proxy.yml` の backend は起動時に `migrate --noinput` を実行するため、`billing` の migration は
backend の再作成で自動的に適用される（新しい依存 `stripe` を入れるため build が必要）。

```bash
cd <本番サーバーの tech-drill-core>
git pull --ff-only
docker compose -f docker-compose.yml -f docker-compose.proxy.yml build backend frontend
docker compose -f docker-compose.yml -f docker-compose.proxy.yml up -d backend frontend
# migration の確認（billing 0001_initial が [X] になっていること）
docker compose -f docker-compose.yml -f docker-compose.proxy.yml exec backend python manage.py showmigrations billing
docker compose -f docker-compose.yml -f docker-compose.proxy.yml logs --tail=100 backend
```

backend / frontend を作り直したら、共有の nginx-proxy コンテナも再起動する（upstream の IP キャッシュ対策。
コンテナ名はサーバーの構成に合わせる）。

### 4. 反映後の確認

1. 既存ユーザーは最初に残高を参照したときに `BILLING_INITIAL_CREDITS` が 1 回だけ入る。
   運営者のアカウントなど多めに入れたい場合は、冪等キー付きで付与する:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.proxy.yml exec backend \
     python manage.py grant_credits <メールアドレス> <クレジット数> --reason "<理由>" --reference <一意なキー>
   ```
2. Stripe ダッシュボードの Webhook 画面で「テストイベントを送信」し、200 が返ることを確認する
   （未対応イベントは `ignored` で 200、署名不一致は 400、`STRIPE_WEBHOOK_SECRET` 未設定は 503）
3. テストモードのカードで「プランに加入 → 付与 → Portal で期間末解約 → パック購入」を一通り行い、
   「プラン・クレジット」画面の残高と履歴を確認する
4. 失敗した webhook は管理画面の `Stripe webhook events`（status=failed, last_error）で確認できる。
   Stripe 側の再送で自動的に再処理される
