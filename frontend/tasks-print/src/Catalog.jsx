import { useState } from 'react'
import { BookOpen, FileText, Pencil, Plus, Trash2 } from 'lucide-react'
import { api } from './api.js'
import { useCatalog } from './catalog-data.js'
import { Dialog, MathText, Pages, TaskSearch } from './fields.jsx'

function Answers({ answer }) {
  const variants = answer.split(/^[ \t]*---[ \t]*$/m).map((text) => text.trim()).filter(Boolean)
  return <>
    {variants.length > 1 && <strong>Допустимо несколько ответов</strong>}
    {variants.map((text, index) => <p className="answer" key={index}>
      <span>{variants.length > 1 ? 'Вариант ' + (index + 1) : 'Ответ'}</span> <MathText>{text}</MathText>
    </p>)}
  </>
}

function TaskDialog({ action, onClose, onSave, onDelete, onError }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { task, type } = action
  const removing = type === 'delete'

  async function submit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const statement = form.get('statement')?.trim()
    const answer = form.get('answer')?.trim()
    if (!removing && (!statement || !answer)) {
      setError('Заполните условие и эталонный ответ.')
      return
    }
    if (!removing && answer.split(/^[ \t]*---[ \t]*$/m).some((text) => !text.trim())) {
      setError('Заполните каждый вариант ответа.')
      return
    }
    const content = task && !removing
      ? Object.fromEntries(Object.entries({ statement, answer }).filter(([key, value]) => task[key] !== value))
      : { statement, answer }
    if (!removing && !Object.keys(content).length) {
      onClose()
      return
    }
    setError('')
    setBusy(true)
    try {
      if (removing) {
        await api.deleteTask(task.id)
        onDelete(task.id)
      } else {
        onSave(await api.saveTask(task, content))
      }
      onClose()
    } catch (failure) {
      setError(failure.message)
      onError(failure)
    } finally {
      setBusy(false)
    }
  }

  return <Dialog label="task-dialog-title" onClose={onClose} busy={busy}>
    <h2 id="task-dialog-title">{removing ? 'Удалить задачу?' : task ? 'Редактировать задачу' : 'Новая задача'}</h2>
    <form className="stack" onSubmit={submit}>
      {removing
        ? <p className="muted">Задача исчезнет из каталога и выбора для новых комплектов. Уже созданные PDF можно будет скачать повторно.</p>
        : <>
          <label>Условие<textarea name="statement" rows={6} required autoFocus defaultValue={task?.statement} /></label>
          <label>Эталонный ответ<textarea name="answer" rows={3} required defaultValue={task?.answer} /></label>
          <p className="muted small">Разделите допустимые ответы строкой из трёх дефисов <code>---</code>.</p>
          <p className="muted small">Формулы LaTeX можно записать между знаками <code>$…$</code> или <code>$$…$$</code>.</p>
        </>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <button type="button" className="secondary" onClick={onClose} disabled={busy}>Отмена</button>
        <button className={removing ? 'danger' : 'primary'} disabled={busy}>
          {busy ? 'Выполняем…' : removing ? 'Удалить' : 'Сохранить'}
        </button>
      </div>
    </form>
  </Dialog>
}

export function Catalog({ canCreate, canEdit, onError }) {
  const catalog = useCatalog()
  const { search, setSearch, tasks: visible } = catalog
  const [action, setAction] = useState(null)
  const [status, setStatus] = useState('')

  return <>
    <div className="page-heading">
      <div><h1>Каталог задач</h1><p>Общий каталог условий и эталонных ответов.</p></div>
      {canCreate && <button className="primary" disabled={catalog.loading} onClick={() => setAction({ type: 'create' })}><Plus size={19} />Новая задача</button>}
    </div>
    <p className="visually-hidden" role="status">{status}</p>
    <section className="panel" aria-labelledby="catalog-title">
      <div className="panel-heading">
        <div className="section-title"><span className="section-icon"><BookOpen size={19} /></span><h2 id="catalog-title">Все задачи</h2><span className="count">{catalog.tasks.length}</span></div>
        <TaskSearch value={search} onChange={setSearch} />
      </div>
      {catalog.loading ? <p className="notice" role="status">Загружаем задачи…</p>
        : catalog.error ? <div className="notice"><p className="error" role="alert">{catalog.error.message}</p><button className="secondary" onClick={catalog.reload}>Повторить</button></div>
        : !visible.length ? <div className="notice empty">
          <span className="section-icon"><FileText size={23} /></span>
          <h3>{search.trim() ? 'Задачи не найдены' : 'В каталоге пока нет задач'}</h3>
          {search.trim() && <button className="secondary" onClick={() => setSearch('')}>Очистить поиск</button>}
        </div>
        : <ul className="task-list">
          {visible.map((task) => <li className="task-row" key={task.id}>
            <div className="task-copy"><MathText>{task.statement}</MathText>
              <Answers answer={task.answer} />
            </div>
            {canEdit && <div className="row-actions">
              <button className="icon-button" aria-label="Редактировать задачу" title="Редактировать задачу" onClick={() => setAction({ type: 'edit', task })}><Pencil size={17} /></button>
              <button className="icon-button remove" aria-label="Удалить задачу" title="Удалить задачу" onClick={() => setAction({ type: 'delete', task })}><Trash2 size={17} /></button>
            </div>}
          </li>)}
        </ul>}
      <Pages catalog={catalog} />
    </section>
    {action && (action.type === 'create' ? canCreate : canEdit) && <TaskDialog action={action} onClose={() => setAction(null)}
      onError={onError} onSave={() => {
        catalog.reload()
        setSearch('')
        setStatus(action.type === 'create' ? 'Задача создана.' : 'Задача обновлена.')
      }} onDelete={() => {
        catalog.reload()
        setStatus('Задача удалена.')
      }} />}
  </>
}
