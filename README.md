<div align="center">

# 数智职导 · 大学生就业数据平台

**Digital Intelligence Management Platform for College Student Employment**

<br>

FastAPI + Vue3 + AI · 新中式极简设计

[![GitHub](https://img.shields.io/badge/GitHub-kirayamaduo-blue)](https://github.com/kirayamaduo/Digital-Intelligence-Management-Platform-for-College-Student-Employment)
[![Gitee](https://img.shields.io/badge/Gitee-ding__o__hong-red)](https://gitee.com/ding_o_hong/CareerPlan)

</div>

---

## 📋 项目概述

面向大学生的智能化就业数据平台，提供**岗位数据采集 → 智能清洗 → AI 分析 → 用户端展示**的完整闭环。

- **采集层**: 爬虫引擎定时从政府网站、招聘平台、技术社区抓取数据
- **清洗层**: 规则引擎 + AI 辅助的数据标准化管道（薪资量化、城市归一、分类分级）
- **分析层**: AI 数字员工（政策解读/数据分析/安全审核 + 简历/面试/规划/城市薪资）基于 DeepSeek，通过受控技能 function calling 查库作答
- **展示层**: 管理端（数据运维）+ 用户端（资讯/问数/数字员工/群聊单聊/推荐/画像）

---

## 🏗️ 技术栈

| 层 | 技术 |
|------|------|
| **后端** | Python 3.13 + FastAPI + SQLAlchemy (async) + SQLite |
| **管理前端** | Vue 3 + TypeScript + Pinia + Element Plus + ECharts |
| **用户前端** | Vue 3 + TypeScript + Pinia + WebSocket |
| **AI** | DeepSeek API (OpenAI 兼容格式) + LLM Service 分发层 + LangChain 记忆增强 |
| **爬虫** | httpx + BeautifulSoup4 + 异步并发 |
| **数据管道** | ODS → DWD → DWS 三层数仓架构 |
| **实时通信** | WebSocket (房间广播 + 机器人对话) |
| **设计** | 新中式极简风：暖纸色系 + 衬线字体 + 无圆角 + 朱红强调色 |
| **部署** | Vite + Uvicorn，单机可运行 |

---

## 🚀 快速启动

### 前置条件

| 工具 | 版本要求 | 验证命令 |
|------|----------|----------|
| Python | 3.12+ | `python --version` |
| Node.js | 22+ | `node --version` |
| npm | 10+ | `npm --version` |

> 💡 什么都不用配。没有 API Key 也能跑——AI 对话会自动降级为演示模式。

---

### 👇 方式一：一键启动（推荐）

**Windows 用户**：双击项目根目录的 `start.bat`，自动完成以下全部步骤。

- 检查 Python / Node.js / npm 是否可用
- 自动创建后端 `.env`，默认使用 SQLite：`sqlite+aiosqlite:///./career_platform.db`
- 自动创建虚拟环境、安装依赖、初始化数据库
- 自动释放并重启 `9000` / `5173` / `5174` 三个服务端口，避免重复启动时端口占用
- 启动后端、管理端、用户端，并执行后端健康检查

如需启用真实 AI 回复，双击 `setup_api_key.bat` 填写 DeepSeek / Kimi Key；也可以命令行执行：

```bat
setup_api_key.bat <deepseek_key> <kimi_key>
```

**Mac / Linux 用户**：手动执行下面三个步骤（只需 2 分钟）。

---

### 👇 方式二：分步启动

#### 1. 启动后端

```bash
cd backend

# 创建虚拟环境（仅第一次）
python -m venv .venv
source .venv/Scripts/activate    # Windows Git Bash
# source .venv/bin/activate      # Mac / Linux

# 安装依赖（仅第一次）
pip install -r requirements.txt -q

# 首次运行需初始化数据库（创建管理员账号、频道、岗位数据等）
# seed.py 不依赖后端运行，直接写入 SQLite
python seed.py --quick

# 启动 API 服务
python -m uvicorn app.main:app --host 0.0.0.0 --port 9000 --reload
```

#### 2. 启动管理前端

```bash
cd admin_frontend

# 安装依赖（仅第一次）
npm install

# 启动开发服务器
npx vite --host 0.0.0.0 --port 5173
```

#### 3. 启动用户前端

```bash
cd user_frontend

# 安装依赖（仅第一次）
npm install

# 启动开发服务器
npx vite --host 0.0.0.0 --port 5174
```

---

### ✅ 验证服务

```bash
# 确认三个端口都在运行
curl -s -o /dev/null -w "后端: HTTP %{http_code}" http://localhost:9000/health   && echo
curl -s -o /dev/null -w "管理端: HTTP %{http_code}" http://localhost:5173/  && echo
curl -s -o /dev/null -w "用户端: HTTP %{http_code}" http://localhost:5174/  && echo
```

### 🌐 访问地址

| 服务 | 地址 | 默认账号 |
|------|------|----------|
| **用户端** | http://localhost:5174 | 注册即可使用 |
| **管理端** | http://localhost:5173 | `admin / admin123` |
| **API 文档** | http://localhost:9000/docs | — |

> 用户端和管理端可同时使用，共享同一套后端数据。

### 🔑 预设账号

| 账号 | 密码 | 角色 | 画像 |
|------|------|------|------|
| `admin` | `admin123` | 管理员 | 计算机·成都·前端 |
| `zhangsan` | `123456` | 普通用户 | 软件工程·成都·Java后端 |
| `lisi` | `123456` | 普通用户 | 电子信息·绵阳·嵌入式 |
| `wangwu` | `123456` | 普通用户 | 计科·成都·产品经理 |
| `zhaoliu` | `123456` | 普通用户 | 数学·重庆·数据科学 |
| `sunqi` | `123456` | 普通用户 | 英语·成都·运营 |

### ⚙️ 可选配置

| 环境变量 | 说明 | 默认值 |
|----------|------|--------|
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥（用于 AI 对话） | — |
| `KIMI_API_KEY` | Kimi API 密钥（备选 LLM） | — |
| `DATABASE_URL` | 数据库连接 | `sqlite+aiosqlite:///./career_platform.db` |
| `SECRET_KEY` | JWT 签名密钥 | 自动生成 |

> 不配置 API Key 时，AI 功能（数字员工对话、智能问数）会自动降级为演示模式，不影响其他功能使用。

---

## 📌 产品现状文档

当前产品结构、近期更新、技术栈、开源资源、部署状态和后续路线统一维护在：

- `docs/产品现状与更新日志.md`

每完成一轮产品迭代，都应同步更新这份文档。

---

## 🗂️ 项目结构

```
CareerPlan/
├── backend/                         # FastAPI 后端
│   ├── app/
│   │   ├── ai/llm_service.py        # LLM 分发服务 (DeepSeek/Kimi)
│   │   ├── ai/agent_memory_service.py # LangChain 记忆 + 群聊上下文注入
│   │   ├── api/v1/                  # 12 个 API 路由模块
│   │   │   ├── auth.py              # JWT 双Token认证 + 画像(含 skills)
│   │   │   ├── users.py             # 用户管理（管理员）
│   │   │   ├── agents.py            # 数字员工 CRUD + 对话(function calling)
│   │   │   ├── chat.py              # 群组/消息/成员（单聊已从公共列表排除）
│   │   │   ├── dashboard.py         # 统计概览/趋势/地域（管理员）
│   │   │   ├── datacollection.py    # 数据源/采集任务/清洗
│   │   │   ├── cleaning_rules.py    # 清洗规则 CRUD + AI助手
│   │   │   ├── moderation.py        # 内容审核
│   │   │   ├── recommend.py         # 讨论组智能推荐
│   │   │   ├── query.py             # 智能问数（受控只读 SQL）+ 我的问数历史
│   │   │   ├── portal.py            # 🆕 用户门户：资讯/概览/单聊/相似同学推荐
│   │   │   └── admin.py             # 系统设置
│   │   ├── collectors/scraper.py    # 多源爬虫引擎 (API/RSS/静态页/通用岗位页)
│   │   ├── services/
│   │   │   ├── cleaner.py           # 数据清洗函数（旧版）
│   │   │   ├── rules_engine.py      # 规则引擎（新版，DB驱动）
│   │   │   └── ws_manager.py        # WebSocket 连接管理器
│   │   ├── models/models.py         # 11 张 ORM 表
│   │   └── main.py                  # 应用入口 + WS端点
│   ├── tests/                       # 自检/集成/演示脚本
│   ├── seed.py                      # 生产环境初始化脚本
│   └── requirements.txt
│
├── admin_frontend/                  # 管理端 Vue3 前端
│   └── src/
│       ├── layouts/AdminLayout.vue  # 侧边栏布局
│       ├── views/                   # 9 个管理页面
│       │   ├── dashboard/           # 数智概览 (ECharts, 颜色 token 化)
│       │   ├── users/               # 用户管理
│       │   ├── agents/              # 数字员工
│       │   ├── chat/                # 讨论群组 (WS)
│       │   ├── datacollection/      # 数据采集
│       │   ├── cleaning/            # 数据清洗 (规则引擎+AI)
│       │   ├── review/              # 内容审核
│       │   ├── settings/            # 系统设置
│       │   └── auth/                # 登录/注册
│       ├── utils/chartTheme.ts      # ECharts 颜色从 CSS token 派生
│       └── styles/main.css          # 新中式极简设计系统
│
├── user_frontend/                   # 用户端 Vue3 前端 🆕（左侧栏，复用 admin 设计系统，严格接真实 API）
│   └── src/
│       ├── layouts/UserLayout.vue   # 左侧固定栏布局（与 AdminLayout 同构）
│       ├── api/ stores/ router/     # axios 封装 / Pinia auth / hash 路由
│       ├── utils/chartTheme.ts      # 问数图表配色（CSS token 派生）
│       ├── styles/main.css          # 复用管理端设计令牌 + 用户端组件样式
│       └── views/
│           ├── home/                # 就业资讯（政策/岗位/资讯，portal）
│           ├── query/               # 智能问数（受控 SQL + 图表/表格 + 历史）
│           ├── agents/              # 数字员工对话（function calling）
│           ├── chat/                # 讨论交流（群聊/单聊 tab + WS + @数字员工）
│           ├── recommend/           # 智能推荐（相似同学 + 讨论组）
│           ├── profile/             # 个人画像（专业/城市/岗位/阶段/技能）
│           └── auth/                # 登录/注册
│
├── docs/
│   ├── *.md                         # 需求、评审与说明文档
│   └── prototypes/user/             # 用户端静态 HTML 原型（设计评审用）
├── start.bat / start.sh             # 一键启动脚本
├── setup_api_key.bat / setup_api_key.sh # API Key 配置脚本
└── README.md
```

---

## 🌐 数据流架构

```
┌─────────────────────────────────────────────────────────────┐
│                      数据采集层                               │
│  [政府网站]──┐                                               │
│  [招聘平台]──┼──→ httpx + BeautifulSoup → OddsCollectedRecord│
│  [RSS/API]───┤                        (ODS原始数据)           │
│  [技术社区]──┘                                               │
└─────────────────────────────────────────────────────────────┘
                     │ 自动清洗钩子
                     ▼
┌─────────────────────────────────────────────────────────────┐
│                      数据清洗层                               │
│  规则引擎 (18条默认规则)                 AI 清洗助手           │
│  ├─ replace: 成都市→成都                ├─ 分析数据质量        │
│  ├─ regex:   招聘前缀清理                ├─ 建议清洗规则        │
│  ├─ map:     城市别名映射                └─ 批量智能清洗        │
│  └─ remove:  公司后缀清理                                     │
│                     │                                          │
│                     ▼                                          │
│              DwdJobPost / DwdCareerArticles (DWD明细数据)       │
└─────────────────────────────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────────┐
│                      应用展示层                               │
│  ┌─────────────┐    ┌─────────────┐                         │
│  │  管理端      │    │  用户端      │                         │
│  │  :5173      │    │  :5174      │                         │
│  │  数据运维    │    │  岗位浏览    │                         │
│  │  规则配置    │    │  AI咨询     │                         │
│  │  审核管理    │    │  频道互动    │                         │
│  │  系统设置    │    │  个人画像    │                         │
│  └─────────────┘    └─────────────┘                         │
└─────────────────────────────────────────────────────────────┘
```

---

## 🤖 数字员工

**默认数字员工（后端启动自动补齐，无需手工 seed）**

后端每次启动会调用 `app/ai/default_agents.py` 的 `ensure_default_agents()`：按名称检查、
缺失则补齐（只新增、不改不删），因此旧库升级后这些数字员工会自动出现在「数字员工」页。

| Agent | 角色 | 绑定技能 |
|-------|------|----------|
| 政策解读专员 | policy_analyst | query_career_data, extract_keywords |
| 就业数据分析员 | data_analyst | query_career_data |
| 安全审核员 | safety_auditor | analyze_message_safety |
| 简历优化顾问 | resume_advisor | query_career_data, extract_keywords |
| 面试辅导教练 | interview_coach | query_career_data |
| 职业规划师 | career_planner | query_career_data |
| 城市与薪资参谋 | city_salary_advisor | query_career_data |
| 资料查询员 | data_fetcher | request_site_crawl, query_career_data |

数字员工通过受控技能（function calling）访问数据库/执行受控爬取，而非自由编造答案；
用户在群聊中 `@机器人名 问题` 即可触发 AI 回复，**可同时 @ 多个**（见下「多 Agent 协作」）。

### LangChain 记忆增强

当前数字员工已接入 LangChain 记忆层：

- **短期对话记忆**：按 `agent + user + room` 维度保存最近多轮对话，支持连续追问
- **群聊上下文抓取**：在群聊 `@数字员工` 时，自动读取当前房间最近消息并注入上下文
- **用户画像注入**：自动携带专业、目标城市、目标岗位、阶段、技能等画像信息
- **技能保留**：继续支持原有 function calling 工具，如 `query_career_data`、`extract_keywords`
- **本地自检**：运行 `python tests/check_agent_memory.py` 可验证上下文注入与记忆累积

### 模型管理（可在管理端切换 provider/模型）

- **持久化设置**：管理端「系统设置」改的 provider（DeepSeek / Kimi）和模型名存入 `system_settings` 表（`app/core/runtime_settings.py`），**重启不丢、保存即生效**。
- **动态路由**：`llm_service` 调用时读取当前 provider，模型解析优先级为「Agent.model（与 provider 匹配时）> 设置里的模型名 > provider 默认」，因此每个数字员工可用不同模型，跨 provider 不匹配会自动回退默认。
- **Key 只走环境变量**：API Key 仅从 `.env`/环境变量读取，管理端只显示「已配置/未配置」，不回显、不接收明文。用 `setup_api_key.bat`(Windows) / `setup_api_key.sh`(macOS/Linux) 配置 `DEEPSEEK_API_KEY` / `KIMI_API_KEY`。
- **未配置对应 Key 时**自动回退演示回复，不报错。
- 自检：`python tests/check_model_config.py`（设置持久化 + provider/模型解析 + demo 回退）。

### 混合推荐 + 轻量向量库

- **零配置向量库** `app/ai/vector_store.py`：jieba 分词 + 哈希向量 + 纯 Python 余弦（无 numpy/外部 embedding，离线可跑），向量落 `vector_records` 表。
- **混合推荐**：`/api/v1/portal/recommended-users` 用 `0.6 × 规则分 + 0.4 × 向量语义相似度` 排序，能捕捉「不完全相等但画像相近」的同学；画像更新自动写向量。

### 采集来源与边界（务实说明）

爬虫不写死选择器，按站点能力分层处理：

- **真实可抓的实时来源**：RemoteOK（公共 JSON API，实时远程岗位）、We Work Remotely（官方 RSS）、Python.org Jobs（静态列表）、Hacker News（Algolia API 招聘线索）、V2EX 酷工作、GitHub Trending、arXiv（官方 Atom API，AI/CS 资讯）。
- **国内真实源（实测可用）**：中国政府网、教育部、科技部、国家统计局 RSS、中国教育考试网、学信网、国家大学生就业服务平台、研招网、四川省教育厅、四川省人社厅、北京市人社局、广东省教育厅、重庆市人社局、清华/川大/华科等高校就业网；默认国内源可运行 `python tests/check_crawl_cn.py` 验证。
- **任意静态招聘页**：抓取正文后用 **LLM 智能抽取**结构化岗位（title/company/city/salary…），无 key 时退化为正则兜底。
- **Boss直聘 / 拉勾 等**：需要登录 + JS 渲染 + 风控验证码，服务器端直接 GET 只能拿到空壳/验证页。系统会**识别为反爬并如实反馈**（状态 failed），**绝不编造数据**。要硬抓这类站点需无头浏览器 + 验证码方案，且违反其 ToS，本项目不做。

### 按需爬取（资料查询员 + 两级安全闸）

用户在「智能问数」页或聊天 `@资料查询员 爬取 https://…` 申请采集未收录网站：

1. **规则安全闸**：拦截非 http(s)、内网/保留 IP、localhost、异常端口（防 SSRF）。
2. **自动判级**：安全审核员 LLM 判 normal/low → 立即受控抓取（保证聊天即时性）；medium/high → 进人工复核队列（管理员 approve/reject）。
3. **受控执行**：复用现有爬虫引擎 → ODS → 岗位清洗入 `DwdJobPost` / 资讯入 `DwdCareerArticles` → 向量索引，全程 `crawl_requests` 表可审计。**不执行 agent 生成的任意代码**。

### 多 Agent 协作（编排者–工人模式）

不是「每个人对同一个问题各答一遍」，而是一支会**分工**的团队（`app/ai/multi_agent.py`）：

1. **规划（首席协调员）**：根据问题 + 各员工能力，把任务拆解并路由给最合适的几位（去重、避免重复劳动）；
2. **执行（专家）**：被选中的员工各自完成分到的子任务，带 LangChain 记忆 + function calling（资料查询员可爬取、数据分析员可查库），顺序执行以兼容 Kimi 等限流较严的 provider；
3. **综合（首席协调员）**：整合各专家产出，去重、印证、必要时指出分歧，给出统一结论。

用法：群聊 `@员工A @员工B 问题` 指定团队；或 `@团队 / @全体 问题` 让协调员**自动组队**（从面向用户的在岗员工里挑选，排除后台审核员）。聊天会先广播「协调员分工」，再依次给出各专家回答与最终综合。

> LLM 调用含限流退避重试；Kimi/DeepSeek 均已实测通过（规划→分工→function calling→综合）。
> 自检脚本统一放在 `backend/tests/`，从 `backend/` 目录运行，如 `python tests/check_features.py`、`tests/check_features_live.py`、`tests/check_model_config.py`、`tests/demo.py`。

---

## 🧹 数据清洗能力

| 维度 | 示例输入 | 清洗后 |
|------|----------|--------|
| 薪资量化 | `15K-25K` / `18000-30000元/月` / `200-300/天` | `15.0-25.0K/月` |
| 城市标准化 | `成都市` / `四川成都` / `蓉` | `成都` |
| 学历标准化 | `大学本科` / `硕士研究生` / `本科及以上` | `本科` / `硕士` |
| 岗位分类 | 标题关键词 → 10 大类 | `前端` / `后端` / `算法` / `数据`... |
| 去重 | 标题+公司+城市 MD5 指纹 | 自动跳过重复 |

---

## 📊 种子数据

执行 `python seed.py` 后自动初始化：

| 数据 | 数量 | 说明 |
|------|------|------|
| 用户 | 6 | admin + 5 个带画像的普通用户 |
| 数字员工 | 8 | 政策解读/数据分析/资料查询/职业规划等 |
| 数据源 | 28 | 政府网站 + 国内高校就业网 + 招聘平台 + RSS/API + 技术社区 |
| 频道 | 8 | 前端/后端/考研/产品/实习/AI/公考/远程 |
| 频道消息 | 18 | 含@机器人的示例对话 |
| 清洗规则 | 18 | 城市/学历/公司/标题标准化规则 |
| ODS 脏数据 | 34 | 模拟真实爬取的各种格式 |
| DWD 岗位 | 38 | 清洗后的标准化岗位数据 |
| 采集趋势 | 30 天 | DWS 层统计 |
| 城市地域 | 8 个 | 含经纬度 |

---

## 🔗 业务闭环

```
注册 → 完善画像(专业/城市/岗位/阶段/技能)
↓
就业资讯 → 政策/岗位/资讯浏览(关键词+城市筛选)
智能问数 → 自然语言→受控只读SQL→图表/表格+中文解释(+我的问数历史)
数字员工 → 选择Agent对话(function calling 查库作答)
讨论交流 → 群聊(加入/@机器人) + 单聊(1:1 私信, WS)
智能推荐 → 相似同学(规则+轻量向量混合)→发起单聊 / 推荐讨论组→加入
↓
画像更新 → 推荐与匹配重新计算
```

---

## 🎨 设计语言

**新中式极简风** (Neo-Chinese Minimalism)

- **配色**: `#FAF9F6` 暖白纸色底 / `#2C2B29` 墨色文 / `#C23B22` 朱红点缀
- **字体**: Noto Serif SC（衬线正文）/ Noto Sans SC（无衬线数据）
- **排版**: 行高 1.8 / 宽大留白 / 无圆角 / 极细 1px 边框
- **元素**: 幽灵按钮 / 文字下划线 / 状态标签

---

## 🔧 环境变量

| 变量 | 说明 | 可选值 |
|------|------|--------|
| `DATABASE_URL` | 数据库连接 | `sqlite+aiosqlite:///./career_platform.db` (默认) |
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 | 用于 AI 对话 |
| `KIMI_API_KEY` | Kimi API 密钥 | 备选 LLM |
| `SECRET_KEY` | JWT 签名密钥 | 自动生成 |

---

## 🧪 测试与自检

```bash
cd backend

# 自检脚本统一在 backend/tests/（从 backend 目录运行）
python tests/check_features.py        # 向量/安全闸/混合推荐/多@
python tests/check_model_config.py    # 模型切换/持久化/demo 回退
python tests/check_agent_memory.py    # LangChain 记忆与上下文注入
python tests/demo.py                  # 完整演示（需 API Key）

# 编译检查后端代码
python -m compileall app -q

# 启动后端后检查健康状态
curl http://localhost:9000/health
```

前端构建检查：

```bash
cd admin_frontend
npm run build

cd ../user_frontend
npm run build
```

---

## 📝 License

MIT License

---

<div align="center">
  <sub>Built with ❤️ for college students' career development</sub>
</div>
