import { useState } from 'react'
import { api } from './api.js'

export function bonusLabel(code) {
  return (code.startsWith('add_') ? '+' : '×') + code.at(-1)
}

export function ManualSheet({ onPick }) {
  const [team, setTeam] = useState('')
  const [options, setOptions] = useState([])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function find(offset) {
    setBusy(true)
    setMessage('')
    try {
      const rows = await api.choices(team, offset)
      setOptions(prev => offset ? [...prev, ...rows] : rows)
      if (!rows.length) setMessage(offset ? 'Показаны все бланки.' : 'У команды нет выданных бланков.')
    } catch (error) {
      setMessage(error.message)
    } finally {
      setBusy(false)
    }
  }

  return <fieldset className="stack" disabled={busy}>
    <label>Команда на бумаге<input type="number" min="1" value={team} onChange={event => {
      setOptions([])
      setMessage('')
      setTeam(event.target.value)
    }} /></label>
    <button className="secondary" type="button" disabled={!/^[1-9]\d*$/.test(team)} onClick={() => find(0)}>Найти бланки</button>
    {busy && <p role="status">Ищем бланки…</p>}
    {message && <p role="status">{message}</p>}
    {options.length > 0 && <label>Задача или бонус
      <select value="" onChange={event => onPick(options[Number(event.target.value)])}>
        <option disabled value="">Выберите бланк</option>
        {options.map(({ qr, task_number }, index) => {
          const sheet = JSON.parse(qr)
          const title = sheet.bonus ? 'Бонус ' + bonusLabel(sheet.bonus) : 'Задача №' + task_number
          const attempt = sheet.attempt_number ? ' · Попытка ' + sheet.attempt_number : ''
          return <option key={qr} value={index}>{title}{attempt} · {sheet.set_id.slice(0, 6)} / {sheet.sheet_id.slice(0, 6)}</option>
        })}
      </select>
    </label>}
    {options.length > 0 && options.length % 100 === 0 && !message &&
      <button type="button" className="secondary" onClick={() => find(options.length)}>Ещё бланки</button>}
  </fieldset>
}
