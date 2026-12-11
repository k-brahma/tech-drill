# Frontend 実装ルール

## 目的
このファイルは `frontend-sveltekit/` 配下の実装ルールを定めるためのもの。

この方針は次の姉妹プロジェクトにもそのまま流用できる前提とする。
- `i-tarot`
- `langtrail`
- `latin-narrator`
- `tts-recorder`
- `tech-drill`
- `medical-receipt-ai`

## API 呼び出しルール

### 1. page / component から相対 `/api/...` を直接叩かない
route ファイルや UI コンポーネントで次のような実装を増やさない。

```ts
fetch('/api/...')
axios.get('/api/...')
```

理由:
- API base URL の管理が散らばる
- Capacitor / mobile 対応が難しくなる
- Vite proxy 前提が UI 層に漏れる

API 呼び出しは共通 API 層を経由させる。

想定配置:
- `src/lib/api.js`
- 将来的な `src/lib/api/*`

### 2. 場当たり的な API client を増やさない
明確な設計上の理由がない限り、ファイルごとに別の Axios instance を作らない。

共通 API client を拡張して使う。

### 3. API base URL は 1 箇所で決める
API の接続先は 1 箇所で解決する。

例:
- `getApiBaseUrl()`
- 共通 API client の設定

page / component 側が次を意識しないようにする。
- Vite proxy 経由か
- same-origin か
- 外部ドメインか
- Capacitor アプリ向けか

## 認証ルール

### 4. page / component から認証 Cookie を直接読んだり書いたりしない
route ファイルや UI コンポーネントで次のような実装を増やさない。

```ts
Cookies.get(...)
Cookies.set(...)
Cookies.remove(...)
```

理由:
- 認証保存方式が散らばる
- Web と App の切り替えが難しくなる
- login / logout / refresh の整合性が崩れやすい

token へのアクセスは共通の auth / storage 層を通す。

### 5. 認証フローの本体は lib 側に置く
page は login / logout アクションを起動してよいが、次は route に持たせない。

- token 保存
- token refresh
- auth state 復元
- logout 時の token clear

想定配置:
- `src/lib/auth.js`
- 将来的な `src/lib/api/auth-storage.ts`
- 将来的な `src/lib/api/token-refresh.ts`

## CSRF ルール

### 6. CSRF の扱いを route ごとに増やさない
次のような処理を page ごとに増やさない。

```ts
const csrfToken = Cookies.get('csrftoken');
await fetch('/api/...', {
  headers: { 'X-CSRFToken': csrfToken || '' }
});
```

理由:
- Web 前提の実装が UI に漏れる
- App 対応が難しくなる
- ページごとに挙動がずれる

CSRF の取得と header 付与は共通層で扱う。

## OAuth ルール

### 7. OAuth の詳細実装を page に広げない
page に新しい popup / `window.open` / `postMessage` 実装を追加しない。

OAuth の開始と callback 処理は共通モジュールに閉じ込める。

これにより:
- Web はブラウザ向け方式
- App は Capacitor Browser / deep link 方式

を切り替えやすくする。

## page / component の責務

### 8. page / component は orchestration に留める
route ファイルやコンポーネントが持ってよい責務:
- 入力の収集
- 共通 action / service の呼び出し
- 成功 / 失敗状態の表示

持たせない責務:
- token 保存
- refresh 戦略
- API base URL の組み立て
- CSRF 方針
- OAuth 通信詳細

## `fetch` を使ってよい場合

### 9. direct `fetch` は明確な理由がある場合だけ許容する
例:
- backend API ではない外部公開リソース
- 一時的な移行対応で、後続整理が前提
- 共通 API utility の内部実装

ただし、その場合でも page / component から相対 `/api/...` を直書きしない。

## 既存コードを触るときのルール

### 10. 既存の散在を温存せず、触った箇所から寄せる
変更対象の page が次を直接使っている場合:
- `/api/...`
- `Cookies`
- CSRF header の組み立て

可能な範囲で共通モジュールへ寄せる。

既存に散らばっていることは「前例」ではなく「技術的負債」として扱う。

## 初回表示バンドルと preload header のルール

### 11. route 先頭で modal / dialog / editor / preview UI を抱え込まない
一覧ページや常用 route では、初回表示に不要な UI を static import しない。

対象例:
- modal
- dialog
- tag manager
- image editor
- photo preview
- markdown preview
- AI assistant panel

これらは「開く瞬間」に `import()` して遅延読み込みする。

理由:
- SvelteKit の初回 HTML レスポンスに含まれる `Link` header が肥大化する
- nginx / Cloudflare 配下で `upstream sent too big header` や 502 の原因になる
- 一覧ページの初回表示に不要な chunk を preload してしまう

### 12. 特に一覧 route は hidden UI を lazy-load 前提で設計する
次のような route は、画面表示時点で見えていない管理 UI を route bundle に載せない。

- `/tasks`
- `/life`
- `/mindset`
- `/pocket`
- 同種の一覧・ダッシュボード系 route

実装方針:
- route 冒頭の static import を外す
- `Component` 参照を state に持つ
- 開く操作の直前で `await import(...)` する
- 失敗時は route の共通 error 表示へ流す

既存 route を触るときは、この観点でも preload 対象を見直す。

## 姉妹プロジェクト共通の現状認識
現時点で次のパターンが複数の姉妹プロジェクトに共通して存在する。

- 共通 API client はある
- それでも route 側で `fetch('/api/...')` を呼んでいる
- それでも route 側で `Cookies` を直接触っている

このパターンは今後の標準にしない。

## テスト補助コードのルール

### 13. Playwright helper の単一ソースを崩さない
E2E 用 helper は 1 箇所に集約する。

標準配置:
- `tests/e2e/helpers/*`

禁止:
- `tests/helpers/*` のような複製 helper を別途作ること
- 同じ auth mock / token setup を別ファイルでコピペ保守すること

理由:
- 一部 spec だけ古い helper を参照して挙動がずれる
- Cookie / localStorage / refresh mock の更新漏れで、原因切り分けが難しくなる
- route refactor とは無関係な E2E failure を生みやすい

既存 helper を触るときは、共通 helper へ寄せて不要な複製を削除する。
