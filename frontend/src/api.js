export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

export async function request(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json', 'X-Olympiad-Cabinet': '1' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'

  const timeout = AbortSignal.timeout(8000)
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: JSON.stringify(body),
      cache: 'no-store',
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError('Сервис доступа недоступен. Проверьте запуск бэкенда и повторите попытку.')
  }

  if (response.status === 204) return
  if (response.ok) return response.json()

  const { detail } = await response.json().catch(() => ({}))
  const messages = {
    401: path === '/auth/login' ? 'Неверный логин или пароль.' : 'Сессия завершилась. Войдите снова.',
    404: 'Не найдено.',
    422: 'Проверьте значения в полях формы.',
    429: 'Слишком много попыток. Повторите позже.',
  }
  const message = [404, 429].includes(response.status) ? messages[response.status] : (
    typeof detail === 'string' ? detail : messages[response.status]
  )
  throw new ApiError(
    message ?? 'Сервис доступа недоступен. Повторите попытку.',
    response.status,
  )
}
