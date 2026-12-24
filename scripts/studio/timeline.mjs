import {duration, total, trim} from './model.mjs'

const $ = id => document.getElementById(id)
const percent = ratio => ratio * 100 + '%'

export function clock(frame) {
  return [Math.floor(frame / 1800), Math.floor(frame / 30) % 60, frame % 30]
    .map(x => String(x).padStart(2, '0')).join(':')
}

export function createTimeline({asset, request, seek, commit, notify, showTab}) {
  const scroll = $('scroller'), sequence = $('sequence'), zoom = $('zoom')
  let edit, length, frame, waveform, selected, peaks
  const position = (el, start, end) => {
    el.style.left = percent(start / length)
    if (end !== undefined) el.style.width = percent((end - start) / length)
  }

  function mark(marks) {
    $('marked').hidden = !marks
    if (marks) position($('marked'), ...marks)
  }

  function tick(at, index, follow = true) {
    frame = at
    $('clock').textContent = clock(at)
    position($('head'), frame)
    if (index !== selected) {
      $('videoTrack').children[selected]?.classList.remove('selected')
      $('videoTrack').children[index]?.classList.add('selected')
      selected = index
    }
    if (!follow) return
    const x = frame / length * sequence.clientWidth
    if (x < scroll.scrollLeft || x >= scroll.scrollLeft + scroll.clientWidth - 5) {
      scroll.scrollLeft = x - scroll.clientWidth * .25
    }
  }

  // Only the visible section of the ruler needs DOM nodes, even at 1024x.
  function ruler() {
    const px = sequence.clientWidth / length
    const step = [1, 2, 5, 10, 15, 30, 60, 150, 300, 450, 900, 1800, 3600, 9000, 18000,
      54000, 108000, 216000, 432000].find(n => px * n >= 76) || 864000
    const start = Math.floor(scroll.scrollLeft / (px * step)) * step
    const stop = Math.min(length, (scroll.scrollLeft + scroll.clientWidth) / px)
    const ticks = []
    for (let f = start; f < stop; f += step) {
      const el = document.createElement('span')
      el.textContent = step < 30 ? clock(f) : clock(f).slice(0, -3)
      position(el, f, f + step)
      ticks.push(el)
    }
    $('ruler').replaceChildren(...ticks)
  }
  scroll.onscroll = ruler
  new ResizeObserver(ruler).observe(scroll)
  zoom.oninput = () => {
    sequence.style.width = percent(2 ** Number(zoom.value))
    scroll.scrollLeft = frame / length * sequence.clientWidth - scroll.clientWidth / 2
    ruler()
  }
  for (const [id, delta] of [['plus', 1], ['minus', -1], ['zoomFit', -10]]) {
    $(id).onclick = () => {
      zoom.value = Number(zoom.value) + delta
      zoom.oninput()
    }
  }

  async function music(id) {
    if (id === waveform) return drawWave()
    waveform = id
    peaks = null
    $('audioTrack').classList.toggle('loaded', !!id)
    $('trackName').textContent = id ? asset(id).name : 'Add music from Media'
    $('wave').replaceChildren()
    if (!id) return
    try {
      const result = await request('api/peaks/' + id)
      if (id !== waveform) return
      peaks = result.peaks
      drawWave()
    } catch (error) { notify(error.message) }
  }

  function drawWave() {
    if (!peaks) return
    // Sample the loop at bounded resolution even for an hours-long timeline.
    const loops = length / asset(waveform).frames
    const ns = 'http://www.w3.org/2000/svg'
    const svg = document.createElementNS(ns, 'svg')
    const path = document.createElementNS(ns, 'path')
    svg.setAttribute('viewBox', '0 -100 1024 200')
    svg.setAttribute('preserveAspectRatio', 'none')
    path.setAttribute('d', Array.from({length:1024}, (_, i) => {
      const p = peaks[Math.floor((i/1024 * loops % 1) * peaks.length)]
      return 'M' + i + ' ' + -100 * p + 'V' + 100 * p
    }).join(''))
    svg.append(path)
    $('wave').replaceChildren(svg)
  }

  function draw(next) {
    const resized = length !== (total(next) || 1)
    length = total(next) || 1
    $('length').textContent = clock(total(next))
    if (edit?.clips !== next.clips) {
      selected = undefined
      let start = 0
      $('videoTrack').replaceChildren(...next.clips.map((clip, index) => {
        const el = document.createElement('button')
        const item = asset(clip.asset)
        const at = start
        start += duration(clip)
        position(el, at, start)
        el.className = 'clip'
        el.style.setProperty('--poster', 'url("poster/' + item.id + '")')
        el.textContent = item.name + (clip.speed === 1 ? '' : ' · ' + clip.speed + '×')
        el.title = item.name + ' · ' + clock(duration(clip))
        el.onclick = event => { if (!event.detail) seek(at) }
        for (const side of ['start', 'end']) {
          const handle = document.createElement('span')
          handle.className = side
          handle.title = 'Trim ' + side
          handle.onpointerdown = event => dragTrim(event, index, side, at, el)
          el.append(handle)
        }
        return el
      }))
    }
    if (edit?.captions !== next.captions || total(next) !== (edit && total(edit))) {
      $('ccLabel').hidden = $('ccTrack').hidden = !next.captions.length
      $('ccTrack').replaceChildren(...next.captions.map((cue,i) => {
        const el = document.createElement('button')
        position(el, cue.start, cue.end)
        el.textContent = cue.text
        el.onclick = () => { seek(cue.start); showTab('captions',i) }
        return el
      }))
    }
    edit = next
    if (resized || edit.music !== waveform) music(edit.music)
    ruler()
  }

  function dragTrim(event, index, side, at, el) {
    if (event.button) return
    event.stopPropagation()
    const clip = edit.clips[index], handle = event.target
    const scale = length / sequence.clientWidth
    const bounds = {start: [0, clip.end - 1], end: [clip.start + 1, asset(clip.asset).frames]}
    const [min, max] = bounds[side]
    let value = clip[side]
    seek(at)
    handle.setPointerCapture(event.pointerId)
    handle.onpointermove = e => {
      const delta = Math.round((e.clientX - event.clientX) * scale * clip.speed)
      value = Math.max(min, Math.min(clip[side] + delta, max))
      const size = duration({...clip, [side]:value})
      const left = side === 'start' ? at + duration(clip) - size : at
      position(el, left, left + size)
    }
    handle.onpointerup = handle.onpointercancel = e => {
      handle.onpointermove = handle.onpointerup = handle.onpointercancel = null
      position(el, at, at + duration(clip))
      if (e.type === 'pointercancel') return
      commit(trim(edit, index, side === 'start' ? value : clip.start,
        side === 'end' ? value : clip.end), at)
    }
  }

  sequence.onpointerdown = event => {
    if (event.button || event.target.closest('#ccTrack')) return
    sequence.setPointerCapture(event.pointerId)
    const scrub = e => {
      const {left, width} = sequence.getBoundingClientRect()
      seek(Math.floor((e.clientX - left) * length / width), false)
    }
    scrub(event)
    sequence.onpointermove = scrub
    sequence.onlostpointercapture = () => { sequence.onpointermove = null }
  }
  return {draw, mark, tick}
}
