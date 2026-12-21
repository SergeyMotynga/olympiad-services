import { useEffect, useState } from 'react'
import { ChevronDown, ChevronUp, Download, FileText, Layers, ListChecks, Printer, X } from 'lucide-react'
import { useSearchParams } from 'react-router'
import { api, downloadPdf } from './api.js'
import { useCatalog } from './catalog-data.js'
import { MathText, Pages, TaskSearch } from './fields.jsx'

const maxSheets = 100
const bonuses = [['add_2', '+2'], ['add_3', '+3'], ['add_4', '+4'], ['multiply_2', '×2'], ['multiply_3', '×3'], ['multiply_4', '×4']]
const formats = {
  standard: ['Обычный комплект', 'Один бланк на задачу'],
  domino: ['Домино', 'Две попытки на задачу'],
}

function TaskPicker({ catalog, selected, setSelected }) {
  const { search, setSearch, tasks: visible } = catalog
  const [labels, setLabels] = useState({})
  useEffect(() => {
    setLabels((current) => Object.fromEntries(selected.map((id) =>
      [id, visible.find((task) => task.id === id)?.statement ?? current[id]])))
  }, [selected, visible])

  function toggle(id) {
    setSelected((ids) => ids.includes(id) ? ids.filter((value) => value !== id) : [...ids, id])
  }

  function move(index, offset) {
    setSelected((ids) => {
      const next = [...ids]
      const target = index + offset
      if (target >= 0 && target < next.length) [next[index], next[target]] = [next[target], next[index]]
      return next
    })
  }

  return <section className="panel picker">
    <div className="panel-heading">
      <div className="section-title"><span className="section-icon"><ListChecks size={20} /></span><h2>Задачи для печати</h2></div>
      <TaskSearch value={search} onChange={setSearch} />
    </div>
    {catalog.loading ? <p className="notice" role="status">Загружаем задачи…</p>
      : catalog.error ? <div className="notice"><p className="error" role="alert">{catalog.error.message}</p><button type="button" className="secondary" onClick={catalog.reload}>Повторить</button></div>
      : !visible.length ? <div className="notice empty">
        <span className="section-icon"><FileText size={23} /></span><h3>{search.trim() ? 'Задачи не найдены' : 'В каталоге пока нет задач'}</h3>
      </div>
      : <ul className="task-list">
        {visible.map((task) => <li key={task.id}>
          <label className="pick-row">
            <input type="checkbox" checked={selected.includes(task.id)} onChange={() => toggle(task.id)} />
            <MathText>{task.statement}</MathText>
          </label>
        </li>)}
      </ul>}
      <Pages catalog={catalog} />
    {selected.length > 0 && <div className="selection">
      <h3>Порядок печати</h3>
      <ol>
        {selected.map((id, index) => <li key={id}>
          <span className="selection-number" aria-hidden="true">{index + 1}</span>
          <span className="selected-task"><MathText>{labels[id] ?? id}</MathText></span>
          <div className="row-actions">
            <button type="button" className="icon-button" disabled={index === 0} title="Переместить выше" aria-label={'Переместить задачу ' + (index + 1) + ' выше'} onClick={() => move(index, -1)}><ChevronUp size={17} /></button>
            <button type="button" className="icon-button" disabled={index === selected.length - 1} title="Переместить ниже" aria-label={'Переместить задачу ' + (index + 1) + ' ниже'} onClick={() => move(index, 1)}><ChevronDown size={17} /></button>
            <button type="button" className="icon-button" title="Убрать из комплекта" aria-label={'Убрать задачу ' + (index + 1) + ' из комплекта'} onClick={() => toggle(id)}><X size={17} /></button>
          </div>
        </li>)}
      </ol>
    </div>}
  </section>
}

function ReadySet({ id, onError }) {
  const [result, setResult] = useState({ loading: true })
  const [download, setDownload] = useState({})
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const request = new AbortController()
    setResult({ loading: true })
    api.printSet(id, request.signal).then(
      (metadata) => { if (!request.signal.aborted) setResult({ metadata }) },
      (error) => { if (!request.signal.aborted) setResult({ error }) },
    )
    return () => request.abort()
  }, [id, revision])

  async function reprint() {
    setDownload({ busy: true })
    try {
      const { blob } = await api.reprint(id)
      downloadPdf(blob, result.metadata.team_number)
      setDownload({})
    } catch (error) {
      onError(error)
      setDownload({ error })
    }
  }

  if (result.loading) return <p role="status">Загружаем комплект…</p>
  if (result.error) return <div className="panel notice">
    <p role="alert" className="error">{result.error.message}</p>
    <button className="secondary" onClick={() => setRevision((value) => value + 1)}>Повторить</button>
  </div>
  const { team_number: team, format, tasks } = result.metadata
  return <section className="panel ready-set">
    <div className="section-title"><span className="section-icon"><FileText size={21} /></span><h2>Команда № {team}</h2></div>
    <p>{formats[format]?.[0]} · Выбрано задач: {tasks.length}</p>
    {download.error && <p className="error" role="alert">{download.error.message}</p>}
    <button className="primary" disabled={download.busy} onClick={reprint}><Download size={18} />{download.busy ? 'Загружаем…' : 'Скачать PDF повторно'}</button>
  </section>
}

function readIssue(key) {
  try {
    const issue = JSON.parse(sessionStorage.getItem(key))
    if (issue?.id && Array.isArray(issue.body?.task_ids) && issue.body.task_ids.every((id) => typeof id === 'string')) return issue
  } catch {
    return null
  }
  return null
}

export function PrintPage({ canList, onError, account }) {
  const [params, setParams] = useSearchParams()
  const setId = params.get('set')
  const catalog = useCatalog(canList && !setId)
  const storageKey = 'tasks-print:pending:' + account
  const [pending, setPending] = useState(() => readIssue(storageKey))
  const [selected, setSelected] = useState(pending?.body.task_ids ?? [])
  const [team, setTeam] = useState(String(pending?.body.team_number ?? ''))
  const [format, setFormat] = useState(pending?.body.format ?? 'standard')
  const [counts, setCounts] = useState(pending?.body.bonus_counts ?? {})
  const [request, setRequest] = useState({})
  const bonusTotal = format === 'standard' ? Object.values(counts).reduce((sum, count) => sum + Number(count), 0) : 0
  const sheetCount = selected.length * (format === 'domino' ? 2 : 1) + bonusTotal
  const validTeam = /^\d+$/.test(team) && Number.isSafeInteger(Number(team)) && Number(team) > 0
  const validCounts = format === 'domino' || Object.values(counts).every((count) => /^\d*$/.test(count) && Number.isSafeInteger(Number(count)))
  const canSubmit = validTeam && validCounts && sheetCount <= maxSheets && selected.length > 0 &&
    !catalog.loading && !catalog.error && !request.busy

  async function submit(event) {
    event.preventDefault()
    if (!canSubmit) return
    setRequest({ busy: true })
    try {
      const body = {
        team_number: Number(team),
        format,
        task_ids: selected,
        ...(format === 'standard' && { bonus_counts: Object.fromEntries(
          Object.entries(counts).filter(([, value]) => Number(value) > 0).map(([code, value]) => [code, Number(value)]),
        ) }),
      }
      if (pending && JSON.stringify(pending.body) !== JSON.stringify(body)) {
        throw new Error('Состав изменился. Для нового выпуска сначала сбросьте незавершённый запрос.')
      }
      const issue = pending ?? { body, id: crypto.randomUUID() }
      try {
        sessionStorage.setItem(storageKey, JSON.stringify(issue))
      } catch {
        throw new Error('Не удалось сохранить запрос в браузере. Выпуск не отправлен.')
      }
      setPending(issue)
      const { blob, setId: id } = await api.createPrintSet(body, issue.id)
      downloadPdf(blob, team)
      if (!id) throw new Error('Не получен адрес комплекта. Повторите попытку.')
      sessionStorage.removeItem(storageKey)
      setPending(null)
      setRequest({})
      setParams({ set: id })
    } catch (error) {
      setRequest({ error })
      onError(error)
      if (error.status === 410) catalog.reload()
    }
  }

  if (setId) return <>
    <div className="page-heading">
      <div><h1>Комплект бланков</h1><p>При повторной печати QR-коды сохраняются.</p></div>
      {canList && <button className="secondary" onClick={() => { if (!pending) setSelected([]); setParams({}) }}>Новый комплект</button>}
    </div>
    <ReadySet key={setId} id={setId} onError={onError} />
  </>
  if (!canList) return <section className="panel notice">
    <h1>Повторная печать</h1>
    <form className="stack" onSubmit={(event) => {
      event.preventDefault()
      setParams({ set: event.currentTarget.elements.code.value.trim() })
    }}>
      <label>Код комплекта<input name="code" required pattern="[a-fA-F0-9\-]{36}" /></label>
      <button className="primary">Открыть комплект</button>
    </form>
  </section>

  return <>
    <div className="page-heading"><div><h1>Печать бланков</h1><p>Соберите комплект для команды и скачайте PDF с QR-кодами.</p></div></div>
    <form className="print-layout" onSubmit={submit}>
      <TaskPicker catalog={catalog} selected={selected} setSelected={setSelected} />
      <section className="panel settings">
        <div className="section-title"><span className="section-icon"><Layers size={19} /></span><h2>Параметры комплекта</h2></div>
        <label>Номер команды<input inputMode="numeric" name="team" value={team} onChange={(event) => setTeam(event.target.value)} placeholder="Например, 12" required /></label>
        {team && !validTeam && <p className="error small">Введите положительное целое число.</p>}
        <fieldset>
          <legend>Формат</legend>
          {Object.entries(formats).map(([code, [label, hint]]) => <label key={code} className="format-option">
            <input type="radio" name="format" value={code} checked={format === code} onChange={() => setFormat(code)} />
            <span>{label}<small>{hint}</small></span>
          </label>)}
        </fieldset>
        {format === 'standard' && <fieldset>
          <legend>Бонусные бланки</legend>
          <div className="bonus-grid">
            {bonuses.map(([code, label]) => <label key={code}>{label}
              <input inputMode="numeric" aria-label={'Количество бланков ' + label} placeholder="0" value={counts[code] ?? ''}
                onChange={(event) => setCounts((values) => ({ ...values, [code]: event.target.value }))} />
            </label>)}
          </div>
          {!validCounts && <p className="error small">Количество должно быть целым числом от нуля.</p>}
        </fieldset>}
        <div className="summary" aria-live="polite">
          <span>Бланков в комплекте</span><strong>{validCounts ? sheetCount : '—'}</strong>
        </div>
        {validCounts && sheetCount > maxSheets && <p className="error" role="alert">В комплекте может быть не более {maxSheets} бланков. Уменьшите число задач или бонусов.</p>}
        {pending && !request.busy && <div>
          <p>Выпуск не подтверждён. Повторите запрос с тем же составом, чтобы сохранить QR-коды.</p>
          <button type="button" className="secondary" onClick={() => {
            sessionStorage.removeItem(storageKey)
            setPending(null)
            setRequest({})
          }}>Сбросить незавершённый запрос</button>
        </div>}
        {request.error && <p className="error" role="alert">{request.error.message}</p>}
        <button className="primary" disabled={!canSubmit}>
          <Printer size={18} />{request.busy ? 'Готовим PDF…' : 'Сформировать PDF'}
        </button>
      </section>
    </form>
  </>
}
