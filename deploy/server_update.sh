#!/usr/bin/env bash
# server_update.sh — 在【服务器】上运行的部署/更新脚本（幂等）
# 用法：cd ~/career-platform && bash deploy/server_update.sh
#
# 首次运行会自动：加 swap、建 venv、装依赖、迁移空数据库结构、写 systemd、写 nginx。
# 之后每次运行只做：更新依赖、重建前端、重启后端、reload nginx。
set -Eeuo pipefail
umask 077

# ===== 可配置 =====
APP_DIR="$HOME/career-platform"
BACKEND_PORT=9100      # 后端内部端口（仅本机）
PUBLIC_PORT=9178       # 兼容入口：只重定向到可信 HTTPS
HTTPS_PORT=9443        # nginx 可信 HTTPS 入口（需在云安全组放行）
PUBLIC_HOST="${PUBLIC_HOST:-api.careerloop.top}"
TLS_CERT="${TLS_CERT:-/etc/letsencrypt/live/${PUBLIC_HOST}/fullchain.pem}"
TLS_KEY="${TLS_KEY:-/etc/letsencrypt/live/${PUBLIC_HOST}/privkey.pem}"
PIP_MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"
SERVICE=career-platform
# 线上默认绝不灌演示/种子数据；确需首次演示数据时显式 RUN_SEED=true。
RUN_SEED="${RUN_SEED:-false}"
BACKUP_DIR="$APP_DIR/.deploy-backup"
NGINX_SITE=/etc/nginx/sites-available/career-platform

cd "$APP_DIR"
echo "============================================"
echo " 部署目录: $APP_DIR"
echo "============================================"

# 证书由现有 Certbot 站点统一续期；这里只引用 live 符号链接，不复制私钥。
# 在任何构建或服务修改前失败，避免退回自签名证书造成假成功。
if ! sudo test -s "$TLS_CERT" || ! sudo test -s "$TLS_KEY"; then
  echo "可信 HTTPS 证书不存在或不可读：$TLS_CERT / $TLS_KEY" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
if sudo test -f "$NGINX_SITE"; then
  sudo cp "$NGINX_SITE" "$BACKUP_DIR/nginx.conf"
  sudo chown "$USER":"$(id -gn)" "$BACKUP_DIR/nginx.conf"
fi

restore_frontend_dist() {
  local frontend_dir="$1"
  rm -rf "$frontend_dir/.dist-next"
  if [ -d "$frontend_dir/.dist-previous" ]; then
    rm -rf "$frontend_dir/dist"
    mv "$frontend_dir/.dist-previous" "$frontend_dir/dist"
  fi
}

restore_backend_snapshot() {
  if [ ! -d "$BACKUP_DIR/backend/app" ]; then
    echo "⚠️ 未找到上一版后端快照，只恢复前端产物" >&2
    return 0
  fi
  echo "==> 恢复上一版后端代码（保留 .env / 数据库 / venv / static）"
  rsync -a --delete \
    --exclude 'venv' --exclude '.venv' --exclude '__pycache__' \
    --exclude '.env' --exclude '*.db*' --exclude 'app/static/' \
    "$BACKUP_DIR/backend/" "$APP_DIR/backend/"
}

rollback_deployment() {
  local exit_code="${1:-1}"
  local failed_line="${2:-unknown}"
  trap - ERR INT TERM
  set +e
  echo
  echo "❌ 部署在第 ${failed_line} 行失败，开始自动恢复上一版本" >&2

  restore_frontend_dist "$APP_DIR/user_frontend"
  restore_frontend_dist "$APP_DIR/admin_frontend"

  if systemctl list-unit-files "${SERVICE}.service" >/dev/null 2>&1; then
    sudo systemctl stop "$SERVICE"
  fi
  restore_backend_snapshot

  if [ -f "$BACKUP_DIR/nginx.conf" ]; then
    sudo cp "$BACKUP_DIR/nginx.conf" "$NGINX_SITE"
  fi
  if systemctl list-unit-files "${SERVICE}.service" >/dev/null 2>&1; then
    sudo systemctl restart "$SERVICE"
  fi
  if sudo nginx -t; then
    sudo systemctl reload nginx
  fi
  echo "⚠️ 代码与前端已回滚；已执行的数据库迁移不会自动反向删除" >&2
  exit "$exit_code"
}

trap 'rollback_deployment $? $LINENO' ERR
trap 'rollback_deployment 130 $LINENO' INT TERM

# ---------- 0. swap（仅首次）----------
if ! swapon --show | grep -q swapfile && [ ! -f /swapfile ]; then
  echo "==> 添加 2G swap"
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

# ---------- 0.5 系统依赖（WeasyPrint 渲染 PDF 所需 + 中文字体）----------
# 幂等：仅当缺少关键库时才 apt 安装
if ! ldconfig -p 2>/dev/null | grep -q 'libpango-1.0' || ! fc-list 2>/dev/null | grep -qi 'Noto Sans CJK'; then
  echo "==> 安装 WeasyPrint 系统依赖与中文字体"
  sudo apt-get update -y || true
  sudo apt-get install -y \
    libpango-1.0-0 libpangocairo-1.0-0 libpangoft2-1.0-0 \
    libcairo2 libgdk-pixbuf-2.0-0 libffi-dev libharfbuzz0b \
    fonts-noto-cjk || true
  sudo fc-cache -f >/dev/null 2>&1 || true
fi

# ---------- 1. 后端 ----------
echo "==> 后端依赖"
cd "$APP_DIR/backend"
[ -d venv ] || python3 -m venv venv
. venv/bin/activate
python -m pip install --upgrade pip -q
pip install -i "$PIP_MIRROR" -r requirements.txt -q

# .env：缺失则生成（默认 SQLite，随机 SECRET_KEY）
if [ ! -f .env ]; then
  echo "==> 生成 backend/.env (SQLite + 随机密钥)"
  cat > .env <<EOF
DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
SECRET_KEY=$(openssl rand -hex 32)
DEBUG=false
EOF
fi
if ! grep -q '^SECRET_KEY=' .env; then
  printf '\nSECRET_KEY=%s\n' "$(openssl rand -hex 32)" >> .env
fi
if ! grep -q '^DEBUG=' .env; then
  printf '\nDEBUG=false\n' >> .env
fi
chmod 600 .env

SECRET_VALUE="$(sed -n 's/^SECRET_KEY=//p' .env | tail -n 1)"
DEBUG_VALUE="$(sed -n 's/^DEBUG=//p' .env | tail -n 1)"
if [ "${#SECRET_VALUE}" -lt 32 ] || [[ "${SECRET_VALUE,,}" == *change-in-production* ]] || [[ "${SECRET_VALUE,,}" == *change-before-production* ]]; then
  echo "backend/.env 的 SECRET_KEY 缺失或不安全，拒绝部署" >&2
  exit 1
fi
if [ "${DEBUG_VALUE,,}" != "false" ]; then
  echo "生产部署要求 backend/.env 明确设置 DEBUG=false" >&2
  exit 1
fi

# 种子数据默认关闭。数据库表由 FastAPI 启动时的 create_all + migrations 创建。
case "${RUN_SEED,,}" in
true|1|yes)
  echo "==> RUN_SEED=true：写入演示种子数据"
  export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"
  if [ ! -f career_platform.db ]; then
    python seed.py
  fi
  python seed_m2.py
  python seed_districts.py
  ;;
*)
  echo "==> 跳过种子数据（默认；如需演示数据显式 RUN_SEED=true）"
  ;;
esac

# Browser Harness（browser_public/browser_job 数据源渲染依赖）：幂等安装，缺失才装
if [ ! -d "$HOME/.cache/ms-playwright" ] || [ -z "$(ls -A "$HOME/.cache/ms-playwright" 2>/dev/null)" ]; then
  echo "==> 安装 Playwright Chromium（首次，耗时较长）"
  python -m playwright install --with-deps chromium || python -m playwright install chromium || true
else
  echo "==> Playwright Chromium 已安装，跳过"
fi
deactivate

# ---------- 2. 前端构建 ----------
# 先构建到临时目录，成功后再切换，避免构建失败破坏当前线上 dist。
build_and_switch_frontend() {
  local frontend_dir="$1"
  local base_path="${2:-}"
  local next_dir="$frontend_dir/.dist-next"
  local previous_dir="$frontend_dir/.dist-previous"

  cd "$frontend_dir"
  npm install --no-audit --no-fund --silent
  rm -rf "$next_dir" "$previous_dir"
  if [ -n "$base_path" ]; then
    npm run build -- --base="$base_path" --outDir="$next_dir"
  else
    npm run build -- --outDir="$next_dir"
  fi
  [ -f "$next_dir/index.html" ] || {
    echo "前端构建产物不完整：$next_dir/index.html 不存在" >&2
    return 1
  }
  # The deployment script uses umask 077 to protect .env and backups, but
  # Nginx still needs read/traverse access to the public frontend artifacts.
  find "$next_dir" -type d -exec chmod 755 {} +
  find "$next_dir" -type f -exec chmod 644 {} +

  if [ -d "$frontend_dir/dist" ]; then
    mv "$frontend_dir/dist" "$previous_dir"
  fi
  if ! mv "$next_dir" "$frontend_dir/dist"; then
    if [ ! -d "$frontend_dir/dist" ] && [ -d "$previous_dir" ]; then
      mv "$previous_dir" "$frontend_dir/dist"
    fi
    echo "前端产物切换失败，已尝试恢复上一版本" >&2
    return 1
  fi
}

echo "==> 构建并切换用户端"
build_and_switch_frontend "$APP_DIR/user_frontend"

echo "==> 构建并切换管理端 (base=/admin/)"
build_and_switch_frontend "$APP_DIR/admin_frontend" "/admin/"

# ---------- 3. systemd（仅首次）----------
if [ ! -f /etc/systemd/system/${SERVICE}.service ]; then
  echo "==> 创建 systemd 服务"
  sudo tee /etc/systemd/system/${SERVICE}.service >/dev/null <<EOF
[Unit]
Description=Career Platform Backend (FastAPI)
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$APP_DIR/backend
EnvironmentFile=$APP_DIR/backend/.env
ExecStart=$APP_DIR/backend/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port ${BACKEND_PORT} --workers 1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload
  sudo systemctl enable ${SERVICE}
fi

# ---------- 4. nginx（每次写入，确保配置随代码更新）----------
echo "==> 写入 nginx 站点 (HTTP ${PUBLIC_PORT} -> HTTPS ${PUBLIC_HOST}:${HTTPS_PORT})"
_career_app_body() {
cat <<EOF
    client_max_body_size 20m;

    root $APP_DIR/user_frontend/dist;
    index index.html;
    location / { try_files \$uri \$uri/ /index.html; }

    location = /admin { return 301 /admin/; }
    location /admin/ {
        alias $APP_DIR/admin_frontend/dist/;
        try_files \$uri \$uri/ /admin/index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:${BACKEND_PORT};
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
    }

    location = /health {
        proxy_pass http://127.0.0.1:${BACKEND_PORT}/health;
        proxy_set_header Host \$host;
    }
    location = /health/ready {
        proxy_pass http://127.0.0.1:${BACKEND_PORT}/health/ready;
        proxy_set_header Host \$host;
    }

    location /ws/ {
        proxy_pass http://127.0.0.1:${BACKEND_PORT};
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 3600s;
    }

    location = /docs { return 404; }
    location ^~ /docs/ { return 404; }
    location = /redoc { return 404; }
    location = /openapi.json { return 404; }
EOF
}

{
  echo "server {"
  echo "    listen ${PUBLIC_PORT};"
  echo "    server_name _;"
  # 固定规范域名，避免访问 IP 时被重定向到证书不匹配的 IP HTTPS 地址。
  echo "    return 308 https://${PUBLIC_HOST}:${HTTPS_PORT}\$request_uri;"
  echo "}"
  echo "server {"
  echo "    listen ${HTTPS_PORT} ssl;"
  echo "    server_name ${PUBLIC_HOST};"
  echo "    ssl_certificate     ${TLS_CERT};"
  echo "    ssl_certificate_key ${TLS_KEY};"
  echo "    ssl_protocols TLSv1.2 TLSv1.3;"
  echo "    add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains\" always;"
  echo "    add_header X-Content-Type-Options \"nosniff\" always;"
  echo "    add_header Referrer-Policy \"strict-origin-when-cross-origin\" always;"
  echo "    add_header Content-Security-Policy \"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; font-src 'self' data:; connect-src 'self' https: wss:; worker-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'\" always;"
  _career_app_body
  echo "}"
} | sudo tee /etc/nginx/sites-available/career-platform >/dev/null
sudo ln -sf /etc/nginx/sites-available/career-platform /etc/nginx/sites-enabled/career-platform
chmod o+x "$HOME"

# ---------- 5. 重启 ----------
echo "==> 重启后端 + reload nginx"
sudo systemctl restart ${SERVICE}
sudo nginx -t
sudo systemctl reload nginx

check_ready() {
  local label="$1"
  shift
  local attempt
  for attempt in 1 2 3 4 5 6; do
    if curl --fail --silent --show-error --max-time 10 --noproxy '*' -o /dev/null "$@"; then
      echo "${label}：通过"
      return 0
    fi
    [ "$attempt" -lt 6 ] && sleep 2
  done
  echo "${label}：失败" >&2
  return 1
}

echo "==> 就绪检查（路由 + 数据库 + 迁移）"
check_ready "后端就绪检查" "http://127.0.0.1:${BACKEND_PORT}/health/ready"
check_ready \
  "可信 HTTPS 就绪检查" \
  --resolve "${PUBLIC_HOST}:${HTTPS_PORT}:127.0.0.1" \
  "https://${PUBLIC_HOST}:${HTTPS_PORT}/health/ready"

docs_status="$(
  curl --silent --show-error --max-time 10 --noproxy '*' -o /dev/null -w "%{http_code}" \
    --resolve "${PUBLIC_HOST}:${HTTPS_PORT}:127.0.0.1" \
    "https://${PUBLIC_HOST}:${HTTPS_PORT}/docs"
)"
openapi_status="$(
  curl --silent --show-error --max-time 10 --noproxy '*' -o /dev/null -w "%{http_code}" \
    --resolve "${PUBLIC_HOST}:${HTTPS_PORT}:127.0.0.1" \
    "https://${PUBLIC_HOST}:${HTTPS_PORT}/openapi.json"
)"
if [ "$docs_status" != "404" ] || [ "$openapi_status" != "404" ]; then
  echo "生产 API 文档暴露检查失败：docs=${docs_status}, openapi=${openapi_status}" >&2
  false
fi
echo "生产 API 文档暴露检查：通过（404）"

security_headers="$(
  curl --silent --show-error --max-time 10 --noproxy '*' -D - -o /dev/null \
    --resolve "${PUBLIC_HOST}:${HTTPS_PORT}:127.0.0.1" \
    "https://${PUBLIC_HOST}:${HTTPS_PORT}/"
)"
for required_header in \
  "strict-transport-security:" \
  "x-content-type-options:" \
  "referrer-policy:" \
  "content-security-policy:"; do
  if ! grep -qi "^${required_header}" <<<"$security_headers"; then
    echo "安全响应头缺失：${required_header}" >&2
    false
  fi
done
echo "HTTPS 安全响应头检查：通过"

redirect_status="$(
  curl --silent --show-error --max-time 10 --noproxy '*' -o /dev/null -w "%{http_code}" \
    "http://127.0.0.1:${PUBLIC_PORT}/health/ready"
)"
redirect_target="$(
  curl --silent --show-error --max-time 10 --noproxy '*' -o /dev/null -w "%{redirect_url}" \
    "http://127.0.0.1:${PUBLIC_PORT}/health/ready"
)"
expected_redirect="https://${PUBLIC_HOST}:${HTTPS_PORT}/health/ready"
if [ "$redirect_status" != "308" ] || [ "$redirect_target" != "$expected_redirect" ]; then
  echo "HTTP 兼容入口检查失败：${redirect_status} ${redirect_target}" >&2
  false
fi
echo "HTTP 兼容入口检查：通过（308 -> ${expected_redirect}）"

# 真实受保护路由应存在并拒绝匿名请求；404/200 都说明路由验收失败。
careerloop_route_status="$(
  curl --silent --show-error --max-time 10 -o /dev/null -w "%{http_code}" \
    --noproxy '*' \
    --resolve "${PUBLIC_HOST}:${HTTPS_PORT}:127.0.0.1" \
    "https://${PUBLIC_HOST}:${HTTPS_PORT}/api/v1/careerloop/analysis"
)"
if [ "$careerloop_route_status" != "401" ]; then
  echo "CareerLoop 真实路由检查失败：期望匿名请求返回 401，实际 ${careerloop_route_status}" >&2
  false
fi
echo "CareerLoop 真实路由检查：通过（HTTPS 401）"

# 至此才丢弃旧 dist；之前任一失败都会由 ERR trap 恢复。
trap - ERR INT TERM
rm -rf \
  "$APP_DIR/user_frontend/.dist-previous" \
  "$APP_DIR/user_frontend/.dist-next" \
  "$APP_DIR/admin_frontend/.dist-previous" \
  "$APP_DIR/admin_frontend/.dist-next"

# 为直接在服务器更新的场景保存本次已验收版本，失败不影响当前服务。
rm -rf "$BACKUP_DIR/backend-next"
if rsync -a --delete \
  --exclude 'venv' --exclude '.venv' --exclude '__pycache__' \
  --exclude '.env' --exclude '*.db*' --exclude 'app/static/' \
  "$APP_DIR/backend/" "$BACKUP_DIR/backend-next/"; then
  rm -rf "$BACKUP_DIR/backend"
  mv "$BACKUP_DIR/backend-next" "$BACKUP_DIR/backend"
else
  echo "⚠️ 本次版本快照保存失败；当前服务已通过验收，不执行回滚" >&2
fi

echo "============================================"
echo " 完成 ✅  https://${PUBLIC_HOST}:${HTTPS_PORT}/"
echo "         管理端: https://${PUBLIC_HOST}:${HTTPS_PORT}/admin/"
echo "============================================"
