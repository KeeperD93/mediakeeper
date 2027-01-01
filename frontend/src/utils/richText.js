import { HIGHLIGHT_COLORS, TEXT_COLORS, TEXT_SIZES } from '@/constants/richText'

const probe = document.createElement('i')

/** A colour as the browser spells it, whichever way it was written. */
function spelt(color) {
  probe.style.color = ''
  probe.style.color = color
  return probe.style.color
}

const spellings = colors => new Set(colors.map(color => spelt(color.value)))
const TEXT = spellings(TEXT_COLORS)
const HIGHLIGHT = spellings(HIGHLIGHT_COLORS)
const SIZES = new Set(TEXT_SIZES.map(size => size.value))

/**
 * A pasted text without the colours and the sizes of where it comes from: black on the dark
 * portal, it could not be read. Those of the palettes stay, for a text moved around.
 */
export function keepPaletteStyles(html) {
  const { body } = new DOMParser().parseFromString(html, 'text/html')
  for (const { style } of body.querySelectorAll('[style]')) {
    if (!TEXT.has(spelt(style.color))) style.color = ''
    if (!HIGHLIGHT.has(spelt(style.backgroundColor))) style.backgroundColor = ''
    if (!SIZES.has(style.fontSize)) style.fontSize = ''
  }
  for (const mark of body.querySelectorAll('[data-color]')) {
    if (!HIGHLIGHT.has(spelt(mark.dataset.color))) mark.removeAttribute('data-color')
  }
  return body.innerHTML
}
