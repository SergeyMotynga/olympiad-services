import { useEffect, useRef, useState } from 'react'
import { Camera, ImagePlus, X } from 'lucide-react'
import { api } from './api.js'
import { scan, originals, pendingSubmission } from './scan.js'
import { ManualSheet, bonusLabel } from './ManualSheet.jsx'

export function SubmissionDialog({ entry, editable, account, lookup, pending, onPending, onStorageError, onClose, onDone, onError }) {
  const [recent, setRecent] = useState([])
  const [warning, setWarning] = useState('')
  const [checked, setChecked] = useState('')
  const [manual, setManual] = useState(false)
  useEffect(() => {
    if (editable && !lookup) originals(account.account_id).then(setRecent).catch(() => setWarning('Хранилище оригиналов недоступно.'))
  }, [account.account_id, editable, lookup])
  const dialog = useRef(null)
  const camera = useRef(null)
  const upload = useRef(null)
  const [picked, setPicked] = useState(pending?.picked ?? null)
  const [team, setTeam] = useState(pending?.picked?.sheet.team_number ?? entry?.team_number ?? '')
  const [number, setNumber] = useState(pending?.number ?? entry?.task_number ?? '')
  const [preview, setPreview] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [invalid, setInvalid] = useState(false)
  const sheet = picked?.sheet ?? entry
  const heading = lookup ? 'Проверить сдачу' : !entry ? 'Новый бланк' : editable ? 'Исправить бланк' : 'Фото бланка'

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
  }, [entry, picked?.file])

  async function choose(event) {
    const file = event.target.files[0]
    event.target.value = ''
    if (file) await processFile(file, true)
  }

  async function processFile(file, remember) {
    setManual(false)
    setChecked('')
    setBusy('Читаем QR…')
    setError('')
    setInvalid(true)
    setPicked(null)
    setPreview('')
    try {
      const result = await scan(file)
      if (!lookup && remember) {
        try {
          setRecent(await originals(account.account_id, file))
        } catch {
          setWarning('Не удалось сохранить оригинал на устройстве.')
        }
      }
      setPicked(result)
      if (!result.qr) {
        setError('QR не читается. Снимите бланк ещё раз.' )
        return
      }
      if (lookup) {
        const response = await api.lookup(result.qr)
        setChecked(response.accepted ? 'Бланк уже принят' : 'В этом периоде бланк не принят')
        return
      }
      setTeam(result.sheet.team_number)
      setNumber('')
      setInvalid(false)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy('')
    }
  }

  async function clearPending() {
    await pendingSubmission(account.account_id, null, picked.key)
    onPending(null)
    onStorageError('')
  }

  async function discard() {
    setBusy('Удаляем локальную копию…')
    try {
      await clearPending()
      onClose()
    } catch (failure) {
      setError(failure.message)
      setBusy('')
    }
  }

  async function save(event) {
    event.preventDefault()
    if (lookup || invalid || busy || (!entry && !picked)) return
    const body = new FormData()
    if (picked) {
      body.set('photo', picked.file)
      body.set('qr', picked.qr)
      if (picked.manual) body.set('manual', 'true')
    }
    if (sheet.bonus) body.set('task_number', number)
    if (entry) {
      body.set('revision', entry.revision)
      body.set('team_number', team)
    }
    setBusy('Сохраняем…')
    setError('')
    try {
      if (entry) return onDone(await api.correct(entry.id, body))
      const saved = await pendingSubmission(account.account_id, { picked, number }, picked.key)
      onPending(saved)
      const receipt = await api.submit(body, picked.key)
      try {
        await clearPending()
      } catch {
        onStorageError('Квитанция получена. Не удалось удалить локальную копию. Проверьте историю и обновите страницу.')
      }
      onDone(receipt)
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
      {pending && <p role="status">Квитанция не получена. Повторите отправку с тем же фото или проверьте историю.</p>}
      {editable && <fieldset className="stack" disabled={!!busy || !!pending}>
        {!pending && <>
        <input ref={camera} hidden type="file" accept="image/jpeg,image/png" capture="environment" onChange={choose} />
        <input ref={upload} hidden type="file" accept="image/jpeg,image/png" onChange={choose} />
        <div className="sheet-actions">
          <button type="button" className="secondary" onClick={() => camera.current.click()}><Camera size={18} />Снять фото</button>
          <button type="button" className="secondary" onClick={() => upload.current.click()}><ImagePlus size={18} />Выбрать файл</button>
        </div>
        <p className="muted small">Один бланк в кадре. JPEG или PNG до 24 МБ. После сжатия до 8 МБ.</p>
        {picked && !picked.qr && !lookup && (manual
          ? <ManualSheet onPick={({ qr, task_number }) => {
            const selected = JSON.parse(qr)
            setPicked({ ...picked, qr, sheet: selected, manual: true })
            setTeam(selected.team_number)
            setNumber(task_number ?? '')
            setInvalid(false)
            setError('')
          }} />
          : <button type="button" className="secondary" onClick={() => setManual(true)}>Ввести вручную</button>)}
        {!lookup && recent.length > 0 && <details>
          <summary>Оригиналы на устройстве ({recent.length} из 3)</summary>
          <div className="stack">
            {recent.map((file, i) => <button key={i} type="button" className="secondary" onClick={() => processFile(file, false)}>
              {i + 1}. {file.name} · {new Date(file.lastModified).toLocaleTimeString('ru-RU')}
            </button>)}
            <button type="button" className="secondary" onClick={() => originals(account.account_id, null).then(setRecent).catch(() => setWarning('Не удалось очистить хранилище.'))}>Удалить оригиналы</button>
          </div>
        </details>}
        </>}
        {sheet && !invalid && <>
          {entry ? <label>Номер команды<input type="number" min="1" value={team} required onChange={event => setTeam(event.target.value)} /></label>
            : <strong>Команда {team}</strong>}
          {sheet.bonus ? <label>Номер задачи с бланка {bonusLabel(sheet.bonus)}
            <input type="number" required min="1" max="100" value={number} onChange={event => {
              setNumber(event.target.value)
              if (picked) setPicked({ ...picked, key: crypto.randomUUID() })
            }} /></label>
            : <p>{picked?.manual ? 'Введено вручную · Задача №' + number : !picked && entry ? 'Задача №' + entry.task_number : 'Задача определится по QR'}{sheet.attempt_number && ' · Попытка ' + sheet.attempt_number}</p>}
        </>}
      </fieldset>}
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {warning && <p role="status">{warning}</p>}
      {checked && <p role="status" className="summary">{checked}</p>}
      {editable && !lookup && <button className="primary" disabled={!!busy || invalid || (!picked && !entry)}>{entry ? 'Сохранить исправление' : 'Отправить бланк'}</button>}
      {pending && <button className="secondary" type="button" disabled={!!busy} onClick={discard}>Удалить незавершённую отправку с устройства</button>}
    </form>
  </dialog>
}
