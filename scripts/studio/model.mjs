// Source and edited ranges are half-open intervals of 30 fps frames.
export function duration({start, end, speed}) {
  const frames = (end - start) / speed
  const floor = Math.floor(frames)
  // Match Python's round-to-even in render_plan.prepare.
  return frames - floor === .5 && floor % 2 === 0 ? floor : Math.round(frames)
}

export function total(edit) {
  return edit.clips.reduce((sum, clip) => sum + duration(clip), 0)
}

export function locate(edit, frame) {
  if (!Number.isSafeInteger(frame) || frame < 0) return null
  let start = 0
  for (const [index, clip] of edit.clips.entries()) {
    const end = start + duration(clip)
    if (frame < end) {
      const source = clip.start + Math.floor((frame - start) * clip.speed)
      return {index, clip, start, source}
    }
    start = end
  }
  return null
}

function newId(edit) {
  const used = new Set(edit.clips.map(clip => clip.id))
  let n = used.size + 1
  while (used.has('c' + n)) n++
  return 'c' + n
}

function validIndex(edit, index) {
  return Number.isInteger(index) && index >= 0 && index < edit.clips.length
}

function withClips(edit, clips, structural = true) {
  const shorts = structural ? edit.shorts.map(short => ({...short, stale: true})) : edit.shorts
  return {...edit, clips, shorts}
}

export function split(edit, index, frame) {
  const hit = locate(edit, frame)
  if (!hit || hit.index !== index || frame === hit.start) return edit
  const {clip, start} = hit
  const left = frame - start
  const offset = left * clip.speed
  // Rounding two pieces independently can shift the join or the end.
  // Check both neighboring source boundaries before rejecting the cut.
  for (const delta of [Math.floor(offset), Math.ceil(offset)]) {
    const boundary = clip.start + delta
    const a = {...clip, end: boundary}
    const b = {...clip, start: boundary}
    if (duration(a) !== left || duration(b) !== duration(clip) - left) continue
    const clips = edit.clips.slice()
    clips.splice(index, 1, a, {...b, id: newId(edit)})
    return withClips(edit, clips)
  }
  return edit
}

// The caller has the media registry and checks end <= asset.frames.
export function trim(edit, index, start, end) {
  if (!validIndex(edit, index) || !Number.isSafeInteger(start) ||
      !Number.isSafeInteger(end) || start < 0 || end <= start) return edit
  const clip = edit.clips[index]
  if (clip.start === start && clip.end === end) return edit
  const clips = edit.clips.slice()
  clips[index] = {...clip, start, end}
  return duration(clips[index]) > 0 ? withClips(edit, clips) : edit
}

export function move(edit, index, newIndex) {
  if (index === newIndex || !validIndex(edit, index) || !validIndex(edit, newIndex)) return edit
  const clips = edit.clips.slice()
  const [clip] = clips.splice(index, 1)
  clips.splice(newIndex, 0, clip)
  return withClips(edit, clips)
}

export function remove(edit, index) {
  if (!validIndex(edit, index)) return edit
  const clips = edit.clips.slice()
  clips.splice(index, 1)
  return withClips(edit, clips)
}

export function duplicate(edit, index) {
  if (!validIndex(edit, index)) return edit
  const clips = edit.clips.slice()
  clips.splice(index + 1, 0, {...clips[index], id: newId(edit)})
  return withClips(edit, clips)
}

export function append(edit, asset) {
  if (asset?.kind !== 'video' || typeof asset.id !== 'string' || !asset.id ||
      !Number.isSafeInteger(asset.frames) || asset.frames < 1) return edit
  const clip = {id: newId(edit), asset: asset.id, start: 0, end: asset.frames,
    speed: 1, mute: false, fit: 'cover', focus: .5, look: 'original'}
  return withClips(edit, [...edit.clips, clip])
}

const settings = {
  speed: value => [.5, .75, 1, 1.25, 1.5, 2].includes(value),
  mute: value => typeof value === 'boolean',
  fit: value => ['cover', 'blur'].includes(value),
  focus: value => Number.isFinite(value) && value >= 0 && value <= 1,
  look: value => ['original', 'mono', 'warm', 'vivid'].includes(value),
}

export function patch(edit, index, changes) {
  if (!validIndex(edit, index) || !changes || typeof changes !== 'object') return edit
  const clip = edit.clips[index]
  const entries = Object.entries(changes)
  if (entries.some(([key, value]) => !Object.hasOwn(settings, key) || !settings[key](value))) return edit
  if (entries.every(([key, value]) => clip[key] === value)) return edit
  const next = {...clip, ...changes}
  if (duration(next) < 1) return edit
  const clips = edit.clips.slice()
  clips[index] = next
  return withClips(edit, clips, next.speed !== clip.speed)
}

// Snapshots share unchanged clips, captions and selections. Treat them as immutable.
export class History {
  #past = []
  #future = []
  #current

  constructor(edit) { this.#current = edit }

  get current() { return this.#current }
  get canUndo() { return this.#past.length > 0 }
  get canRedo() { return this.#future.length > 0 }

  push(next) {
    if (next === this.#current) return this.#current
    this.#past.push(this.#current)
    if (this.#past.length > 100) this.#past.shift()
    this.#future.length = 0
    this.#current = next
    return this.#current
  }

  undo() {
    if (this.canUndo) {
      this.#future.push(this.#current)
      this.#current = this.#past.pop()
    }
    return this.#current
  }

  redo() {
    if (this.canRedo) {
      this.#past.push(this.#current)
      this.#current = this.#future.pop()
    }
    return this.#current
  }
}

export function validCaption(text) {
  return text.length <= 2000 && !/[\x00-\x09\x0b-\x1f]/.test(text) &&
    text.split('\n').every(line => line.trim() && !/^\s*[-+]?\d+:\d+:\d+.*-->/.test(line))
}

// Local transcribe.py output and plain UTF-8 SRT. Reject malformed blocks
// before touching the current edit, so import is a single undoable operation.
export function parseSrt(input) {
  const time = value => {
    const parts = /^(\d+):([0-5]\d):([0-5]\d)[,.](\d{3})$/.exec(value)
    if (!parts) return NaN
    const [,h,m,s,ms] = parts.map(Number)
    return Math.round((h*3600 + m*60 + s + ms/1000) * 30)
  }
  return input.trim().replace(/\r\n?/g, '\n').split(/\n[ \t]*\n+/).map((block, i) => {
    const lines = block.split('\n')
    if (/^\d+\s*$/.test(lines[0])) lines.shift()
    const span = lines.shift()?.trim().split(/\s+-->\s+/) ?? []
    const [start,end] = span.map(time)
    const text = lines.join('\n').trim()
    if (span.length !== 2 || !Number.isSafeInteger(end) || !(start < end) || !validCaption(text)) {
      throw new Error('Check timing and text in SRT caption ' + (i + 1))
    }
    return {start,end,text}
  })
}
