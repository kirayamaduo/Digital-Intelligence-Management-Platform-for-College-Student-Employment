/**
 * 从 CSS 设计令牌派生 ECharts 颜色，避免在图表中散落硬编码 hex，
 * 保证图表与“新中式纸媒”配色一致。
 */

function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

export const chartColors = {
  get vermilion() { return cssVar('--accent-vermilion', '#C23B22') },
  get sage() { return cssVar('--accent-sage', '#7B8D6E') },
  get gold() { return cssVar('--accent-gold', '#B8975A') },
  get info() { return cssVar('--info', '#5A7B9A') },
  get success() { return cssVar('--success', '#6B8E5A') },
  get danger() { return cssVar('--danger', '#C23B22') },
  get border() { return cssVar('--border-color', '#E0DFDB') },
  get borderLight() { return cssVar('--border-light', '#EDECE8') },
  get textSecondary() { return cssVar('--text-secondary', '#5A5956') },
  get textTertiary() { return cssVar('--text-tertiary', '#8B8A86') },
}

/** 分类调色板（克制取用强调色） */
export const chartPalette = () => [
  chartColors.vermilion,
  chartColors.sage,
  chartColors.info,
  chartColors.gold,
]

export function chartBaseOption() {
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
  }
}
