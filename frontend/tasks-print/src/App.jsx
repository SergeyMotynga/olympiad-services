import { useCallback, useEffect, useState } from 'react'
import { Intake } from './Intake.jsx'
import { ScanLine, BookOpen, ChevronRight, LayoutGrid, LogOut, Printer, Sigma, Users } from 'lucide-react'
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router'
import { api } from './api.js'
import { Catalog } from './Catalog.jsx'
import { PrintPage } from './PrintPage.jsx'

function Brand() {
  return <div className="brand"><span className="brand-mark"><Sigma size={23} /></span><span>Математические<br />игры</span></div>
}

function Login({ onLogin }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      await api.login({ login: form.get('login'), password: form.get('password') })
      if (!await onLogin()) setError('Не удалось открыть сессию. Проверьте настройки браузера и попробуйте снова.')
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return <main className="centered">
    <section className="panel login">
      <Brand />
      <h1>Вход в кабинет</h1>
      <form className="stack" onSubmit={submit}>
        <label>Логин<input name="login" autoComplete="username" required /></label>
        <label>Пароль<input name="password" type="password" autoComplete="current-password" required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Вход…' : 'Войти'}</button>
      </form>
    </section>
  </main>
}

function NotFound() {
  return <section className="panel notice"><h1>Страница не найдена</h1></section>
}

export function App() {
  const location = useLocation()
  const navigate = useNavigate()
  const [session, setSession] = useState({ loading: true })
  const [logoutBusy, setLogoutBusy] = useState(false)
  const [logoutError, setLogoutError] = useState('')

  const readAccount = useCallback(async (signal) => {
    try {
      const account = await api.currentAccount(signal)
      if (!signal?.aborted) setSession({ account })
      return true
    } catch (error) {
      if (signal?.aborted) return false
      setSession(error.status === 401 ? {} : { error: error.message })
      return false
    }
  }, [])

  useEffect(() => {
    let active
    function refresh() {
      active?.abort()
      active = new AbortController()
      void readAccount(active.signal)
    }
    refresh()
    window.addEventListener('focus', refresh)
    return () => {
      active?.abort()
      window.removeEventListener('focus', refresh)
    }
  }, [location.pathname, readAccount])

  async function signOut() {
    setLogoutBusy(true)
    setLogoutError('')
    try {
      await api.logout()
      setSession({})
      navigate('/', { replace: true })
    } catch (error) {
      if (error.status === 401) setSession({})
      else setLogoutError(error.message)
    } finally {
      setLogoutBusy(false)
    }
  }

  function operationFailed(error) {
    if (error.status === 401 || error.status === 404) void readAccount()
  }

  if (session.loading) return <main className="centered"><p role="status">Загружаем кабинет…</p></main>
  if (session.error) return <main className="centered">
    <section className="panel notice"><h1>Кабинет недоступен</h1>
      <p role="alert">{session.error}</p>
      <button className="primary" onClick={() => void readAccount()}>Повторить</button>
    </section>
  </main>
  if (!session.account) return <Login onLogin={readAccount} />

  const operations = new Set(session.account.operations)
  const canList = operations.has('tasks:list')
  const canPrint = operations.has('tasks:print')
  const canReceive = operations.has('submissions:list')
  const sectionName = canReceive && location.pathname === '/intake' ? 'Приём бланков' : canPrint && location.pathname === '/print' ? 'Печать бланков'
    : canList && location.pathname === '/catalog' ? 'Каталог задач' : null

  return <div className="workspace">
    <a className="skip" href="#main">К содержимому</a>
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Разделы кабинета">
        <a href="/overview"><LayoutGrid size={18} />Обзор</a>
        {operations.has('roles:list') && <a href="/accounts"><Users size={19} />Аккаунты</a>}
        {canList && <NavLink to="/catalog"><BookOpen size={19} />Каталог задач</NavLink>}
        {canPrint && <NavLink to="/print"><Printer size={19} />Печать бланков</NavLink>}
        {canReceive && <NavLink to="/intake"><ScanLine size={19} />Приём бланков</NavLink>}
      </nav>
      <div className="profile">
        <span className="avatar" aria-hidden="true">{Array.from(session.account.login)[0]?.toUpperCase()}</span>
        <span className="profile-name">{session.account.login}</span>
        <button className="icon-button" title="Выйти" aria-label="Выйти" disabled={logoutBusy} onClick={signOut}><LogOut size={18} /></button>
      </div>
    </aside>
    <div className="workspace-body">
      <header className="topbar"><span>Кабинет</span>{sectionName && <><ChevronRight size={14} aria-hidden="true" /><span>{sectionName}</span></>}</header>
      <main className="content" id="main" tabIndex={-1}>
        {logoutError && <p role="alert" className="error">{logoutError}</p>}
        <Routes>
          <Route index element={canList || canPrint || canReceive ? <Navigate replace to={canList ? '/catalog' : canPrint ? '/print' : '/intake'} /> : <NotFound />} />
          <Route path="catalog" element={canList ? <Catalog canCreate={operations.has('tasks:create')} canEdit={operations.has('tasks:update')} onError={operationFailed} /> : <NotFound />} />
          <Route path="print" element={canPrint ? <PrintPage key={session.account.login} account={session.account.account_id ?? session.account.login} canList={canList} onError={operationFailed} /> : <NotFound />} />
          <Route path="intake" element={canReceive ? <Intake key={session.account.account_id} account={session.account} operations={operations} onError={operationFailed} /> : <NotFound />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
    </div>
  </div>
}
