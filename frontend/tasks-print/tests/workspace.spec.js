import { expect, test } from '@playwright/test'
import { createServer } from 'node:http'
import { join } from 'node:path'

const first = '00000000-0000-4000-8000-000000000001'
const second = '00000000-0000-4000-8000-000000000002'
const setId = '00000000-0000-4000-8000-000000000010'
const author = ['tasks:list', 'tasks:create', 'tasks:update']
const admin = [...author, 'tasks:print']
const fixtures = [
  { id: first, statement: 'Найдите значение $2^5$.', answer: '$32$' },
  { id: second, statement: 'Докажите, что сумма двух нечётных чисел чётна.', answer: 'Представить каждое число в виде $2k+1$.' },
]

async function stubApi(page, options = {}) {
  const { operations = admin, initial = fixtures, signedIn = true, printStatus = 201 } = options
  let tasks = initial.slice()
  let signed = signedIn
  let issued
  const requests = []
  await page.route('**/tasks-print/api/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace('/tasks-print/api', '')
    const method = request.method()
    const body = request.postDataJSON()
    requests.push({ path, method, body, key: request.headers()['idempotency-key'] })
    if (path === '/auth/login') {
      signed = true
      return route.fulfill({ json: { access_token: 'fixture' } })
    }
    if (path === '/auth/logout') {
      signed = false
      return route.fulfill({ status: 204 })
    }
    if (path === '/auth/me') {
      return route.fulfill(signed
        ? { json: { login: 'demo', operations } }
        : { status: 401, json: { detail: 'Unauthorized' } })
    }
    if (path === '/tasks' && method === 'GET') {
      const params = new URL(request.url()).searchParams
      const query = (params.get('q') || '').toLowerCase()
      const start = tasks.findIndex((task) => task.id === params.get('after')) + 1
      const matches = tasks.slice(start).filter((task) => (task.statement + task.answer).toLowerCase().includes(query))
      return route.fulfill({ json: matches.slice(0, Number(params.get('limit') ?? 50)) })
    }
    if (path === '/tasks' && method === 'POST') {
      const task = { id: first, ...body }
      tasks.push(task)
      return route.fulfill({ status: 201, json: task })
    }
    if (path === '/tasks/' + first && method === 'PATCH') {
      tasks = tasks.map((task) => task.id === first ? { ...task, ...body } : task)
      return route.fulfill({ json: tasks[0] })
    }
    if (path === '/tasks/' + first && method === 'DELETE') {
      tasks = tasks.filter((task) => task.id !== first)
      return route.fulfill({ status: 204 })
    }
    if (path === '/print-sets' && method === 'POST') {
      if (!issued && options.loseResponse) {
        issued = body
        return route.abort('connectionreset')
      }
      issued = body
      if (printStatus !== 201) return route.fulfill({ status: printStatus, json: { detail: 'Нет доступа' } })
      return route.fulfill({
        status: 201, headers: { location: '/print-sets/' + setId },
        contentType: 'application/pdf', body: '%PDF-1.7\n',
      })
    }
    if (issued && path === '/print-sets/' + setId) return route.fulfill({ json: {
      team_number: issued.team_number, format: issued.format, tasks: issued.task_ids,
    } })
    if (issued && path === '/print-sets/' + setId + '/pdf') {
      return route.fulfill({ contentType: 'application/pdf', body: '%PDF-1.7\n' })
    }
    return route.fulfill({ status: 404, json: { detail: 'Not Found' } })
  })
  return requests
}

test('составитель входит, создаёт, находит, редактирует и удаляет задачу', async ({ page }) => {
  const requests = await stubApi(page, { operations: author, initial: [], signedIn: false })
  await page.goto('./')
  await page.getByLabel('Логин').fill('demo')
  await page.getByLabel('Пароль').fill('demo')
  await page.getByRole('button', { name: 'Войти' }).click()
  await expect(page.getByText('В каталоге пока нет задач')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Печать бланков' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Новая задача' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByLabel('Условие', { exact: true }).fill('Найдите $2^5$.')
  await page.getByLabel('Эталонный ответ').fill('32')
  await page.getByRole('button', { name: 'Сохранить' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.locator('.katex').first()).toBeVisible()
  await page.getByRole('searchbox').fill('не совпадает')
  await expect(page.getByText('Задачи не найдены')).toBeVisible()
  await page.getByRole('button', { name: 'Очистить поиск' }).click()
  await page.getByRole('button', { name: 'Редактировать задачу' }).click()
  await page.getByLabel('Эталонный ответ').fill('тридцать два')
  await page.getByRole('button', { name: 'Сохранить' }).click()
  await expect(page.getByText('тридцать два')).toBeVisible()
  await page.getByRole('button', { name: 'Удалить задачу' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Удалить', exact: true }).click()
  await expect(page.getByText('В каталоге пока нет задач')).toBeVisible()
  await page.getByRole('button', { name: 'Выйти' }).click()
  await expect(page.getByRole('heading', { name: 'Вход в кабинет' })).toBeVisible()
  expect(requests.filter(({ method }) => ['POST', 'PATCH', 'DELETE'].includes(method)).map(({ method }) => method))
    .toEqual(['POST', 'POST', 'PATCH', 'DELETE', 'POST'])
  expect(requests.find(({ method }) => method === 'PATCH').body).toEqual({ answer: 'тридцать два' })
})

test('администратор меняет порядок, скачивает PDF и повторяет печать по ссылке', async ({ page }) => {
  const requests = await stubApi(page)
  await page.goto('./')
  await expect(page.getByRole('heading', { name: 'Все задачи' })).toBeVisible()
  await expect(page.locator('.katex').first()).toBeVisible()
  if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: join(process.env.UI_SCREENSHOTS, 'catalog.png'), fullPage: true })
  await page.getByRole('link', { name: 'Печать бланков' }).click()
  await page.getByRole('checkbox').nth(0).check()
  await page.getByRole('checkbox').nth(1).check()
  await page.getByRole('button', { name: 'Переместить задачу 2 выше' }).click()
  await page.getByLabel('Номер команды').fill('12')
  await page.getByLabel('Количество бланков +2').fill('3')
  await expect(page.locator('.summary')).toContainText('5')
  if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: join(process.env.UI_SCREENSHOTS, 'print.png'), fullPage: true })

  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Сформировать PDF' }).click()
  expect((await download).suggestedFilename()).toBe('blanks-team-12.pdf')
  expect(requests.find(({ method, path }) => method === 'POST' && path === '/print-sets').body)
    .toEqual({ team_number: 12, format: 'standard', task_ids: [second, first], bonus_counts: { add_2: 3 } })
  await expect(page.getByRole('heading', { name: 'Комплект бланков' })).toBeVisible()
  await page.reload()
  const reprint = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Скачать PDF повторно' }).click()
  expect((await reprint).suggestedFilename()).toBe('blanks-team-12.pdf')
  expect(requests.some(({ path }) => path === '/print-sets/' + setId + '/pdf')).toBe(true)
})

test('на мобильном домино исключает бонусы, а при 503 выбор сохраняется', async ({ page }) => {
  const requests = await stubApi(page, { printStatus: 503 })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('print')
  await page.getByRole('checkbox').first().check()
  await page.getByLabel('Количество бланков +2').fill('3')
  await page.getByRole('radio', { name: /Домино/ }).check()
  await expect(page.getByLabel('Количество бланков +2')).toHaveCount(0)
  await expect(page.locator('.summary')).toContainText('2')
  await page.getByLabel('Номер команды').fill('0')
  await expect(page.getByRole('button', { name: 'Сформировать PDF' })).toBeDisabled()
  await page.getByLabel('Номер команды').fill('7')
  if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: join(process.env.UI_SCREENSHOTS, 'mobile.png'), fullPage: true })
  await page.getByRole('button', { name: 'Сформировать PDF' }).click()
  await expect(page.getByRole('alert')).toContainText('Сервис доступа недоступен')
  await expect(page.getByRole('checkbox').first()).toBeChecked()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  expect(requests.find(({ method }) => method === 'POST').body)
    .toEqual({ team_number: 7, format: 'domino', task_ids: [first] })
})

test('представитель не видит закрытые разделы и их данные', async ({ page }) => {
  const requests = await stubApi(page, { operations: ['submissions:list'] })
  await page.goto('print')
  await expect(page.getByRole('heading', { name: 'Страница не найдена' })).toBeVisible()
  await expect(page.getByRole('navigation').getByRole('link')).toHaveText(['Обзор', 'Приём бланков'])
  expect(requests.map(({ path }) => path)).toEqual(['/auth/me'])
})

test('прокси передаёт HttpOnly-сессию как Bearer для API каталога', async ({ page }) => {
  const taskHeaders = []
  let signedIn = false
  const service = createServer((request, response) => {
    let status = 200
    let body
    if (request.url === '/auth/login') {
      signedIn = true
      response.setHeader('Set-Cookie', 'olympiad_session=proxy-test; HttpOnly; SameSite=Lax; Path=/')
      body = {}
    } else if (request.url === '/auth/me') {
      status = signedIn && request.headers.cookie?.includes('olympiad_session=proxy-test') &&
        request.headers['x-olympiad-cabinet'] === '1' ? 200 : 401
      body = status === 200 ? { login: 'demo', operations: author } : { detail: 'Unauthorized' }
    } else if (request.url.split('?')[0] === '/tasks') {
      taskHeaders.push(request.headers)
      status = request.headers.authorization === 'Bearer proxy-test' ? 200 : 401
      body = status === 200 ? fixtures : { detail: 'Unauthorized' }
    } else {
      status = 404
      body = { detail: 'Not Found' }
    }
    request.resume()
    response.writeHead(status, { 'Content-Type': 'application/json' }).end(JSON.stringify(body))
  })

  await new Promise((resolve, reject) => {
    service.once('error', reject)
    service.listen(4177, '127.0.0.1', resolve)
  })
  try {
    await page.goto('./')
    await page.getByLabel('Логин').fill('demo')
    await page.getByLabel('Пароль').fill('demo')
    await page.getByRole('button', { name: 'Войти' }).click()
    await expect(page.locator('.katex').first()).toBeVisible()
    expect(await page.evaluate(() => document.cookie)).not.toContain('olympiad_session')
    const unmarked = await page.request.get('api/tasks')
    expect(unmarked.status()).toBe(401)
    expect(taskHeaders.map(({ authorization, cookie }) => ({ authorization, cookie })))
      .toEqual([{ authorization: 'Bearer proxy-test', cookie: undefined }, { authorization: undefined, cookie: undefined }])
  } finally {
    await new Promise((resolve) => service.close(resolve))
  }
})

test('повтор после обрыва сохраняет ключ, новый комплект получает другой', async ({ page }) => {
  const requests = await stubApi(page, { loseResponse: true })
  await page.goto('print')
  const submit = page.getByRole('button', { name: 'Сформировать PDF' })
  await page.getByRole('checkbox').first().check()
  await page.getByLabel('Номер команды').fill('7')
  await page.getByLabel('Количество бланков +2').fill('100')
  await expect(page.getByRole('alert')).toContainText('100')
  await expect(submit).toBeDisabled()
  await page.getByLabel('Количество бланков +2').fill('99')
  await submit.click()
  await expect(page.getByRole('alert')).toContainText('Повторите попытку')
  await page.reload()
  await expect(page.getByLabel('Номер команды')).toHaveValue('7')
  await expect(page.getByLabel('Количество бланков +2')).toHaveValue('99')
  await expect(page.getByRole('checkbox').first()).toBeChecked()
  await submit.click()
  await expect(page).toHaveURL(new RegExp(setId + '$'))
  await page.getByRole('button', { name: 'Новый комплект' }).click()
  await page.getByRole('checkbox').first().check()
  await submit.click()
  await expect(page.getByRole('heading', { name: 'Комплект бланков' })).toBeVisible()
  const keys = requests.filter(({ path }) => path === '/print-sets').map(({ key }) => key)
  expect(keys).toHaveLength(3)
  expect(keys[0]).toMatch(/^[a-f0-9-]{36}$/)
  expect(keys[1]).toBe(keys[0])
  expect(keys[2]).not.toBe(keys[0])
})

test('с правом печати без каталога можно открыть только готовый комплект', async ({ page }) => {
  const requests = await stubApi(page, { operations: ['tasks:print'] })
  await page.goto('./')
  await page.getByLabel('Код комплекта').fill(setId)
  await page.getByRole('button', { name: 'Открыть комплект' }).click()
  await expect(page.getByRole('heading', { name: 'Комплект бланков' })).toBeVisible()
  await expect(page.getByText('Новый комплект')).toHaveCount(0)
  expect(requests.some(({ path }) => path === '/tasks')).toBe(false)
})

test('выбор для печати сохраняется при переходе и поиске', async ({ page }) => {
  const initial = Array.from({ length: 51 }, (_, i) => ({ id: String(i), statement: 'Задача ' + i, answer: '0' }))
  const requests = await stubApi(page, { initial })
  await page.goto('print')
  await page.getByRole('checkbox').first().check()
  await page.getByRole('button', { name: 'Далее' }).click()
  await expect(page.getByRole('checkbox')).toHaveCount(1)
  await page.getByRole('checkbox').first().check()
  await page.getByRole('searchbox').fill('Задача 29')
  await expect(page.getByRole('checkbox', { name: /Задача 29/ })).toBeVisible()
  await page.getByLabel('Номер команды').fill('12')
  await page.getByRole('button', { name: 'Сформировать PDF' }).click()
  await expect(page.getByRole('heading', { name: 'Комплект бланков' })).toBeVisible()
  expect(requests.find(({ path }) => path === '/print-sets').body.task_ids).toEqual(['0', '50'])
})

test('проверяющий видит все допустимые ответы и последнюю полную страницу', async ({ page }) => {
  const initial = Array.from({ length: 50 }, (_, i) => ({ id: String(i), statement: 'Задача ' + i, answer: i ? '0' : '5 см\n---\n50 мм' }))
  await stubApi(page, { operations: ['tasks:list'], initial })
  await page.goto('catalog')
  await expect(page.getByText('Задача 0', { exact: true })).toBeVisible()
  await expect(page.getByText('Допустимо несколько ответов')).toBeVisible()
  await expect(page.getByText('50 мм', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Далее' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Редактировать задачу' })).toHaveCount(0)
})
