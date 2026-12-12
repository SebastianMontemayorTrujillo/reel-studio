import assert from 'node:assert/strict'
import test from 'node:test'
import {
  append, duplicate, duration, History, locate, move, patch, remove, split, total, trim,
} from '../scripts/studio/model.mjs'

const first = {id: 'c1', asset: 'dawn', start: 15, end: 105, speed: 1,
  mute: false, fit: 'cover', focus: .5, look: 'original'}
const second = {...first, id: 'c3', asset: 'tide', start: 45, end: 135, speed: 1.5, mute: true}
const edit = {
  name: 'Golden hour', aspect: '16:9', clips: [first, second], music: 'wind', musicDb: -6,
  captions: [{start: 80, end: 113, text: 'On the water'}],
  shorts: [{name: 'Opening', start: 65, end: 150, stale: false}],
}
const asset = {id: 'cloud', name: 'Cloud.mp4', kind: 'video', frames: 300, audio: false}

// Fail immediately if a command changes a history snapshot in place.
for (const list of [edit.clips, edit.captions, edit.shorts]) {
  list.forEach(Object.freeze)
  Object.freeze(list)
}
Object.freeze(edit)
Object.freeze(asset)

test('duration rounds once, with ties to even as in render_plan.py', () => {
  for (const [length, speed, frames] of [
    [9, .5, 18], [7, .75, 9], [11, 1.25, 9], [10, 1.5, 7], [7, 2, 4], [9, 2, 4], [1, 2, 0],
  ]) {
    assert.equal(duration({...first, speed, end: first.start + length}), frames)
  }
  assert.equal(total(edit), 150)
})

test('the out frame of one clip is the in frame of the next, including for short marks', () => {
  assert.deepEqual(locate(edit, 89), {clip: first, index: 0, start: 0, source: 104})
  assert.deepEqual(locate(edit, 90), {clip: second, index: 1, start: 90, source: 45})
  assert.equal(locate(edit, 91).source, 46)
  assert.equal(locate(edit, 149).source, 133)
  for (const frame of [-1, 1.5, 150, NaN]) assert.equal(locate(edit, frame), null)
  assert.equal(locate({...edit, clips: []}, 0), null)
})

test('frame lookup on a two-hour cut uses the edited clock', () => {
  const hour = 60 * 60 * 30
  const long = {...edit, clips: [{...first, end: first.start + hour},
    {...second, end: second.start + hour / 2, speed: .5}]}
  assert.equal(total(long), 2 * hour)
  assert.equal(locate(long, 2 * hour - 1).source, second.start + hour / 2 - 1)
  assert.equal(locate(long, 2 * hour), null)
})

test('split uses an absolute playhead, keeps settings and assigns a fresh right ID', () => {
  const cut = split(edit, 1, 110)
  const [a, b, c] = cut.clips
  assert.deepEqual([a, b, c], [first, {...second, end: 75}, {...second, start: 75, id: c.id}])
  assert.equal(new Set([a.id, b.id, c.id]).size, 3)
  assert.equal(locate(cut, 110).clip, c)
  for (const frame of [88, 90, 91.5, 150]) assert.equal(split(edit, 1, frame), edit)
})

test('split only succeeds if a source boundary preserves both join and total', () => {
  for (const speed of [.5, .75, 1, 1.25, 1.5, 2]) {
    for (let length = 2; length <= 24; length++) {
      const clip = {...first, speed, end: first.start + length}
      const before = {...edit, clips: [clip]}
      const possible = new Set()
      for (let at = clip.start + 1; at < clip.end; at++) {
        const left = duration({...clip, end: at})
        if (left + duration({...clip, start: at}) === total(before)) possible.add(left)
      }
      for (let frame = 1; frame < total(before); frame++) {
        const after = split(before, 0, frame)
        if (!possible.has(frame)) {
          assert.equal(after, before)
        } else {
          assert.equal(duration(after.clips[0]), frame)
          assert.equal(after.clips[0].end, after.clips[1].start)
          assert.equal(total(after), total(before))
        }
      }
    }
  }
})

test('trim accepts source coordinates and excludes the out frame', () => {
  const cut = trim(edit, 1, 63, 93)
  assert.equal(total(cut), 110)
  assert.equal(locate(cut, 90).source, 63)
  assert.equal(locate(cut, 110), null)
  assert.deepEqual(trim(cut, 1, 45, 135).clips, edit.clips)
  for (const [a, b] of [[-1, 30], [60, 60], [10, 2], [1, 5.1], [45, 135]]) {
    assert.equal(trim(edit, 1, a, b), edit)
  }
  const tiny = trim(edit, 1, 50, 51)
  assert.equal(patch(tiny, 1, {speed: 2}), tiny)
  const fast = patch(edit, 1, {speed: 2})
  assert.equal(trim(fast, 1, 50, 51), fast)
})

test('append, duplicate, move and remove work on copies with stable clip IDs', () => {
  const added = append(edit, asset)
  assert.deepEqual(added.clips[2], {...first, id: added.clips[2].id, asset: 'cloud', start: 0, end: 300})
  const copied = duplicate(added, 0)
  const clone = copied.clips[1]
  assert.deepEqual(clone, {...first, id: clone.id})
  assert.equal(new Set(copied.clips.map(c => c.id)).size, 4)
  assert.equal(total(copied), 540)
  const moved = move(copied, 0, 2)
  assert.deepEqual(moved.clips, [clone, second, first, added.clips[2]])
  assert.deepEqual(remove(move(moved, 2, 0), 1).clips, added.clips)
  assert.deepEqual(remove(remove(edit, 1), 0).clips, [])
  assert.deepEqual(edit.clips, [first, second])
})

test('structural edits flag shorts for review and leave all absolute times alone', () => {
  for (const next of [split(edit, 0, 30), trim(edit, 0, 30, 60), move(edit, 0, 1),
    duplicate(edit, 0), remove(edit, 1), append(edit, asset), patch(edit, 1, {speed: .75})]) {
    assert.deepEqual(next.shorts, [{name: 'Opening', start: 65, end: 150, stale: true}])
    assert.deepEqual(next.captions, edit.captions)
  }
  assert.equal(edit.shorts[0].stale, false)
})

test('inspector settings preserve short validity and reject invalid or no-op changes', () => {
  const changes = {mute: true, look: 'vivid', fit: 'blur', focus: 0}
  const next = patch(edit, 0, changes)
  assert.deepEqual(next.clips[0], {...first, ...changes})
  assert.deepEqual(next.shorts, edit.shorts)
  for (const change of [{}, {speed: 1}, {speed: 1.2}, {mute: 1}, {focus: -1}, {focus: NaN},
    {focus: '0.5'}, {fit: 'contain'}, {look: 'cold'}, {mute: true, id: 'bad'}, {start: 30}]) {
    assert.equal(patch(edit, 0, change), edit)
  }
})

test('invalid operations return the same edit and do not disturb history', () => {
  for (const next of [remove(edit, -1), duplicate(edit, .2), move(edit, 0, 2), move(edit, 0, 0),
    patch(edit, 2, {mute: true}), trim(edit, 2, 0, 20), split(edit, 2, 15),
    append(edit, {...asset, kind: 'audio'}), append(edit, {...asset, frames: 0})]) {
    assert.equal(next, edit)
  }
  const history = new History(edit)
  assert.equal(history.undo(), edit)
  assert.equal(history.canUndo, false)
  const cut = history.push(remove(edit, 0))
  assert.equal(history.canUndo, true)
  assert.equal(history.undo(), edit)
  assert.equal(history.current.shorts[0].stale, false)
  history.push(move(edit, 0, 0))
  assert.equal(history.canRedo, true)
  assert.equal(history.redo(), cut)
  assert.equal(history.redo(), cut)
  history.undo()
  history.push({...edit, name: 'Coast'})
  assert.equal(history.canRedo, false)
  assert.equal(history.current.name, 'Coast')
})

test('history retains at most 100 undo steps', () => {
  const history = new History(edit)
  for (let i = 1; i <= 105; i++) history.push({...edit, name: String(i)})
  for (let i = 0; i < 100; i++) history.undo()
  assert.equal(history.current.name, '5')
  assert.equal(history.canUndo, false)
})

test('import multiline UTF-8 SRT into edited frames with CRLF and hour boundaries', async () => {
  const {parseSrt} = await import('../scripts/studio/model.mjs')
  const srt = '\uFEFF1\r\n00:00:00,033 --> 00:00:02,000\r\n¡Hola!\r\nThanks\r\n\r\n' +
    '2\r\n01:00:00,100 --> 01:00:03,400\r\nOutro\r\n'
  assert.deepEqual(parseSrt(srt), [
    {start:1, end:60, text:'¡Hola!\nThanks'},
    {start:108003, end:108102, text:'Outro'},
  ])
})

test('caption import cannot smuggle a second timing or create empty or inverted cuts', async () => {
  const {parseSrt} = await import('../scripts/studio/model.mjs')
  const good = '1\n00:00:00,033 --> 00:00:02,000\nTest'
  for (const text of ['', 'bad', good + '\n' + good, good.replace('02,000','00,040'),
    good.replace('Test', ''), good.replace('Test', 'A'.repeat(2001))]) {
    assert.throws(() => parseSrt(text), /caption|SRT/i)
  }
})
