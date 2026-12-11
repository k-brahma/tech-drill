#!/bin/bash
# Docker安全実行スクリプト - 環境を自動判定して適切なコマンドを実行

# 色の定義
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# .envファイルから環境変数を読み込む
if [ -f .env ]; then
    export $(cat .env | grep ENV= | xargs)
else
    echo -e "${RED}ERROR: .env file not found!${NC}"
    exit 1
fi

# コマンドライン引数を取得
COMMAND="$1"
shift
ARGS="$@"

# 環境に応じて適切なdocker composeコマンドを実行
if [ "$ENV" = "PROD" ]; then
    echo -e "${YELLOW}⚠️  環境: 本番 (PRODUCTION)${NC}"
    echo -e "${YELLOW}実行するコマンド: docker compose $COMMAND $ARGS${NC}"
    
    # 危険なコマンドの確認
    if [[ "$COMMAND" == "down" && "$ARGS" == *"-v"* ]]; then
        echo -e "${RED}⛔ 危険: 本番環境でvolume削除は禁止されています！${NC}"
        echo -e "${RED}このコマンドは実行できません。${NC}"
        exit 1
    fi
    
    # buildやrestartの場合は警告
    if [[ "$COMMAND" == "build" || "$COMMAND" == "restart" || "$COMMAND" == "up" ]]; then
        echo -e "${YELLOW}本番環境での操作を実行しますか？ (yes/no)${NC}"
        read -r response
        if [ "$response" != "yes" ]; then
            echo "キャンセルしました。"
            exit 0
        fi
    fi
    
    docker compose $COMMAND $ARGS
    
elif [ "$ENV" = "DEV" ]; then
    echo -e "${GREEN}✅ 環境: 開発 (DEVELOPMENT)${NC}"
    echo -e "${GREEN}実行するコマンド: docker compose -f docker-compose.dev.yml $COMMAND $ARGS${NC}"
    docker compose -f docker-compose.dev.yml $COMMAND $ARGS
else
    echo -e "${RED}ERROR: Unknown environment: $ENV${NC}"
    echo "ENVは'PROD'または'DEV'である必要があります。"
    exit 1
fi