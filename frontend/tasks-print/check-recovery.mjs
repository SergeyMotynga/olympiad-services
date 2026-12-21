import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { chromium, expect } from '@playwright/test'
import { createServer } from 'vite'

const password = readFileSync(0, 'utf8').trim()
const server = await createServer({ server: { host: '127.0.0.1', port: 4192 } })
await server.listen()
let browser
try {
  browser = await chromium.launch()
  const page = await browser.newPage()
  const results = []
  await page.route('**/api/print-sets', async (route) => {
    const response = await route.fetch()
    results.push({
      key: route.request().headers()['idempotency-key'],
      status: response.status(),
      location: response.headers().location,
      pdf: await response.body(),
    })
    if (results.length === 1) return route.abort('connectionreset')
    return route.fulfill({ response })
  })
  await page.goto('http://127.0.0.1:4192/tasks-print/print')
  await page.getByLabel('Логин').fill('test.admin')
  await page.getByLabel('Пароль').fill(password)
  await page.getByRole('button', { name: 'Войти' }).click()
  await page.getByRole('checkbox').first().check()
  await page.getByLabel('Номер команды').fill('17')
  await page.getByRole('radio', { name: /Домино/ }).check()
  const submit = page.getByRole('button', { name: 'Сформировать PDF' })
  await submit.click()
  await expect(page.getByRole('alert')).toContainText('Повторите попытку')
  assert.equal(results[0].status, 201)
  assert.equal(results[0].location, '/print-sets/' + results[0].key)
  assert.equal(results[0].pdf.subarray(0, 4).toString(), '%PDF')
  await page.reload()
  await expect(page.getByLabel('Номер команды')).toHaveValue('17')
  await expect(page.getByRole('radio', { name: /Домино/ })).toBeChecked()
  await expect(page.getByRole('checkbox').first()).toBeChecked()
  await submit.click()
  await expect(page.getByRole('heading', { name: 'Комплект бланков' })).toBeVisible()
  assert.equal(results.length, 2)
  assert.deepEqual(results[1], results[0])
  assert.equal(new URL(page.url()).searchParams.get('set'), results[0].key)
  console.log('Повтор после потери ответа и перезагрузки совпал по ключу, Location и PDF.')
} finally {
  await browser?.close()
  await server.close()
}
