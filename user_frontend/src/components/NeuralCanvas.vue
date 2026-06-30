<template>
  <canvas
    ref="canvasRef"
    class="neural-canvas"
    :class="[
      `neural-canvas-${variant}`,
      {
        'neural-canvas-interactive': interactive,
        'neural-canvas-globe': globeView,
        'neural-canvas-ambient': ambient,
      },
    ]"
  ></canvas>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

type Variant = 'field' | 'sphere'
type CanvasTheme = 'dark' | 'light' | 'ink'

const props = withDefaults(defineProps<{
  variant?: Variant
  density?: number
  labels?: string[]
  theme?: CanvasTheme
  globeView?: boolean
  interactive?: boolean
  autoRotate?: boolean
  showLabels?: boolean
  ambient?: boolean
  radiusScale?: number
}>(), {
  variant: 'field',
  density: 1,
  labels: () => [],
  theme: 'dark',
  globeView: false,
  interactive: false,
  autoRotate: false,
  showLabels: true,
  ambient: false,
  radiusScale: 0.34,
})

type FieldParticle = {
  x: number
  y: number
  vx: number
  vy: number
  size: number
  tone: number
}

type SphereNode = {
  theta: number
  phi: number
  radius: number
  tone: number
  pulse: number
  labelIndex?: number
}

type SphereTransform = {
  rotY: number
  rotX: number
  radius: number
  cx: number
  cy: number
}

const canvasRef = ref<HTMLCanvasElement>()
let ctx: CanvasRenderingContext2D | null = null
let frame = 0
let width = 0
let height = 0
let dpr = 1
let raf = 0
let resizeObserver: ResizeObserver | null = null
let fieldParticles: FieldParticle[] = []
let sphereNodes: SphereNode[] = []
let sphereLinks: Array<[number, number]> = []

const pointer = {
  x: 0,
  y: 0,
  active: false,
}

const view = {
  userRotY: 0,
  userRotX: -0.42,
  autoRotY: 0,
  zoom: 1,
  dragging: false,
  dragPointerId: -1,
  lastX: 0,
  lastY: 0,
}

const darkPalette = [
  [76, 211, 255],
  [255, 111, 97],
  [255, 204, 102],
  [84, 224, 164],
  [181, 140, 255],
]

const fallbackCssPalette: Array<[number, number, number]> = [
  [63, 81, 181],
  [194, 59, 34],
  [184, 151, 90],
  [123, 141, 110],
  [90, 123, 154],
]

let cssPalette: Array<[number, number, number]> = [...fallbackCssPalette]
let cssLineRgb: [number, number, number] = [44, 43, 41]

/** 整体透明度系数，让球体更淡一些 */
const SPHERE_FAINT = 0.72

function hexToRgb(hex: string): [number, number, number] | null {
  const clean = hex.replace('#', '').trim()
  if (clean.length === 3) {
    return [
      parseInt(clean[0] + clean[0], 16),
      parseInt(clean[1] + clean[1], 16),
      parseInt(clean[2] + clean[2], 16),
    ]
  }
  if (clean.length === 6) {
    return [
      parseInt(clean.slice(0, 2), 16),
      parseInt(clean.slice(2, 4), 16),
      parseInt(clean.slice(4, 6), 16),
    ]
  }
  return null
}

function readCssColors() {
  const el = canvasRef.value ?? document.documentElement
  const styles = getComputedStyle(el)
  const varNames = [
    '--accent-indigo',
    '--accent-vermilion',
    '--accent-gold',
    '--accent-sage',
    '--info',
  ]
  const next = varNames
    .map((name) => hexToRgb(styles.getPropertyValue(name)))
    .filter((rgb): rgb is [number, number, number] => rgb !== null)
  if (next.length >= 3) cssPalette = next

  const line = hexToRgb(styles.getPropertyValue('--text-primary'))
  if (line) cssLineRgb = line
}

function activePalette() {
  if (props.theme === 'ink') {
    return cssPalette.length ? cssPalette : fallbackCssPalette
  }
  if (props.theme === 'light') {
    return cssPalette.length ? cssPalette : fallbackCssPalette
  }
  return darkPalette
}

function color(tone: number, alpha = 1) {
  const palette = activePalette()
  const [r, g, b] = palette[tone % palette.length]
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

function surfaceColor(alpha: number) {
  return props.theme === 'light'
    ? `rgba(250, 249, 246, ${alpha})`
    : `rgba(10, 12, 18, ${alpha})`
}

function textColor(alpha: number) {
  return props.theme === 'light'
    ? `rgba(${cssLineRgb[0]}, ${cssLineRgb[1]}, ${cssLineRgb[2]}, ${alpha})`
    : `rgba(245, 247, 251, ${alpha})`
}

function lineColor(alpha: number) {
  if (props.theme === 'light') {
    return `rgba(${cssLineRgb[0]}, ${cssLineRgb[1]}, ${cssLineRgb[2]}, ${alpha})`
  }
  return `rgba(255, 255, 255, ${alpha})`
}

function random(min: number, max: number) {
  return min + Math.random() * (max - min)
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value))
}

function resize() {
  const canvas = canvasRef.value
  if (!canvas) return
  const rect = canvas.getBoundingClientRect()
  dpr = Math.min(window.devicePixelRatio || 1, 2)
  width = Math.max(1, rect.width)
  height = Math.max(1, rect.height)
  canvas.width = Math.floor(width * dpr)
  canvas.height = Math.floor(height * dpr)
  canvas.style.width = `${width}px`
  canvas.style.height = `${height}px`
  ctx?.setTransform(dpr, 0, 0, dpr, 0, 0)
  readCssColors()
  seed()
}

function seed() {
  if (props.variant === 'sphere') {
    const count = Math.round((props.globeView ? 170 : 210) * props.density)
    const labelCount = props.showLabels ? Math.min(props.labels.length, 10) : 0
    // 用斐波那契球均匀铺点，节点分布更规整，连线更有“网”的质感
    const golden = Math.PI * (3 - Math.sqrt(5))
    sphereNodes = Array.from({ length: count }, (_, index) => {
      const y = 1 - (index / Math.max(1, count - 1)) * 2
      const phi = Math.acos(clamp(y, -1, 1))
      const theta = (golden * index) % (Math.PI * 2)
      return {
        theta,
        phi,
        radius: random(0.93, 1),
        tone: index % activePalette().length,
        pulse: random(0, Math.PI * 2),
        labelIndex: index < labelCount ? index : undefined,
      }
    })

    // 预计算每个节点的最近邻连线，形成随球旋转的稳定网格
    const unit = sphereNodes.map((n) => ({
      x: Math.sin(n.phi) * Math.cos(n.theta),
      y: Math.cos(n.phi),
      z: Math.sin(n.phi) * Math.sin(n.theta),
    }))
    const k = 3
    const seen = new Set<string>()
    sphereLinks = []
    for (let i = 0; i < unit.length; i += 1) {
      const dists: Array<{ j: number; d: number }> = []
      for (let j = 0; j < unit.length; j += 1) {
        if (i === j) continue
        const dot = unit[i].x * unit[j].x + unit[i].y * unit[j].y + unit[i].z * unit[j].z
        dists.push({ j, d: 1 - dot })
      }
      dists.sort((a, b) => a.d - b.d)
      for (let n = 0; n < k && n < dists.length; n += 1) {
        const j = dists[n].j
        const key = i < j ? `${i}-${j}` : `${j}-${i}`
        if (seen.has(key)) continue
        seen.add(key)
        sphereLinks.push([i, j])
      }
    }
    return
  }

  const area = width * height
  const count = Math.min(150, Math.max(42, Math.round(area / 10500 * props.density)))
  fieldParticles = Array.from({ length: count }, (_, index) => ({
    x: random(0, width),
    y: random(0, height),
    vx: random(-0.38, 0.38),
    vy: random(-0.32, 0.32),
    size: random(0.8, 2.1),
    tone: index % activePalette().length,
  }))
}

function getSphereTransform(time: number): SphereTransform {
  if (props.autoRotate && !view.dragging) {
    view.autoRotY += props.globeView ? 0.0018 : 0.0024
  }

  const wobble = props.autoRotate && !view.dragging
    ? Math.sin(time * 0.00014) * (props.globeView ? 0.04 : 0.08)
    : 0

  const baseScale = props.globeView ? 1.08 : props.radiusScale
  const radius = Math.min(width, height) * baseScale * view.zoom
  const cx = props.globeView ? width * 0.54 : width / 2
  const cy = props.globeView ? height * 0.82 : height / 2

  return {
    rotY: view.autoRotY + view.userRotY,
    rotX: view.userRotX + wobble,
    radius,
    cx,
    cy,
  }
}

function drawField(time: number) {
  if (!ctx) return
  ctx.clearRect(0, 0, width, height)

  const maxDistance = Math.min(152, Math.max(94, width / 7))
  for (const particle of fieldParticles) {
    if (pointer.active && !view.dragging) {
      const dx = particle.x - pointer.x
      const dy = particle.y - pointer.y
      const distance = Math.hypot(dx, dy)
      if (distance < 150 && distance > 1) {
        const force = (150 - distance) / 150
        particle.vx += (dx / distance) * force * 0.018
        particle.vy += (dy / distance) * force * 0.018
      }
    }

    particle.x += particle.vx
    particle.y += particle.vy
    particle.vx *= 0.995
    particle.vy *= 0.995

    if (particle.x < -20) particle.x = width + 20
    if (particle.x > width + 20) particle.x = -20
    if (particle.y < -20) particle.y = height + 20
    if (particle.y > height + 20) particle.y = -20
  }

  for (let i = 0; i < fieldParticles.length; i += 1) {
    const a = fieldParticles[i]
    for (let j = i + 1; j < fieldParticles.length; j += 1) {
      const b = fieldParticles[j]
      const distance = Math.hypot(a.x - b.x, a.y - b.y)
      if (distance > maxDistance) continue
      const alpha = (1 - distance / maxDistance) * 0.28
      const gradient = ctx.createLinearGradient(a.x, a.y, b.x, b.y)
      gradient.addColorStop(0, color(a.tone, alpha))
      gradient.addColorStop(1, color(b.tone, alpha * 0.6))
      ctx.strokeStyle = gradient
      ctx.lineWidth = 0.8
      ctx.beginPath()
      ctx.moveTo(a.x, a.y)
      ctx.lineTo(b.x, b.y)
      ctx.stroke()
    }
  }

  for (const particle of fieldParticles) {
    const pulse = 0.35 + Math.sin(time / 620 + particle.x * 0.015) * 0.18
    ctx.fillStyle = color(particle.tone, 0.42 + pulse)
    ctx.shadowColor = color(particle.tone, 0.55)
    ctx.shadowBlur = 14
    ctx.beginPath()
    ctx.arc(particle.x, particle.y, particle.size + pulse, 0, Math.PI * 2)
    ctx.fill()
  }
  ctx.shadowBlur = 0
}

function projectPoint(theta: number, phi: number, rUnit: number, transform: SphereTransform) {
  const nodeRadius = transform.radius * rUnit
  const x0 = Math.sin(phi) * Math.cos(theta + transform.rotY)
  const y0 = Math.cos(phi)
  const z0 = Math.sin(phi) * Math.sin(theta + transform.rotY)
  const y1 = y0 * Math.cos(transform.rotX) - z0 * Math.sin(transform.rotX)
  const z1 = y0 * Math.sin(transform.rotX) + z0 * Math.cos(transform.rotX)
  const scale = 1.08 + z1 * 0.22
  return {
    x: transform.cx + x0 * nodeRadius * scale,
    y: transform.cy + y1 * nodeRadius * scale,
    z: z1,
    scale,
  }
}

function projectNode(node: SphereNode, transform: SphereTransform) {
  const p = projectPoint(node.theta, node.phi, node.radius, transform)
  return {
    x: p.x,
    y: p.y,
    z: p.z,
    scale: p.scale,
    tone: node.tone,
    pulse: node.pulse,
    labelIndex: node.labelIndex,
  }
}

// 绘制随球旋转的经纬线框（meridians + parallels），大幅增加线条层次
function drawWireframe(transform: SphereTransform, ambientFactor: number) {
  if (!ctx) return
  const steps = 48
  const meridians = 14
  const parallels = 9
  ctx.lineWidth = props.theme === 'light' ? 1.6 : 1.4

  const strokePolyline = (pts: Array<{ x: number; y: number; z: number }>) => {
    if (!ctx) return
    for (let i = 0; i < pts.length - 1; i += 1) {
      const a = pts[i]
      const b = pts[i + 1]
      const zAvg = (a.z + b.z) / 2
      const front = (zAvg + 1) / 2
      const base = props.theme === 'light' ? 0.05 : 0.12
      const span = props.theme === 'light' ? 0.11 : 0.22
      const alpha = (base + front * span) * ambientFactor * SPHERE_FAINT
      ctx.strokeStyle = lineColor(Math.max(0.03, alpha))
      ctx.beginPath()
      ctx.moveTo(a.x, a.y)
      ctx.lineTo(b.x, b.y)
      ctx.stroke()
    }
  }

  for (let m = 0; m < meridians; m += 1) {
    const theta = (m / meridians) * Math.PI * 2
    const pts = []
    for (let s = 0; s <= steps; s += 1) {
      const phi = (s / steps) * Math.PI
      pts.push(projectPoint(theta, phi, 1, transform))
    }
    strokePolyline(pts)
  }

  for (let p = 1; p <= parallels; p += 1) {
    const phi = (p / (parallels + 1)) * Math.PI
    const pts = []
    for (let s = 0; s <= steps; s += 1) {
      const theta = (s / steps) * Math.PI * 2
      pts.push(projectPoint(theta, phi, 1, transform))
    }
    strokePolyline(pts)
  }
}

function truncateLabel(label: string) {
  const compact = label.replace(/\s+/g, ' ').trim()
  return compact.length > 10 ? `${compact.slice(0, 10)}...` : compact
}

function drawLabel(point: ReturnType<typeof projectNode>, label: string) {
  if (!ctx) return
  const front = Math.max(0, Math.min(1, (point.z + 0.25) / 1.25))
  if (front <= 0.08) return

  const text = truncateLabel(label)
  ctx.font = '12px "Noto Sans SC", "PingFang SC", sans-serif'
  const paddingX = 8
  const paddingY = 5
  const textWidth = Math.min(112, ctx.measureText(text).width)
  const x = Math.max(8, Math.min(width - textWidth - paddingX * 2 - 8, point.x + 8))
  const y = Math.max(12, Math.min(height - 28, point.y - 18))
  const alpha = 0.34 + front * 0.46

  ctx.strokeStyle = color(point.tone, alpha * 0.72)
  ctx.lineWidth = 0.8
  ctx.beginPath()
  ctx.moveTo(point.x, point.y)
  ctx.lineTo(x, y + 10)
  ctx.stroke()

  ctx.fillStyle = surfaceColor(props.theme === 'light' ? 0.86 : 0.78)
  ctx.strokeStyle = color(point.tone, alpha)
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.roundRect(x, y, textWidth + paddingX * 2, 24, 4)
  ctx.fill()
  ctx.stroke()

  ctx.fillStyle = textColor(0.72 + front * 0.18)
  ctx.fillText(text, x + paddingX, y + paddingY + 12, textWidth)
}

function drawSphere(time: number) {
  if (!ctx) return
  ctx.clearRect(0, 0, width, height)

  const transform = getSphereTransform(time)
  const { cx, cy, radius } = transform
  const ambientFactor = (props.ambient ? 0.86 : 1) * SPHERE_FAINT
  const palette = activePalette()

  const glow = ctx.createRadialGradient(cx, cy - radius * 0.18, 0, cx, cy, radius * 1.85)
  if (props.theme === 'light' || props.theme === 'ink') {
    const [c0, c1, c2] = palette
    glow.addColorStop(0, `rgba(${c0[0]}, ${c0[1]}, ${c0[2]}, ${0.1 * ambientFactor})`)
    glow.addColorStop(0.4, `rgba(${c1[0]}, ${c1[1]}, ${c1[2]}, ${0.05 * ambientFactor})`)
    glow.addColorStop(0.74, `rgba(${c2[0]}, ${c2[1]}, ${c2[2]}, ${0.03 * ambientFactor})`)
    glow.addColorStop(1, 'rgba(0, 0, 0, 0)')
  } else {
    glow.addColorStop(0, `rgba(76, 211, 255, ${0.16 * ambientFactor})`)
    glow.addColorStop(0.36, `rgba(255, 111, 97, ${0.07 * ambientFactor})`)
    glow.addColorStop(0.72, `rgba(84, 224, 164, ${0.035 * ambientFactor})`)
    glow.addColorStop(1, 'rgba(0, 0, 0, 0)')
  }
  ctx.fillStyle = glow
  ctx.fillRect(0, 0, width, height)

  drawWireframe(transform, ambientFactor)

  const allProjected = sphereNodes.map((node) => projectNode(node, transform))

  // 最近邻连线 — 使用 CSS 品牌色，随球体旋转
  for (const [i, j] of sphereLinks) {
    const a = allProjected[i]
    const b = allProjected[j]
    const zAvg = (a.z + b.z) / 2
    const front = (zAvg + 1) / 2
    const alpha = props.theme === 'light'
      ? (0.04 + front * 0.14) * ambientFactor
      : (0.05 + front * 0.28) * ambientFactor
    ctx.strokeStyle = color(a.tone + b.tone, Math.max(0.03, Math.min(0.55, alpha)))
    ctx.lineWidth = 1.4 + front * 0.8
    ctx.beginPath()
    ctx.moveTo(a.x, a.y)
    ctx.lineTo(b.x, b.y)
    ctx.stroke()
  }

  const projected = allProjected.slice().sort((a, b) => a.z - b.z)

  const nodeBoost = props.theme === 'light' ? 1.35 : 1
  for (const point of projected) {
    const front = (point.z + 1) / 2
    const alpha = Math.min(0.72, (0.18 + front * 0.38) * ambientFactor * nodeBoost)
    const size = (props.theme === 'light' ? 1.5 : 1.2) + point.scale * 1.2 + Math.sin(time / 480 + point.pulse) * 0.35
    ctx.fillStyle = color(point.tone, alpha)
    if (front > 0.45) {
      ctx.shadowColor = color(point.tone, 0.5 * ambientFactor)
      ctx.shadowBlur = 9
    } else {
      ctx.shadowBlur = 0
    }
    ctx.beginPath()
    ctx.arc(point.x, point.y, size, 0, Math.PI * 2)
    ctx.fill()
  }
  ctx.shadowBlur = 0

  if (props.showLabels) {
    for (const point of projected) {
      if (point.labelIndex === undefined) continue
      const label = props.labels[point.labelIndex]
      if (label) drawLabel(point, label)
    }
  }

  ctx.shadowBlur = 0
  if (!props.globeView) {
    ctx.strokeStyle = lineColor(0.18 * ambientFactor)
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.arc(cx, cy, radius * 0.84, -Math.PI * 0.14 + time * 0.0004, Math.PI * 0.42 + time * 0.0004)
    ctx.stroke()
  }
}

function tick(time: number) {
  frame += 1
  if (frame % 3 === 0 && props.variant === 'field') {
    for (const particle of fieldParticles) {
      particle.vx += random(-0.012, 0.012)
      particle.vy += random(-0.012, 0.012)
    }
  }

  if (props.variant === 'sphere') drawSphere(time)
  else drawField(time)
  raf = requestAnimationFrame(tick)
}

function updatePointer(event: PointerEvent) {
  const rect = canvasRef.value?.getBoundingClientRect()
  if (!rect) return
  pointer.x = event.clientX - rect.left
  pointer.y = event.clientY - rect.top
  if (!view.dragging) pointer.active = true
}

function resetPointer() {
  if (!view.dragging) pointer.active = false
}

function onPointerDown(event: PointerEvent) {
  if (!props.interactive || props.variant !== 'sphere') return
  view.dragging = true
  view.dragPointerId = event.pointerId
  view.lastX = event.clientX
  view.lastY = event.clientY
  pointer.active = false
  canvasRef.value?.setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent) {
  if (!view.dragging || event.pointerId !== view.dragPointerId) return
  const dx = event.clientX - view.lastX
  const dy = event.clientY - view.lastY
  view.lastX = event.clientX
  view.lastY = event.clientY
  view.userRotY += dx * 0.0065
  view.userRotX = clamp(view.userRotX + dy * 0.0048, -1.15, 0.35)
}

function onPointerUp(event: PointerEvent) {
  if (event.pointerId !== view.dragPointerId) return
  view.dragging = false
  view.dragPointerId = -1
  canvasRef.value?.releasePointerCapture(event.pointerId)
}

function onWheel(event: WheelEvent) {
  if (!props.interactive || props.variant !== 'sphere') return
  event.preventDefault()
  const delta = event.deltaY > 0 ? -0.06 : 0.06
  view.zoom = clamp(view.zoom + delta, props.globeView ? 0.72 : 0.55, props.globeView ? 1.45 : 1.8)
}

onMounted(() => {
  const canvas = canvasRef.value
  if (!canvas) return
  readCssColors()
  ctx = canvas.getContext('2d')
  resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(canvas)
  canvas.addEventListener('pointermove', updatePointer)
  canvas.addEventListener('pointerleave', resetPointer)
  canvas.addEventListener('pointerdown', onPointerDown)
  canvas.addEventListener('pointermove', onPointerMove)
  canvas.addEventListener('pointerup', onPointerUp)
  canvas.addEventListener('pointercancel', onPointerUp)
  canvas.addEventListener('wheel', onWheel, { passive: false })
  resize()
  raf = requestAnimationFrame(tick)
})

onUnmounted(() => {
  cancelAnimationFrame(raf)
  resizeObserver?.disconnect()
  const canvas = canvasRef.value
  if (!canvas) return
  canvas.removeEventListener('pointermove', updatePointer)
  canvas.removeEventListener('pointerleave', resetPointer)
  canvas.removeEventListener('pointerdown', onPointerDown)
  canvas.removeEventListener('pointermove', onPointerMove)
  canvas.removeEventListener('pointerup', onPointerUp)
  canvas.removeEventListener('pointercancel', onPointerUp)
  canvas.removeEventListener('wheel', onWheel)
})
</script>

<style scoped>
.neural-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  pointer-events: none;
}

.neural-canvas-interactive {
  pointer-events: auto;
  touch-action: none;
  cursor: grab;
}

.neural-canvas-interactive:active {
  cursor: grabbing;
}

.neural-canvas-field {
  mix-blend-mode: screen;
}

.neural-canvas-sphere {
  filter: saturate(1.12);
}

.neural-canvas-globe {
  filter: saturate(1.08);
}

.neural-canvas-ambient {
  filter: saturate(1.05);
}
</style>
