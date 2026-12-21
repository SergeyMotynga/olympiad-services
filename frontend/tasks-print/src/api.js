const apiBase = import.meta.env.BASE_URL + 'api'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function request(path, { method = 'GET', body, signal, pdf = false, image = false, issueId } = {}) {
  const headers = {
    Accept: pdf ? 'application/pdf' : 'application/json',
    'X-Olympiad-Cabinet': '1',
  }
  if (issueId) headers['Idempotency-Key'] = issueId
  const multipart = body instanceof FormData
  if (!multipart && body !== undefined) headers['Content-Type'] = 'application/json'

  let response
  try {
    const timeout = AbortSignal.timeout(pdf ? 90_000 : 10_000)
    response = await fetch(apiBase + path, {
      method,
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      body: multipart ? body : JSON.stringify(body),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError('Сервис недоступен. Повторите попытку.')
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null)
    const messages = {
      401: path === '/auth/login' ? 'Проверьте логин и пароль.' : 'Сессия завершилась. Войдите снова.',
      404: 'Страница или запись не найдена.',
      422: 'Проверьте значения в форме.',
      503: response.headers.has('Retry-After') ? 'Очередь печати заполнена. Повторите попытку.' : 'Сервис доступа недоступен. Повторите попытку позже.',
    }
    if (path.startsWith('/intake/') && typeof data?.detail === 'string' && ![401, 404].includes(response.status)) {
      throw new ApiError(data.detail, response.status)
    }
    throw new ApiError(
      messages[response.status] ?? (typeof data?.detail === 'string' ? data.detail : 'Запрос не выполнен.'),
      response.status,
    )
  }
  if (response.status === 204) return
  if (image) return response.blob()
  if (pdf) {
    if (!response.headers.get('content-type')?.startsWith('application/pdf')) {
      throw new ApiError('Сервис не вернул PDF. Повторите попытку.')
    }
    const location = response.headers.get('location') ?? ''
    return { blob: await response.blob(), setId: /^\/print-sets\/([\da-f-]{36})$/i.exec(location)?.[1] }
  }
  return response.json()
}

export const api = {
  choices: (team, offset) => request('/print-sets/teams/' + encodeURIComponent(team) + '/sheets?offset=' + offset),
  lookup: (qr) => request('/intake/submissions/lookup', { method: 'POST', body: { qr } }),
  stats: () => request('/intake/submissions/stats'),
  period: (signal) => request('/intake/periods/current', { signal }),
  openPeriod: (deadline) => request('/intake/periods', { method: 'POST', body: { deadline } }),
  submissions: (query, signal) => request('/intake/submissions?' + query, { signal }),
  photo: (id, signal) => request('/intake/submissions/' + id + '/photo', { image: true, signal }),
  submit: (body, issueId) => request('/intake/submissions', { method: 'POST', body, issueId }),
  correct: (id, body) => request('/intake/submissions/' + id, { method: 'PATCH', body }),
  currentAccount: (signal) => request('/auth/me', { signal }),
  login: (body) => request('/auth/login', { method: 'POST', body }),
  logout: () => request('/auth/logout', { method: 'POST' }),
  tasks: (signal, q, after) => {
    const params = new URLSearchParams({ limit: '51' })
    if (q) params.set('q', q)
    if (after) params.set('after', after)
    return request('/tasks?' + params, { signal })
  },
  saveTask: (task, body) => request(task ? '/tasks/' + task.id : '/tasks', {
    method: task ? 'PATCH' : 'POST',
    body,
  }),
  deleteTask: (id) => request('/tasks/' + id, { method: 'DELETE' }),
  createPrintSet: (body, issueId) => request('/print-sets', { method: 'POST', body, pdf: true, issueId }),
  printSet: (id, signal) => request('/print-sets/' + encodeURIComponent(id), { signal }),
  reprint: (id) => request('/print-sets/' + encodeURIComponent(id) + '/pdf', { pdf: true }),
}

export function downloadPdf(blob, team) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'blanks-team-' + team + '.pdf'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
