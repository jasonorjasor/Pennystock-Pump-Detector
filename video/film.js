import { CUES } from './cues.js'
import { GO, GO_INK, H, INK, PAPER, PEN, SIGN, W, arrow, at, box, button, canvas, clamp, g, inOut, layer, lerp, out, pen, person, pointer, pop, rand, ring, type, wide, write } from './draw.js'

const get = async (path) => (await fetch(path)).json()
const [ratings, prices, made] = await Promise.all(['ratings', 'prices', 'trades'].map((name) => get(`../web/demo/${name}.json`)))
const picture = async (name) => { const image = new Image(); image.src = `shots/${name}.jpg`; await image.decode(); return image }
const typed = await Promise.all([0, 1, 2, 3, 4, 5].map((n) => picture(`type${n}`)))
const result = await picture('result')
await Promise.all(['900 40px Overpass', '500 40px Overpass', '650 40px Shantell'].map((font) => document.fonts.load(font)))

const { hype, sign, you, trap, check, reply, end } = CUES
const { path, stocks, before, hold, lower, runs_lost } = ratings.doubling
const usd = (n) => `${Math.round(n) < 0 ? '−' : ''}$${Math.abs(Math.round(n)).toLocaleString('en-US')}`
const of100 = (share) => Math.round(share * 100)

/** One thick line through points, as on the page. */
function road(points, color, width) {
  g.strokeStyle = color; g.lineWidth = width; g.lineJoin = g.lineCap = 'round'; g.setLineDash([])
  g.beginPath(); points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.stroke()
}
/** The value part way between two days. */
const between = (values, day) => { const i = clamp(Math.floor(day), 0, values.length - 2); return lerp(values[i], values[i + 1], clamp(day - i)) }
const upTo = (values, day, place) => {
  const points = []
  for (let i = 0; i <= Math.floor(day) && i < values.length; i += 1) points.push(place(i, values[i]))
  if (day < values.length - 1) points.push(place(day, between(values, day)))
  return points
}

function bubble(words, x, y, size, { fill = PAPER, color = INK, from, right = false, scale = 1 } = {}) {
  const w = wide(words, size) + size * 1.1, h = size * (words.split('\n').length * 0.96 + 0.74)
  layer(() => {
    const left = right ? -w : 0
    g.fillStyle = fill
    g.fillRect(left, -h, w, h)
    g.beginPath()
    if (right) { g.moveTo(-size * 0.9, 0); g.lineTo(-size * 0.15, size * 0.5); g.lineTo(-size * 0.2, -1) } else { g.moveTo(size * 0.9, 0); g.lineTo(size * 0.15, size * 0.5); g.lineTo(size * 0.2, -1) }
    g.fill()
    type(words, left + size * 0.55, -h + size * 1.13, size, { color })
    if (from) type(from, left + 4, -h - 14, 28, { color: fill, weight: 700, track: 0 })
  }, { x, y, scale })
  return h
}

// --- 1. The tip, as loud as they come ----------------------------------------
const rocket = prices.closes.DEMOA.slice(-15)
// Words, where they end up, size, who. The first four arrive in the middle, too big, before they move over.
const TIPS = [
  ['DEMOA just doubled', 90, 300, 92, 'Kyle'], ['up 172% in 6 days', 1080, 285, 84, 'Marcus'], ['still early', 110, 520, 92, 'Kyle'],
  ['my cousin quit his job', 890, 905, 76, 'Dee'], ['GET IN', 1420, 600, 112, 'Kyle'], ['GET IN', 110, 770, 112, 'Marcus'], ['WHY ARE YOU WAITING', 90, 1010, 74, 'Kyle'],
]
function tip(t) {
  const now = Math.min(t, hype.freeze), kick = Math.exp(-((now * 2) % 1) * 5)
  box(0, 0, W, H, GO)
  road(upTo(rocket, lerp(4, 14, at(now, 0, 5.5) ** 1.2), (i, v) => [-80 + i * 146, 1060 - v * 560]), GO_INK, 42 + kick * 8)
  const zoom = 1 + now * 0.006 + kick * 0.012
  layer(() => TIPS.forEach(([words, x, y, size, from], i) => {
    const start = hype.says[i] - (i ? 0 : 0.3), shout = words === words.toUpperCase()
    if (now < start) return
    const settle = i < 4 ? inOut(at(now, hype.says[i] + 0.55, 0.4)) : 1
    const big = 1.75, w = (wide(words, size) + size * 1.1) * big
    layer(() => bubble(words, 0, 0, size, { from, fill: shout ? INK : PAPER, color: shout ? PAPER : INK }),
      { x: lerp((W - w) / 2, x, settle), y: lerp(660, y, settle), scale: pop(at(now, start, 0.28)) * lerp(big, 1, settle), turn: (rand(i + 3) - 0.5) * 0.05 })
  }), { x: W / 2 * (1 - zoom), y: H / 2 * (1 - zoom), scale: zoom })
  type('Kyle’s Winners Only Chat', 60, 70, 38, { color: PAPER, track: -0.01 })
  type('DEMOA is a made-up stock', W - 50, 1050, 32, { color: PAPER, align: 'right', weight: 700, track: 0 })
  const up = at(now, hype.button, 0.35)
  if (up) {
    // The button is the loudest thing on the screen, because that is its job.
    layer(() => button('Buy $500', 0, 0, 150, { fill: SIGN, color: INK, scale: 1 + kick * 0.05 }), { x: W / 2, y: lerp(1300, 560, pop(up)) })
    const reach = out(at(now, hype.reach, hype.freeze - hype.reach))
    pointer(lerp(1750, 1080, reach), lerp(1180, 600, reach))
  }
}

// --- 2. The sign -------------------------------------------------------------
function board(size) {
  layer(() => { g.beginPath(); g.roundRect(-size / 2, -size / 2, size, size, size * 0.07); g.fillStyle = SIGN; g.fill() }, { turn: Math.PI / 4 })
}
function signFalls(t) {
  tip(t)
  const fall = at(t, sign.land - 0.22, 0.22), since = t - sign.land
  if (!fall) return
  const shake = since > 0 ? Math.exp(-since * 9) * 26 : 0
  const grow = inOut(at(t, sign.zoom, 0.9)), scale = lerp(1, 3, grow)
  g.fillStyle = `rgba(17,17,17,${0.55 * at(t, sign.land - 0.05, 0.1)})`; g.fillRect(0, 0, W, H)
  layer(() => {
    box(-22, 300, 44, 900, INK)
    layer(() => board(810)); layer(() => { g.beginPath(); g.roundRect(-375, -375, 750, 750, 44); g.lineWidth = 16; g.strokeStyle = INK; g.stroke() }, { turn: Math.PI / 4, alpha: 1 - at(t, sign.zoom + 0.3, 0.3) })
    type('You are\nnot early.', 0, -10, 130, { align: 'center', lead: 0.94 })
  }, { x: W / 2 + (rand(Math.floor(t * 60)) - 0.5) * shake, y: lerp(-900, H / 2, fall ** 2) + (rand(Math.floor(t * 60) + 9) - 0.5) * shake, scale, turn: since > 0 ? Math.sin(since * 17) * Math.exp(-since * 4) * 0.05 : -0.06 })
}

// --- 3. Where you were standing ----------------------------------------------
const X = (day) => day * 120, Y = (value) => -value * 1400
const spot = (day) => [X(day), Y(between(path, day))]
const tilt = (day) => { const [a, b] = [spot(day - 0.05), spot(day + 0.35)]; return Math.atan2(b[1] - a[1], b[0] - a[0]) }
const EARLIER = before - 15                                     // 15 trading days is three weeks
function today(t) {
  if (t < you.rewind) return before
  if (t < you.back) return lerp(before, EARLIER, inOut(at(t, you.rewind, you.back - you.rewind)))
  if (t < you.climb) return lerp(EARLIER, before - 4, at(t, you.back + 0.25, you.climb - you.back - 0.25))
  if (t < you.slide) return lerp(before - 4, before, at(t, you.climb, you.top - you.climb))
  const x = at(t, you.slide, you.bottom - you.slide)
  return lerp(before, before + hold, x < 1 ? x ** 1.25 * (1.9 - 0.9 * x) : 1)
}
function follow(t) {
  const day = today(t), [x, y] = spot(day)
  // The camera sits between the person and where they are going.
  const look = at(t, you.back, 1.2) * (1 - at(t, you.climb, 1))
  const zoom = lerp(1.25, 1, inOut(at(t, you.rewind, 0.8))) * lerp(1, 0.9, inOut(at(t, you.slide, 1.4))) * lerp(1, 1.2, inOut(at(t, you.bottom, 1)))
  return { day, x, y, zoom, cx: x + look * 260, cy: lerp(y, y - 60, look) }
}
function walkLine(t) {
  box(0, 0, W, H, SIGN)
  const { day, x, y, zoom, cx, cy } = follow(t)
  const arrive = inOut(at(t, sign.leave, 0.8))
  const buzzing = t > you.top && t < you.buy, rewinding = t > you.rewind && t < you.back
  const shake = buzzing ? 5 : 0
  layer(() => {
    road(upTo(path, day, (i, v) => [X(i), Y(v)]), INK, 34)
    const [qx, qy] = spot(EARLIER + 6.4)
    if (t > you.back) {
      pen(arrow(qx - 20, qy + 130, qx + 10, qy + 40), t, you.quiet, 0.25)
      write('nobody texts\nyou here', qx, qy + 185, 60, t, you.quiet + 0.1, { align: 'center' })
      const [hx, hy] = spot(before - 1.9)
      pen(arrow(hx + 150, hy + 50, hx + 45, hy + 14), t, you.orHere, 0.2)
      write('or here', hx + 165, hy + 75, 60, t, you.orHere + 0.05)
    }
    const [px, py] = spot(before)
    if (t < you.rewind) {
      pen(arrow(px + 230, py - 210, px + 105, py - 150), t, you.note, 0.25)
      write('this is you', px + 245, py - 210, 66, t, you.note + 0.1)
    }
    if (t > you.top) {
      pen(ring(px + 8, py - 92, 118, 142), t, you.ring, 0.35, { seed: 4 })
      pen(arrow(px - 265, py - 215, px - 150, py - 140, -0.16), t, you.ring + 0.3, 0.2)
      write('you hear\nabout it here', px - 690, py - 260, 66, t, you.ring + 0.35)
    }
    const [bx, by] = spot(before + hold)
    write(`two weeks later,\ndown ${100 - of100(path[before + hold])}%`, bx - 560, by + 130, 66, t, you.bottom + 0.1)
    // The person.
    const sliding = t > you.slide && t < you.bottom, climbing = t > you.climb && t < you.top
    const pose = sliding ? 'slide' : t >= you.bottom ? 'sit' : 'stand'
    const walking = t > you.back + 0.25 && t < you.top
    person(x, y - 15, t, {
      pose, step: walking || rewinding ? day * (climbing ? 5 : 3.6) : 0, face: 1, scale: 1.55,
      turn: sliding ? tilt(day) : 0, buzz: buzzing || t < you.rewind, skin: PAPER,
      look: sliding ? 'shock' : t >= you.bottom ? 'sad' : t > you.buy || buzzing ? 'glad' : 'flat',
    })
    if (t > you.buy) {
      const paid = 500 * between(path, day), jump = pop(at(t, you.buy, 0.3))
      layer(() => { const label = usd(paid), w = wide(label, 62) + 44; box(-w / 2, -48, w, 80, GO); type(label, 0, 14, 62, { color: PAPER, align: 'center' }) },
        { x: x + (sliding ? 10 : 0), y: y - (t < you.slide ? 300 : 235), scale: jump })
    }
  }, { x: W / 2 - cx * zoom + (rand(Math.floor(t * 60)) - 0.5) * shake - 0 + (1 - arrive) * 2300, y: 610 - cy * zoom, scale: zoom })
  // The headline is carried away by the same move that brings the person in.
  if (arrive < 1) type('You are\nnot early.', W / 2 - arrive * 2300, H / 2 - 30, 390, { align: 'center', lead: 0.94 })
  if (buzzing) {
    [['still early', 1290, 330, 74], ['GET IN', 1400, 520, 92], ['it doubled!!', 1240, 700, 74]].forEach(([words, bx, by, size], i) =>
      layer(() => bubble(words, 0, 0, size, { fill: INK, color: PAPER }), { x: bx, y: by, scale: pop(at(t, you.top + i * 0.25, 0.22)) * (1 - at(t, you.buy - 0.1, 0.1)), turn: (rand(i) - 0.5) * 0.08 }))
  }
  if (rewinding) type('◀◀  three weeks', 70, 1010, 84)
  if (t > you.back && t < you.top) {
    const show = out(at(t, you.back, 0.4)) * (1 - at(t, you.top - 0.25, 0.25))
    layer(() => { type('Three weeks earlier.', 70, 150, 104); type(`The usual path of ${stocks} real penny stocks that doubled in six days.`, 74, 214, 40, { weight: 500, track: -0.01 }) }, { alpha: show, x: (1 - show) * -60 })
  }
  if (t > you.lower) layer(() => { type(`${of100(lower)} of 100`, 70, 200, 170); type(`were lower two weeks after they doubled.`, 78, 268, 46, { weight: 600, track: -0.01 }) }, { x: (1 - out(at(t, you.lower, 0.3))) * -900 })
}

// --- 4. Win it back ----------------------------------------------------------
const pick = (ticker) => made.trades.find((trade) => trade.ticker === ticker)
const BUYS = ['MADED', 'MADEJ', 'MADEI', 'MADEC', 'MADEF'].map(pick)
function lose(t) {
  if (t < trap.press) {
    walkLine(t)
    const up = pop(at(t, trap.button, 0.3)), down = at(t, trap.press - 0.06, 0.06)
    layer(() => button('Win it back', 0, 0, 120, { fill: GO, color: PAPER, down }), { x: 1440, y: 880, scale: up })
    const reach = out(at(t, trap.button + 0.15, 0.55))
    pointer(lerp(1900, 1530, reach), lerp(1250, 915, reach), down)
    return
  }
  const flood = at(t, trap.press, 0.25)
  if (flood < 1) lose(trap.press - 0.001)
  g.save()
  g.beginPath(); g.arc(1440, 880, flood * flood * 1800 + 60, 0, 7); g.clip()
  box(0, 0, W, H, GO)
  const count = trap.buys.filter((start) => t >= start).length, start = trap.buys[count - 1]
  const worth = (n) => BUYS.slice(0, n).reduce((sum, trade) => sum + 500 * (trade.path.at(-1) - 1), 0)
  const place = (i, v) => [40 + i * 57, 965 - v * 440]
  if (count) {
    const trade = BUYS[count - 1], gap = (trap.buys[count] ?? start + 0.9) - start
    const shown = lerp(made.before, trade.path.length - 1, inOut(at(t, start + 0.04, Math.min(0.55, gap * 0.8))))
    road(upTo(trade.path, shown, place), PAPER, 30)
    road(upTo(trade.path, made.before, place), GO_INK, 30)
    const [rx, ry] = place(made.before, 1)
    if (count === 1) { pen(ring(rx, ry, 46), t, start - 0.05, 0.2, { color: GO_INK }); write('you bought here', rx - 480, ry - 40, 54, t, start, { color: GO_INK }) }
    const move = trade.path.at(-1) - 1, ended = at(t, start + Math.min(0.55, gap * 0.8), 0.1)
    if (ended) { const [ex, ey] = place(25, trade.path.at(-1)); type(`${move < 0 ? 'down' : 'up'} ${of100(Math.abs(move))}%`, Math.min(ex - 100, 1140), ey + (move < 0 ? 110 : -60), 72, { color: PAPER }) }
    const total = lerp(worth(count - 1), worth(count), out(at(t, start + 0.1, Math.min(0.5, gap * 0.8))))
    type(`${total > 0 ? '+' : ''}${usd(total)}`, 60, 260, 250, { color: GO_INK })
    BUYS.slice(0, count).forEach((item, n) => {
      const y = 330 + n * 92, seen = out(at(t, trap.buys[n] + 0.2, 0.2))
      layer(() => { type(item.ticker, 1500, y, 50, { color: GO_INK }); type(usd(500 * item.path.at(-1)), 1860, y, 50, { color: PAPER, align: 'right' }) }, { alpha: seen })
    })
    type('$500 each', 1500, 230, 50, { color: GO_INK, weight: 600 })
  }
  type('Made-up trades, pretend money', W - 60, 74, 30, { color: PAPER, align: 'right', weight: 600, track: 0 })
  const down = trap.buys.some((s) => t > s - 0.06 && t < s + 0.08) ? 1 : 0
  if (t < trap.odds) {
    button('Win it back', 1440, 930, 110, { fill: GO_INK, color: PAPER, down })
    pointer(1530, 955, down)
  }
  const odds = out(at(t, trap.odds, 0.35))
  if (odds) {
    layer(() => {
      box(0, 0, W, H, GO_INK)
      type('After 5 buys,', 90, 270, 120, { color: PAPER })
      type(`${of100(runs_lost)} of 100 runs`, 82, 510, 262, { color: PAPER })
      type('had lost money.', 90, 690, 120, { color: PAPER })
      type('Real penny stocks that had just doubled, played out 20,000 times.', 96, 780, 40, { color: '#8fe9b0', weight: 500, track: -0.01 })
      const press = at(t, trap.walk - 0.06, 0.06), reach = out(at(t, trap.walk - 0.8, 0.6))
      layer(() => button('Walk away', 0, 0, 100, { fill: SIGN, color: INK, down: press }), { x: 420, y: 940, scale: pop(at(t, trap.odds + 0.6, 0.3)) })
      if (reach) pointer(lerp(1300, 520, reach), lerp(1250, 960, reach), press)
    }, { y: (1 - odds) * H })
  }
  g.restore()
}

// --- 5. The real page --------------------------------------------------------
// The page was captured 1440 wide. A view is the part of it to show, in page pixels.
const shot = (image, view) => {
  const k = image.width / 1440, h = (view.w * H) / W
  g.drawImage(image, view.x * k, view.y * k, view.w * k, h * k, 0, 0, W, H)
}
const mixView = (a, b, x) => ({ x: lerp(a.x, b.x, x), y: lerp(a.y, b.y, x), w: lerp(a.w, b.w, x) })
const FULL = { x: 0, y: 0, w: 1440 }, SEARCH = { x: 0, y: 385, w: 755 }, HEAD = { x: 0, y: 100, w: 1440 }, SIGNS = { x: 0, y: 760, w: 1440 }
function checkIt(t) {
  if (t < check.page + 0.5) {
    const flood = at(t, trap.walk, 0.3)
    if (flood < 1) lose(trap.walk)
    g.save(); g.beginPath(); g.arc(420, 940, flood * flood * 2100, 0, 7); g.clip()
    box(0, 0, W, H, SIGN)
    const show = out(at(t, check.title - 0.2, 0.3))
    type('Or check it', 110, 500 + (1 - show) * 60, 270, { color: INK })
    if (t > check.title + 0.05) type('before you buy it.', 116, 690 + (1 - out(at(t, check.title + 0.05, 0.3))) * 60, 190)
    g.restore()
  }
  const slide = inOut(at(t, check.page - 0.35, 0.5))
  if (!slide) return
  layer(() => {
    if (t < check.result) {
      const n = check.keys.filter((start) => t >= start).length
      const view = mixView(FULL, SEARCH, inOut(at(t, check.page + 0.1, 0.5)))
      shot(typed[n], view)
      const k = W / view.w, down = at(t, check.press - 0.05, 0.05) * (1 - at(t, check.press + 0.08, 0.05)), reach = out(at(t, check.keys[3], 0.55))
      pointer(lerp(1900, (530 - view.x) * k, reach), lerp(1300, (705 - view.y) * k, reach), down)
      return
    }
    const into = inOut(at(t, check.result + 0.2, 0.7)), scroll = inOut(at(t, check.scroll, 0.8))
    const view = mixView(mixView(FULL, HEAD, into), SIGNS, scroll), k = W / view.w
    const place = (x, y) => [(x - view.x) * k, (y - view.y) * k]
    const wipe = out(at(t, check.result, 0.45))
    if (wipe < 1) shot(typed[5], SEARCH)
    g.save(); g.beginPath(); g.rect(0, 0, W * wipe, H); g.clip(); shot(result, view); g.restore()
    if (scroll < 0.6) {
      const [ux, uy] = place(55, 402), [vx] = place(660, 402)
      layer(() => pen(`M${ux} ${uy}C${lerp(ux, vx, 0.3)} ${uy - 14} ${lerp(ux, vx, 0.6)} ${uy + 12} ${vx} ${uy - 4}`, t, check.under, 0.3, { width: 11 }), { alpha: 1 - scroll * 2 })
    }
    if (scroll === 1) {
      const [cx, cy] = place(242, 1081)
      pen(ring(cx, cy, 222 * k, 46 * k), t, check.ring, 0.35, { width: 9 })
    }
  }, { y: (1 - slide) * H })
  const proof = inOut(at(t, check.proof, 0.45))
  if (proof) layer(() => {
    box(0, 0, W, H, INK)
    type('Counted, not guessed.', 100, 250, 120, { color: SIGN })
    const n = Math.round(ratings.past.days * out(at(t, check.proof + 0.2, 0.8)))
    type(n.toLocaleString('en-US'), 92, 560, 330, { color: PAPER })
    type('past days the model had not been trained on', 104, 645, 56, { color: PAPER, weight: 600, track: -0.015 })
    if (t > check.proof + 1.25) layer(() => { box(104, 750, 1690, 6, SIGN); type('Now in a live test, with the rules registered before the first pick.', 104, 850, 56, { color: SIGN, weight: 700, track: -0.015 }) }, { alpha: at(t, check.proof + 1.25, 0.2) })
  }, { y: (1 - proof) * H })
}

// --- 6. Send it back ---------------------------------------------------------
const ASK = 'Are you selling\nwhile I’m buying?'
function answer(t) {
  const slide = inOut(at(t, reply.start - 0.3, 0.5))
  if (slide < 1) checkIt(t)
  if (!slide) return
  layer(() => {
    box(0, 0, W, H, INK)
    type('Kyle', W / 2, 90, 48, { color: PAPER, align: 'center', track: 0 }); box(0, 128, W, 4, '#333')
    const lift = out(at(t, reply.send, 0.3))
    bubble('still early. get in', 110, 370 - lift * 60, 100, { fill: GO, color: PAPER })
    if (t < reply.send) {
      box(110, 830, 1700, 170, '#1d1d1d', 6, SIGN)
      const words = ASK.replace('\n', ' '), n = Math.floor(words.length * at(t, reply.keys, 1.1))
      type(words.slice(0, n), 150, 942, 92, { color: PAPER })
      if (Math.floor(t * 4) % 2 === 0 || (n && n < words.length)) box(150 + wide(words.slice(0, n), 92) + 8, 868, 7, 94, SIGN)
    } else {
      bubble(ASK, W - 110, lerp(960, 720, lift), 130, { fill: SIGN, color: INK, right: true })
      if (t > reply.seen) type('Seen', W - 112, 830, 42, { color: '#999', align: 'right', weight: 600, track: 0 })
    }
    const dots = pop(at(t, reply.dots, 0.2)) * (1 - at(t, reply.gone, 0.12))
    if (dots > 0) layer(() => {
      box(0, -90, 210, 110, '#333')
      for (const i of [0, 1, 2]) { g.beginPath(); g.arc(55 + i * 50, -35 - Math.max(0, Math.sin(t * 9 - i * 0.9)) * 16, 13, 0, 7); g.fillStyle = PAPER; g.fill() }
    }, { x: 110, y: 960, scale: dots })
    if (t > reply.left) type('Kyle left the chat.', W / 2, 965, 58, { color: '#bbb', align: 'center', weight: 600, track: 0 })
  }, { y: (1 - slide) * H })
}

// --- 7. The end --------------------------------------------------------------
function close(t) {
  const slide = inOut(at(t, end.start - 0.25, 0.45))
  if (slide < 1) answer(t)
  layer(() => {
    box(0, 0, W, H, SIGN)
    // The start of the real path again, still flat, and the person walking off along it.
    const place = (i, v) => [i * 84 - 60, 1290 - v * 700]
    road(upTo(path, 24, place), INK, 26)
    const day = lerp(16.6, 20.6, at(t, end.start, CUES.length - end.start)), [px, py] = place(day, between(path, day))
    const buzz = t > end.link + 0.25 && t < end.link + 1, thrown = t - (end.link + 1.1)
    person(px, py - 13, t, { step: t * 8, scale: 1.35, skin: PAPER, buzz, phone: thrown < 0, pose: thrown > -0.12 && thrown < 0.35 ? 'throw' : 'stand', look: thrown > 0 ? 'glad' : 'flat' })
    if (thrown > 0) layer(() => box(-11, -19, 22, 38, INK), { x: px + 62 + thrown * 420, y: py - 185 - thrown * 900 + thrown ** 2 * 1500, turn: thrown * 11 })
    type('You are\nnot early.', 90, 270, 250, { lead: 0.92 })
    if (t > end.name) layer(() => type('Check it before you buy it.', 104, 0, 74), { y: 640 + (1 - out(at(t, end.name, 0.3))) * 40, alpha: at(t, end.name, 0.15) })
    if (t > end.link) layer(() => {
      const link = 'jasonorjasor.github.io/Pennystock-Pump-Detector', w = wide(link, 50) + 56
      box(100, 690, w * out(at(t, end.link, 0.35)), 88, INK)
      if (t > end.link + 0.15) type(link, 128, 751, 50, { color: SIGN })
    })
    type('Microcap Observatory. Not financial advice.', W - 60, 74, 30, { align: 'right', weight: 600, track: 0 })
  }, { y: (1 - slide) * H })
}

window.CUES = CUES
window.drawFilm = (t) => {
  g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.setLineDash([])
  const scene = t < hype.freeze ? tip : t < sign.leave ? signFalls : t < trap.button ? walkLine : t < trap.walk ? lose : t < reply.start - 0.3 ? checkIt : t < end.start - 0.25 ? answer : close
  scene(t)
  return canvas
}
