# E2Eテスト作成ガイド

このドキュメントは、TechDrill (tech-drill)プロジェクトのE2Eテスト作成時の注意点と、実際に遭遇した問題の解決方法をまとめたものです。

## 目次
1. [必須確認事項](#必須確認事項)
2. [よくある落とし穴と解決方法](#よくある落とし穴と解決方法)
3. [デバッグ手法](#デバッグ手法)
4. [実践的なテストパターン](#実践的なテストパターン)

## 必須確認事項

### 1. APIエンドポイントの正確な把握

**❌ 間違い - 推測でエンドポイントを作らない**
```javascript
// 存在しないエンドポイント
await page.route('**/api/chats/messages/test-session', ...)
```

**✅ 正解 - 実際のサービスコードを確認**
```javascript
// chatService.js:30 を確認して正しいパスを使用
await page.route('**/api/chats/sessions/test-session', ...)
```

**確認方法:**
```bash
# サービスファイルでエンドポイントを確認
grep -r "api.get\|api.post" src/lib/services/
```

### 2. レスポンス構造の正確な再現

**❌ 間違い - 配列を直接返す**
```javascript
body: JSON.stringify([
  { id: 'msg-1', content: 'Hello', ... }
])
```

**✅ 正解 - 実際のAPI構造に合わせる**
```javascript
body: JSON.stringify({
  messages: [  // messagesプロパティでラップ
    { id: 'msg-1', content: 'Hello', ... }
  ]
})
```

### 3. DOMセレクタの確認

**❌ 間違い - 推測でセレクタを書く**
```javascript
await expect(page.locator('.modal-backdrop')).toBeVisible();
```

**✅ 正解 - 実装を確認**
```javascript
// MessageSelectionModal.svelte:169 を確認
await expect(page.locator('.modal-overlay')).toBeVisible();
```

**確認方法:**
```bash
# コンポーネントで実際のクラス名を検索
grep -r "class=.*modal" src/lib/components/
```

## よくある落とし穴と解決方法

### 1. SvelteKitのルーティングとAPIモックの罠

**問題:** セッション作成後、同じAPIが複数回呼ばれる
```javascript
// 実際のログ
API Call: GET /api/chats/sessions/debug-session  // 1回目
API Call: GET /api/chats/sessions/debug-session  // 2回目（なぜ？）
```

**解決策:** モックは冪等性を持たせる
```javascript
// 何回呼ばれても同じレスポンスを返す
await page.route('**/api/chats/sessions/**', async route => {
  // sessionCreatedフラグなどで状態管理しない
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({ messages: [...] })
  });
});
```

### 2. APIモックの順序問題

**問題:** 一般的なパスが先にマッチしてしまう
```javascript
// ❌ 間違い
if (url.includes('/api/chats/sessions')) {  // これが先だと全てマッチ
  // セッション一覧
} else if (url.includes('/api/chats/sessions/debug-session')) {
  // 個別セッション（到達しない！）
}
```

**解決策:** 具体的なルートを先に配置
```javascript
// ✅ 正解
if (url.includes('/api/chats/sessions/debug-session')) {
  // 個別セッション
} else if (url.includes('/api/chats/sessions')) {
  // セッション一覧
}
```

### 3. 要素が表示されない問題

**問題:** `.message`セレクタが永遠に見つからない
```javascript
await page.waitForSelector('.message', { timeout: 5000 });
// タイムアウトエラー
```

**原因:** `messages`が空配列の時、`.message`要素は一切レンダリングされない
```svelte
<!-- ChatMessageList.svelte -->
{#if messages.length === 0}
  <div class="empty-messages">...</div>  <!-- .messageクラスなし -->
{:else}
  {#each messages as message}
    <div class="message">...</div>
  {/each}
{/if}
```

**解決策:** APIモックが正しくmessagesを返しているか確認

### 4. タイミング問題

**問題:** コンポーネントの初期化が完了する前にアサーションが実行される
```javascript
await page.goto('/chats');
// すぐにボタンを探すと見つからない
await expect(page.locator('button')).toBeVisible(); // 失敗
```

**解決策:** 適切な待機処理を入れる
```javascript
await page.goto('/chats');
await page.waitForLoadState('networkidle');
// または
await page.waitForTimeout(1000);  // 最終手段
await expect(page.locator('button')).toBeVisible();
```

### 5. 認証状態の管理

**問題:** ページ遷移時に認証が失われる

**解決策:** `contentType`を明示的に指定
```javascript
// tasks.spec.js, life.spec.jsから学んだパターン
await route.fulfill({
  status: 200,
  contentType: 'application/json',  // これが重要！
  body: JSON.stringify({...})
});
```

## デバッグ手法

### 1. デバッグ専用テストの作成

```javascript
test('debug: check API calls and DOM state', async ({ page }) => {
  // 全てのAPI呼び出しをログ出力
  const apiCalls = [];
  await page.route('**/api/**', async route => {
    const url = route.request().url();
    const method = route.request().method();
    console.log(`API Call: ${method} ${url}`);
    apiCalls.push({ url, method });
    // ...
  });
  
  // 操作実行
  // ...
  
  // 状態を出力
  console.log('Total API calls:', apiCalls.length);
  apiCalls.forEach(call => {
    console.log(`  ${call.method} ${call.url}`);
  });
  
  // スクリーンショット
  await page.screenshot({ 
    path: 'test-results/debug-screenshot.png', 
    fullPage: true 
  });
});
```

### 2. 段階的なテスト構築

```javascript
// Step 1: 最小限のテスト（ナビゲーションのみ）
test('should create session and navigate', async ({ page }) => {
  // ...
  await page.waitForURL(/\/chats\/test-session/);
  expect(page.url()).toContain('/chats/test-session');
});

// Step 2: UI要素の確認を追加
test('should show button after creating session', async ({ page }) => {
  // Step 1の内容 + 
  await expect(page.locator('button')).toBeVisible();
});

// Step 3: インタラクションを追加
test('should open modal when clicking button', async ({ page }) => {
  // Step 2の内容 +
  await page.locator('button').click();
  await expect(page.locator('.modal-overlay')).toBeVisible();
});
```

## 実践的なテストパターン

### 1. 成功しているテストからパターンをコピー

同じプロジェクト内の成功しているテストは最良の参考資料：
- `tasks.spec.js` - タスク管理のテスト
- `life.spec.js` - ライフログのテスト  
- `chats.spec.js` - 基本的なチャット機能のテスト

### 2. beforeEachの基本構造

```javascript
import { setupAuth } from './e2e/helpers/auth.js';

test.beforeEach(async ({ page, context }) => {
  // 1. 認証状態の初期化
  await setupAuth(page, context);

  // 2. 対象APIモックの設定
  await page.route('**/api/module/list', ...);

  // 3. ページへ遷移
  await page.goto('/target-page');

  // 4. 初期化完了を待つ
  await page.waitForLoadState('networkidle');
});
```

### 3. テスト失敗時のチェックリスト

1. **APIエンドポイントは正しいか？**
   - `src/lib/services/`を確認
   
2. **レスポンス構造は正しいか？**
   - バックエンドのAPIレスポンスと一致しているか
   
3. **セレクタは正しいか？**
   - 実際のコンポーネントを確認
   
4. **モックの順序は正しいか？**
   - より具体的なパスが先に来ているか
   
5. **contentTypeは指定しているか？**
   - `contentType: 'application/json'`
   
6. **タイミング問題はないか？**
   - `waitForLoadState`や`waitForTimeout`を試す

## テスト実行コマンド

```bash
# 全テスト実行
npm run test:e2e

# 特定のファイルのみ
npx playwright test chat-message-selection.spec.js

# 特定のテストのみ（行番号指定）
npx playwright test chat-message-selection.spec.js:72

# デバッグモード（ブラウザが開く）
npx playwright test --debug

# ヘッドレスモードを無効化（ブラウザが見える）
npx playwright test --headed

# レポーターを指定
npx playwright test --reporter=list
```

## 最後に

テストが本番で動作している機能に対して失敗する場合、ほとんどの場合はテスト側の問題です。
焦らず、デバッグテストを作成して実際の動作を観察することから始めましょう。

---

*最終更新: 2025年8月 - チャットメッセージ選択機能のテスト追加時*
