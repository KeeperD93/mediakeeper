// The new media manager shows itself around the first time, and tells what a file holds.
import { test, expect } from '@playwright/test'
import { mockFileManager, SHOW } from './_fixtures/file-manager.js'

test.beforeEach(({ isMobile }) => test.skip(isMobile, 'The media manager is for a large screen.'))

const TOUR = '/api/auth/preferences'
const bubble = page => page.locator('.fm-tour-bubble')

for (const [width, height] of [
  [1366, 768],
  [2560, 1325],
]) {
  test(`each bubble of the tour is whole on a screen of ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    const sent = await mockFileManager(page, { isNewcomer: true })
    await page.goto(`/media-manager?place=series&path=${SHOW}/Season 01`)
    await expect(bubble(page)).toContainText('Welcome to the new media manager')
    for (const part of ['places', 'path', 'bar', 'names', 'list', 'actions', 'duo', 'history']) {
      await page.keyboard.press('ArrowRight')
      await expect(page.locator('.fm-tour-light')).toBeVisible()
      await expect(async () => {
        const light = await page.locator('.fm-tour-light').boundingBox()
        const shown = await page.locator(`[data-tour="${part}"]`).boundingBox()
        // The light is on that part, whatever the zoom of the page.
        for (const side of ['x', 'y', 'width', 'height'])
          expect(Math.abs(light[side] - shown[side])).toBeLessThan(2)
        const box = await bubble(page).boundingBox()
        expect(box.x).toBeGreaterThanOrEqual(0)
        expect(box.y).toBeGreaterThanOrEqual(0)
        expect(box.x + box.width).toBeLessThanOrEqual(width)
        expect(box.y + box.height).toBeLessThanOrEqual(height)
      }).toPass()
    }
    await page.keyboard.press('ArrowRight')
    await page.getByRole('button', { name: 'Close' }).click()
    await expect(bubble(page)).toHaveCount(0)
    expect(sent).toContainEqual(['POST', TOUR, { file_manager_tour: true }])
    await page.reload()
    await expect(page.locator('.fm-line').first()).toBeVisible()
    await expect(bubble(page)).toHaveCount(0)
  })
}

test('the details of a file, and of the next one with the keyboard', async ({ page }) => {
  const track = language_code => ({ language_code, codec: 'AAC', channels: 6 })
  await mockFileManager(page, {
    answers: {
      '/api/media/metadata': {
        size_bytes: 1.5 * 1024 ** 3,
        duration_seconds: 2700,
        overall_bitrate_bps: 4_500_000,
        video_tracks: [{ codec: 'HEVC', resolution: '1920×1080', fps: '23.976 fps' }],
        audio_tracks: [track('fr'), track('en')],
        subtitle_tracks: [{ language_code: 'fr', codec: 'SUBRIP', is_forced: true }],
      },
    },
  })
  await page.goto(`/media-manager?place=series&path=${SHOW}/Season 01`)
  await page.locator('.fm-line').first().focus()
  await page.keyboard.press('i')
  const sheet = page.getByRole('dialog', { name: 'Details of the file' })
  await expect(sheet).toContainText('show.s01e01.mkv')
  await expect(sheet).toContainText('1920×1080')
  await page.keyboard.press('ArrowRight')
  await expect(sheet).toContainText('show.s01e02.mkv')
  await page.keyboard.press('Escape')
  await expect(sheet).toHaveCount(0)
})
