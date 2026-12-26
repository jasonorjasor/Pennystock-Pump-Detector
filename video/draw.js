// Small drawing helpers. Everything is a pure function of time, so any frame can be drawn on its own.
export const canvas = document.getElementById('film')
export const g = canvas.getContext('2d')
export const W = 1920, H = 1080
export const SIGN = '#ffc700', INK = '#111', PEN = '#a80b22', GO = '#00a344', PAPER = '#fff', GO_INK = '#03140a'

export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
export const lerp = (a, b, t) => a + (b - a) * t
/** How far through a move we are, from 0 to 1. */
export const at = (t, start, length) => clamp((t - start) / length)
export const out = (x) => 1 - (1 - x) ** 4
export const inOut = (x) => (x < 0.5 ? 8 * x ** 4 : 1 - (-2 * x + 2) ** 4 / 2)
export const pop = (x) => (x <= 0 ? 0 : x >= 1 ? 1 : 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2)
/** A fixed random number from 0 to 1, so shakes and pen wobbles are the same every time. */
export const rand = (n) => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x) }

export function layer(draw, { x = 0, y = 0, scale = 1, turn = 0, alpha = 1 } = {}) {
  if (alpha <= 0 || scale <= 0) return
  g.save()
  g.translate(x, y); g.rotate(turn); g.scale(scale, scale); g.globalAlpha *= alpha
  draw()
  g.restore()
}

export function type(words, x, y, size, { weight = 900, color = INK, align = 'left', font = 'Overpass', track = -0.035, lead = 0.96 } = {}) {
  g.font = `${weight} ${size}px ${font}`
  g.letterSpacing = `${(font === 'Shantell' ? 0 : track) * size}px`
  g.textAlign = align; g.textBaseline = 'alphabetic'; g.fillStyle = color
  words.split('\n').forEach((line, i) => g.fillText(line, x, y + i * size * lead))
}
export function wide(words, size, weight = 900) {
  g.font = `${weight} ${size}px Overpass`; g.letterSpacing = `${-0.035 * size}px`
  return Math.max(...words.split('\n').map((line) => g.measureText(line).width))
}
export function box(x, y, w, h, fill, edge = 0, color = INK) {
  if (fill) { g.fillStyle = fill; g.fillRect(x, y, w, h) }
  if (edge) { g.strokeStyle = color; g.lineWidth = edge; g.lineJoin = 'miter'; g.strokeRect(x, y, w, h) }
}

/** The pen redraws itself eight times a second, like a hand-drawn cartoon. */
const beat = (t) => Math.floor(t * 8)
const lengths = new Map()
export function pen(d, t, start, length = 0.35, { color = PEN, width = 7, seed = 1 } = {}) {
  const done = at(t, start, length)
  if (!done) return
  if (!lengths.has(d)) {
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
    path.setAttribute('d', d)
    lengths.set(d, path.getTotalLength())
  }
  const long = lengths.get(d), n = beat(t) + seed * 31
  g.save()
  g.translate((rand(n) - 0.5) * 2.4, (rand(n + 0.5) - 0.5) * 2.4)
  g.strokeStyle = color; g.lineWidth = width; g.lineCap = g.lineJoin = 'round'
  g.setLineDash([long * done, long * 2])
  g.stroke(new Path2D(d))
  g.restore()
}
export const ring = (x, y, rx, ry = rx) =>
  `M${x + rx} ${y - ry * 0.3}C${x + rx * 0.8} ${y - ry * 1.35} ${x - rx * 1.1} ${y - ry * 1.15} ${x - rx * 1.08} ${y + ry * 0.1}` +
  `C${x - rx} ${y + ry * 1.2} ${x + rx * 1.05} ${y + ry * 1.15} ${x + rx * 1.1} ${y - ry * 0.05}` +
  `C${x + rx * 1.1} ${y - ry * 0.6} ${x + rx * 0.5} ${y - ry * 1.1} ${x - rx * 0.1} ${y - ry * 1.12}`
export function arrow(x1, y1, x2, y2, bend = 0.16, barb = 26) {
  const mx = (x1 + x2) / 2 - (y2 - y1) * bend, my = (y1 + y2) / 2 + (x2 - x1) * bend
  const a = Math.atan2(y2 - my, x2 - mx)
  const tip = (turn) => `M${x2} ${y2}L${x2 - barb * Math.cos(a + turn)} ${y2 - barb * Math.sin(a + turn)}`
  return `M${x1} ${y1}Q${mx} ${my} ${x2} ${y2}${tip(0.55)}${tip(-0.6)}`
}
/** Handwriting, one letter after another. */
export function write(words, x, y, size, t, start, { color = PEN, align = 'left', speed = 34 } = {}) {
  let left = Math.floor((t - start) * speed)
  if (left <= 0) return
  const n = beat(t)
  words.split('\n').forEach((line, i) => {
    if (left <= 0) return
    let from = x
    if (align === 'center') { g.font = `650 ${size}px Shantell`; g.letterSpacing = '0px'; from = x - g.measureText(line).width / 2 }
    type(line.slice(0, left), from + (rand(n + i) - 0.5) * 1.6, y + i * size * 1.08, size, { font: 'Shantell', weight: 650, color })
    left -= line.length
  })
}

/** The person: a few pen strokes. `x, y` is where they stand. */
export function person(x, y, t, { pose = 'stand', step = 0, face = 1, scale = 1, turn = 0, buzz = 0, look = 'flat', skin = SIGN, color = PEN, phone = true } = {}) {
  g.save()
  const n = beat(t)
  g.translate(x, y); g.rotate(turn); g.scale(face * scale, scale)
  g.lineCap = g.lineJoin = 'round'; g.strokeStyle = color; g.lineWidth = 7
  const j = (k) => (rand(n + k * 7.3) - 0.5) * 1.8
  const line = (...p) => { g.beginPath(); p.forEach(([a, b], i) => (i ? g.lineTo(a + j(i), b + j(i + 9)) : g.moveTo(a, b))); g.stroke() }
  let hip = [0, -52], neck = [4, -104], hand = [38, -92]
  if (pose === 'slide') {
    hip = [0, -12]; neck = [-22, -62]
    line(hip, [30, -20], [58, -8]); line(hip, [34, -10], [64, 2])
    line([-17, -50], [-52, -72], [-44, -106]); hand = [22, -104]
    line([-17, -50], [8, -68], hand)
  } else if (pose === 'sit') {
    hip = [0, -10]; neck = [2, -62]
    line(hip, [30, -34], [44, -2]); line(hip, [36, -28], [54, -2])
    hand = [34, -46]; line([1, -48], [16, -30], hand)
  } else {
    const swing = Math.sin(step), lift = (s) => Math.max(0, Math.cos(step) * s) * 16
    line(hip, [10 + swing * 12, -28], [swing * 26, -lift(1)]); line(hip, [10 - swing * 12, -28], [-swing * 26, -lift(-1)])
    if (pose === 'throw') { hand = [46, -128]; line([3, -90], [30, -96], hand) }
    else { line([3, -90], [16, -70], hand) }
    line([3, -90], [-10 - swing * 10, -68], [-6 - swing * 18, -48])
  }
  line(hip, neck)
  const head = [neck[0] + 5, neck[1] - 23]
  g.beginPath(); g.ellipse(head[0], head[1], 23 + j(3) * 0.5, 24 + j(4) * 0.5, 0, 0, 7); g.fillStyle = skin; g.fill(); g.stroke()
  g.fillStyle = color
  for (const e of [4, 15]) { g.beginPath(); g.arc(head[0] + e, head[1] - 3, look === 'shock' ? 4 : 2.8, 0, 7); g.fill() }
  g.lineWidth = 4; g.beginPath()
  if (look === 'shock') g.ellipse(head[0] + 10, head[1] + 11, 4, 6, 0, 0, 7)
  else if (look === 'glad') g.arc(head[0] + 9, head[1] + 5, 8, 0.2, 2.9)
  else if (look === 'sad') g.arc(head[0] + 10, head[1] + 16, 7, 3.5, 5.9)
  else { g.moveTo(head[0] + 4, head[1] + 10); g.lineTo(head[0] + 15, head[1] + 10) }
  g.stroke()
  if (phone) {
    const s = buzz ? Math.sin(t * 95) * 3 : 0
    g.fillStyle = INK; g.fillRect(hand[0] - 7 + s, hand[1] - 22, 16, 28)
    if (buzz) {
      g.fillStyle = PAPER; g.fillRect(hand[0] - 4 + s, hand[1] - 18, 10, 19)
      g.lineWidth = 5
      for (const r of [22, 36]) { g.beginPath(); g.arc(hand[0] + 4, hand[1] - 10, r, -0.7, 0.5); g.stroke() }
    }
  }
  g.restore()
}

/** A mouse pointer. */
export function pointer(x, y, down = 0) {
  layer(() => {
    const p = new Path2D('M0 0L0 74L18 58L31 88L45 82L32 53L56 52Z')
    g.lineJoin = 'round'; g.lineWidth = 12; g.strokeStyle = PAPER; g.stroke(p)
    g.lineWidth = 5; g.strokeStyle = INK; g.fillStyle = INK; g.fill(p); g.stroke(p)
  }, { x, y, scale: 1.15 - down * 0.15 })
}
/** The page's big button. */
export function button(words, x, y, size, { fill = INK, color = SIGN, down = 0, scale = 1 } = {}) {
  const w = wide(words, size) + size * 1.4, h = size * 1.75
  layer(() => { box(-w / 2, -h / 2, w, h, fill); type(words, 0, size * 0.36, size, { color, align: 'center' }) }, { x, y: y + down * 6, scale: scale * (1 - down * 0.05) })
  return { w, h }
}
