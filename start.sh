#!/usr/bin/env bash
#
# CareerPlan 一键启动脚本 (macOS / Linux)
# 等价于 Windows 的 start.bat
#
# 用法:
#   chmod +x start.sh    # 首次赋予执行权限
#   ./start.sh           # 启动后端 + 管理端 + 用户端
#
# 三个服务在后台运行，日志写入 logs/ 目录。按 Ctrl+C 可一并停止。

set -euo pipefail

# ---------- 路径与配置 ----------
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
ADMIN="$ROOT/admin_frontend"
USER_FE="$ROOT/user_frontend"
ENV_FILE="$BACKEND/.env"
LOG_DIR="$ROOT/logs"

API_HOST="127.0.0.1"
API_PORT="9000"
ADMIN_HOST="127.0.0.1"
ADMIN_PORT="5173"
USER_HOST="127.0.0.1"
USER_PORT="5174"

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

# 后台进程 PID，用于退出时清理
PIDS=()

# ---------- 颜色输出 ----------
c_info()  { printf "\033[36m%s\033[0m\n" "$*"; }
c_ok()    { printf "\033[32m%s\033[0m\n" "$*"; }
c_warn()  { printf "\033[33m%s\033[0m\n" "$*"; }
c_err()   { printf "\033[31m%s\033[0m\n" "$*" >&2; }

fail() {
    c_err ""
    c_err "[错误] 启动失败：$*"
    cleanup
    exit 1
}

# ---------- 退出清理：停止所有后台服务 ----------
cleanup() {
    if [ "${#PIDS[@]}" -gt 0 ]; then
        c_warn ""
        c_warn "正在停止所有服务..."
        for pid in "${PIDS[@]}"; do
            kill "$pid" 2>/dev/null || true
        done
    fi
}
trap cleanup EXIT INT TERM

# ---------- 释放被占用的端口 ----------
free_port() {
    local port="$1"
    local label="$2"
    local pids
    pids="$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null || true)"
    if [ -n "$pids" ]; then
        c_warn "  $label 端口 $port 被占用 (PID: $pids)，正在释放..."
        echo "$pids" | xargs kill -9 2>/dev/null || true
        sleep 1
    fi
}

echo "========================================"
echo "  CareerPlan 一键启动 (macOS / Linux)"
echo "========================================"
echo

# ---------- 0. 环境检查 ----------
PYTHON_CMD=""
if command -v python3 >/dev/null 2>&1; then
    PYTHON_CMD="python3"
elif command -v python >/dev/null 2>&1; then
    PYTHON_CMD="python"
else
    fail "未找到 Python 3.12+，请先安装：brew install python"
fi

command -v node >/dev/null 2>&1 || fail "未找到 Node.js，请先安装：brew install node"
command -v npm  >/dev/null 2>&1 || fail "未找到 npm，请重新安装 Node.js"

mkdir -p "$LOG_DIR"

# ---------- 生成 / 补全 backend/.env ----------
if [ ! -f "$ENV_FILE" ]; then
    c_info "[0/3] 创建 backend/.env ..."
    DEV_SECRET="$("$PYTHON_CMD" -c 'import secrets; print(secrets.token_urlsafe(48))')"
    cat > "$ENV_FILE" <<EOF
APP_NAME=Career Data Agent Platform
APP_VERSION=1.0.0
DEBUG=true
DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
SECRET_KEY=$DEV_SECRET
CORS_ORIGINS=["http://localhost:5173","http://localhost:5174","http://127.0.0.1:5173","http://127.0.0.1:5174"]
# DEEPSEEK_API_KEY=your-key-here
# KIMI_API_KEY=your-key-here
# 种子账号默认不创建。需要时显式设置 RUN_SEED=true，并配置：
# SEED_ADMIN_PASSWORD=至少12位的独立密码
# SEED_DEMO_PASSWORD=至少12位的独立密码
EOF
elif ! grep -q '^DATABASE_URL=' "$ENV_FILE"; then
    c_info "[0/3] 向 backend/.env 追加 SQLite DATABASE_URL ..."
    printf '\nDATABASE_URL=sqlite+aiosqlite:///./career_platform.db\n' >> "$ENV_FILE"
fi

if ! grep -q '^DEBUG=' "$ENV_FILE"; then
    printf '\nDEBUG=true\n' >> "$ENV_FILE"
fi
if ! grep -q '^SECRET_KEY=' "$ENV_FILE"; then
    DEV_SECRET="$("$PYTHON_CMD" -c 'import secrets; print(secrets.token_urlsafe(48))')"
    printf '\nSECRET_KEY=%s\n' "$DEV_SECRET" >> "$ENV_FILE"
fi
SECRET_VALUE="$(sed -n 's/^SECRET_KEY=//p' "$ENV_FILE" | tail -n 1)"
if [ "${#SECRET_VALUE}" -lt 32 ] || [[ "${SECRET_VALUE,,}" == *change-in-production* ]] || [[ "${SECRET_VALUE,,}" == *change-before-production* ]]; then
    fail "backend/.env 中 SECRET_KEY 缺失或不安全；请生成至少 32 位独立随机值"
fi
chmod 600 "$ENV_FILE"

# ---------- 1. 后端 ----------
c_info "[1/3] 准备后端 ..."
cd "$BACKEND"

if [ ! -d ".venv" ]; then
    c_info "  创建虚拟环境 ..."
    "$PYTHON_CMD" -m venv .venv || fail "创建虚拟环境失败"
fi

# shellcheck disable=SC1091
source .venv/bin/activate

c_info "  安装依赖 ..."
python -m pip install --upgrade pip -q || fail "升级 pip 失败"

# Python 3.14+ 下，requirements 固定的 pydantic 2.9 需现场编译 Rust 且不兼容，
# 改装带预编译 wheel 的新版 pydantic；其余 Python 版本直接用固定版本。
PY_MINOR="$(python -c 'import sys; print(sys.version_info[1])')"
if [ "$PY_MINOR" -ge 14 ]; then
    c_warn "  检测到 Python 3.14+，使用兼容版 pydantic"
    REQ_TMP="$(mktemp)"
    grep -vE '^[[:space:]]*(pydantic|pydantic-core)==' requirements.txt > "$REQ_TMP"
    pip install -r "$REQ_TMP" -q || { rm -f "$REQ_TMP"; fail "安装后端依赖失败"; }
    pip install -q "pydantic>=2.10,<3" || { rm -f "$REQ_TMP"; fail "安装 pydantic 失败"; }
    rm -f "$REQ_TMP"
else
    pip install -r requirements.txt -q || fail "安装后端依赖失败"
fi

# passlib 1.7.4 与 bcrypt 5.x 不兼容，固定到 4.0.1
pip install "bcrypt==4.0.1" -q || true

case "${RUN_SEED:-false}" in
    true|TRUE|1|yes|YES)
        c_info "  RUN_SEED=true：显式写入种子数据 ..."
        python seed.py || fail "种子初始化失败（请检查 SEED_ADMIN_PASSWORD / SEED_DEMO_PASSWORD）"
        ;;
    *)
        c_info "  跳过种子账号（默认）；表结构将在后端启动时自动初始化"
        ;;
esac

free_port "$API_PORT" "后端"
c_info "  启动后端 API (端口 $API_PORT) ..."
nohup uvicorn app.main:app --host "$API_HOST" --port "$API_PORT" --reload \
    > "$LOG_DIR/backend.log" 2>&1 &
PIDS+=("$!")

# 健康检查
c_info "  等待后端就绪 ..."
HEALTHY=0
for _ in $(seq 1 30); do
    if curl -s -o /dev/null -w "%{http_code}" "http://$API_HOST:$API_PORT/health" 2>/dev/null | grep -q "200"; then
        HEALTHY=1
        break
    fi
    sleep 1
done
if [ "$HEALTHY" -eq 1 ]; then
    c_ok "  后端健康检查通过"
else
    fail "后端健康检查失败，请查看 $LOG_DIR/backend.log"
fi

# ---------- 2. 管理前端 ----------
c_info "[2/3] 准备管理前端 ..."
cd "$ADMIN"
if [ ! -d "node_modules" ]; then
    c_info "  安装管理前端依赖 ..."
    if [ -f "package-lock.json" ]; then npm ci || fail "npm ci 失败"; else npm install || fail "npm install 失败"; fi
fi
free_port "$ADMIN_PORT" "管理端"
c_info "  启动管理前端 (端口 $ADMIN_PORT) ..."
nohup npx vite --host "$ADMIN_HOST" --port "$ADMIN_PORT" \
    > "$LOG_DIR/admin_frontend.log" 2>&1 &
PIDS+=("$!")

# ---------- 3. 用户前端 ----------
c_info "[3/3] 准备用户前端 ..."
cd "$USER_FE"
if [ ! -d "node_modules" ]; then
    c_info "  安装用户前端依赖 ..."
    if [ -f "package-lock.json" ]; then npm ci || fail "npm ci 失败"; else npm install || fail "npm install 失败"; fi
fi
free_port "$USER_PORT" "用户端"
c_info "  启动用户前端 (端口 $USER_PORT) ..."
nohup npx vite --host "$USER_HOST" --port "$USER_PORT" \
    > "$LOG_DIR/user_frontend.log" 2>&1 &
PIDS+=("$!")

sleep 3

echo
echo "========================================"
c_ok "  所有服务已启动！"
echo "========================================"
echo
echo "  管理端:  http://localhost:$ADMIN_PORT"
echo "  用户端:  http://localhost:$USER_PORT"
echo "  API 文档: http://localhost:$API_PORT/docs"
echo
echo "  账号: 请注册，或使用显式配置创建的种子账号"
echo "  可选: 运行 ./setup_api_key.sh 配置真实 AI 回复"
echo
echo "  日志目录: $LOG_DIR"
echo "  按 Ctrl+C 停止所有服务"
echo

# 保持脚本前台运行，等待任一子进程退出（或 Ctrl+C）
wait
