# 部署说明（云服务器）

平台已部署在腾讯云服务器，采用 **Nginx 静态托管前端 + 反向代理 FastAPI 后端** 的形态，
后端由 **systemd** 守护，数据库默认 **SQLite**（零配置、与服务器现有 MySQL 隔离）。

## 访问地址

| 端 | 地址 |
|----|------|
| 学生端（用户） | `http://43.138.240.228:9178/` |
| 管理端 | `http://43.138.240.228:9178/admin/` |
| 后端 API 文档 | `http://43.138.240.228:9178/docs` |

默认账号：`admin / admin123`（管理员）、`zhangsan / 123456`（普通用户）。

## 架构

```
公网:9178 ──> Nginx ┬─ /            -> user_frontend/dist   (学生端)
                    ├─ /admin/      -> admin_frontend/dist  (管理端, base=/admin/)
                    ├─ /api/  ──┐
                    └─ /ws/   ──┴──> 127.0.0.1:9100  (FastAPI, systemd 守护)
                                          └── SQLite: backend/career_platform.db
```

- 端口选择：后端内部 `9100`，对外 `9178`（均避开服务器上已有服务）。
- 该 Nginx 站点是**独立新增**的，不影响服务器上其它项目（careerloop / news 等）。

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

`server_update.sh` 幂等：首次会自动加 swap、建 venv、初始化数据库、写 systemd 与 nginx 配置；之后只重建+重启。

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

对外端口 `9178` 需在**腾讯云控制台 → 轻量应用服务器 → 防火墙（安全组）**中放行（当前已放行）。
如需更换对外端口，改 `server_update.sh` 里的 `PUBLIC_PORT` 并删除 `/etc/nginx/sites-available/career-platform` 后重跑。
