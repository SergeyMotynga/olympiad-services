import { useEffect, useEffectEvent, useState } from 'react'
import { KeyRound, ShieldCheck, UserRoundPlus } from 'lucide-react'
import { request } from './api.js'
import { RolePermissions } from './RolePermissions.jsx'

const roleNames = { admin: 'Администратор', author: 'Составитель', representative: 'Представитель', reviewer: 'Проверяющий' }
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i

function RoleField({ roles }) {
  return <label>Роль<select name="role_id" required defaultValue="">
    <option value="" disabled>Выберите роль</option>
    {roles.map((role) => <option key={role.id} value={role.id}>{roleNames[role.code] ?? role.name}</option>)}
  </select></label>
}

function AccountForm({ roles, isChange, target, pending, setPending, onSaved, onSessionChange }) {
  const operation = isChange ? 'change' : 'create'
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    const role_id = Number(values.get('role_id'))
    const login = values.get('login')?.trim()
    const password = values.get('password')
    const id = values.get('account_id')?.trim()
    if (isChange && !uuid.test(id)) {
      setError('Введите ID аккаунта в формате UUID.')
      return
    }
    if (!isChange && (!login || new TextEncoder().encode(password).length > 72)) {
      setError(login ? 'Пароль должен занимать не больше 72 байт в UTF-8.' : 'Введите логин.')
      return
    }
    setError('')
    setPending(operation)
    try {
      const account = isChange
        ? await request('/accounts/' + id + '/role', { method: 'PATCH', body: { role_id } })
        : await request('/accounts', { method: 'POST', body: { login, password, role_id } })
      form.reset()
      onSaved(account, isChange)
    } catch (failure) {
      setError(failure.message)
      if (failure.status === 401 || failure.status === 404) onSessionChange()
    } finally {
      setPending(null)
    }
  }

  const title = isChange ? 'Смена роли' : 'Новый аккаунт'
  return <section className="panel account-form" aria-label={title}>
    <div className="section-title"><span className="section-icon">{isChange ? <KeyRound size={19} /> : <UserRoundPlus size={19} />}</span><h2>{title}</h2></div>
    <form onSubmit={submit}><fieldset disabled={Boolean(pending)}>
      {isChange
        ? <label>ID аккаунта<input name="account_id" defaultValue={target} placeholder="UUID аккаунта" required /><small>Есть в обзоре аккаунта или в результате его создания.</small></label>
        : <>
          <label>Логин<input name="login" placeholder="Например, task.author" autoComplete="off" maxLength={32} required /></label>
          <label>Пароль<input name="password" type="password" autoComplete="new-password" minLength={8} required /><small>От 8 символов, до 72 байт в UTF-8.</small></label>
        </>}
      <RoleField roles={roles} />
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary">{pending === operation ? 'Сохраняем…' : isChange ? 'Изменить роль' : 'Создать аккаунт'}</button>
    </fieldset></form>
  </section>
}

export function Accounts({ account, onSessionChange }) {
  const [roles, setRoles] = useState({ loading: true })
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState(null)
  const [pending, setPending] = useState(null)
  const refreshSession = useEffectEvent(() => onSessionChange())
  const operations = new Set(account.operations)

  useEffect(() => {
    const controller = new AbortController()
    setRoles({ loading: true })
    request('/roles', { signal: controller.signal }).then(
      (items) => { if (!controller.signal.aborted) setRoles({ items }) },
      (error) => {
        if (controller.signal.aborted) return
        setRoles({ error })
        if (error.status === 401 || error.status === 404) refreshSession()
      },
    )
    return () => controller.abort()
  }, [retry])

  function showResult(saved, isChange) {
    setResult({ saved, isChange })
    if (isChange && saved.id === account.account_id) onSessionChange()
  }

  return <>
    <div className="page-heading"><div><h1>Аккаунты</h1><p>Создавайте аккаунты и назначайте роли участников.</p></div></div>
    {roles.loading ? <p role="status">Загружаем роли…</p>
      : roles.error ? <div className="panel notice"><p className="error" role="alert">{roles.error.message}</p><button className="secondary" onClick={() => setRetry((value) => value + 1)}>Повторить</button></div>
      : !roles.items.length ? <div className="panel notice"><p>Сервис не вернул доступные роли.</p></div>
      : <>
        <section className="panel roles">
          <div className="section-title"><span className="section-icon"><ShieldCheck size={19} /></span><h2>Роли</h2></div>
          <ul>{roles.items.map((role) => <li key={role.id}>{roleNames[role.code] ?? role.name}</li>)}</ul>
        </section>
        {operations.has('roles:manage') && <RolePermissions roles={roles.items} onSessionChange={onSessionChange}
          onCreated={(created) => setRoles((current) => ({ items: [...current.items, created] }))} />}
        <div className="account-forms">
          {operations.has('accounts:create') && <AccountForm roles={roles.items} pending={pending} setPending={setPending} onSaved={showResult} onSessionChange={onSessionChange} />}
          {operations.has('accounts:change_role') && <AccountForm key={result?.saved.id} roles={roles.items} isChange target={result?.saved.id} pending={pending} setPending={setPending} onSaved={showResult} onSessionChange={onSessionChange} />}
        </div>
      </>}
    {result && <p className="success" role="status">
      <strong>{result.isChange ? 'Роль изменена' : 'Аккаунт создан'} · {result.saved.login}</strong><code>{result.saved.id}</code>
    </p>}
  </>
}
