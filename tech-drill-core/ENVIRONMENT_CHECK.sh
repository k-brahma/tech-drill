#!/bin/bash

# 環境チェックスクリプト - 本番環境での誤操作を防ぐ

# .envファイルから環境変数を読み込む
if [ -f .env ]; then
    export $(cat .env | grep ENV= | xargs)
fi

# 環境を確認
if [ "$ENV" = "PROD" ]; then
    echo "⚠️  警告: 現在は本番環境 (PROD) です！"
    echo "本番環境での作業を続けますか？ (yes/no)"
    read -r response
    if [ "$response" != "yes" ]; then
        echo "作業をキャンセルしました。"
        exit 1
    fi
else
    echo "✅ 開発環境 (DEV) で作業中です。"
fi