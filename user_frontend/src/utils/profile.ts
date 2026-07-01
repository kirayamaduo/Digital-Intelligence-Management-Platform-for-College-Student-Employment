// 画像完整度：按“对推荐/问数/匹配的价值”加权，前后台口径统一。

export interface ProfileLike {
  nickname?: string
  username?: string
  major?: string
  target_city?: string
  current_stage?: string
  target_position?: string
  skills?: string[] | string | null
}

export interface CompletenessItem {
  key: string
  label: string
  filled: boolean
  weight: number
  ratio: number // 0~1，技能可为部分完成
  benefit: string
}

function skillCount(skills: ProfileLike['skills']): number {
  if (Array.isArray(skills)) return skills.filter(Boolean).length
  if (typeof skills === 'string') return skills.split(',').map(s => s.trim()).filter(Boolean).length
  return 0
}

export function completenessChecklist(user: ProfileLike | null | undefined): CompletenessItem[] {
  const u = user || {}
  const sc = skillCount(u.skills)
  const skillRatio = Math.min(sc, 3) / 3
  return [
    {
      key: 'target_position',
      label: '目标岗位',
      filled: !!u.target_position,
      weight: 22,
      ratio: u.target_position ? 1 : 0,
      benefit: '推荐、岗位匹配与模拟面试的核心依据',
    },
    {
      key: 'skills',
      label: '技能关键词',
      filled: sc > 0,
      weight: 22,
      ratio: skillRatio,
      benefit: '让 AI 更懂你的能力，问数与推荐更精准（建议 3 个以上）',
    },
    {
      key: 'target_city',
      label: '意向城市',
      filled: !!u.target_city,
      weight: 18,
      ratio: u.target_city ? 1 : 0,
      benefit: '岗位与就业政策会按城市为你筛选',
    },
    {
      key: 'major',
      label: '专业方向',
      filled: !!u.major,
      weight: 15,
      ratio: u.major ? 1 : 0,
      benefit: '匹配相关专业的数据、岗位与政策',
    },
    {
      key: 'current_stage',
      label: '当前阶段',
      filled: !!u.current_stage,
      weight: 13,
      ratio: u.current_stage ? 1 : 0,
      benefit: '区分实习/校招/考研，内容更贴合你的处境',
    },
    {
      key: 'nickname',
      label: '昵称',
      filled: !!(u.nickname || u.username),
      weight: 10,
      ratio: (u.nickname || u.username) ? 1 : 0,
      benefit: '社区交流与好友中展示的名字',
    },
  ]
}

export function computeCompleteness(user: ProfileLike | null | undefined): number {
  const items = completenessChecklist(user)
  const total = items.reduce((s, i) => s + i.weight, 0)
  const got = items.reduce((s, i) => s + i.weight * i.ratio, 0)
  return total ? Math.round((got / total) * 100) : 0
}

export function nextProfileTip(user: ProfileLike | null | undefined): string {
  const missing = completenessChecklist(user)
    .filter(i => i.ratio < 1)
    .sort((a, b) => b.weight - a.weight)[0]
  if (!missing) return '画像已可支撑推荐与问答'
  return `补「${missing.label}」，${missing.benefit}`
}
