import { useEffect, useRef, useState } from 'react'
import { Camera, ImagePlus, X } from 'lucide-react'
import { api } from './api.js'
import { scan } from './scan.js'

export function bonusLabel(code) {
  return (code.startsWith('add_') ? '+' : '×') + code.at(-1)
}

export function SubmissionDialog({ entry, editable, onClose, onDone, onError }) {
  const dialog = useRef(null)
  const camera = useRef(null)
  const upload = useRef(null)
  const [picked, setPicked] = useState(null)
  const [team, setTeam] = useState(entry?.team_number ?? '')
  const [number, setNumber] = useState(entry?.task_number ?? '')
  const [preview, setPreview] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [invalid, setInvalid] = useState(false)
  const sheet = picked?.sheet ?? entry
  const heading = !entry ? 'Новый бланк' : editable ? 'Исправить бланк' : 'Фото бланка'

  useEffect(() => {
    const node = dialog.current
    node.showModal()
    return () => node.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let url
    async function load() {
      try {
        const image = picked?.file ?? (entry && await api.photo(entry.id, controller.signal))
        if (image && !controller.signal.aborted) {
          url = URL.createObjectURL(image)
          setPreview(url)
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure.message)
      }
    }
    void load()
    return () => {
      controller.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [entry, picked])

  async function choose(event) {
    const file = event.target.files[0]
    event.target.value = ''
    if (!file) return
    setBusy('Читаем QR…')
    setError('')
    setInvalid(true)
    setPicked(null)
    setPreview('')
    try {
      const result = await scan(file)
      setPicked(result)
      setTeam(result.sheet.team_number)
      setNumber('')
      setInvalid(false)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy('')
    }
  }

  async function save(event) {
    event.preventDefault()
    if (invalid || busy || (!entry && !picked)) return
    const body = new FormData()
    if (picked) {
      body.set('photo', picked.file)
      body.set('qr', picked.qr)
    }
    if (sheet.bonus) body.set('task_number', number)
    if (entry) {
      body.set('revision', entry.revision)
      body.set('team_number', team)
    }
    setBusy('Сохраняем…')
    setError('')
    try {
      onDone(entry ? await api.correct(entry.id, body) : await api.submit(body, picked.key))
    } catch (failure) {
      setError(failure.message)
      onError(failure)
    } finally {
      setBusy('')
    }
  }

  return <dialog ref={dialog} aria-labelledby="sheet-title" onCancel={(event) => {
    event.preventDefault()
    if (!busy) onClose()
  }}>
    <div className="intake-flex">
      <h2 id="sheet-title">{heading}</h2>
      <button className="icon-button" disabled={!!busy} aria-label="Закрыть" onClick={onClose}><X /></button>
    </div>
    <form className="stack" onSubmit={save}>
      {preview && <img className="sheet-preview" src={preview} alt="Бланк ответа" />}
      {editable && <fieldset className="stack" disabled={!!busy}>
        <input ref={camera} hidden type="file" accept="image/jpeg,image/png" capture="environment" onChange={choose} />
        <input ref={upload} hidden type="file" accept="image/jpeg,image/png" onChange={choose} />
        <div className="sheet-actions">
          <button type="button" className="secondary" onClick={() => camera.current.click()}><Camera size={18} />Снять фото</button>
          <button type="button" className="secondary" onClick={() => upload.current.click()}><ImagePlus size={18} />Выбрать файл</button>
        </div>
        <p className="muted small">Один бланк с QR в кадре. JPEG или PNG до 8 МБ и 16 Мп.</p>
        {sheet && !invalid && <>
          {entry ? <label>Номер команды<input type="number" min="1" value={team} required onChange={event => setTeam(event.target.value)} /></label>
            : <strong>Команда {team}</strong>}
          {sheet.bonus ? <label>Номер задачи с бланка {bonusLabel(sheet.bonus)}
            <input type="number" required min="1" max="100" value={number} onChange={event => {
              setNumber(event.target.value)
              if (picked) setPicked({ ...picked, key: crypto.randomUUID() })
            }} /></label>
            : <p>{!picked && entry ? 'Задача №' + entry.task_number : 'Задача определится по QR'}{sheet.attempt_number && ' · Попытка ' + sheet.attempt_number}</p>}
        </>}
      </fieldset>}
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {editable && <button className="primary" disabled={!!busy || invalid || (!picked && !entry)}>{entry ? 'Сохранить исправление' : 'Отправить бланк'}</button>}
    </form>
  </dialog>
}
