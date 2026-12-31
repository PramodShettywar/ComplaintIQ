// Browser tests. Start the API first (it serves the built dashboard), then: npm run e2e
import { expect, test } from '@playwright/test'

const FRAUD = 'A caller took my OTP and Rs 85,000 was debited by UPI. I did not authorise this. My number is 9876543210. Block my account immediately!'

test.beforeEach(async ({ page }) => {
  page.errors = []
  page.on('pageerror', (e) => page.errors.push(e.message))
})
test.afterEach(async ({ page }) => expect(page.errors).toEqual([]))

test('every page opens from the menu', async ({ page }) => {
  await page.goto('/')
  for (const n of ['Complaint explorer', 'AI complaint analysis', 'Root cause analytics', 'SLA monitoring', 'Operations assistant', 'Human review', 'Reports', 'Model evaluation', 'Executive overview']) {
    await page.getByRole('navigation').getByRole('link', { name: n }).click()
    await expect(page.getByRole('heading', { level: 1, name: n })).toBeVisible()
    await expect(page.getByRole('alert')).toHaveCount(0)
  }
})

test('overview category opens filtered complaints', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /^Loans/ }).click()
  await expect(page).toHaveURL(/category=Loans/)
  await expect(page.getByLabel('Category')).toHaveValue('Loans')
  const col = page.getByRole('table', { name: 'Complaints' }).locator('tbody tr td:nth-child(2) p:last-child')
  await expect(col.first()).toHaveText('Loans')
  const cells = await col.allTextContents()
  expect(cells.length).toBeGreaterThan(0)
  expect(new Set(cells)).toEqual(new Set(['Loans']))
})

test('filters, search and detail panel', async ({ page }) => {
  await page.goto('/complaints')
  await page.getByLabel('Urgency').selectOption('High')
  await page.getByLabel('Sentiment').selectOption('negative')
  await expect(page).toHaveURL(/urgency=High.*sentiment=negative/)
  await page.getByRole('table').getByRole('button').first().click()
  const d = page.getByRole('dialog')
  await expect(d.getByText('Why this priority')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(d).toHaveCount(0)
  await page.getByRole('searchbox').fill('zzzznothing')
  await expect(page.getByText('No complaints match these filters')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(page.getByRole('table', { name: 'Complaints' })).toBeVisible()
})

test('fraud complaint: analyse, register, correct in review, then resolve', async ({ page }) => {
  await page.goto('/analyse')
  await page.getByLabel('Complaint text').fill(FRAUD)
  await page.getByRole('button', { name: 'Analyse and register' }).click()
  const r = page.getByTestId('analysis-result')
  await expect(r.getByText('Human review required')).toBeVisible()
  await expect(r.getByText('Critical', { exact: true })).toBeVisible()
  await expect(r.getByText(/Masked before processing: phone/)).toBeVisible()
  await expect(r.getByRole('heading', { name: 'Sources' })).toBeVisible()
  const id = await page.getByRole('status').getByRole('link').textContent()
  await page.goto('/reviews')
  await expect(page.getByRole('link', { name: id })).toBeVisible()
  const card = page.locator('section', { has: page.getByRole('link', { name: id }) })
  await card.getByLabel('Correct issue').selectOption('Unauthorised UPI or online debit')
  await card.getByRole('button', { name: 'Save correction' }).click()
  await expect(page.getByRole('link', { name: id })).toHaveCount(0)
  await page.goto(`/complaints?id=${id}`)
  const d = page.getByRole('dialog')
  await expect(d.getByText('Human reviewer')).toBeVisible()
  await expect(d.getByText('9876543210')).toHaveCount(0)
  await d.getByLabel('New status').selectOption('Resolved')
  await expect(d.getByRole('button', { name: 'Save status' })).toBeDisabled()
  await d.getByLabel('Reason').fill('Handled by the fraud desk')
  await d.getByRole('button', { name: 'Save status' }).click()
  await expect(d.getByText(/Open to Resolved/)).toBeVisible()
})

test('vague complaint asks for more information', async ({ page }) => {
  await page.goto('/analyse')
  await page.getByRole('button', { name: 'Too vague' }).click()
  await page.getByRole('button', { name: 'Analyse complaint' }).click()
  await expect(page.getByText('Human review required')).toBeVisible()
})

test('assistant answers with data and with sources', async ({ page }) => {
  await page.goto('/assistant')
  await page.getByLabel('Your question').fill('How many complaints are overdue?')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('answer')).toContainText('pending complaints are overdue')
  await page.getByLabel('Your question').fill('What does the RBI Ombudsman scheme cover?')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page.getByRole('link', { name: /Ombudsman Scheme, 2026/ }).first()).toBeVisible()
})

test('reports download as PDF and CSV', async ({ page }) => {
  await page.goto('/reports')
  for (const f of ['PDF', 'CSV']) {
    const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: `Download Complaint analytics as ${f}` }).click()])
    expect(dl.suggestedFilename()).toBe(`complaintiq-complaints.${f.toLowerCase()}`)
  }
})

test('root cause pattern can be confirmed and reopened by a supervisor', async ({ page }) => {
  await page.goto('/root-causes')
  const row = page.locator('button[aria-expanded]').first()
  await row.click()
  await page.getByLabel('Confirmed cause').fill('Reversal batch failed on 3 December')
  await page.getByRole('button', { name: 'Confirm cause' }).click()
  await expect(row).toContainText('Confirmed cause')
  await page.getByRole('button', { name: 'Reopen' }).click()
  await expect(row).toContainText('Detected pattern')
})

test('phone layout: menu works and nothing overflows', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  for (const u of ['/', '/complaints', '/analyse', '/root-causes', '/sla', '/assistant', '/reviews', '/reports', '/models']) {
    await page.goto(u)
    await page.waitForLoadState('networkidle')
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), u).toBeLessThanOrEqual(0)
  }
  await page.getByRole('button', { name: 'Open menu' }).click()
  await page.getByRole('link', { name: 'SLA monitoring' }).click()
  await expect(page.getByRole('heading', { name: 'SLA monitoring' })).toBeVisible()
})
