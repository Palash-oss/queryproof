import { expect, test } from '@playwright/test'

test('ask the sample shop, see a wrong number struck out, then add and delete a CSV', async ({
  page,
}) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Ask', exact: true }).click()
  await page.getByRole('button', { name: 'What are our total sales?' }).click()

  const paper = page.getByRole('region', { name: 'What are our total sales?' })
  await expect(paper.locator('s')).toHaveText('₹19,40,358')
  await expect(paper.getByText('₹8,32,054').last()).toBeVisible()
  await expect(paper.getByText('Verified', { exact: true })).toBeVisible()

  await paper.getByRole('button', { name: 'Show these rows for Nothing counted twice' }).click()
  await expect(
    paper.getByRole('table').getByRole('columnheader', { name: 'customer_id' }),
  ).toBeVisible()

  await page.getByRole('link', { name: 'Data', exact: true }).click()
  await page.locator('input[type=file]').setInputFiles({
    name: 'tea_sales.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('Order ID,City,Amount\n1,Pune,100\n2,pune,250\n3,Delhi,50\n'),
  })
  await expect(page.getByRole('heading', { name: /^tea_sales/ })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Show these rows for Mixed spelling in city' })).toBeVisible()

  await page.getByRole('button', { name: 'Delete now' }).click()
  await expect(page.getByText('Your files are deleted. This is the sample shop.')).toBeVisible()
  await expect(page.getByRole('heading', { name: /^tea_sales/ })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: /^customers/ })).toBeVisible()
})

test('ask from the home page, split the number, and reopen it with Find', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel('Ask the sample shop').fill('total sales in February')
  await page.keyboard.press('Enter')
  await page.waitForURL('**/ask')
  await page.getByRole('button', { name: 'by customer city' }).click()
  // "Mumbai" and "mumbai" are two bars, so this must not be called Verified.
  const split = page.getByRole('region', { name: /by customer city, where order date is in February/ })
  await expect(split.getByText('Check this', { exact: true })).toBeVisible()

  // The component library behind Find must not restyle the page it opens over.
  const heading = page.getByRole('heading', { level: 1, includeHidden: true })
  const sizeOf = () => heading.evaluate((h1) => getComputedStyle(h1).fontSize)
  const before = await sizeOf()
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('february')
  await expect(page.getByRole('option').first()).toBeVisible()
  expect(await sizeOf()).toBe(before)
  await page.keyboard.press('Enter')
  await page.waitForURL('**/answers/*')
})

test('on a phone, a question from the home page lands on its answer', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByLabel('Ask the sample shop').fill('total sales in February')
  await page.keyboard.press('Enter')
  await page.waitForURL('**/ask')
  await expect(page.getByRole('region', { name: 'total sales in February' }).getByText('Verified', { exact: true })).toBeInViewport()
})
