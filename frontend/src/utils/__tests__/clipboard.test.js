import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { copyText } from '@/utils/clipboard'

describe('copyText', () => {
  let button
  beforeEach(() => {
    button = document.createElement('button')
    document.body.append(button)
    button.focus()
  })
  afterEach(() => {
    button.remove()
    delete navigator.clipboard
    delete document.execCommand
  })

  const giveClipboard = writeText =>
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })

  it('uses the clipboard of the browser', async () => {
    const writeText = vi.fn().mockResolvedValue()
    giveClipboard(writeText)
    expect(await copyText('Test Movie')).toBe(true)
    expect(writeText).toHaveBeenCalledWith('Test Movie')
  })

  it.each([
    ['there is none, as over http', () => {}],
    ['it refuses', () => giveClipboard(vi.fn().mockRejectedValue(new Error('denied')))],
  ])('copies as Ctrl+C would when %s', async (_, given) => {
    given()
    let selected
    document.execCommand = vi.fn(() => {
      const field = document.activeElement
      selected = field.value.slice(field.selectionStart, field.selectionEnd)
      return true
    })
    expect(await copyText('Test Movie')).toBe(true)
    expect(document.execCommand).toHaveBeenCalledWith('copy')
    expect(selected).toBe('Test Movie')
    expect(document.querySelector('textarea')).toBe(null)
    expect(document.activeElement).toBe(button)
  })

  it('says when nothing was copied', async () => {
    document.execCommand = vi.fn(() => false)
    expect(await copyText('Test Movie')).toBe(false)
    delete document.execCommand
    expect(await copyText('Test Movie')).toBe(false)
  })
})
