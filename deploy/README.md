# 部署说明（云服务器）

平台已部署在腾讯云服务器，采用 **Nginx 静态托管前端 + 反向代理 FastAPI 后端** 的形态，
后端由 **systemd** 守护，数据库默认 **SQLite**（零配置、与服务器现有 MySQL 隔离）。

## 访问地址

| 端 | 地址 |
|----|------|
| 学生端（用户） | `https://api.careerloop.top:9443/` |
| 管理端 | `https://api.careerloop.top:9443/admin/` |
| 后端健康检查 | `https://api.careerloop.top:9443/health` |

生产 Nginx 明确关闭 `/docs`、`/redoc` 与 `/openapi.json`，API 文档只在受控本地开发环境开放。

现有服务器账号沿用线上数据库；全新部署默认不创建演示账号，也不会写入演示岗位。
仅在隔离的演示环境中才应显式启用种子数据，并在首次登录后立即更换默认密码。

## 架构

```
公网:9178 ──308──> https://api.careerloop.top:9443
公网:9443 ──> Nginx ┬─ /            -> user_frontend/dist   (学生端)
                    ├─ /admin/      -> admin_frontend/dist  (管理端, base=/admin/)
                    ├─ /api/  ──┐
                    └─ /ws/   ──┴──> 127.0.0.1:9100  (FastAPI, systemd 守护)
                                          └── SQLite: backend/career_platform.db
```

- 端口选择：后端内部 `9100`；对外 `9443` 使用 Certbot 可信证书，`9178` 只保留为兼容重定向入口。
- 该 Nginx 站点是**独立新增**的，不影响服务器上其它项目（careerloop / news 等）。
- 用户端与管理端虽然同源，但分别使用 `user_*` / `admin_*` 登录态键；从旧 HTTP/IP
  入口切换后需重新登录一次，不通过 URL 携带访问令牌迁移会话。

## 日常更新（改完代码后发布）

在**本地项目根目录**执行：

```bash
export SSHPASS='服务器密码'      # 或提前配置 ssh 免密则无需此行
bash deploy/push.sh
```

`push.sh` 会：rsync 同步代码 → 在服务器执行 `server_update.sh`（更新依赖、重建前端、重启后端、reload nginx）。

> 服务器访问 GitHub 不稳定，因此采用 rsync 直推，而非在服务器 `git pull`。

### GitHub Actions（CI / 可选自动部署）

- **CI**（`.github/workflows/ci.yml`）：push / PR 到 `main` 时自动跑后端联调脚本 + 双端前端构建。
- **Deploy**（`.github/workflows/deploy.yml`）：在 Actions 页手动触发，需配置 Secrets：
  - `DEPLOY_HOST`：如 `43.138.240.228`
  - `DEPLOY_USER`：如 `ubuntu`（可省略，默认 ubuntu；如果服务器使用 root 登录则填 root）
  - `DEPLOY_PASSWORD`：SSH 密码

本地仍可用 `bash deploy/push.sh` 直推，与 CI 部署互不冲突。

## 仅在服务器上更新

```bash
cd ~/career-platform && bash deploy/server_update.sh
```

`server_update.sh` 幂等：首次会自动加 swap、建 venv、由后端迁移创建空数据库结构、写 systemd 与 nginx 配置；之后只重建+重启。
部署脚本默认不写入任何演示种子数据。仅在明确需要演示账号/样例数据时运行
`RUN_SEED=true bash deploy/server_update.sh`。

前端会先构建到临时目录，构建成功后才切换线上 `dist`；后端与可信 HTTPS `/health/ready`
任一检查失败时脚本会以失败状态退出。同步代码时会排除整个
`backend/app/static/`，避免 `rsync --delete` 删除运行期上传文件。

推送前会把当前线上后端保存到 `.deploy-backup/backend`。新版本的旧前端
`dist` 会一直保留到 `/health/ready` 完成数据库、迁移标记和 CareerLoop
路由检查；任一阶段失败会自动恢复双前端、后端快照和上一版 Nginx 配置，
并重启上一版后端。已执行的数据库迁移不会反向删除，因此新增迁移必须保持
向后兼容和非破坏性。

## CareerLoop 跨端桥接

在服务器 `backend/.env` 中配置与 Spring 服务一致的独立桥接密钥：

```dotenv
CAREERLOOP_BRIDGE_BASE_URL=http://127.0.0.1:8080/internal/career-platform/v1
CAREERLOOP_BRIDGE_KEY=请使用独立的高强度随机密钥
CAREERLOOP_BRIDGE_TIMEOUT_SECONDS=5
CAREERLOOP_LINK_WINDOW_SECONDS=600
CAREERLOOP_LINK_MAX_ATTEMPTS=8
CAREERLOOP_LINK_FAILURE_THRESHOLD=5
CAREERLOOP_LINK_COOLDOWN_SECONDS=900
```

该密钥只存在于两套后端服务，不会进入浏览器构建产物。修改后重启
`career-platform` 服务。连接码接口同时按认证网站账号和来源 IP 两个独立
维度限流；连续失败会进入冷却，限流状态持久化到 SQLite，服务重启不会清空冷却。
限流器不接收也不保存用户提交的连接码内容。

可信入口上线后，还需在 CareerLoop 服务端配置
`CAREER_PLATFORM_PUBLIC_URL=https://api.careerloop.top:9443/passport`，并在小程序
构建时设置 `VITE_WEBSITE_PASSPORT_URL` 为同一地址；缺少任一项时，小程序会按设计
保持“安全入口未配置”，不会生成连接码。

## HTTPS 证书续期

部署脚本直接引用 Certbot 的 live 路径：

```text
/etc/letsencrypt/live/api.careerloop.top/fullchain.pem
/etc/letsencrypt/live/api.careerloop.top/privkey.pem
```

证书续期后必须 reload Nginx 才会载入新证书。应确认服务器已有 Certbot deploy hook
执行 `systemctl reload nginx`。部署验收使用域名连接并校验证书，不允许用 `curl -k`
掩盖证书链或主机名错误。当前保留 `9178` 明文兼容端口，因此暂不启用 HSTS；非 80
端口在 HSTS 升级时会保留端口，可能把 `http:9178` 错升级为没有 TLS 的 `https:9178`。

## 运维常用命令（服务器）

```bash
sudo systemctl status career-platform     # 后端状态
sudo journalctl -u career-platform -n 100  # 后端日志
sudo systemctl restart career-platform     # 重启后端
sudo nginx -t && sudo systemctl reload nginx
```

## 配置 AI 能力（可选）

数字员工/智能问答依赖 DeepSeek 或 Kimi 的 API Key。在服务器编辑 `backend/.env` 追加：

```
DEEPSEEK_API_KEY=sk-xxxxxx
# 或
KIMI_API_KEY=sk-xxxxxx
```

然后 `sudo systemctl restart career-platform`。未配置时平台其余功能正常，仅 AI 对话不可用。

## 端口放行

对外端口 `9443` 与兼容重定向端口 `9178` 均需在**腾讯云控制台 → 轻量应用服务器 → 防火墙（安全组）**中放行。
如需更换入口，需同步修改 `server_update.sh` 里的 `PUBLIC_HOST` / `HTTPS_PORT`
与证书路径，再更新 DNS、防火墙和 CareerLoop 的公网护照地址；脚本每次都会重写
Nginx 站点，不需要手动删除旧配置。
