# 管理员本机转发助手（Relay Agent）

## 这是什么

部分政府/门户网站会按 IP 段屏蔽云服务器，导致数据采集在服务器上频繁"网络不可达"，
但用管理员自己家里/办公室的网络访问是正常的。这个小脚本运行在管理员本机，通过
WebSocket 常驻连接后端；当服务器直连目标站点在网络层被屏蔽时，后端会把"帮我抓一下
这个 URL"的任务发给当前在线的这个脚本，脚本用本机的真实出口 IP 发起一次普通的 HTTP
GET 请求，并把结果传回后端。

**边界（如实说明）**：只做纯 HTTP GET 转发，不代理任意流量，不是通用代理/加速服务；
不在本机跑无头浏览器，抓回的是未渲染的原始 HTML（多数政府网站是服务端渲染，够用）。
只有这个脚本在线时，服务器才会走这条路；离线时系统行为和现在完全一致。

## 安装

需要 Python 3.9+。

```bash
cd tools/relay_agent
python -m venv venv
# Windows: venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
```

## 配置

1. 用管理员账号登录后台，进入"系统设置"页，找到"本机转发助手"卡片，点击
   "生成/重置转发令牌"。明文令牌**只会显示一次**，请立即复制。
2. 复制 `.env.example` 为 `.env`：

```bash
copy .env.example .env
```

3. 编辑 `.env`，填入：
   - `RELAY_SERVER_URL`：`wss://api.careerloop.top:9443/ws/relay-agent`
   - `RELAY_TOKEN`：上一步复制的令牌

   线上证书由受信任 CA 签发，`INSECURE_SKIP_VERIFY` 必须保持 `false`。如果本机
   旧 `.env` 仍使用服务器 IP 或 `true`，请一并改掉，不能依靠跳过证书校验连接生产环境。

`.env` 不会被提交到 git（已在项目 `.gitignore` 中忽略），令牌只保存在本机。

## 运行

```bash
python agent.py
```

正常连接后会打印类似：

```
[auth] 已连接，助手名：ADMIN-PC
```

保持这个窗口/进程运行即可。断线会自动重连（指数退避）。在设置页的"本机转发助手"
卡片可以看到在线状态。

## 开机自启（可选，Windows）

用"任务计划程序"（Task Scheduler）创建一个基本任务：
- 触发器：用户登录时
- 操作：启动程序，程序为 `venv\Scripts\python.exe`，参数为 `agent.py` 的完整路径，
  "起始于"填 `tools\relay_agent` 目录
- 建议同时勾选"不管用户是否登录都要运行"或"只在网络可用时启动"视需求而定

也可以简单地把 `python agent.py` 写进一个 `.bat` 文件，放进
`shell:startup`（Win+R 输入并回车）对应的文件夹里。

## 常见问题

- **认证失败**：令牌可能已在设置页被"重置"过（重置会让旧令牌立即失效），重新生成一份
  填入 `.env` 即可。
- **一直显示离线**：检查服务器地址/端口（9443）是否可从本机访问，检查 `.env` 里的
  `RELAY_SERVER_URL` 是否正确（注意是 `wss://`，不是 `https://`）。
- **抓到的内容不完整**：如果目标站点强依赖 JS 客户端渲染，纯 HTTP 抓取可能拿不到全部
  内容，这是本工具的已知限制（如实说明，不会假装抓取成功）。
