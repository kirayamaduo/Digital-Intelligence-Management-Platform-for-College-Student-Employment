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
    grid: chartGrid(),
  }
}

export function chartGrid(extra: Record<string, unknown> = {}) {
  return {
    left: 44,
    right: 28,
    top: 56,
    bottom: 36,
    containLabel: true,
    ...extra,
  }
}

export function topLegend(data?: string[]) {
  return {
    type: 'scroll',
    top: 4,
    left: 'center',
    data,
    itemWidth: 12,
    itemHeight: 8,
    textStyle: { color: chartColors.textSecondary, fontSize: 12 },
  }
}

export function bottomLegend(data?: string[]) {
  return {
    type: 'scroll',
    bottom: 0,
    left: 'center',
    data,
    itemWidth: 12,
    itemHeight: 8,
    textStyle: { color: chartColors.textSecondary, fontSize: 12 },
  }
}

export function pieSeriesLayout() {
  return {
    radius: ['34%', '58%'],
    center: ['50%', '42%'],
    avoidLabelOverlap: true,
    minAngle: 4,
    label: { show: false },
    labelLine: { show: false },
  }
}
