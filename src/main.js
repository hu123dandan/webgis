import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import './style.css'

const WIDE = [
  [27.95, 112.6],
  [28.5, 113.4],
]
const MAIN = [
  [28.05, 112.85],
  [28.35, 113.15],
]

const state = {
  mode: 'swipe',
  ai: false,
  points: true,
  labels: true,
  blinkTimer: null,
  confirmed: new Set(),
  steps: new Set(),
  active: null,
}

const $ = (sel) => document.querySelector(sel)

const map = L.map('map', {
  zoomControl: false,
  minZoom: 11,
  maxZoom: 14,
  maxBounds: WIDE,
  maxBoundsViscosity: 0.9,
  zoomSnap: 0.25,
})
map.setView([28.215, 112.985], 12.6)
L.control.zoom({ position: 'bottomright' }).addTo(map)
L.control.scale({ imperial: false, position: 'bottomright', maxWidth: 120 }).addTo(map)

const tileOpts = {
  minZoom: 11,
  maxZoom: 14,
  tileSize: 256,
  noWrap: true,
  keepBuffer: 2,
  bounds: L.latLngBounds(WIDE),
  attribution: 'Landsat C2 L2 · Microsoft Planetary Computer',
}
const layer1988 = L.tileLayer('./tiles/1988/{z}/{x}/{y}.jpg', tileOpts).addTo(map)
const layer2020 = L.tileLayer('./tiles/2020/{z}/{x}/{y}.jpg', tileOpts).addTo(map)

let swipe = null
let swipeRatio = 0.5
let points = []
let site = {}
let evidence = {}
const markers = new Map()

function updateSwipe() {
  if (!swipe) return
  const size = map.getSize()
  const nw = map.containerPointToLayerPoint([0, 0])
  const se = map.containerPointToLayerPoint(map.getSize())
  const w = size.x
  const x = nw.x + w * swipeRatio
  swipe.el.style.left = nw.x + 'px'
  swipe.el.style.top = nw.y + 'px'
  swipe.el.style.width = w + 'px'
  swipe.el.style.height = size.y + 'px'
  const left = layer1988.getContainer()
  const right = layer2020.getContainer()
  if (left) left.style.clip = `rect(${nw.y}px, ${x}px, ${se.y}px, ${nw.x}px)`
  if (right) right.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${x}px)`
  const px = w * swipeRatio + 'px'
  swipe.divider.style.left = px
  swipe.grip.style.left = px
  swipe.handle.style.left = px
}

function enableSwipe() {
  const el = document.createElement('div')
  el.className = 'swipe-layer'
  el.innerHTML =
    '<div class="swipe-divider"></div><div class="swipe-grip"></div>' +
    '<div class="swipe-handle"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 5 3 12l6.5 7V5Zm5 0v14L21 12l-6.5-7Z"/></svg></div>'
  if (!map.getPane('swipePane')) {
    const pane = map.createPane('swipePane')
    pane.style.zIndex = 250
    pane.style.pointerEvents = 'none'
  }
  map.getPane('swipePane').appendChild(el)
  swipe = {
    el,
    divider: el.querySelector('.swipe-divider'),
    grip: el.querySelector('.swipe-grip'),
    handle: el.querySelector('.swipe-handle'),
  }
  const startDrag = (ev) => {
    ev.preventDefault()
    const rect = map.getContainer().getBoundingClientRect()
    const move = (e) => {
      swipeRatio = Math.min(0.97, Math.max(0.03, (e.clientX - rect.left) / rect.width))
      updateSwipe()
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    move(ev)
  }
  swipe.grip.addEventListener('pointerdown', startDrag)
  swipe.handle.addEventListener('pointerdown', startDrag)
  map.on('move zoom resize', updateSwipe)
  updateSwipe()
}

function clearClip() {
  for (const layer of [layer1988, layer2020]) {
    const c = layer.getContainer && layer.getContainer()
    if (c) c.style.clip = ''
  }
}

function setMode(mode) {
  state.mode = mode
  clearInterval(state.blinkTimer)
  state.blinkTimer = null
  if (swipe) {
    map.off('move zoom resize', updateSwipe)
    swipe.el.remove()
    swipe = null
  }
  clearClip()
  layer1988.setOpacity(1)
  layer2020.setOpacity(1)

  const overlay = $('.map-overlay')
  overlay.className = 'map-overlay'
  const status = $('#mapStatus')

  if (mode === 'swipe') {
    enableSwipe()
    overlay.classList.add('swipe')
    $('#edgeLeft').textContent = '1988'
    $('#edgeRight').textContent = '2020'
    status.textContent = '卷帘对比 · 拖动中缝'
    $('#modeHint').textContent = '拖动中缝，左 1988 · 右 2020。'
  } else if (mode === 'blink') {
    overlay.classList.add('single')
    $('#edgeLeft').textContent = '1988 ⇄ 2020'
    $('#edgeRight').textContent = ''
    let showNew = true
    layer2020.setOpacity(1)
    status.textContent = '闪烁对比 · 1988 与 2020 交替显示'
    state.blinkTimer = setInterval(() => {
      showNew = !showNew
      layer2020.setOpacity(showNew ? 1 : 0)
    }, 900)
    $('#modeHint').textContent = '每 0.9 秒在两期影像之间切换，注意固定观察同一处。'
  } else {
    overlay.classList.add('single')
    const isOld = mode === '1988'
    layer1988.setOpacity(isOld ? 1 : 0)
    layer2020.setOpacity(isOld ? 0 : 1)
    $('#edgeLeft').textContent = isOld ? '1988-09-28' : '2020-10-22'
    $('#edgeRight').textContent = ''
    status.textContent = isOld ? '单期影像 · 1988-09-28 Landsat 5 TM' : '单期影像 · 2020-10-22 Landsat 8 OLI'
    $('#modeHint').textContent = '单期查看可仔细观察细节；建议再切回卷帘确认变化位置。'
  }
}

function labelIcon(text, cls = '') {
  return L.divIcon({
    className: 'map-label ' + cls,
    html: text,
    iconSize: [0, 0],
    iconAnchor: [0, 0],
  })
}

function pointIcon(num) {
  return L.divIcon({
    className: 'point-marker',
    html: `<span>${num}</span>`,
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  })
}

function fmt(n, digits = 2) {
  return n === null || n === undefined || Number.isNaN(n) ? '—' : n.toFixed(digits)
}

function evidenceRows(id) {
  const e = evidence[id]
  if (!e) return ''
  const cls = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : '')
  const arrow = (v) => (v > 0 ? '▲' : v < 0 ? '▼' : '·')
  return `
    <div class="ev-rows">
      <div class="ev-row"><span>NDVI 均值（1 km 缓冲）</span><b>${fmt(e.ndvi1988)} → ${fmt(e.ndvi2020)}</b></div>
      <div class="ev-row"><span>NDVI 变化</span><b class="${cls(e.ndviDelta)}">${arrow(e.ndviDelta)} ${fmt(Math.abs(e.ndviDelta))}</b></div>
      <div class="ev-row"><span>高植被占比（NDVI&gt;0.45）</span><b>${fmt(e.veg1988 * 100, 0)}% → ${fmt(e.veg2020 * 100, 0)}%</b></div>
      <div class="ev-row"><span>水体占比</span><b>${fmt(e.water1988 * 100, 1)}% → ${fmt(e.water2020 * 100, 1)}%</b></div>
    </div>
    <p class="ev-note">30 m 像元统计，云/云影像元已剔除；两期季节相差约 3 周，NDVI 绝对值受物候影响，宜看变化方向而非精确数值。</p>
  `
}

function aiBlock(point) {
  if (!state.ai) {
    return `<div class="ai-off">AI 助手已关闭。开启后可查看本点位的预生成问答（不作答、不联网）。</div>`
  }
  return point.ai
    .map((qa, i) => {
      const key = `${point.id}:${i}`
      const revealed = state.confirmed.has(key)
      return `
        <button type="button" class="ai-q" data-q="${key}">问：${qa.q}</button>
        <div class="ai-answer ${revealed ? 'revealed' : 'locked'}" data-a="${key}">
          <div class="ai-tag"><span>AI 预生成 · 需教师确认</span><span>${revealed ? '已确认' : '待确认'}</span></div>
          <div class="ai-body">${qa.a}</div>
          <div class="ai-act">
            <button type="button" class="ok" data-confirm="${key}">确认展示</button>
            <button type="button" data-hide="${key}">暂不展示</button>
          </div>
        </div>`
    })
    .join('')
}

function popupHtml(point) {
  const c = point.cards
  const list = (arr) => `<ul>${arr.map((x) => `<li>${x}</li>`).join('')}</ul>`
  return `
    <div class="popup-head"><span class="num">${point.num}</span><h3>${point.name}</h3></div>
    <div class="popup-sub">${point.tag}</div>
    <div class="cards">
      <div class="card see"><h4>看到什么</h4>${list(c.see)}</div>
      <div class="card concept"><h4>对应概念</h4>${list(c.concept)}</div>
      <div class="card explain"><h4>可能解释</h4>${list(c.explain)}</div>
      <div class="card blind"><h4>看不到什么</h4>${list(c.blind)}</div>
    </div>
    <div class="evidence"><h4>数据证据 · 1988 vs 2020</h4>${evidenceRows(point.id)}</div>
    <div class="ai-block"><h4>问 AI ${state.ai ? '' : '<span class="badge off">已关闭</span>'}</h4>${aiBlock(point)}</div>
    <div class="task"><h4>课堂任务</h4>${point.task}</div>
  `
}

function openPoint(point) {
  state.active = point.id
  document.querySelectorAll('#pointList button').forEach((b) => {
    b.classList.toggle('active', b.dataset.id === point.id)
  })
  markers.forEach((m, id) => {
    const el = m.getElement()
    if (el) el.classList.toggle('is-active', id === point.id)
  })
  const marker = markers.get(point.id)
  if (marker) {
    const zoom = Math.max(map.getZoom(), 13)
    if (map.getZoom() !== zoom || !map.getBounds().contains([point.lat, point.lon])) {
      map.setView([point.lat, point.lon], zoom, { animate: false })
    }
    marker.openPopup()
  }
}

function buildMarkers() {
  for (const p of points) {
    const marker = L.marker([p.lat, p.lon], { icon: pointIcon(p.num), title: p.name, riseOnHover: true })
    marker.bindPopup(popupHtml(p), { maxWidth: 470, minWidth: 440, maxHeight: 520, className: 'tp-popup', autoPanPadding: [24, 24] })
    marker.on('popupopen', () => {
      state.active = p.id
      marker.setPopupContent(popupHtml(p))
      wirePopup(p)
      const el = marker.getElement()
      if (el) el.classList.add('is-active')
    })
    marker.on('popupclose', () => {
      const el = marker.getElement()
      if (el) el.classList.remove('is-active')
    })
    marker.addTo(map)
    markers.set(p.id, marker)
  }
}

function wirePopup(point) {
  const popupEl = document.querySelector('.tp-popup')
  if (!popupEl) return
  L.DomEvent.disableClickPropagation(popupEl)
  L.DomEvent.disableScrollPropagation(popupEl)

  popupEl.querySelectorAll('[data-confirm]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.confirm
      state.confirmed.add(key)
      const box = popupEl.querySelector(`[data-a="${key}"]`)
      if (box) {
        box.classList.remove('locked')
        box.classList.add('revealed')
        const tag = box.querySelector('.ai-tag span:last-child')
        if (tag) tag.textContent = '已确认'
      }
    })
  })
  popupEl.querySelectorAll('[data-hide]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.hide
      state.confirmed.delete(key)
      const box = popupEl.querySelector(`[data-a="${key}"]`)
      if (box) {
        box.classList.add('locked')
        box.classList.remove('revealed')
        const tag = box.querySelector('.ai-tag span:last-child')
        if (tag) tag.textContent = '待确认'
      }
    })
  })
  popupEl.querySelectorAll('.ai-q').forEach((btn) => {
    btn.addEventListener('click', () => {
      const box = popupEl.querySelector(`[data-a="${btn.dataset.q}"]`)
      if (box) box.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    })
  })
}

function renderPointList() {
  $('#pointList').innerHTML = points
    .map(
      (p) => `
      <li><button type="button" data-id="${p.id}">
        <span class="num">${p.num}</span>
        <span class="meta"><strong>${p.name}</strong><span>${p.tag}</span></span>
      </button></li>`,
    )
    .join('')
  $('#pointList')
    .querySelectorAll('button')
    .forEach((btn) => btn.addEventListener('click', () => openPoint(points.find((p) => p.id === btn.dataset.id))))
}

function renderLabels() {
  if (!state.labels) return
  for (const l of site.labels || []) {
    L.marker([l.lat, l.lon], {
      icon: labelIcon(l.text, l.cls || ''),
      interactive: false,
      keyboard: false,
    }).addTo(map).markerRef = true
  }
}

function bindControls() {
  $('#modeSwitch').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-mode]')
    if (!btn) return
    $('#modeSwitch').querySelectorAll('button').forEach((b) => b.classList.toggle('active', b === btn))
    setMode(btn.dataset.mode)
  })

  $('#togglePoints').addEventListener('change', (e) => {
    state.points = e.target.checked
    markers.forEach((m) => (state.points ? m.addTo(map) : m.remove()))
  })

  $('#aiToggle').addEventListener('change', (e) => {
    state.ai = e.target.checked
    const badge = $('#aiState')
    badge.textContent = state.ai ? '已开启' : '已关闭'
    badge.className = 'badge ' + (state.ai ? 'on' : 'off')
    // 重新渲染已打开的点位弹窗，让 AI 区块立即生效
    const p = points.find((x) => x.id === state.active)
    const mk = markers.get(state.active)
    if (p && mk && mk.isPopupOpen()) {
      mk.setPopupContent(popupHtml(p))
      wirePopup(p)
    }
  })

  $('#steps').addEventListener('click', (e) => {
    const li = e.target.closest('li[data-step]')
    if (!li) return
    const key = li.dataset.step
    if (state.steps.has(key)) state.steps.delete(key)
    else state.steps.add(key)
    li.classList.toggle('done', state.steps.has(key))
  })
  $('#resetSteps').addEventListener('click', () => {
    state.steps.clear()
    document.querySelectorAll('#steps li').forEach((li) => li.classList.remove('done'))
  })

  map.on('mousemove', (e) => {
    $('#coord').textContent = `${e.latlng.lng.toFixed(4)}°E · ${e.latlng.lat.toFixed(4)}°N`
  })

  $('#sidebarToggle').addEventListener('click', () => $('.sidebar').classList.toggle('open'))
}

async function loadJson(path) {
  const res = await fetch(path)
  if (!res.ok) throw new Error(`加载 ${path} 失败: ${res.status}`)
  return res.json()
}

async function boot() {
  const status = $('#mapStatus')
  try {
    const [siteData, pointData, evData] = await Promise.all([
      loadJson('./data/site.json'),
      loadJson('./data/points.json'),
      loadJson('./data/evidence.json'),
    ])
    site = siteData
    points = pointData
    evidence = evData
  } catch (err) {
    status.textContent = '数据加载失败，请通过静态服务器打开（不要直接双击 index.html）'
    console.error(err)
    return
  }
  renderPointList()
  buildMarkers()
  renderLabels()
  bindControls()
  setMode('swipe')
}

boot()
