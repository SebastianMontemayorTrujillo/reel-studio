export function createExport({request, notify, pause, current}) {
  const byId = id => document.getElementById(id)
  const dialog = byId('exportDialog')
  const settings = byId('settings')
  const job = byId('job')
  const results = byId('results')
  const scope = byId('scope')
  const formats = [...byId('formats').querySelectorAll('input[type=checkbox]')]
  const start = byId('startJob')
  const cancel = byId('cancelJob')
  const progress = byId('progress')
  const status = byId('status')
  const message = document.createElement('p')
  dialog.setAttribute('aria-labelledby', 'exportTitle')
  progress.setAttribute('aria-label', 'Export progress')
  message.setAttribute('role', 'alert')

  function show(panel, title, header) {
    for (const section of [settings, job, results]) section.hidden = section !== panel
    byId('exportTitle').textContent = title
    byId('exportText').textContent = header
  }

  function configure(shortIndex = null) {
    const {edit, marks} = current()
    scope.replaceChildren(new Option('Full timeline', 'full'))
    if (marks) scope.add(new Option('Marked range', 'marked'))
    for (const [i, short] of edit.shorts.entries()) {
      const option = new Option(short.name + (short.stale ? ' (review required)' : ''), i)
      option.disabled = short.stale
      scope.add(option)
    }
    if (shortIndex !== null) scope.value = String(shortIndex)
    scope.onchange = () => {
      const aspect = scope.value === 'full' ? edit.aspect : '9:16'
      for (const box of formats) box.checked = box.value === aspect
    }
    scope.onchange()
    message.hidden = true
    results.replaceChildren()
    show(settings, 'Export video', 'Export')
    if (dialog.open) scope.focus()
  }

  function feedback(text) {
    const action = job.hidden ? start : cancel
    action.before(message)
    message.textContent = text
    message.hidden = false
    if (!dialog.open) notify(text)
  }

  function completed(files, description) {
    const video = document.createElement('video')
    video.controls = true
    video.preload = 'auto'
    video.src = files.find(file => file.name.endsWith('.mp4')).url
    video.setAttribute('aria-label', 'Rendered video')
    const summary = document.createElement('p')
    summary.textContent = description
    results.replaceChildren(video, summary)
    for (const {name, url} of files) {
      const link = document.createElement('a')
      link.href = url
      link.download = name
      link.textContent = 'Download ' + name
      results.append(link)
    }
    const warning = document.createElement('small')
    warning.textContent = 'Keep plan.json private. It contains local file paths.'
    const again = document.createElement('button')
    again.type = 'button'
    again.textContent = 'New export'
    again.onclick = () => configure()
    results.append(warning, again)
    show(results, 'Rendered snapshot', 'Export ready')
    if (dialog.open) video.focus()
    else notify('Export ready to review')
  }

  async function render(body, description) {
    show(job, 'Exporting video', 'Exporting')
    message.hidden = true
    progress.value = 0
    status.textContent = 'Preparing snapshot…'
    cancel.disabled = true
    const {id} = await request('api/render', body)
    const path = 'api/jobs/' + id
    cancel.disabled = false
    if (dialog.open) cancel.focus()
    cancel.onclick = async () => {
      cancel.disabled = true
      status.textContent = 'Canceling…'
      try {
        await request(path + '/cancel', {})
      } catch (error) {
        cancel.disabled = false
        feedback(error.message)
      }
    }

    // Closing the dialog leaves the job running. Retry only status reads.
    let failures = 0
    for (;;) {
      let state
      try {
        state = await request(path)
        failures = 0
      } catch (error) {
        if (++failures > 3) throw error
        status.textContent = 'Reconnecting to the local editor…'
        await new Promise(resolve => setTimeout(resolve, 1000))
        continue
      }
      if (state.status === 'done') return completed(state.files, description)
      if (state.status === 'canceled') throw new Error('Export canceled.')
      if (state.status === 'failed') throw new Error(state.error)
      progress.value = state.progress
      const percent = Math.round(state.progress * 100) + '%'
      byId('exportText').textContent = 'Export ' + percent
      if (!cancel.disabled) status.textContent = percent + ' complete. Close this dialog to keep editing.'
      await new Promise(resolve => setTimeout(resolve, 500))
    }
  }

  start.onclick = async () => {
    const aspects = formats.filter(box => box.checked).map(box => box.value)
    if (!aspects.length) return feedback('Select at least one format.')
    const {edit, marks} = current()
    const quality = byId('quality').value
    let range = null
    if (scope.value === 'marked') {
      if (!marks) return feedback('Set in and out points before exporting.')
      range = marks
    } else if (scope.value !== 'full') {
      const short = edit.shorts[scope.value]
      if (!short || short.stale) return feedback('Review this short before exporting.')
      range = [short.start, short.end]
    }
    const label = quality === 'draft' ? 'Draft' : 'Final'
    const description = [label, scope.selectedOptions[0].text, aspects.join(', ')].join(' · ')
    try {
      await render({edit, quality, aspects, range}, description)
    } catch (error) {
      if (current().edit !== edit) configure()
      else show(settings, 'Export video', 'Export')
      feedback(error.message)
      if (dialog.open) start.focus()
    }
  }

  dialog.addEventListener('close', () => results.querySelector('video')?.pause())
  return function open(shortIndex = null) {
    pause()
    if (job.hidden && (results.hidden || shortIndex !== null)) configure(shortIndex)
    dialog.showModal()
  }
}
