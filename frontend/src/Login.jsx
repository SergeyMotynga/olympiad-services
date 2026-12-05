import { Sigma } from 'lucide-react'

export function Brand() {
  return <div className="brand"><span className="brand-mark"><Sigma size={23} aria-hidden="true" /></span><span>Математические<br />игры</span></div>
}

export function Login({ busy, error, onLogin }) {
  function submit(event) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    onLogin({ login: fields.get('login').trim(), password: fields.get('password') })
  }
  return <main className="centered">
    <section className="panel auth-card">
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
