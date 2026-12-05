import { useEffect, useState } from 'react'
import { request } from './api.js'

export function RolePermissions({ roles, onCreated, onSessionChange }) {
  const [selected, setSelected] = useState('')
  const [state, setState] = useState({ loading: false })
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [retry, setRetry] = useState(0)
  const role = roles.find(({ id }) => String(id) === selected)

  useEffect(() => {
    if (!selected) return
    const controller = new AbortController()
    setState({ loading: true })
    const options = { signal: controller.signal }
    Promise.all([
      request('/permissions', options),
      request('/roles/' + selected + '/permissions', options),
    ]).then(
      ([catalog, grants]) => { if (!controller.signal.aborted) setState({ catalog, grants }) },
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
    try {
      const created = await request('/roles', {
        method: 'POST', body: { code: fields.get('code').trim(), name: fields.get('name').trim() },
      })
      onCreated(created)
      setSelected(String(created.id))
      form.reset()
      setNotice('Роль создана.')
    } catch (error) {
      setNotice(error.message)
      if (error.status === 401 || error.status === 404) onSessionChange()
    } finally {
      setBusy(false)
    }
  }

  async function changePermission(code, granted) {
    setBusy(true)
    setNotice('')
    try {
      await request('/roles/' + selected + '/permissions/' + encodeURIComponent(code), {
        method: granted ? 'PUT' : 'DELETE',
      })
      setState((current) => ({ ...current, grants: granted
        ? [...current.grants, code] : current.grants.filter((value) => value !== code) }))
      setNotice(granted ? 'Право выдано.' : 'Право отозвано.')
      onSessionChange()
    } catch (error) {
      setNotice(error.message)
      if (error.status === 401 || error.status === 404) onSessionChange()
    } finally {
      setBusy(false)
    }
  }

  return <section className="panel account-form role-management" aria-labelledby="role-management-title">
    <h2 id="role-management-title">Управление ролями</h2>
    <form onSubmit={createRole}>
      <fieldset disabled={busy}>
        <label>Код новой роли<input name="code" pattern="[a-z][a-z0-9_\-]{1,31}" required /></label>
        <label>Название новой роли<input name="name" maxLength={100} required /></label>
        <button className="primary">Создать роль</button>
      </fieldset>
    </form>
    <label>Роль для настройки
      <select value={selected} disabled={busy} onChange={(event) => {
        setState({ loading: true })
        setSelected(event.target.value)
        setNotice('')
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
    {selected && state.catalog && <>
      {role?.code === 'admin' && <p>Администратор имеет все зарегистрированные права.</p>}
      <fieldset disabled={busy || role?.code === 'admin'} className="permission-options">
        <legend>Операции роли</legend>
        {state.catalog.map(({ code, title, assignable }) => <label key={code}>
          <input type="checkbox" disabled={!assignable} checked={state.grants.includes(code)}
            onChange={(event) => changePermission(code, event.target.checked)} />
          <span>{title} <code>{code}</code>{!assignable && <small>Только администратор</small>}</span>
        </label>)}
      </fieldset>
    </>}
    {notice && <p role="status">{notice}</p>}
  </section>
}
