import { ChevronDown } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { request } from './api.js'

export function RolePermissions({ roles, onCreated, onSessionChange }) {
  const dropdown = useRef(null)
  const [selected, setSelected] = useState('')
  const [state, setState] = useState({ loading: false })
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [formError, setFormError] = useState('')
  const [selection, setSelection] = useState([])
  const [retry, setRetry] = useState(0)
  const role = roles.find(({ id }) => String(id) === selected)
  const saved = state.grants ?? []
  const grant = selection.filter((code) => !saved.includes(code))
  const revoke = saved.filter((code) => !selection.includes(code))
  const dirty = grant.length > 0 || revoke.length > 0
  const titleCounts = new Map()
  for (const { title } of state.catalog ?? []) {
    titleCounts.set(title, (titleCounts.get(title) ?? 0) + 1)
  }

  useEffect(() => {
    function closeOutside(event) {
      const field = dropdown.current
      if (field?.open && !field.contains(event.target)) field.open = false
    }
    document.addEventListener('click', closeOutside)
    return () => document.removeEventListener('click', closeOutside)
  }, [])

  useEffect(() => {
    if (!selected) return
    const controller = new AbortController()
    setState({ loading: true })
    const options = { signal: controller.signal }
    Promise.all([
      request('/permissions', options),
      request('/roles/' + selected + '/permissions', options),
    ]).then(
      ([catalog, grants]) => {
        if (controller.signal.aborted) return
        setState({ catalog, grants })
        setSelection(grants)
      },
      (error) => { if (!controller.signal.aborted) setState({ error }) },
    )
    return () => controller.abort()
  }, [selected, retry])

  async function createRole(event) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    setBusy(true)
    setNotice('')
    setFormError('')
    try {
      const created = await request('/roles', {
        method: 'POST', body: { name: fields.get('name').trim() },
      })
      onCreated(created)
      setState({ loading: true })
      setSelected(String(created.id))
      form.reset()
      setNotice('Роль создана.')
    } catch (error) {
      setFormError(error.message)
      if (error.status === 401 || error.status === 404) onSessionChange()
    } finally {
      setBusy(false)
    }
  }

  async function savePermissions(event) {
    event.preventDefault()
    if (!dirty) return
    setBusy(true)
    setNotice('')
    setFormError('')
    try {
      const grants = await request('/roles/' + selected + '/permissions', {
        method: 'PATCH', body: { grant, revoke },
      })
      setState((current) => ({ ...current, grants }))
      setSelection(grants)
      setNotice('Права сохранены.')
      onSessionChange()
    } catch (error) {
      setFormError(error.message)
      if (error.status === 401 || error.status === 404) onSessionChange()
    } finally {
      setBusy(false)
    }
  }

  return <section className="panel account-form role-management" aria-labelledby="role-management-title">
    <h2 id="role-management-title">Управление ролями</h2>
    <form onSubmit={createRole}>
      <fieldset disabled={busy}>
        <label>Название новой роли<input name="name" maxLength={100} required /></label>
        <button className="primary">Создать роль</button>
      </fieldset>
    </form>
    <label>Роль для настройки
      <select value={selected} disabled={busy} onChange={(event) => {
        setState({ loading: true })
        setSelected(event.target.value)
        setSelection([])
        setNotice('')
        setFormError('')
      }}>
        <option value="">Выберите роль</option>
        {roles.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
      </select>
    </label>
    {selected && state.loading && <p role="status">Загружаем права…</p>}
    {selected && state.error && <div>
      <p className="error" role="alert">{state.error.message}</p>
      <button className="secondary" onClick={() => setRetry((value) => value + 1)}>Повторить</button>
    </div>}
    {selected && state.catalog && <form onSubmit={savePermissions}>
      {role?.code === 'admin' && <p>Администратор имеет все зарегистрированные права.</p>}
      {state.catalog.length === 0 && <p>В каталоге пока нет операций.</p>}
      {state.catalog.length > 0 && <details className="permission-select" ref={dropdown}
        onKeyDown={(event) => {
          if (event.key !== 'Escape' || !event.currentTarget.open) return
          event.currentTarget.open = false
          event.currentTarget.querySelector('summary').focus()
        }}>
        <summary>
          <span>Операции роли</span>
          <span className="permission-select-count">
            {role?.code === 'admin' ? 'Все операции' : 'Выбрано ' + selection.length}
            <ChevronDown size={18} aria-hidden="true" />
          </span>
        </summary>
        <fieldset disabled={busy || role?.code === 'admin'} className="permission-options"
          aria-label="Операции роли">
          {state.catalog.map(({ code, title, assignable }) => <label key={code}>
            <input type="checkbox" disabled={!assignable} checked={selection.includes(code)}
              onChange={(event) => {
                const { checked } = event.target
                setSelection((current) => checked ? [...current, code] : current.filter((value) => value !== code))
                setNotice('')
              }} />
            <span>{title}{titleCounts.get(title) > 1 && <small>{code}</small>}
              {!assignable && <small>Только администратор</small>}</span>
          </label>)}
        </fieldset>
      </details>}
      {role?.code !== 'admin' && state.catalog.some(({ assignable }) => assignable) &&
        <button className="primary" disabled={busy || !dirty}>Сохранить права</button>}
    </form>}
    {formError && <p className="error" role="alert">{formError}</p>}
    {notice && <p role="status">{notice}</p>}
  </section>
}
