/* ========================================================
   用户端原型 · 共享脚本
   - 注入左侧栏（复用 admin AdminLayout 结构与几何图标）
   - 设置激活态、顶部页眉、当前日期
   - 提供少量演示用 mock 数据
   纯静态原型：无后端，仅供审阅交互与视觉
   ======================================================== */

const MENU = [
  { path: 'index.html',     label: '就业资讯', icon: '&#x25A0;' },
  { path: 'query.html',     label: '智能问数', icon: '&#x25B2;' },
  { path: 'agents.html',    label: '数字员工', icon: '&#x25C6;' },
  { path: 'chat.html',      label: '讨论交流', icon: '&#x25D8;' },
  { path: 'recommend.html', label: '智能推荐', icon: '&#x25B6;' },
  { path: 'profile.html',   label: '个人画像', icon: '&#x25CB;' },
];

function currentDateText() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  const wd = ['星期日','星期一','星期二','星期三','星期四','星期五','星期六'];
  return `${y} 年 ${m} 月 ${d} 日 · ${wd[now.getDay()]}`;
}

function renderLayout({ active, title, subtitle }) {
  const here = location.pathname.split('/').pop() || 'index.html';
  const navHtml = MENU.map(item => {
    const isActive = (active || here) === item.path;
    return `<a class="nav-item ${isActive ? 'active' : ''}" href="${item.path}">
      <span class="nav-icon">${item.icon}</span>
      <span class="nav-label">${item.label}</span>
    </a>`;
  }).join('');

  const sidebar = `
    <aside class="sidebar">
      <div class="sidebar-brand">
        <h2 class="brand-title">数智管理</h2>
        <p class="brand-subtitle">学生用户中心</p>
      </div>
      <nav class="sidebar-nav">${navHtml}</nav>
      <div class="sidebar-footer">
        <div class="user-info">
          <span class="user-name">林晓 · 同学</span>
          <span class="user-role">普通用户</span>
        </div>
        <a class="btn btn-text btn-sm" href="login.html">退出登录</a>
      </div>
    </aside>`;

  const header = `
    <div class="content-header">
      <div>
        <h1 class="page-title">${title}</h1>
        ${subtitle ? `<div class="page-subtitle">${subtitle}</div>` : ''}
      </div>
      <div class="header-meta"><span class="meta-date">${currentDateText()}</span></div>
    </div>`;

  const root = document.getElementById('app');
  const inner = root.innerHTML;
  root.classList.add('app-layout');
  root.innerHTML = `${sidebar}<main class="main-content">${header}<div class="content-body">${inner}</div></main>`;
}

/* ---------------- 演示 mock 数据 ---------------- */
const MOCK = {
  profile: {
    nickname: '林晓', major: '计算机科学与技术', city: '成都',
    stage: '2026 届 · 求职中', position: '前端开发工程师',
    skills: ['Vue', 'TypeScript', 'ECharts', '数据可视化'],
  },
  feed: {
    policy: [
      { title: '成都市 2026 年高校毕业生就业创业补贴申领指南', summary: '符合条件的毕业生可申领一次性求职创业补贴，线上提交材料，审核周期约 10 个工作日。', source: '成都市人社局', tags: ['成都','补贴','应届'], date: '2026-06-24', hot: true },
      { title: '教育部关于做好 2026 届高校毕业生就业工作的通知', summary: '强调拓宽市场化就业渠道，鼓励基层就业，落实就业服务不断线。', source: '教育部', tags: ['全国','政策'], date: '2026-06-20' },
      { title: '四川省事业单位公开招聘应届毕业生专项公告', summary: '面向 2026 届毕业生设置专项岗位，部分岗位放宽专业限制。', source: '四川省人社厅', tags: ['四川','事业单位'], date: '2026-06-18' },
    ],
    job: [
      { title: '前端开发工程师（应届）· 字节跳动', summary: '负责 Web 端业务开发，要求熟悉 Vue/React，了解工程化与性能优化。', source: '字节跳动', tags: ['成都','前端','15-25K'], date: '2026-06-25', hot: true },
      { title: '数据分析师 · 美团', summary: '面向校招生，需 SQL、Python 基础，有可视化经验优先。', source: '美团', tags: ['成都','数据','12-20K'], date: '2026-06-23' },
      { title: 'Java 后端开发 · 腾讯', summary: '参与后台服务设计与开发，熟悉 Spring、MySQL、分布式基础。', source: '腾讯', tags: ['深圳','后端','18-30K'], date: '2026-06-22' },
    ],
    news: [
      { title: '近一周成都 AI 相关岗位环比增长 12%', summary: '平台采集数据显示，算法、数据、大模型应用类岗位需求持续走高。', source: '平台数智观察', tags: ['趋势','AI'], date: '2026-06-25', hot: true },
      { title: '2026 届毕业生最关注的五个面试问题', summary: '基于讨论群高频话题整理，含项目深挖、薪资沟通等。', source: '平台资讯', tags: ['面试','经验'], date: '2026-06-21' },
    ],
  },
  agents: [
    { id: 1, name: '就业数据分析员', tag: '数据分析', desc: '负责智能问数、趋势比较和统计解释，可调用数据查询技能。', skills: ['query_career_data'], avatar: '析' },
    { id: 2, name: '政策解读专员', tag: '政策解读', desc: '负责政策摘要、标签提取和通俗化解释，帮你看懂复杂文件。', skills: ['extract_keywords','summarize'], avatar: '政' },
  ],
  rooms: [
    { id: 1, name: '成都前端求职群', online: 28, tags: ['成都','前端','2026届'], desc: '相似经历的同学在这里交流' },
    { id: 2, name: '考研上岸交流群', online: 14, tags: ['考研','备考','政策'], desc: '一起备战与上岸经验分享' },
    { id: 3, name: '数据分析方向交流', online: 9, tags: ['数据','SQL','可视化'], desc: '数据岗求职与项目讨论' },
  ],
};

window.UP = { renderLayout, MOCK, currentDateText };
