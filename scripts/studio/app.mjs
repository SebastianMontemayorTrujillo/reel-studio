import {History, parseSrt, validCaption, total, locate, duration, trim, split, move, duplicate, remove, append, patch} from './model.mjs'
import {createPlayer} from './player.mjs'
import {createTimeline, clock} from './timeline.mjs'
import {createExport} from './export.mjs'

const $ = id => document.getElementById(id)
const all = selector => document.querySelectorAll(selector)
const sec = frames => +(frames / 30).toFixed(3)
const read = el => Math.round(el.valueAsNumber * 30)
const width = text => Math.min(26, Math.max(4, text.length + 1)) + 'ch'
function element(tag, text, cls) {
  const el = document.createElement(tag)
  if (cls) el.className = cls
  if (text) el.textContent = text
  return el
}
function control(text, fn, cls) {
  const el = element('button', text, cls)
  el.onclick = fn
  return el
}
function icon(el, name) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg'), use = document.createElementNS(ns, 'use')
  svg.setAttribute('aria-hidden', 'true')
  use.setAttribute('href', 'icons.svg#' + name)
  svg.append(use)
  el.replaceChildren(svg)
  if (el.title) el.setAttribute('aria-label', el.title)
  return el
}
for (const el of all('[data-icon]')) icon(el, el.dataset.icon)
let timeout
function notify(text) {
  $('toast').textContent = text
  $('toast').hidden = false
  clearTimeout(timeout)
  timeout = setTimeout(() => { $('toast').hidden = true }, 4500)
}

async function request(path, data) {
  let options
  if (data !== undefined) {
    const binary = data instanceof File
    const headers = {'X-Studio': '1'}
    if (!binary) headers['Content-Type'] = 'application/json'
    options = {method: 'POST', headers, body: binary ? data : JSON.stringify(data)}
  }
  const response = await fetch(path, options)
  const result = await response.json()
  if (!response.ok) throw Object.assign(new Error(result.error), {status:response.status})
  return result
}

let revision, history, edit, pending, saving, conflict, timer
let frame = 0, index = -1, marks = null, loop = false, muted = false
const assets = new Map()
const asset = id => assets.get(id)
const clip = () => edit.clips[index]
const start = i => edit.clips.slice(0, i).reduce((sum, c) => sum + duration(c), 0)

function queue() {
  pending = edit
  if (conflict) return
  $('saved').textContent = 'Saving…'
  clearTimeout(timer)
  timer = setTimeout(save, 240)
}
async function save() {
  if (!pending || saving || conflict) return
  saving = true
  try {
    while (pending) {
      const next = pending
      revision = (await request('api/save', {edit:next, revision})).revision
      if (pending === next) pending = null
    }
    $('saved').textContent = 'Saved'
    $('saved').classList.remove('warning')
  } catch (error) {
    conflict = error.status === 409
    $('saved').textContent = conflict ? 'Conflict' : 'Retry save'
    $('saved').classList.add('warning')
    notify(conflict ? 'Another tab has newer edits. Reload to use them. This tab has unsaved changes.' : error.message)
  } finally { saving = false }
}
$('saved').onclick = () => conflict ? notify('Reload to use the newer version. Changes here are unsaved.') :
  pending ? save() : notify('Project saved on this computer')
window.onbeforeunload = e => {
  if (pending) { e.preventDefault(); e.returnValue = true }
}
document.addEventListener('visibilitychange', () => { if (document.hidden) save() })

const pageSize = 40
let cuePage = 0

function showTab(name, cueIndex) {
  for (const tab of all('[data-tab]')) {
    const active = tab.dataset.tab === name
    tab.classList.toggle('active', active)
    tab.setAttribute('aria-pressed', active)
    $(tab.dataset.tab).hidden = !active
  }
  if (cueIndex !== undefined) {
    $('search').value = ''
    listCues(Math.floor(cueIndex / pageSize))
    $('cues').children[cueIndex % pageSize]?.querySelector('textarea').focus()
  }
}
for (const tab of all('[data-tab]')) tab.onclick = () => showTab(tab.dataset.tab)

function library() {
  $('count').textContent = assets.size
  $('assets').replaceChildren(...Array.from(assets.values(), item => {
    const isVideo = item.kind === 'video'
    const button = control('', () => {
      if (isVideo) commit(append(edit, item), total(edit))
      else if (edit.music !== item.id) commit({...edit, music:item.id})
    }, 'asset')
    button.title = (isVideo ? 'Append video · ' : 'Use music · ') + item.name
    const image = element('div', '', 'thumb')
    if (isVideo) {
      const img = element('img')
      img.alt = ''
      img.loading = 'lazy'
      img.src = 'poster/' + item.id
      image.append(img)
    } else icon(image, 'music')
    const info = element('div')
    info.append(element('b', item.name), element('small', clock(item.frames).slice(0, -3)
      + '  ·  ' + (isVideo ? item.width + ' × ' + item.height : 'Audio')))
    button.append(image, info, icon(element('i'), item.id === edit.music ? 'check' : 'plus'))
    return button
  }))
  $('mix').hidden = !edit.music
  $('level').value = edit.musicDb
  $('db').textContent = edit.musicDb + ' dB'
}

async function upload(files) {
  showTab('media')
  if ($('import').disabled) return notify('Wait for this import to finish')
  $('import').disabled = true
  const label = $('import').lastChild
  for (const file of files) {
    label.textContent = 'Importing ' + file.name
    try {
      const {asset:item} = await request('api/import?name=' + encodeURIComponent(file.name), file)
      assets.set(item.id, item)
      library()
    } catch (error) { notify(file.name + ' · ' + error.message) }
  }
  $('upload').value = ''
  label.textContent = 'Import media'
  $('import').disabled = false
}
$('import').onclick = () => $('upload').click()
$('upload').onchange = e => upload([...e.target.files])
document.ondragover = e => e.preventDefault()
document.ondrop = e => { e.preventDefault(); upload([...e.dataTransfer.files]) }
$('unmix').onclick = () => commit({...edit, music:null})
$('level').oninput = e => { $('db').textContent = e.target.value + ' dB' }
$('level').onchange = e => commit({...edit, musicDb:e.target.valueAsNumber})

function inspect() {
  const c = clip()
  $('properties').hidden = !c
  for (const id of ['delete','duplicate','reset','split','play','in','out','make','previous','next','last','home','addCue','addShort']) {
    $(id).disabled = !c
  }
  $('left').disabled = !c || index === 0
  $('right').disabled = !c || index === edit.clips.length - 1
  $('empty').hidden = !!c
  if (!c) return
  const item = asset(c.asset)
  $('filename').textContent = item.name
  $('dimensions').textContent = item.width + ' × ' + item.height
  $('start').value = sec(c.start)
  $('end').value = sec(c.end)
  $('speed').value = c.speed
  $('mute').checked = c.mute
  $('mute').disabled = !item.audio
  $('focus').value = c.focus * 100
  $('position').textContent = $('focus').value + '%'
  $('looks').style.setProperty('--poster', 'url("poster/' + item.id + '")')
  for (const key of ['fit', 'look']) {
    for (const el of all('[data-' + key + ']')) {
      el.setAttribute('aria-pressed', el.dataset[key] === c[key])
    }
  }
}

function tick(at, follow = true) {
  frame = at
  const selection = locate(edit, frame)?.index ?? -1
  timeline.tick(at, selection, follow)
  if (index !== selection) { index = selection; inspect() }
}
function seek(at, follow = true) {
  const target = Math.max(0, Math.min(total(edit) - 1, at))
  player.show(edit, target)
  tick(target, follow)
}
function pause() { player.pause() }
function toggle() {
  if (player.playing) return pause()
  if (frame >= total(edit) - 1) seek(0)
  player.play()
}
const player = createPlayer({
  onError:notify, onFrame:tick,
  onPlaying(playing) {
    icon($('play'), playing ? 'pause' : 'play')
    if (loop && !playing && frame === total(edit) - 1) {
      queueMicrotask(() => { if (loop && frame === total(edit) - 1 && !document.hidden) toggle() })
    }
  },
})
const timeline = createTimeline({asset, request, seek, commit, notify, showTab})
const openExport = createExport({request, notify, pause, current:() => ({edit, marks})})
$('export').onclick = () => openExport()

function render(next, at) {
  const changedNotes = edit?.captions !== next.captions || edit?.shorts !== next.shorts ||
    total(edit) !== total(next)
  if (edit && edit.shorts !== next.shorts && edit.clips !== next.clips) marks = null
  const changedMix = !edit || edit.music !== next.music || edit.musicDb !== next.musicDb
  edit = next
  if (changedMix) library()
  document.title = edit.name + ' · Reel Studio'
  $('name').value = edit.name
  $('name').style.width = width(edit.name)
  $('aspect').value = edit.aspect
  document.querySelector('.canvas').style.aspectRatio = edit.aspect.replace(':','/')
  const [x,y] = edit.aspect.split(':').map(Number)
  document.querySelector('.canvas').style.width = 'min(100%, ' + x/y*100 + 'cqh)'
  $('undo').disabled = !history.canUndo
  $('redo').disabled = !history.canRedo
  timeline.draw(edit)
  updateMarks(marks)
  if (changedNotes) annotations()
  index = -2
  seek(at)
}
function commit(next, at = frame) {
  if (next === edit) return
  if (next.captions.length > 10000) return notify('Limit the project to 10,000 captions')
  if (next.shorts.length > 1000) return notify('Limit the project to 1,000 shorts')
  if (next.clips.length > 256) return notify('A project can contain up to 256 clips')
  render(history.push(next), at)
  queue()
}
function restore(next) {
  if (next !== edit) { render(next, frame); queue() }
}
$('undo').onclick = () => restore(history.undo())
$('redo').onclick = () => restore(history.redo())
$('name').oninput = e => { e.target.style.width = width(e.target.value) }
$('name').onchange = e => {
  const name = e.target.value.trim() || edit.name
  e.target.value = name
  if (name !== edit.name) commit({...edit, name})
}
$('aspect').onchange = e => commit({...edit, aspect:e.target.value})

// Source changes keep the same selected clip and clamp the edited playhead.
function adjust(changes) {
  const next = patch(edit, index, changes)
  const at = Math.min(frame, start(index) + duration(next.clips[index]) - 1)
  commit(next, at)
  inspect()
}
$('start').onchange = $('end').onchange = () => {
  const a = read($('start')), b = read($('end'))
  const next = b <= asset(clip().asset).frames ? trim(edit, index, a, b) : edit
  if (next === edit && (a !== clip().start || b !== clip().end)) notify('Choose valid times inside the source')
  commit(next, start(index))
  inspect()
}
$('speed').onchange = e => adjust({speed:Number(e.target.value)})
$('mute').onchange = e => adjust({mute:e.target.checked})
$('focus').oninput = e => {
  const focus = e.target.valueAsNumber / 100
  $('position').textContent = e.target.value + '%'
  player.show(patch(edit, index, {focus}), frame)
}
$('focus').onchange = e => adjust({focus:e.target.valueAsNumber / 100})
for (const button of all('[data-look],[data-fit]')) button.onclick = () => adjust({...button.dataset})
$('reset').onclick = () => adjust({fit:'cover', focus:.5, look:'original', speed:1, mute:false})

$('split').onclick = () => {
  const next = split(edit, index, frame)
  if (next === edit) return notify('Choose a frame inside the clip. At this speed, try the next frame.')
  commit(next)
}
$('delete').onclick = () => commit(remove(edit, index), start(index))
$('duplicate').onclick = () => commit(duplicate(edit, index), start(index + 1))
$('left').onclick = () => commit(move(edit, index, index - 1), start(index - 1))
$('right').onclick = () => commit(move(edit, index, index + 1), start(index) + duration(edit.clips[index + 1]))
$('home').onclick = () => seek(0)
$('last').onclick = () => seek(total(edit) - 1)
$('previous').onclick = () => seek(frame > start(index) ? start(index) : start(Math.max(0, index - 1)))
$('next').onclick = () => seek(start(index + 1))
$('play').onclick = $('monitor').onclick = toggle
$('sound').onclick = () => {
  muted = !muted
  player.setMuted(muted)
  $('sound').setAttribute('aria-pressed', muted)
  icon($('sound'), muted ? 'muted' : 'sound')
}
$('loop').onclick = () => $('loop').setAttribute('aria-pressed', loop = !loop)
$('safe').onclick = () => $('safe').setAttribute('aria-pressed', !($('guides').hidden = !$('guides').hidden))
$('full').onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await $('viewer').requestFullscreen()
  } catch { notify('Full screen is unavailable in this browser') }
}
$('empty').onclick = () => showTab('media')
$('keys').onclick = () => { pause(); $('shortcuts').showModal() }

function updateMarks(bounds) {
  marks = bounds
  timeline.mark(marks)
  $('clear').hidden = !marks
  $('markIn').value = sec(marks?.[0] ?? 0)
  $('markOut').value = sec(marks?.[1] ?? total(edit))
}
function valid(a, b) {
  if (a >= 0 && b > a && b <= total(edit)) return true
  notify('Choose an out point after the in point and within the timeline')
  return false
}
$('in').onclick = () => updateMarks([frame, marks?.[1] > frame ? marks[1] : total(edit)])
$('out').onclick = () => {
  const end = frame === total(edit) - 1 ? frame + 1 : frame
  if (!end) return notify('Move the playhead past the first frame')
  updateMarks([marks?.[0] < end ? marks[0] : 0, end])
}
$('clear').onclick = () => updateMarks(null)
$('markIn').onchange = $('markOut').onchange = () => {
  const a = read($('markIn')), b = read($('markOut'))
  updateMarks(valid(a, b) ? [a,b] : marks)
}
$('make').onclick = () => {
  showTab('shorts')
  if (!marks) updateMarks([start(index), start(index + 1)])
  $('shortName').focus()
}
$('addShort').onclick = () => {
  const name = $('shortName').value.trim() || 'Short ' + (edit.shorts.length + 1)
  const [start,end] = marks || [0,total(edit)]
  if (!valid(start, end)) return
  commit({...edit, shorts:[...edit.shorts, {name, start, end, stale:false}]})
  $('shortName').value = ''
}
$('addCue').onclick = () => {
  const text = $('words').value.trim()
  if (!validCaption(text)) return notify('Use plain caption text without blank lines, tabs or time codes')
  $('search').value = ''
  const cue = {text, start:frame, end:Math.min(frame + 75, total(edit))}
  const captions = [...edit.captions, cue].sort((a,b) => a.start - b.start)
  cuePage = Math.floor(captions.indexOf(cue) / pageSize)
  commit({...edit, captions})
  $('words').value = ''
}

function discard(key, i) {
  const el = control('', () => commit({...edit, [key]:edit[key].filter((_, n) => i !== n)}))
  el.title = key === 'shorts' ? 'Delete short' : 'Delete caption'
  return icon(el, 'trash')
}

function annotations() {
  $('moments').replaceChildren(...edit.shorts.map((short, i) => {
    const {name, start, end, stale} = short
    const card = element('div', '', 'short')
    const line = element('div', '', 'row')
    const choose = () => {
      if (!valid(start,end)) return
      updateMarks([start,end])
      seek(start)
    }
    line.append(control(name, choose, 'grow'), discard('shorts', i))
    card.append(line, element('small', clock(start) + ' – ' + clock(end)))
    const actions = element('div', '', 'row')
    if (end > total(edit)) card.append(element('p','Review · Outside edit. Adjust marks and save a new short.', 'warning'))
    else {
      actions.append(control('Play', () => { choose(); player.play(end) }))
      if (stale) {
        card.append(element('p', 'Timeline changed. Play this range before confirming.', 'warning'))
        actions.append(control('Review & keep', () => {
          const shorts = edit.shorts.slice()
          shorts[i] = {...short, stale:false}
          commit({...edit,shorts})
          choose()
        }, 'secondary'))
      } else actions.append(control('Export', () => openExport(i), 'render secondary'))
    }
    card.append(actions)
    return card
  }))
  listCues()
}

$('loadSrt').onclick = () => $('srt').click()
$('srt').onchange = async e => {
  const [file] = e.target.files
  if (!file) return
  e.target.value = ''
  try {
    if (file.size > 1500000) throw new Error('Import an SRT under 1.5 MB')
    const cues = parseSrt(await file.text())
    if (cues.some(c => c.end > total(edit))) throw new Error('SRT extends past this timeline. Check the edit or subtitle times.')
    const captions = [...edit.captions, ...cues].sort((a,b) => a.start - b.start)
    if (new Blob([JSON.stringify({...edit,captions})]).size > 2050000) throw new Error('This import exceeds the project size limit')
    $('search').value = ''
    cuePage = 0
    commit({...edit,captions})
  } catch (error) { notify(error.message) }
}
$('search').oninput = () => listCues(0)
function listCues(page = cuePage) {
  const term = $('search').value.toLocaleLowerCase()
  const matches = edit.captions.map((_, i) => i).filter(i =>
    !term || edit.captions[i].text.toLocaleLowerCase().includes(term))
  const size = pageSize
  page = Math.min(page, Math.max(0, Math.ceil(matches.length / size) - 1))
  cuePage = page
  const prev = control('Previous', () => listCues(page - 1))
  const next = control('Next', () => listCues(page + 1))
  prev.disabled = page === 0
  next.disabled = (page + 1) * size >= matches.length
  $('pager').hidden = matches.length <= size
  $('pager').replaceChildren(prev,element('small', (page+1) + ' / ' + Math.ceil(matches.length/size)),next)
  if (!matches.length && term) return $('cues').replaceChildren(element('p','No matching captions'))
  $('cues').replaceChildren(...matches.slice(page*size,(page+1)*size).map(i => {
    const cue = edit.captions[i]
    const card = element('div', '', 'caption')
    const line = element('div', '', 'row')
    const text = element('textarea')
    const pair = element('div', '', 'pair')
    text.setAttribute('aria-label', 'Caption ' + (i+1))
    text.maxLength = 2000
    text.value = cue.text
    line.append(control(clock(cue.start), () => seek(cue.start)), discard('captions', i))
    const update = change => {
      const captions = edit.captions.slice()
      captions[i] = {...cue, ...change}
      commit({...edit,captions})
    }
    text.onchange = () => {
      if (!validCaption(text.value.trim())) {
        text.value = cue.text
        return notify('Use plain caption text without blank lines, tabs or time codes')
      }
      update({text:text.value.trim()})
    }
    for (const side of ['start', 'end']) {
      const input = element('input')
      input.type = 'number'
      input.step = '0.001'
      input.setAttribute('aria-label','Caption ' + side + ' in seconds')
      input.value = sec(cue[side])
      input.onchange = () => {
        const next = {...cue, [side]:read(input)}
        if (valid(next.start,next.end)) update(next)
        else input.value = sec(cue[side])
      }
      pair.append(input)
    }
    card.append(line,text,pair)
    if (cue.end > total(edit)) card.append(element('p','Caption extends past the edit', 'warning'))
    return card
  }))
}

document.addEventListener('keydown', e => {
  if (!edit || document.querySelector('dialog[open]')) return
  const key = e.key.toLowerCase()
  if (e.target.matches('input, textarea, select')) {
    if (key === 'enter' && e.target.matches('input')) e.target.blur()
    return
  }
  if (e.metaKey || e.ctrlKey) {
    if (key !== 'z') return
    e.preventDefault()
    $(e.shiftKey ? 'redo' : 'undo').click()
  } else if (!e.altKey) {
    const map = {s:'split', i:'in', o:'out', delete:'delete', home:'home', end:'last', '?':'keys',' ':'play'}
    if (key === 'arrowleft' || key === 'arrowright') {
      e.preventDefault()
      seek(frame + (key === 'arrowleft' ? -1 : 1) * (e.shiftKey ? 30 : 1))
    } else if (Object.hasOwn(map, key)) {
      e.preventDefault()
      $(map[key]).click()
    }
  }
})

try {
  const state = await request('api/project')
  revision = state.revision
  for (const item of state.assets) assets.set(item.id, item)
  history = new History(state.edit)
  render(state.edit, 0)
  $('saved').textContent = 'Saved'
} catch (error) {
  $('saved').textContent = 'Open failed'
  notify(error.message)
  console.error(error)
}
