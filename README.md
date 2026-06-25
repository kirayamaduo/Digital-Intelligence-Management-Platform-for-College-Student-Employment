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
- **分析层**: 3 个 AI 数字员工（政策解读/数据分析/安全审核）基于 DeepSeek API
- **展示层**: 管理端（数据运维）+ 用户端（求职浏览）

---

## 🏗️ 技术栈

| 层 | 技术 |
|------|------|
| **后端** | Python 3.13 + FastAPI + SQLAlchemy (async) + SQLite/MySQL |
| **管理前端** | Vue 3 + TypeScript + Pinia + Element Plus + ECharts |
| **用户前端** | Vue 3 + TypeScript + Pinia + WebSocket |
| **AI** | DeepSeek API (OpenAI 兼容格式) + LLM Service 分发层 |
| **爬虫** | httpx + BeautifulSoup4 + 异步并发 |
| **数据管道** | ODS → DWD → DWS 三层数仓架构 |
| **实时通信** | WebSocket (房间广播 + 机器人对话) |
| **设计** | 新中式极简风：暖纸色系 + 衬线字体 + 无圆角 + 朱红强调色 |
| **部署** | Vite + Uvicorn，单机可运行 |

---

## 🚀 快速启动

### 前置条件

- Python 3.12+
- Node.js 22+
- （可选）DeepSeek / OpenAI API Key（用于 AI 对话）

### 1. 启动后端

```bash
cd backend

# 创建虚拟环境
python -m venv .venv
source .venv/bin/activate      # Linux/Mac
source .venv/Scripts/activate   # Windows Git Bash

# 安装依赖
pip install -r requirements.txt

# 初始化数据（用户/Agent/频道/规则/岗位）
python seed.py

# 启动服务
python -m uvicorn app.main:app --host 0.0.0.0 --port 9000 --reload
```

### 2. 启动管理前端

```bash
cd admin_frontend
npm install
npm run dev    # 默认 http://localhost:5173
```

### 3. 启动用户前端

```bash
cd user_frontend
npm install
npm run dev    # 默认 http://localhost:5180
```

### 4. 访问

| 服务 | 地址 | 默认账号 |
|------|------|----------|
| 用户端 | http://localhost:5180 | 注册即可 |
| 管理端 | http://localhost:5173 | admin / admin123 |
| API 文档 | http://localhost:9000/docs | — |

---

## 🗂️ 项目结构

```
CareerPlan/
├── backend/                         # FastAPI 后端
│   ├── app/
│   │   ├── ai/llm_service.py        # LLM 分发服务 (DeepSeek/Kimi)
│   │   ├── api/v1/                  # 10 个 API 路由模块
│   │   │   ├── auth.py              # JWT 双Token认证
│   │   │   ├── users.py             # 用户管理
│   │   │   ├── agents.py            # 数字员工 CRUD + 对话
│   │   │   ├── chat.py              # 频道/消息/成员管理
│   │   │   ├── dashboard.py         # 统计概览/趋势/地域
│   │   │   ├── datacollection.py    # 数据源/采集任务/清洗
│   │   │   ├── cleaning_rules.py    # 清洗规则 CRUD + AI助手
│   │   │   ├── moderation.py        # 内容审核
│   │   │   ├── recommend.py         # 频道智能推荐
│   │   │   └── admin.py             # 系统设置
│   │   ├── collectors/scraper.py    # 爬虫引擎 (5种数据源)
│   │   ├── services/
│   │   │   ├── cleaner.py           # 数据清洗函数（旧版）
│   │   │   ├── rules_engine.py      # 规则引擎（新版，DB驱动）
│   │   │   └── ws_manager.py        # WebSocket 连接管理器
│   │   ├── models/models.py         # 11 张 ORM 表
│   │   └── main.py                  # 应用入口 + WS端点
│   ├── seed.py                      # 生产环境初始化脚本
│   └── requirements.txt
│
├── admin_frontend/                  # 管理端 Vue3 前端
│   └── src/
│       ├── layouts/AdminLayout.vue  # 侧边栏布局
│       ├── views/                   # 9 个管理页面
│       │   ├── dashboard/           # 数智概览 (ECharts)
│       │   ├── users/               # 用户管理
│       │   ├── agents/              # 数字员工
│       │   ├── chat/                # 讨论群组 (WS)
│       │   ├── datacollection/      # 数据采集
│       │   ├── cleaning/            # 数据清洗 (规则引擎+AI)
│       │   ├── review/              # 内容审核
│       │   ├── settings/            # 系统设置
│       │   └── auth/                # 登录/注册
│       └── styles/main.css          # 新中式极简设计系统
│
├── user_frontend/                   # 用户端 Vue3 前端 🆕
│   └── src/
│       ├── layouts/UserLayout.vue   # 顶部导航+底部Tab
│       └── views/
│           ├── home/                # 发现页 (统计+快捷入口)
│           ├── jobs/                # 岗位浏览 (筛选+详情)
│           ├── ai/                  # AI 对话 (Agent选择)
│           ├── channels/            # 频道列表 + WS聊天
│           ├── profile/             # 个人中心 + 编辑画像
│           └── auth/                # 登录/注册
│
└── README.md
```

---

## 🌐 数据流架构

```
┌─────────────────────────────────────────────────────────────┐
│                      数据采集层                               │
│  [政府网站]──┐                                               │
│  [招聘平台]──┼──→ httpx + BeautifulSoup → OddsCollectedRecord│
│  [技术社区]──┘                        (ODS原始数据)           │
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
│              DwdJobPost (DWD明细数据)                          │
└─────────────────────────────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────────┐
│                      应用展示层                               │
│  ┌─────────────┐    ┌─────────────┐                         │
│  │  管理端      │    │  用户端      │                         │
│  │  :5173      │    │  :5180      │                         │
│  │  数据运维    │    │  岗位浏览    │                         │
│  │  规则配置    │    │  AI咨询     │                         │
│  │  审核管理    │    │  频道互动    │                         │
│  │  系统设置    │    │  个人画像    │                         │
│  └─────────────┘    └─────────────┘                         │
└─────────────────────────────────────────────────────────────┘
```

---

## 🤖 数字员工

| Agent | 角色 | 能力 |
|-------|------|------|
| 政策解读专员 | 📜 就业政策专家 | 考研/考公/落户/创业补贴政策解读 |
| 就业数据分析员 | 📊 市场分析师 | 行业趋势/薪资统计/城市对比 |
| 安全审核员 | 🛡️ 安全审核专家 | 聊天内容安全审核 (管理端) |

用户在群聊中 `@机器人名 问题` 即可触发 AI 回复。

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
| 数字员工 | 3 | 政策解读/数据分析/安全审核 |
| 数据源 | 9 | 政府网站 + V2EX + GitHub + 招聘平台 |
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
注册 → 完善画像(专业/城市/岗位/阶段)
↓
发现页 → 岗位浏览(筛选+详情+页签分类)
       → AI咨询(选择Agent精准提问)
       → 频道参与(加入/聊天/@机器人)
↓
画像更新 → 频道匹配重新计算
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

## 📝 License

MIT License

---

<div align="center">
  <sub>Built with ❤️ for college students' career development</sub>
</div>
