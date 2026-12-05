import { CheckCircle2, Fingerprint, KeyRound, RefreshCw, ShieldCheck } from 'lucide-react'

const operationGroups = {
  'Доступ и роли': {
    'roles:list': 'Просмотр ролей',
    'roles:manage': 'Управление ролями и правами',
    'accounts:create': 'Создание аккаунтов',
    'accounts:change_role': 'Смена роли аккаунта',
  },
  'Задачи и печать': {
    'tasks:list': 'Просмотр задач',
    'tasks:create': 'Создание задач',
    'tasks:update': 'Редактирование задач',
    'tasks:print': 'Печать бланков',
  },
  'Приём бланков': {
    'submissions:open': 'Открытие приёма',
    'submissions:list': 'Просмотр истории',
    'submissions:create': 'Отправка бланков',
    'submissions:update': 'Исправление записи',
  },
}
const knownOperations = new Set(Object.values(operationGroups).flatMap(Object.keys))
const dateFormat = new Intl.DateTimeFormat('ru', { dateStyle: 'medium', timeStyle: 'short' })

export function Overview({ account, onRefresh, busy }) {
  const allowed = new Set(account.operations)
  const unknown = account.operations.filter((operation) => !knownOperations.has(operation))
  return <>
    <div className="page-heading">
      <div><h1>Личный кабинет</h1><p>Текущая сессия и права аккаунта.</p></div>
      <button className="secondary" onClick={onRefresh} disabled={busy}><RefreshCw size={17} aria-hidden="true" />{busy ? 'Подождите…' : 'Обновить права'}</button>
    </div>
    <div className="facts">
      <section className="panel fact">
        <div className="section-title"><span className="section-icon"><Fingerprint size={19} /></span><h2>Аккаунт</h2></div>
        <strong>{account.login}</strong><code>{account.account_id}</code>
      </section>
      <section className="panel fact">
        <div className="section-title"><span className="section-icon"><CheckCircle2 size={19} /></span><h2>Сессия</h2></div>
        <strong>Активна</strong><span>До {dateFormat.format(new Date(account.expires_at))}</span>
      </section>
      <section className="panel fact">
        <div className="section-title"><span className="section-icon"><KeyRound size={19} /></span><h2>Доступные операции</h2></div>
        <strong aria-live="polite">{account.operations.length}</strong><span>По текущей роли</span>
      </section>
    </div>
    <section className="panel permissions">
      <div className="section-title"><span className="section-icon"><ShieldCheck size={19} /></span><h2>Права доступа</h2></div>
      {!allowed.size && <p className="muted">У текущего аккаунта пока нет доступных операций.</p>}
      <div className="permission-groups">{Object.entries(operationGroups).map(([group, operations]) => {
        const labels = Object.keys(operations).filter((operation) => allowed.has(operation))
        return Boolean(labels.length) && <div key={group}><h3>{group}</h3>
          <ul>{labels.map((operation) => <li key={operation}>{operations[operation]}</li>)}</ul>
        </div>
      })}
      {unknown.length > 0 && <div><h3>Другие операции</h3><ul>{unknown.map((operation) => <li key={operation}><code>{operation}</code></li>)}</ul></div>}</div>
    </section>
  </>
}
