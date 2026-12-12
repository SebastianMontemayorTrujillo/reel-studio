import {duration, locate, total} from './model.mjs'

const FPS = 30
const filters = {
  original: 'none',
  mono: 'grayscale(1)',
  warm: 'sepia(.24) saturate(1.12)',
  vivid: 'saturate(1.28) contrast(1.06)',
}

// Keep the active decoder when seeking or cutting within the same asset.
function source(element, id) {
  const url = id ? 'media/' + encodeURIComponent(id) : null
  if (element.getAttribute('src') === url) return
  if (url) element.src = url
  else {
    element.removeAttribute('src')
    element.load()
  }
}

export function createPlayer({onFrame, onPlaying, onError}) {
  const video = document.getElementById('monitor')
  const backdrop = document.getElementById('backdrop')
  const context = backdrop.getContext('2d')
  const cue = document.getElementById('cue')
  const music = document.getElementById('music')
  music.loop = true
  music.preload = 'metadata'

  let edit, hit, frame, length, stop, animation
  let muted = false, playing = false, session = 0

  function setMuted(value) {
    muted = value
    video.muted = muted || !!hit?.clip.mute
    music.muted = muted
  }

  function drawBackdrop() {
    if (!hit || hit.clip.fit !== 'blur' || video.readyState < 2 || video.seeking) return
    const [w, h] = edit.aspect.split(':').map(Number)
    const {videoWidth: width, videoHeight: height} = video
    const sw = Math.min(width, height * w / h)
    const sh = Math.min(height, width * h / w)
    const {focus} = hit.clip
    context.filter = video.style.filter
    context.drawImage(video, (width - sw) * focus, (height - sh) * focus,
      sw, sh, 0, 0, backdrop.width, backdrop.height)
    backdrop.hidden = false
  }

  function update() {
    const text = hit ? edit.captions.filter(c => c.start <= frame && frame < c.end)
      .map(c => c.text).join('\n') : ''
    if (cue.textContent !== text) cue.textContent = text
    if (edit.music && length) {
      const fade = Math.min(.6 * FPS, length / 3)
      music.volume = 10 ** (edit.musicDb / 20) * Math.min(1, (length - frame) / fade)
    }
    drawBackdrop()
  }

  function seek() {
    if (!hit || !video.readyState) return
    const {clip, start} = hit
    video.playbackRate = clip.speed
    const seconds = (clip.start + (frame - start) * clip.speed) / FPS
    if (Math.abs(video.currentTime - seconds) > .0001) video.currentTime = seconds
  }

  function position(target) {
    frame = target
    hit = locate(edit, frame)
    const clip = hit?.clip
    video.hidden = !clip
    backdrop.hidden = true
    source(video, clip?.asset)
    if (clip) {
      const focus = clip.focus * 100 + '%'
      video.style.objectFit = clip.fit === 'blur' ? 'contain' : 'cover'
      video.style.objectPosition = clip.fit === 'blur' ? 'center' : focus + ' ' + focus
      video.style.filter = filters[clip.look]
      setMuted(muted)
      seek()
    }
    update()
  }

  function pause() {
    session++
    cancelAnimationFrame(animation)
    video.pause()
    music.pause()
    if (playing) {
      playing = false
      onPlaying(false)
    }
  }

  function show(next, target) {
    pause()
    edit = next
    length = total(edit)
    source(music, edit.music)
    position(Math.max(0, Math.min(length - 1, target)))
  }

  function syncMusic() {
    if (!edit?.music || !Number.isFinite(music.duration) || !music.duration) return
    music.currentTime = (frame / FPS) % music.duration
  }

  function startMusic() {
    if (!playing || !edit.music || video.seeking) return
    syncMusic()
    const token = session
    music.play().catch(error => {
      if (session === token && error.name !== 'AbortError') {
        onError('Cannot play this music in your browser. Render a draft to hear the mix.')
      }
    })
  }

  function startClip() {
    const token = ++session
    video.play().catch(() => {
      if (session !== token) return
      pause()
      onError('Cannot play this video in your browser. Try rendering a draft.')
    })
    animation = requestAnimationFrame(tick)
  }

  function play(endFrame) {
    if (!hit || playing) return
    stop = Math.min(length, endFrame ?? length)
    if (stop <= frame) return
    playing = true
    onPlaying(true)
    startClip()
  }

  function advance() {
    cancelAnimationFrame(animation)
    // Even adjacent clips can change speed. Restart both clocks together.
    video.pause()
    music.pause()
    const join = hit.start + duration(hit.clip)
    if (join >= stop) {
      const previous = frame
      position(stop - 1)
      if (frame !== previous) onFrame(frame)
      pause()
    } else {
      position(join)
      onFrame(frame)
      startClip()
    }
  }

  // Follow the media clock, including during buffering and at fractional speeds.
  // A slowed source can span multiple edited frames per decoded picture.
  function tick() {
    if (!playing) return
    if (video.paused && !video.ended) return pause()
    if (video.readyState >= 2 && !video.seeking) {
      const {clip, start} = hit
      const elapsed = (video.currentTime * FPS - clip.start) / clip.speed
      const next = start + Math.floor(elapsed + 1e-6)
      if (next >= stop || next >= start + duration(clip)) return advance()
      if (next > frame) {
        frame = next
        update()
        onFrame(frame)
      }
    }
    animation = requestAnimationFrame(tick)
  }

  video.addEventListener('loadedmetadata', seek)
  video.addEventListener('loadeddata', drawBackdrop)
  video.addEventListener('seeked', drawBackdrop)
  video.addEventListener('playing', startMusic)
  video.addEventListener('waiting', () => music.pause())
  video.addEventListener('ended', () => {
    if (playing && video.ended) advance()
  })
  video.addEventListener('error', () => {
    if (!hit) return
    pause()
    onError('Cannot load this video. Check the source or render a draft.')
  })
  music.addEventListener('loadedmetadata', syncMusic)
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) pause()
  })

  return {show, play, pause, setMuted, get playing() { return playing }}
}
