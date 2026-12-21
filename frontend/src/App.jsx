import { useEffect, useEffectEvent, useRef, useState } from 'react'
import { BookOpen, ChevronRight, LayoutGrid, LogOut, Printer, ScanLine, Users } from 'lucide-react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router'
import { request } from './api.js'
import { Accounts } from './Accounts.jsx'
import { Brand, Login } from './Login.jsx'
import { Overview } from './Overview.jsx'

export function App() {
  const location = useLocation()
  const navigate = useNavigate()
  const [session, setSession] = useState({ loading: true })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const activeRefresh = useRef(null)

  const account = session.account
  const canListRoles = account?.operations.includes('roles:list')
  const accountsPage = location.pathname === '/accounts'
  const returnToAccounts = new URLSearchParams(location.search).get('from') === 'accounts'

  async function refresh() {
    activeRefresh.current?.abort()
    const controller = new AbortController()
    activeRefresh.current = controller
    try {
      const current = await request('/auth/me', { signal: controller.signal })
      if (!controller.signal.aborted) setSession({ account: current })
    } catch (failure) {
      if (!controller.signal.aborted) throw failure
    }
  }

  useEffect(() => {
    refresh().catch((failure) => {
      setSession(failure.status === 401 ? {} : { error: failure.message })
    })
    return () => activeRefresh.current?.abort()
  }, [])

  const refreshOnFocus = useEffectEvent(() => {
    if (!account || busy) return
    refresh().catch((failure) => {
      setSession(failure.status === 401 ? {} : { error: failure.message })
    })
  })

  useEffect(() => {
    const onFocus = () => refreshOnFocus()
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])

  async function run(action) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (failure) {
      if (account && failure.status === 401) {
        setSession({})
        navigate('/login', { replace: true })
      } else {
        setError(failure.message)
      }
    } finally {
      setBusy(false)
    }
  }

  function signOut() {
    return run(async () => {
      await request('/auth/logout', { method: 'POST' })
      activeRefresh.current?.abort()
      setSession({})
      navigate('/login', { replace: true })
    })
  }

  function login(body) {
    return run(async () => {
      await request('/auth/login', { method: 'POST', body })
      await refresh()
    })
  }

  if (session.loading) return <main className="centered"><p role="status">Проверяем сессию…</p></main>
  if (session.error) return <main className="centered"><section className="panel notice">
    <h1>Кабинет недоступен</h1><p role="alert">{session.error}</p>
    <button className="primary" onClick={() => window.location.reload()}>Повторить</button>
  </section></main>
  if (!account) return location.pathname === '/login'
    ? <Login busy={busy} error={error} onLogin={login} />
    : <Navigate to={accountsPage ? '/login?from=accounts' : '/login'} replace />

  return <div className="workspace">
    <a className="skip" href="#main">К содержимому</a>
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Кабинет">
        <NavLink to="/overview"><LayoutGrid size={18} aria-hidden="true" />Обзор</NavLink>
        {canListRoles && <NavLink to="/accounts" reloadDocument><Users size={19} aria-hidden="true" />Аккаунты</NavLink>}
        {account.operations.includes('tasks:list') && <a href="/tasks-print/catalog"><BookOpen size={19} />Каталог задач</a>}
        {account.operations.includes('tasks:print') && <a href="/tasks-print/print"><Printer size={19} />Печать бланков</a>}
        {account.operations.includes('submissions:list') && <a href="/tasks-print/intake"><ScanLine size={19} />Приём бланков</a>}
      </nav>
      <div className="profile">
        <span className="avatar" aria-hidden="true">{Array.from(account.login)[0]?.toUpperCase()}</span>
        <span className="profile-name">{account.login}</span>
        <button type="button" className="icon-button" disabled={busy} aria-label="Выйти" title="Выйти" onClick={signOut}><LogOut size={18} /></button>
      </div>
    </aside>
    <div className="workspace-body">
      <header className="topbar"><span>Кабинет</span><ChevronRight size={14} aria-hidden="true" /><span>{accountsPage && canListRoles ? 'Аккаунты' : 'Обзор'}</span></header>
      <main className="content" id="main" tabIndex={-1}>
        {error && <p className="error-banner" role="alert">{error}</p>}
        <Routes>
          <Route index element={<Navigate to="/overview" replace />} />
          <Route path="login" element={returnToAccounts && canListRoles ? <ReturnToAccounts /> : <Navigate to="/overview" replace />} />
          <Route path="overview" element={<Overview account={account} onRefresh={() => run(() => refresh())} busy={busy} />} />
          <Route path="accounts" element={canListRoles ? <Accounts account={account} onSessionChange={() => run(() => refresh())} /> : <MissingPage />} />
          <Route path="*" element={<MissingPage />} />
        </Routes>
      </main>
    </div>
  </div>
}

function ReturnToAccounts() {
  useEffect(() => { window.location.replace('/accounts') }, [])
  return <p role="status">Открываем аккаунты…</p>
}

function MissingPage() {
  return <section className="panel notice"><h1>Страница не найдена</h1><Link to="/overview">Перейти к обзору</Link></section>
}
