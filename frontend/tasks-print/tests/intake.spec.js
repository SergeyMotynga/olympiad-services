import { test, expect } from '@playwright/test'
import QRCode from 'qrcode'
import { randomUUID } from 'node:crypto'

test('представитель читает QR, отправляет бонус и исправляет команду с телефона', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  const actor = randomUUID()
  const operations = ['submissions:list', 'submissions:create', 'submissions:update']
  const qr = JSON.stringify({ version: 1, set_id: randomUUID(), sheet_id: randomUUID(),
    format: 'standard', team_number: 12, bonus: 'multiply_3' })
  const image = await QRCode.toBuffer(qr, { scale: 6 })
  const rows = []
  await page.route('**/tasks-print/api/**', async route => {
    const req = route.request()
    const { pathname } = new URL(req.url())
    if (pathname.endsWith('/auth/me')) return route.fulfill({ json: { login: 'user', account_id: actor, operations } })
    if (pathname.endsWith('/periods/current')) return route.fulfill({ json: { active: true, deadline: new Date(Date.now() + 60000) } })
    if (pathname.endsWith('/photo')) return route.fulfill({ contentType: 'image/png', body: image })
    if (req.method() === 'POST') {
      expect(req.headers()['idempotency-key']).toBeTruthy()
      expect(req.postDataBuffer().toString()).toContain(qr)
      expect(req.postDataBuffer().toString()).toContain('name="task_number"\r\n\r\n3')
      rows.push({ id: randomUUID(), received_at: new Date(), team_number: 12, task_number: 3,
        bonus: 'multiply_3', author_id: actor, status: 'accepted', revision: 1 })
      return route.fulfill({ json: rows[0], status: 201 })
    }
    if (req.method() === 'PATCH') {
      expect(req.postDataBuffer().toString()).toContain('name="team_number"\r\n\r\n15')
      rows[0].team_number = 15
      return route.fulfill({ json: rows[0] })
    }
    return route.fulfill({ json: rows })
  })
  await page.goto('./')
  await expect(page.getByText('Открыть приём')).toHaveCount(0)
  await page.getByText('Принять ответ').click()
  const file = page.locator('input[type=file]').last()
  const blank = await page.locator('h1').screenshot()
  await file.setInputFiles({ name: 'blank.png', mimeType: 'image/png', buffer: blank })
  await expect(page.getByRole('alert')).toContainText('QR не читается')
  await expect(page.getByText('Отправить бланк')).toBeDisabled()
  expect(rows).toHaveLength(0)
  await file.setInputFiles({ name: 'answer.png', mimeType: 'image/png', buffer: image })
  await page.getByLabel('Номер задачи с бланка ×3').fill('3')
  await page.getByText('Отправить бланк').click()
  await expect(page.getByRole('status').filter({ hasText: 'Команда 12 · Бланк принят' })).toBeVisible()
  await page.getByText('Исправить', { exact: true }).click()
  await page.getByLabel('Номер команды').fill('15')
  await page.getByText('Сохранить исправление').click()
  await expect(page.getByText('Команда 15 · Задача №3')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  expect(rows).toHaveLength(1)
})

test('повреждённый код, три оригинала и проверка запасного экземпляра', async ({ page }) => {
  const account_id = randomUUID()
  const qr = JSON.stringify({ version: 1, set_id: randomUUID(), sheet_id: randomUUID(),
    format: 'standard', team_number: 14, task_id: randomUUID() })
  const image = await QRCode.toBuffer(qr, { scale: 8 })
  let sent = 0
  await page.route('**/tasks-print/api/**', async route => {
    const req = route.request()
    const { pathname } = new URL(req.url())
    if (pathname.endsWith('/auth/me')) return route.fulfill({ json: {
      login: 'user', account_id, operations: ['submissions:list', 'submissions:create'],
    } })
    if (pathname.endsWith('/periods/current')) return route.fulfill({ json: { active: true, deadline: new Date(Date.now() + 60000) } })
    if (pathname.endsWith('/teams/14/sheets')) return route.fulfill({ json: [{ qr, task_number: 4 }] })
    if (pathname.endsWith('/lookup')) {
      expect(req.postDataJSON()).toEqual({ qr })
      return route.fulfill({ json: { accepted: true } })
    }
    if (req.method() === 'POST') {
      sent++
      expect(req.postDataBuffer().toString()).toContain('name="manual"\r\n\r\ntrue')
      expect(req.postDataBuffer().toString()).toContain(qr)
      return route.fulfill({ json: { team_number: 14, status: 'accepted' }, status: 201 })
    }
    return route.fulfill({ json: [] })
  })
  await page.goto('./')
  await page.getByText('Принять ответ').click()
  const file = page.locator('input[type=file]').last()
  const blank = await page.locator('h1').screenshot()
  for (let n = 1; n <= 4; n++) {
    await file.setInputFiles({ name: n + '.png', mimeType: 'image/png', buffer: blank })
    await expect(page.getByText('Ввести вручную')).toBeEnabled()
  }
  await page.getByText('Оригиналы на устройстве (3 из 3)').click()
  await expect(page.getByText(/1\.png/)).toHaveCount(0)
  await expect(page.getByText(/4\.png/)).toBeVisible()
  await page.getByText('Ввести вручную').click()
  await page.getByLabel('Команда на бумаге').fill('14')
  await page.getByText('Найти бланки').click()
  await page.getByLabel('Задача или бонус').selectOption({ index: 1 })
  await page.getByText('Отправить бланк').click()
  await expect(page.getByRole('status').filter({ hasText: 'Команда 14 · Бланк принят' })).toBeVisible()
  await page.getByText('Проверить сдачу').click()
  await file.setInputFiles({ name: 'copy.png', mimeType: 'image/png', buffer: image })
  await expect(page.getByText('Бланк уже принят')).toBeVisible()
  expect(sent).toBe(1)
})

test('после обрыва ответа закрытие и перезагрузка сохраняют фото, ключ и бонус', async ({ page }) => {
  const author = randomUUID()
  let account = author
  let active = true
  const qr = JSON.stringify({ version: 1, set_id: randomUUID(), sheet_id: randomUUID(),
    format: 'standard', team_number: 14, bonus: 'multiply_3' })
  const image = await QRCode.toBuffer(qr, { scale: 6 })
  const requests = []
  await page.route('**/tasks-print/api/**', async route => {
    const req = route.request()
    const { pathname } = new URL(req.url())
    if (pathname.endsWith('/auth/me')) return route.fulfill({ json: {
      login: 'user', account_id: account, operations: ['submissions:list', 'submissions:create'],
    } })
    if (pathname.endsWith('/periods/current')) return route.fulfill({ json: {
      active, deadline: new Date(Date.now() + (active ? 60000 : -60000)),
    } })
    if (req.method() !== 'POST') return route.fulfill({ json: [] })
    const data = await new Response(req.postDataBuffer(), {
      headers: { 'content-type': req.headers()['content-type'] },
    }).formData()
    requests.push({ key: req.headers()['idempotency-key'], qr: data.get('qr'),
      number: data.get('task_number'), photo: Buffer.from(await data.get('photo').arrayBuffer()) })
    if (requests.length === 1) return route.abort('connectionreset')
    return route.fulfill({ json: { id: requests[0].key, team_number: 14, status: 'accepted' }, status: 201 })
  })
  await page.goto('./')
  const accept = page.getByText('Принять ответ')
  const retry = page.getByRole('button', { name: 'Повторить отправку' })
  await accept.click()
  await page.locator('input[type=file]').last().setInputFiles({
    name: 'answer.png', mimeType: 'image/png', buffer: image,
  })
  const number = page.getByLabel('Номер задачи с бланка ×3')
  await number.fill('3')
  await page.getByText('Отправить бланк').click()
  await expect(page.getByRole('alert')).toContainText('Повторите попытку')
  await page.getByRole('button', { name: 'Закрыть' }).click()
  await retry.click()
  await expect(number).toHaveValue('3')
  account = randomUUID()
  await page.reload()
  await expect(accept).toBeEnabled()
  await expect(retry).toHaveCount(0)
  account = author
  active = false
  await page.reload()
  await retry.click()
  await expect(number).toHaveValue('3')
  await expect(page.getByAltText('Бланк ответа')).toBeVisible()
  await page.getByText('Отправить бланк').click()
  await expect(page.getByText('Команда 14 · Бланк принят')).toBeVisible()
  expect(requests).toHaveLength(2)
  expect(requests[0].key).toBeTruthy()
  expect(requests[0]).toMatchObject({ qr, number: '3', photo: image })
  expect(requests[1]).toEqual(requests[0])
  await page.reload()
  await expect(accept).toBeDisabled()
  await expect(retry).toHaveCount(0)
})

test('администратор задаёт срок один раз', async ({ page }) => {
  let period = null
  await page.route('**/tasks-print/api/**', async route => {
    const req = route.request()
    const { pathname } = new URL(req.url())
    if (pathname.endsWith('/auth/me')) return route.fulfill({ json: {
      login: 'admin', account_id: randomUUID(), operations: ['submissions:list', 'submissions:open'],
    } })
    if (pathname.endsWith('/periods/current')) return route.fulfill({ json: period })
    if (pathname.endsWith('/periods') && req.method() === 'POST') {
      period = { deadline: req.postDataJSON().deadline, active: true }
      return route.fulfill({ json: period, status: 201 })
    }
    return route.fulfill({ json: [] })
  })
  await page.goto('./')
  await page.getByLabel('Окончание по местному времени').fill('2031-02-02T15:00')
  await page.getByText('Открыть приём').click()
  await expect(page.getByText('Приём открыт')).toBeVisible()
  await expect(page.getByText('Открыть приём')).toHaveCount(0)
  await expect(page.getByText('Закрыть приём')).toHaveCount(0)
})

test('сжатая фотография сохраняет исходный QR', async ({ page }) => {
  const qr = JSON.stringify({ version: 1, set_id: randomUUID(), sheet_id: randomUUID(),
    format: 'standard', team_number: 14, task_id: randomUUID() })
  const image = await QRCode.toDataURL(qr, { scale: 12 })
  await page.route('**/tasks-print/api/auth/me', route => route.fulfill({ status: 401, json: {} }))
  await page.goto('./')
  const result = await page.evaluate(async url => {
    const { scan } = await import('/tasks-print/src/scan.js')
    const canvas = document.createElement('canvas')
    canvas.width = 3000
    canvas.height = 2000
    const ctx = canvas.getContext('2d')
    const gradient = ctx.createLinearGradient(0, 0, 2500, 1700)
    gradient.addColorStop(0, '#fdecd7')
    gradient.addColorStop(1, '#bbb9af')
    ctx.fillStyle = gradient
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    const photo = new Image()
    photo.src = url
    await photo.decode()
    ctx.drawImage(photo, 200, 200)
    const original = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
    const compressed = await scan(original)
    const readBack = await scan(compressed.file)
    return { qr: readBack.qr, smaller: compressed.file.size < original.size }
  }, image)
  expect(result).toEqual({ qr, smaller: true })
})
