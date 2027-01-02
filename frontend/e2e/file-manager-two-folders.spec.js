// Two folders side by side, files dragged, and lines ticked with a rectangle, in a real browser.
import { test, expect } from '@playwright/test'
import { mockFileManager, SHOW } from './_fixtures/file-manager.js'

const panes = page => page.locator('.fm-pane')
const ticked = pane => pane.locator('.fm-line.on')
const moves = sent =>
  sent.filter(([, path]) => path === '/api/media/gestures').map(([, , body]) => body)

test.beforeEach(({ isMobile }) => {
  test.skip(isMobile, 'The media manager is for a large screen.')
})

test('files go from a folder to the one beside it with the mouse', async ({ page }) => {
  const sent = await mockFileManager(page)
  await page.goto('/media-manager?place=downloads&place2=series')
  const [first, second] = [panes(page).first(), panes(page).last()]
  const movie = first.locator('.fm-line', { hasText: 'Test.Movie' })
  await movie.click()
  await first.locator('.fm-line', { hasText: 'Another.Movie' }).click({ modifiers: ['Control'] })
  await movie.locator('.fm-name').dragTo(second.locator('.fm-line', { hasText: SHOW }))
  await expect(page.locator('.fm-actions')).toContainText('2 items moved.')
  expect(moves(sent)[0].lines.map(one => one.folder)).toEqual(
    Array(2).fill(`/media/series/${SHOW}`),
  )

  // To the folder that is open, below its lines.
  await movie
    .locator('.fm-name')
    .dragTo(second.locator('.fm-list'), { targetPosition: { x: 200, y: 200 } })
  await expect.poll(() => moves(sent).length).toBe(2)
  expect(moves(sent)[1].lines[0].folder).toBe('/media/series')
  // The address keeps both.
  await second.getByRole('button', { name: SHOW, exact: true }).click()
  await page.reload()
  await expect(second.locator('.fm-line')).toHaveCount(3)
  await expect(first.locator('.fm-line')).toHaveCount(3)
})

test('a rectangle drawn from below the lines ticks those it touches', async ({ page }) => {
  await mockFileManager(page)
  await page.goto(`/media-manager?place=series&path=${encodeURIComponent(`${SHOW}/Season 01`)}`)
  const lines = page.locator('.fm-line')
  await expect(lines).toHaveCount(6)
  await page.getByRole('button', { name: 'Untick all' }).click()
  const [third, last] = [await lines.nth(3).boundingBox(), await lines.nth(5).boundingBox()]
  await page.mouse.move(last.x + 300, last.y + last.height + 30)
  await page.mouse.down()
  await page.mouse.move(last.x + 100, last.y + 10)
  await page.mouse.move(last.x + 60, third.y + third.height / 2)
  await expect(page.locator('.fm-rectangle')).toBeVisible()
  const box = await page.locator('.fm-rectangle').boundingBox()
  expect(Math.abs(box.y - (third.y + third.height / 2))).toBeLessThan(3)
  expect(Math.abs(box.x - (last.x + 60))).toBeLessThan(3)
  await page.mouse.up()
  await expect(page.locator('.fm-rectangle')).toBeHidden()
  await expect(ticked(page)).toHaveCount(3)
  // From the margin, with Ctrl: added to the others.
  await page.keyboard.down('Control')
  const first = await lines.first().boundingBox()
  await page.mouse.move(first.x - 10, first.y + first.height / 2)
  await page.mouse.down()
  await page.mouse.move(first.x + 40, first.y + first.height / 2 + 8)
  await page.mouse.move(first.x + 50, first.y + first.height / 2 + 9)
  await page.mouse.up()
  await page.keyboard.up('Control')
  await expect(ticked(page)).toHaveCount(4)
})

test('a rectangle held at the edge goes on through a long list', async ({ page }) => {
  await mockFileManager(page, {
    answers: {
      '/api/media/naming/propose': { files: [], titles: [], is_silent: false, is_partial: false },
    },
  })
  await page.goto('/media-manager?place=films')
  await page.locator('.fm-line').first().waitFor()
  const list = await page.locator('.fm-list').boundingBox()
  await page.mouse.move(list.x + 8, list.y + 20)
  await page.mouse.down()
  await page.mouse.move(list.x + 60, list.y + 200)
  await page.mouse.move(list.x + 60, list.y + list.height - 5)
  await expect.poll(() => ticked(page).count()).toBeGreaterThan(40)
  await page.mouse.up()
})
