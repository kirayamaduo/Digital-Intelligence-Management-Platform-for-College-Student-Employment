#!/usr/bin/env bash
# push.sh — 本地一键推送 + 远端更新
# 在本机项目根目录运行：bash deploy/push.sh
# 作用：rsync 同步代码到服务器，然后远端执行 server_update.sh（装依赖/构建/重启）
set -euo pipefail

# ===== 配置（按需修改）=====
SERVER_IP="${SERVER_IP:-${DEPLOY_HOST:-43.138.240.228}}"
SERVER_USER="${SERVER_USER:-${DEPLOY_USER:-ubuntu}}"
REMOTE_DIR="${REMOTE_DIR:-${DEPLOY_DIR:-~/career-platform}}"
# 这里只用于展示远端脚本的规范入口，不伪装成可在本地覆盖的部署参数。
# 如需改域名或端口，应同步修改 server_update.sh 的 Nginx/证书配置。
PUBLIC_HOST="api.careerloop.top"
HTTPS_PORT="9443"
# 密码登录可设置环境变量： export SSHPASS='你的密码'，脚本会自动用 sshpass
# 推荐改用免密：ssh-copy-id ubuntu@IP

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$SCRIPT_DIR"

SSH_HOST_ALIAS="${SSH_HOST_ALIAS:-career-platform-prod}"
SSH_KNOWN_HOSTS="${SSH_KNOWN_HOSTS:-$HOME/.ssh/known_hosts}"
if [ ! -f "$SSH_KNOWN_HOSTS" ] || ! ssh-keygen -F "$SSH_HOST_ALIAS" -f "$SSH_KNOWN_HOSTS" >/dev/null; then
  echo "缺少已验证主机密钥：请先把服务器公钥以别名 '$SSH_HOST_ALIAS' 写入 $SSH_KNOWN_HOSTS" >&2
  echo "脚本不会通过 ssh-keyscan 或关闭 StrictHostKeyChecking 自动信任未知主机。" >&2
  exit 1
fi
SSH="ssh -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$SSH_KNOWN_HOSTS -o HostKeyAlias=$SSH_HOST_ALIAS"
RSYNC_RSH="ssh -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$SSH_KNOWN_HOSTS -o HostKeyAlias=$SSH_HOST_ALIAS"
PREFIX=""
if [ -n "${SSHPASS:-}" ] && command -v sshpass >/dev/null 2>&1; then
  PREFIX="sshpass -e"
fi

echo "==> 保存当前线上后端快照（用于失败回滚）"
$PREFIX $SSH "${SERVER_USER}@${SERVER_IP}" "
  set -e
  if [ -d ${REMOTE_DIR}/backend/app ]; then
    mkdir -p ${REMOTE_DIR}/.deploy-backup/backend
    rsync -a --delete \
      --exclude 'venv' --exclude '.venv' --exclude '__pycache__' \
      --exclude '.env' --exclude '*.db*' --exclude 'app/static/' \
      ${REMOTE_DIR}/backend/ ${REMOTE_DIR}/.deploy-backup/backend/
  fi
"

echo "==> 同步代码到 ${SERVER_USER}@${SERVER_IP}:${REMOTE_DIR}"
$PREFIX rsync -az --delete \
  --exclude 'venv' --exclude '.venv' --exclude 'node_modules' --exclude 'logs' \
  --exclude '*.db*' --exclude '.git' --exclude 'dist' --exclude '.dist-*' --exclude '.DS_Store' \
  --exclude '.env' --exclude '.playwright-cli' \
  --exclude '/.deploy-backup/' \
  --exclude '/backend/app/static/' \
  -e "$RSYNC_RSH" \
  ./ "${SERVER_USER}@${SERVER_IP}:${REMOTE_DIR}/"

echo "==> 远端执行更新脚本"
$PREFIX $SSH "${SERVER_USER}@${SERVER_IP}" "cd ${REMOTE_DIR} && bash deploy/server_update.sh"

echo "==> 完成：https://${PUBLIC_HOST}:${HTTPS_PORT}/  （管理端 /admin/）"
