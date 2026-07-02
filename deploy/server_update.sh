#!/usr/bin/env bash
# server_update.sh — 在【服务器】上运行的部署/更新脚本（幂等）
# 用法：cd ~/career-platform && bash deploy/server_update.sh
#
# 首次运行会自动：加 swap、建 venv、装依赖、初始化数据库、写 systemd、写 nginx。
# 之后每次运行只做：更新依赖、重建前端、重启后端、reload nginx。
set -euo pipefail

# ===== 可配置 =====
APP_DIR="$HOME/career-platform"
BACKEND_PORT=9100      # 后端内部端口（仅本机）
PUBLIC_PORT=9178       # nginx 对外端口（需在云安全组放行）
HTTPS_PORT=9443        # nginx HTTPS 端口（自签证书，语音/摄像头等需安全上下文；需在云安全组放行）
CERT_DIR=/etc/ssl/career-platform
PUBLIC_IP="${PUBLIC_IP:-43.138.240.228}"
PIP_MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"
SERVICE=career-platform

cd "$APP_DIR"
echo "============================================"
echo " 部署目录: $APP_DIR"
echo "============================================"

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

# 数据库：不存在才初始化（避免覆盖线上数据）
if [ ! -f career_platform.db ]; then
  echo "==> 初始化数据库 (seed.py)"
  export DATABASE_URL="sqlite+aiosqlite:///./career_platform.db"
  python seed.py || true
fi
echo "==> 补充种子数据 (seed_m2 / seed_districts)"
python seed_m2.py 2>/dev/null || true
python seed_districts.py 2>/dev/null || true

# Browser Harness（browser_public/browser_job 数据源渲染依赖）：幂等安装，缺失才装
if [ ! -d "$HOME/.cache/ms-playwright" ] || [ -z "$(ls -A "$HOME/.cache/ms-playwright" 2>/dev/null)" ]; then
  echo "==> 安装 Playwright Chromium（首次，耗时较长）"
  python -m playwright install --with-deps chromium || python -m playwright install chromium || true
else
  echo "==> Playwright Chromium 已安装，跳过"
fi
deactivate

# ---------- 2. 前端构建 ----------
echo "==> 构建用户端"
cd "$APP_DIR/user_frontend"
npm install --no-audit --no-fund --silent
npx vite build

echo "==> 构建管理端 (base=/admin/)"
cd "$APP_DIR/admin_frontend"
npm install --no-audit --no-fund --silent
npx vite build --base=/admin/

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

# ---------- 4. 自签 HTTPS 证书（仅首次；语音/摄像头需安全上下文）----------
if [ ! -f "$CERT_DIR/selfsigned.crt" ]; then
  echo "==> 生成自签 HTTPS 证书 (CN/SAN=$PUBLIC_IP)"
  sudo mkdir -p "$CERT_DIR"
  sudo openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
    -keyout "$CERT_DIR/selfsigned.key" \
    -out "$CERT_DIR/selfsigned.crt" \
    -subj "/CN=$PUBLIC_IP" \
    -addext "subjectAltName=IP:$PUBLIC_IP" >/dev/null 2>&1 || true
fi

# ---------- 5. nginx（每次写入，确保配置随代码更新）----------
echo "==> 写入 nginx 站点 (HTTP ${PUBLIC_PORT} + HTTPS ${HTTPS_PORT})"
_career_server_body() {
cat <<EOF
    server_name _;
    client_max_body_size 20m;

    root $APP_DIR/user_frontend/dist;
    index index.html;
    location / { try_files \$uri \$uri/ /index.html; }

    # 无尾斜杠的 /admin 会落到学生端 root，导致管理端白屏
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

    location /ws/ {
        proxy_pass http://127.0.0.1:${BACKEND_PORT};
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_read_timeout 3600s;
    }

    location /docs { proxy_pass http://127.0.0.1:${BACKEND_PORT}/docs; proxy_set_header Host \$host; }
    location /openapi.json { proxy_pass http://127.0.0.1:${BACKEND_PORT}/openapi.json; }
EOF
}

{
  echo "server {"
  echo "    listen ${PUBLIC_PORT};"
  echo "    # 模拟面试需摄像头/麦克风，HTTP 下浏览器会禁用 → 自动跳 HTTPS"
  echo "    location /interview { return 301 https://\$host:${HTTPS_PORT}\$request_uri; }"
  _career_server_body
  echo "}"
  echo "server {"
  echo "    listen ${HTTPS_PORT} ssl;"
  echo "    ssl_certificate     $CERT_DIR/selfsigned.crt;"
  echo "    ssl_certificate_key $CERT_DIR/selfsigned.key;"
  _career_server_body
  echo "}"
} | sudo tee /etc/nginx/sites-available/career-platform >/dev/null
sudo ln -sf /etc/nginx/sites-available/career-platform /etc/nginx/sites-enabled/career-platform
chmod o+x "$HOME"

# ---------- 5. 重启 ----------
echo "==> 重启后端 + reload nginx"
sudo systemctl restart ${SERVICE}
sudo nginx -t && sudo systemctl reload nginx

sleep 3
echo "==> 健康检查"
curl -s -o /dev/null -w "后端 HTTP %{http_code}\n" "http://127.0.0.1:${BACKEND_PORT}/" || true
curl -s -o /dev/null -w "公网入口 HTTP %{http_code}\n" "http://127.0.0.1:${PUBLIC_PORT}/" || true
echo "============================================"
echo " 完成 ✅  访问 http://<公网IP>:${PUBLIC_PORT}/   管理端 /admin/"
echo "         模拟面试(摄像头/语音): https://<公网IP>:${HTTPS_PORT}/interview"
echo "============================================"
