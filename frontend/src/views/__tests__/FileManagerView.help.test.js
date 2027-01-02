/** The page shows itself around, and tells what a file holds. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { useFileManagerVersion } from '@/composables/file-manager/useFileManagerVersion'
import i18n from '@/i18n'
import { TOUR_STEPS } from '@/constants/fileManager'
import { FOLDER, open, server, useGestureBench } from './fileManagerGestures'
import { button, click, held, line, press } from './fileManagerPage'

useGestureBench()

const bubble = () => document.querySelector('.fm-tour-bubble')
const sheet = () => document.querySelector('.fm-window')
const METADATA = '/api/media/metadata'

describe('new media manager — guided tour', () => {
  const sent = vi.fn()
  const account = { '/api/auth/preferences': () => ({}), 'POST /api/auth/preferences': sent }
  // What the page around it does: it asks the account.
  let preferences = null
  mount(
    { setup: () => ((preferences = useFileManagerVersion()), () => null) },
    { global: { plugins: [i18n] } },
  )
  const { wasShownAround, loadVersion } = preferences

  beforeEach(() => {
    sent.mockReset()
    wasShownAround.value = null
  })

  it('begins by itself once, when the account says that it never did', async () => {
    await open({ 'a.mkv': 'A.mkv' }, account)
    expect(bubble()).toBeNull()
    await loadVersion()
    await flushPromises()
    expect(bubble().textContent).toContain('Welcome to the new media manager')
    await click(button('Skip'))
    expect(bubble()).toBeNull()
    expect(sent.mock.calls.map(([, body]) => body)).toEqual([{ file_manager_tour: true }])
  })

  it('goes through every part, forth and back, and starts again on request', async () => {
    wasShownAround.value = true
    await open({ 'a.mkv': 'A.mkv' }, account)
    expect(bubble()).toBeNull()
    await click(button('Guided tour'))
    const titles = new Set()
    for (let i = 0; i < TOUR_STEPS.length; i++) {
      titles.add(bubble().querySelector('h2').textContent)
      expect(bubble().textContent).toContain(`${i + 1} of ${TOUR_STEPS.length}`)
      await press('ArrowRight', {}, bubble())
    }
    expect(titles.size).toBe(TOUR_STEPS.length)
    expect(button('Next')).toBeUndefined()
    await press('ArrowLeft', {}, bubble())
    expect(bubble().textContent).toContain(`${TOUR_STEPS.length - 1} of`)
    await press('Escape', {}, bubble())
    expect(bubble()).toBeNull()
    // The account knows already.
    expect(sent).not.toHaveBeenCalled()
  })
})

describe('new media manager — details of a file', () => {
  const track = (language_code, more) => ({ language_code, codec: 'AAC', channels: 2, ...more })
  const holds = (...audio_tracks) => ({ size_bytes: 1, video_tracks: [], audio_tracks })

  it('tells what a file holds, and goes to the next one', async () => {
    const files = { 'A.S01E01.MULTi.mkv': 'A1.mkv', 'A.S01E02.MULTi.mkv': 'A2.mkv' }
    const answers = {
      [`${FOLDER}/A.S01E01.MULTi.mkv`]: holds(track('fr'), track('ja')),
      [`${FOLDER}/A.S01E02.MULTi.mkv`]: holds(track('fr'), track('en', { is_commentary: true })),
    }
    await open(files, { [METADATA]: query => answers[query.get('path')] })
    line('A.S01E01.MULTi.mkv').focus()
    await press('i', {}, line('A.S01E01.MULTi.mkv'))
    expect(sheet().textContent).toContain('A.S01E01.MULTi.mkv')
    expect(sheet().textContent).toContain('Japanese')
    expect(sheet().textContent).not.toContain('holds only one')
    expect(button('Previous').disabled).toBe(true)
    await click(button('Next'))
    expect(sheet().textContent).toContain('A.S01E02.MULTi.mkv')
    expect(sheet().textContent).toContain('The name announces several languages')
    expect(button('Next').disabled).toBe(true)
  })

  it('does not deny several languages when the tracks do not say theirs', async () => {
    const files = { 'A.MULTi.mkv': 'A.mkv' }
    await open(files, { [METADATA]: holds(track(''), track('')) })
    await press('i', {}, line('A.MULTi.mkv'))
    expect(sheet().textContent).toContain('A.MULTi.mkv')
    expect(sheet().textContent).not.toContain('The name announces several languages')
  })

  it('shows nothing of a file left for another one meanwhile', async () => {
    const [late, release] = held(holds(track('ja')))
    await open({ 'a.mkv': 'A.mkv', 'b.mkv': 'B.mkv' }, { [METADATA]: late })
    await press('i', {}, line('a.mkv'))
    server()[METADATA] = holds()
    await click(button('Next'))
    await release()
    expect(sheet().textContent).toContain('b.mkv')
    expect(sheet().textContent).not.toContain('Japanese')
    expect(sheet().textContent).toContain('This file has no audio track.')
  })

  it('says why a file could not be read', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await open({ 'a.mkv': 'A.mkv' }, { [METADATA]: { error: 'ffprobe_timeout' } })
    await press('i', {}, line('a.mkv'))
    expect(sheet().querySelector('[role="alert"]').textContent.length).toBeGreaterThan(10)
  })
})
