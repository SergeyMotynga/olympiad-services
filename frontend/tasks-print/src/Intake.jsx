import { useEffect, useState } from 'react'
import { Camera, Clock3, History, RefreshCw } from 'lucide-react'
import { api } from './api.js'
import { bonusLabel } from './ManualSheet.jsx'
import { SubmissionDialog } from './SubmissionDialog.jsx'
import { pendingSubmission } from './scan.js'
import './intake.css'

function date(value) {
  return new Date(value).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'medium' })
}

function Period({ period, canOpen, onOpen, onError }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function open(event) {
    event.preventDefault()
    const deadline = new FormData(event.currentTarget).get('deadline')
    setBusy(true)
    setError('')
    try {
      onOpen(await api.openPeriod(new Date(deadline).toISOString()))
    } catch (failure) {
      setError(failure.message)
      onError(failure)
    } finally {
      setBusy(false)
    }
  }

  return <section className="panel period intake-flex">
    <div className="section-title">
      <span className="section-icon"><Clock3 size={21} /></span>
      <div>
        <h2>{!period ? 'Приём не открыт' : period.active ? 'Приём открыт' : 'Приём завершён'}</h2>
        {period && <p className="muted small">{period.active ? 'До ' : 'Срок истёк '}{date(period.deadline)}</p>}
      </div>
    </div>
    {!period?.active && canOpen && <form className="period-form" onSubmit={open}>
      <label>Окончание по местному времени<input type="datetime-local" name="deadline" required /></label>
      <button className="secondary" disabled={busy}>Открыть приём</button>
    </form>}
    {error && <p role="alert" className="error">{error}</p>}
  </section>
}

function Filters({ onFilter }) {
  function apply(event) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const query = new URLSearchParams()
    for (const [field, value] of values) if (value) query.set(field, value)
    onFilter(query.toString())
  }
  return <form className="intake-filters" onSubmit={apply} onReset={() => onFilter('')}>
    <label>Команда<input name="team_number" type="number" placeholder="Все" min="1" /></label>
    <label>Задача<input name="task_number" type="number" placeholder="Все" min="1" max="100" /></label>
    <label>Статус<select name="status"><option value="">Все</option><option value="accepted">Принят</option><option value="rejected">Отклонён</option></select></label>
    <label>Автор<input name="author_id" placeholder="ID автора" /></label>
    <button className="secondary">Применить</button>
    <button type="reset" className="secondary">Сбросить</button>
  </form>
}

function Item({ row, account, canEdit, onSelect }) {
  const actor = id => id === account.account_id ? account.login : id
  return <li className="sheet-row">
    <div>
      <strong>Команда {row.team_number} · {row.task_number ? 'Задача №' + row.task_number : 'Без номера'}</strong>
      {row.manual && <span className="count">Вручную</span>}
      {row.bonus && <span className="count"> {bonusLabel(row.bonus)}</span>}
      {row.attempt_number && <span> · Попытка {row.attempt_number}</span>}
      <p className="muted small">{date(row.received_at)} · {actor(row.author_id)}</p>
      {row.edited_at && <p className="muted small">Исправлено {date(row.edited_at)} · {actor(row.edited_by)}</p>}
    </div>
    <div><span className={'decision ' + row.status}>{row.reason ? 'Отклонён' : 'Принят'}</span>
      {row.reason && <p className="small error">{row.reason}</p>}
    </div>
    <div className="sheet-actions">
      <button className="secondary" onClick={() => onSelect({ entry: row, editable: false })}>Фото</button>
      {canEdit && <button className="secondary" onClick={() => onSelect({ entry: row, editable: true })}>Исправить</button>}
    </div>
  </li>
}

export function Intake({ account, operations, onError }) {
  const [period, setPeriod] = useState()
  const [rows, setRows] = useState([])
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [version, setVersion] = useState(0)
  const [stats, setStats] = useState(null)
  const [modal, setModal] = useState(null)
  const [pending, setPending] = useState(null)
  const [storageReady, setStorageReady] = useState(false)
  const [storageError, setStorageError] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const refresh = () => setVersion(n => n + 1)

  useEffect(() => {
    let active = true
    setStorageReady(false)
    setPending(null)
    setStorageError('')
    pendingSubmission(account.account_id).then(value => {
      if (active) {
        setPending(value ?? null)
        setStorageReady(true)
      }
    }).catch(() => {
      if (active) setStorageError('Хранилище отправок недоступно. Разрешите хранение данных и обновите страницу.')
    })
    return () => { active = false }
  }, [account.account_id])

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setStats(null)
    setLoading(true)
    setError('')
    const params = new URLSearchParams(query)
    params.set('offset', offset)
    Promise.all([api.period(signal), api.submissions(params, signal)]).then(([current, history]) => {
      if (signal.aborted) return
      setPeriod(current)
      setRows(history)
    }).catch(failure => {
      if (!signal.aborted) {
        setRows([])
        setError(failure.message)
        if (failure.status === 401) onError(failure)
      }
    }).finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [query, offset, version])

  useEffect(() => {
    const delay = period?.active ? new Date(period.deadline).getTime() - Date.now() : 30000
    const timer = setInterval(refresh, Math.max(5000, Math.min(30000, delay + 200)))
    return () => clearInterval(timer)
  }, [period])

  function finish(row) {
    setModal(null)
    setResult(row)
    setOffset(0)
    refresh()
  }

  return <>
    <div className="page-heading">
      <h1>Приём бланков</h1>
      <div className="sheet-actions">
      <button className="secondary" onClick={() => setModal({ editable: true, lookup: true })}>Проверить сдачу</button>
      {operations.has('submissions:create') && <button className="primary" disabled={!storageReady || (!pending && !period?.active)}
        onClick={() => { setResult(null); setModal({ editable: true }) }}>
        <Camera size={19} />{pending ? 'Повторить отправку' : 'Принять ответ'}
      </button>}
      </div>
    </div>
    {storageError && <p role="alert" className="error">{storageError}</p>}
    {period !== undefined && <Period period={period} canOpen={operations.has('submissions:open')}
      onOpen={value => { setPeriod(value); refresh() }} onError={onError} />}
    {result && <p className={'decision notice-result ' + result.status} role="status">
      Команда {result.team_number} · {result.reason ? 'Отклонён. ' + result.reason : 'Бланк принят'}
    </p>}
    <section className="panel">
      <div className="panel-heading">
        <div className="section-title"><History size={21} /><h2>История отправок</h2></div>
        <button className="icon-button" aria-label="Обновить историю" onClick={refresh}><RefreshCw size={18} /></button>
      </div>
      <Filters onFilter={value => { setQuery(value); setOffset(0); refresh() }} />
      {error ? <div className="notice error" role="alert">{error}</div>
        : loading && !rows.length ? <p className="empty" role="status">Загружаем бланки…</p>
        : rows.length ? <ul className="task-list">{rows.map(row => <Item key={row.id} row={row} account={account}
          canEdit={operations.has('submissions:update')} onSelect={setModal} />)}</ul>
        : <p className="empty muted">{query || offset ? 'Бланки не найдены' : 'Пока нет отправок'}</p>}
      {(offset > 0 || rows.length === 50) && <div className="panel-heading">
        <button className="secondary" disabled={!offset} onClick={() => setOffset(offset - 50)}>Назад</button>
        <button className="secondary" disabled={rows.length < 50} onClick={() => setOffset(offset + 50)}>Далее</button>
      </div>}
    </section>
    <section className="panel notice attempts">
      <button className="secondary" onClick={async () => {
        if (stats) return setStats(null)
        try { setStats(await api.stats()) } catch (failure) { setError(failure.message); onError(failure) }
      }}>Попытки по задачам</button>
      {stats && (stats.length ? <table>
        <thead><tr><th>Задача · ID</th><th>Принято за период</th></tr></thead>
        <tbody>{stats.map(row => <tr key={row.task_id}><td>{row.task_id}</td><td>{row.attempts}</td></tr>)}</tbody>
      </table> : <p>Принятых попыток пока нет.</p>)}
    </section>
    {modal && <SubmissionDialog account={account} {...modal}
      pending={!modal.entry && !modal.lookup && pending} onPending={setPending}
      onStorageError={setStorageError} onDone={finish} onError={onError} onClose={() => setModal(null)} />}
  </>
}
