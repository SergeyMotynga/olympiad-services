import { randomBytes } from 'node:crypto'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

const adminLogin = process.env.CABINET_TEST_ADMIN ?? 'test.admin'
const adminPassword = process.env.CABINET_TEST_PASSWORD

test.beforeAll(() => {
  if (!adminPassword) throw new Error('Для браузерных тестов укажите CABINET_TEST_PASSWORD тестового администратора.')
})

async function login(page, name, password) {
  await page.getByLabel('Логин', { exact: true }).fill(name)
  await page.getByLabel('Пароль', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Войти', exact: true }).click()
}

test('один вход открывает все разделы, выход завершает общую сессию', async ({ page }) => {
  await page.goto('/login')
  await login(page, adminLogin, adminPassword)
  for (const [link, path] of [
    ['Каталог задач', '/tasks-print/catalog'],
    ['Печать бланков', '/tasks-print/print'],
    ['Приём бланков', '/tasks-print/intake'],
    ['Обзор', '/overview'],
  ]) {
    await page.getByRole('link', { name: link, exact: true }).click()
    await expect(page).toHaveURL(path)
    await expect(page.locator('h1')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Выйти' })).toBeVisible()
    await expect(page.getByRole('alert')).toHaveCount(0)
  }
  await page.getByRole('button', { name: 'Выйти' }).click()
  await expect(page).toHaveURL('/login')
  await page.goto('/tasks-print/')
  await expect(page.getByRole('button', { name: 'Войти' })).toBeVisible()
})

test('администратор создаёт аккаунт, а смена роли применяется к открытой сессии', async ({ page, browser }) => {
  await page.goto('/accounts')
  await expect(page).toHaveURL(/\/login\?from=accounts$/)
  await login(page, adminLogin, adminPassword)
  await expect(page.getByRole('heading', { name: 'Аккаунты', exact: true })).toBeVisible()

  const name = 'browser.' + randomBytes(5).toString('hex')
  const password = randomBytes(20).toString('hex')
  const roleName = 'Жюри ' + randomBytes(4).toString('hex')
  const management = page.getByRole('region', { name: 'Управление ролями' })
  const operations = management.locator('summary').filter({ hasText: 'Операции роли' })
  const readRoles = management.getByRole('checkbox', { name: 'Просматривать роли' })
  const save = management.getByRole('button', { name: 'Сохранить права' })
  await management.getByLabel('Роль для настройки').selectOption({ label: 'Администратор' })
  await expect(operations).toContainText('Все операции')
  await operations.click()
  await expect(readRoles).toBeChecked()
  await expect(readRoles).toBeDisabled()
  await expect(save).toHaveCount(0)

  await expect(management.getByLabel('Код новой роли')).toHaveCount(0)
  await management.getByLabel('Название новой роли').fill(roleName)
  await management.getByRole('button', { name: 'Создать роль' }).click()
  await expect(management.getByText('Роль создана.', { exact: true })).toBeVisible()
  await expect(readRoles).toBeHidden()
  await operations.focus()
  await operations.press('Enter')
  await expect(save).toBeDisabled()
  await readRoles.focus()
  await readRoles.press('Space')
  await expect(readRoles).toBeChecked()
  const demoPermission = management.getByRole('checkbox', { name: 'Печатать бланки' })
  if (process.env.CABINET_DEMO_PERMISSIONS) await demoPermission.check()
  const selectionLabel = process.env.CABINET_DEMO_PERMISSIONS ? 'Выбрано 2' : 'Выбрано 1'
  await expect(management.getByText(selectionLabel)).toBeVisible()
  if (process.env.UI_SCREENSHOTS) await management.screenshot({
    path: join(process.env.UI_SCREENSHOTS, 'permissions-dropdown.png'),
  })
  await readRoles.focus()
  await readRoles.press('Escape')
  await expect(readRoles).toBeHidden()
  await expect(operations).toBeFocused()
  const roleId = await management.getByLabel('Роль для настройки').inputValue()
  const permissions = await page.request.get('/api/roles/' + roleId + '/permissions', {
    headers: { 'X-Olympiad-Cabinet': '1' },
  })
  expect(await permissions.json()).toEqual([])
  await save.click()
  await expect(management.getByRole('status')).toContainText('Права сохранены.')
  if (process.env.CABINET_DEMO_PERMISSIONS) {
    const saved = await page.request.get('/api/roles/' + roleId + '/permissions', {
      headers: { 'X-Olympiad-Cabinet': '1' },
    })
    expect(await saved.json()).toEqual(['roles:list', 'tasks:print'])
  }

  const create = page.getByRole('region', { name: 'Новый аккаунт' })
  await create.getByLabel('Логин').fill(name)
  await create.getByLabel('Пароль').fill(password)
  await create.getByRole('combobox').selectOption({ label: 'Представитель' })
  await create.getByRole('button', { name: 'Создать аккаунт' }).click()
  const created = page.getByRole('status').filter({ hasText: 'Аккаунт создан' })
  await expect(created).toContainText(name)
  const id = await created.locator('code').textContent()
  const change = page.getByRole('region', { name: 'Смена роли' })
  await expect(change.getByLabel('ID аккаунта')).toHaveValue(id)

  const memberContext = await browser.newContext()
  try {
    const member = await memberContext.newPage()
    await member.goto('/login')
    await login(member, name, password)
    await expect(member.getByRole('heading', { name: 'Личный кабинет' })).toBeVisible()
    await expect(member.getByRole('link', { name: 'Аккаунты' })).toHaveCount(0)
    await expect(member.getByText('У текущего аккаунта пока нет доступных операций.')).toBeVisible()
    if (process.env.UI_SCREENSHOTS) await member.screenshot({
      path: join(process.env.UI_SCREENSHOTS, 'rbac-before.png'), fullPage: true,
    })
    const direct = await member.request.get('/accounts')
    expect(direct.status()).toBe(404)
    expect(direct.headers()['cache-control']).toBe('no-store')

    await change.getByRole('combobox').selectOption({ label: roleName })
    await change.getByRole('button', { name: 'Изменить роль' }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Роль изменена' })).toContainText(name)
    await member.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(member.getByText('Просмотр ролей', { exact: true })).toBeVisible()
    await operations.click()
    await readRoles.click()
    if (process.env.CABINET_DEMO_PERMISSIONS) await demoPermission.uncheck()
    await save.click()
    await expect(management.getByRole('status')).toContainText('Права сохранены.')
    await member.evaluate(() => window.dispatchEvent(new Event('focus')))
    await expect(member.getByRole('link', { name: 'Аккаунты' })).toHaveCount(0)
    await expect(member.getByText('Отправка бланков', { exact: true })).toHaveCount(0)
    if (process.env.UI_SCREENSHOTS) await member.screenshot({
      path: join(process.env.UI_SCREENSHOTS, 'rbac-after.png'), fullPage: true,
    })
    await member.reload()
    await expect(member.getByRole('heading', { name: 'Личный кабинет' })).toBeVisible()
    expect(await member.evaluate(() => document.cookie)).not.toContain('olympiad_session')
  } finally {
    await memberContext.close()
  }

  if (process.env.UI_SCREENSHOTS) {
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: join(process.env.UI_SCREENSHOTS, 'accounts.png'), fullPage: true })
  }
  await page.getByRole('button', { name: 'Выйти' }).click()
  await expect(page.getByRole('heading', { name: 'Вход в кабинет' })).toBeVisible()
  expect((await page.request.get('/api/auth/me', { headers: { 'X-Olympiad-Cabinet': '1' } })).status()).toBe(401)
})

test('на мобильном видны ошибка входа и обзор, элементы помещаются по ширине', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/login')
  if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: join(process.env.UI_SCREENSHOTS, 'login-mobile.png'), fullPage: true })
  await login(page, adminLogin, randomBytes(20).toString('hex'))
  await expect(page.getByRole('alert')).toContainText('Неверный логин или пароль')
  await login(page, adminLogin, adminPassword)
  await expect(page.getByRole('heading', { name: 'Личный кабинет' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: join(process.env.UI_SCREENSHOTS, 'overview-mobile.png'), fullPage: true })
})

test('кабинет возвращает к входу, если сессия завершилась во время загрузки ролей', async ({ page }) => {
  await page.goto('/login')
  await login(page, adminLogin, adminPassword)
  await expect(page.getByRole('heading', { name: 'Личный кабинет' })).toBeVisible()

  await page.route('**/api/roles', async (route) => {
    const logout = await page.request.post('/api/auth/logout', { headers: { 'X-Olympiad-Cabinet': '1' } })
    expect(logout.status()).toBe(204)
    await route.continue()
  }, { times: 1 })
  await page.getByRole('link', { name: 'Аккаунты' }).click()
  await expect(page.getByRole('heading', { name: 'Вход в кабинет' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Аккаунты' })).toHaveCount(0)
})

test('кабинет показывает ограничение повторных попыток входа', async ({ page }) => {
  await page.goto('/login')
  const loginName = 'limited.' + randomBytes(5).toString('hex')
  const password = randomBytes(20).toString('hex')
  for (let attempt = 0; attempt < 6; attempt += 1) {
    const [response] = await Promise.all([
      page.waitForResponse('**/api/auth/login'),
      login(page, loginName, password),
    ])
    expect(response.status()).toBe(401)
  }
  const [limited] = await Promise.all([
    page.waitForResponse('**/api/auth/login'),
    login(page, loginName.toUpperCase(), password),
  ])
  expect(limited.status()).toBe(429)
  await expect(page.getByRole('alert')).toContainText('Слишком много попыток')
  if (process.env.UI_SCREENSHOTS) await page.screenshot({
    path: join(process.env.UI_SCREENSHOTS, 'login-rate-limit.png'), fullPage: true,
  })
})
