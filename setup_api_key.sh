#!/usr/bin/env bash
#
# CareerPlan API Key 配置脚本 (macOS / Linux)
# 等价于 Windows 的 setup_api_key.bat
#
# 用法:
#   chmod +x setup_api_key.sh                          # 首次赋予执行权限
#   ./setup_api_key.sh                                 # 交互式输入
#   ./setup_api_key.sh <deepseek_key> <kimi_key>       # 命令行直接传入
#
# 留空表示保留现有设置。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
ENV_FILE="$BACKEND/.env"

c_info() { printf "\033[36m%s\033[0m\n" "$*"; }
c_ok()   { printf "\033[32m%s\033[0m\n" "$*"; }
c_err()  { printf "\033[31m%s\033[0m\n" "$*" >&2; }

echo "========================================"
echo "  CareerPlan API Key 配置"
echo "========================================"
echo
echo "留空表示保留现有设置。"
echo "也可直接运行: ./setup_api_key.sh <deepseek_key> <kimi_key>"
echo

[ -d "$BACKEND" ] || { c_err "[错误] 未找到 backend 目录"; exit 1; }

# 不存在则先创建 .env
if [ ! -f "$ENV_FILE" ]; then
    c_info "创建 backend/.env ..."
    cat > "$ENV_FILE" <<'EOF'
APP_NAME=Career Data Agent Platform
APP_VERSION=1.0.0
DEBUG=true
DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
SECRET_KEY=career-platform-dev-secret-key-change-before-production
CORS_ORIGINS=["http://localhost:5173","http://localhost:5174","http://127.0.0.1:5173","http://127.0.0.1:5174"]
EOF
fi

# 写入 / 更新单个 key（处理已注释或已存在的行）
set_env() {
    local key="$1"
    local value="$2"
    [ -z "$value" ] && return 0
    local tmp
    tmp="$(mktemp)"
    local found=0
    # 匹配 "KEY=" 或 "# KEY="（允许前导空格）
    while IFS= read -r line || [ -n "$line" ]; do
        if printf '%s' "$line" | grep -Eq "^[[:space:]]*#?[[:space:]]*${key}="; then
            printf '%s=%s\n' "$key" "$value" >> "$tmp"
            found=1
        else
            printf '%s\n' "$line" >> "$tmp"
        fi
    done < "$ENV_FILE"
    if [ "$found" -eq 0 ]; then
        printf '%s=%s\n' "$key" "$value" >> "$tmp"
    fi
    mv "$tmp" "$ENV_FILE"
    c_ok "  已写入 $key"
}

# 显示当前状态（不回显明文）
key_status() {
    if grep -Eq "^[[:space:]]*$1=" "$ENV_FILE" 2>/dev/null; then echo "已配置"; else echo "未配置"; fi
}
echo "backend/.env 当前状态："
echo "  DeepSeek API Key: $(key_status DEEPSEEK_API_KEY)"
echo "  Kimi API Key:     $(key_status KIMI_API_KEY)"
echo "  Ollama 本地模型:  在 backend/.env 配置 OLLAMA_BASE_URL / OLLAMA_MODEL"
echo
echo "提示：在「管理端 -> 模型与设置」可切换 DeepSeek / Kimi / Ollama 本地模型。"
echo

DEEPSEEK_KEY="${1:-}"
KIMI_KEY="${2:-}"

if [ -z "$DEEPSEEK_KEY" ]; then
    read -r -p "DeepSeek API Key: " DEEPSEEK_KEY || true
fi
if [ -z "$KIMI_KEY" ]; then
    read -r -p "Kimi API Key: " KIMI_KEY || true
fi

set_env "DEEPSEEK_API_KEY" "$DEEPSEEK_KEY"
set_env "KIMI_API_KEY" "$KIMI_KEY"

# 确保 SQLite DATABASE_URL 存在
if ! grep -q '^DATABASE_URL=' "$ENV_FILE"; then
    printf '\nDATABASE_URL=sqlite+aiosqlite:///./career_platform.db\n' >> "$ENV_FILE"
fi

# Ollama 本地大模型默认配置（不存在则追加）
if ! grep -q '^OLLAMA_BASE_URL=' "$ENV_FILE" 2>/dev/null; then
    cat >> "$ENV_FILE" <<'EOF'

# Ollama 本地大模型（可选，管理端切换 provider=ollama 后生效）
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=qwen2.5:7b
OLLAMA_EMBEDDING_MODEL=nomic-embed-text
EOF
    c_ok "  已写入 Ollama 默认配置（可按需修改）"
fi

echo
c_ok "完成。API Key 已写入: $ENV_FILE"
echo "如果服务正在运行，请重启 ./start.sh 使配置生效。"
