import { test, expect } from '@playwright/test'

test('shows loading, a real SAM response, transport failure and recovery', async ({ page }) => {
  // Hold the first request so the loading state can be observed, then send it unchanged.
  let resume
  const gate = new Promise(resolve => { resume = resolve })
  await page.route('**/api/health', async route => {
    await gate
    await route.continue()
  }, { times: 1 })
  await page.goto('/#status')
  await expect(page.getByRole('heading')).toHaveText('Checking connection…')
  await expect(page.getByRole('button')).toBeDisabled()
  const check = page.waitForResponse(response => response.url().endsWith('/api/health'))
  resume()
  const response = await check
  expect(response.status()).toBe(200)
  const data = await response.json()
  expect(data).toMatchObject({ service: 'WinterRoute AI', status: 'ok', environment: 'local', database: 'reachable' })
  console.log('SAM health', data)
  await expect(page.getByRole('heading')).toHaveText('Backend connected')
  await expect(page.getByText('DynamoDB Local')).toBeVisible()
  await expect(page.locator('main')).toHaveCSS('display', 'flex')
  await page.screenshot({ path: 'test-results/status.png' })

  await page.context().setOffline(true)
  await page.getByRole('button', { name: 'Check again' }).click()
  await expect(page.getByRole('heading')).toHaveText('Connection failed')
  await page.context().setOffline(false)
  await page.setViewportSize({ width: 375, height: 812 })
  await page.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByRole('heading')).toHaveText('Backend connected')
  expect(await page.evaluate(() => document.body.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/mobile.png' })
})
